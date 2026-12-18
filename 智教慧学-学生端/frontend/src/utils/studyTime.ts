/**
 * 学习时长与有效计时纯函数（EP-1）。
 *
 * - 页面可见时长近似保持旧口径（<5s 丢弃 / 单段 30min 封顶）；
 * - 有效时间单独累计：60 秒无操作暂停、切标签暂停、回来继续，单题封顶 600 秒；
 * - 不记录鼠标轨迹/按键内容/剪贴板，事件只用于重置空闲计时。
 */

export interface TimeLogPayload {
  scene: 'practice' | 'review' | 'knowledge'
  duration_seconds: number
  started_at: string
  ended_at: string
  question_id?: number
  effective_seconds?: number
  effective_capped?: boolean
}

export interface QuestionTimeLogPayload extends TimeLogPayload {
  question_id: number
  effective_seconds: number
  effective_capped: boolean
}

export const SEGMENT_CAP_SECONDS = 30 * 60
export const MIN_REPORT_SECONDS = 5
export const IDLE_PAUSE_SECONDS = 60
export const EFFECTIVE_CAP_SECONDS = 600

/** 由可见时段构造旧版上报载荷；不足阈值或非法时段返回 null（安静丢弃） */
export function buildTimeLog(
  scene: TimeLogPayload['scene'],
  startedAtMs: number,
  endedAtMs: number,
): TimeLogPayload | null {
  if (!(endedAtMs > startedAtMs)) return null
  const rawSeconds = Math.floor((endedAtMs - startedAtMs) / 1000)
  if (rawSeconds < MIN_REPORT_SECONDS) return null
  const duration = Math.min(rawSeconds, SEGMENT_CAP_SECONDS)
  return {
    scene,
    duration_seconds: duration,
    started_at: new Date(startedAtMs).toISOString(),
    ended_at: new Date(startedAtMs + duration * 1000).toISOString(),
  }
}

/** 题目级载荷：总停留沿用 duration_seconds，同时附有效时间与封顶标记。 */
export function buildQuestionTimeLog(
  scene: TimeLogPayload['scene'],
  questionId: number,
  startedAtMs: number,
  endedAtMs: number,
  effectiveMs: number,
  options: { capSeconds?: number; capped?: boolean } = {},
): QuestionTimeLogPayload | null {
  if (!Number.isFinite(questionId) || questionId <= 0) return null
  const base = buildTimeLog(scene, startedAtMs, endedAtMs)
  if (!base) return null
  const cap = options.capSeconds ?? EFFECTIVE_CAP_SECONDS
  const rawEffective = Math.max(0, Math.floor(effectiveMs / 1000))
  return {
    ...base,
    question_id: questionId,
    effective_seconds: Math.min(rawEffective, cap),
    effective_capped: Boolean(options.capped) || rawEffective > cap,
  }
}

export interface EffectiveTimerOptions {
  idlePauseMs?: number
  capSeconds?: number
}

/**
 * 有效时间累计器：只在可见且最近一次操作后 60 秒内累计。
 * - resume(now) 开始/恢复计时；
 * - activity(now) 重置空闲窗口；空窗结束后的新操作开启新有效段；
 * - pause(now) 切标签/离开时结算并暂停；
 * - snapshot(now) 返回当前封顶后的有效毫秒与是否超限。
 */
export class EffectiveTimeAccumulator {
  private readonly idlePauseMs: number
  private readonly capSeconds: number
  private activeStart: number | null = null
  private lastActivity: number | null = null
  private accumulatedMs = 0

  constructor(options: EffectiveTimerOptions = {}) {
    this.idlePauseMs = options.idlePauseMs ?? IDLE_PAUSE_SECONDS * 1000
    this.capSeconds = options.capSeconds ?? EFFECTIVE_CAP_SECONDS
  }

  private close(now: number) {
    if (this.activeStart === null) return
    const last = this.lastActivity ?? now
    const cutoff = Math.min(now, last + this.idlePauseMs)
    if (cutoff > this.activeStart) this.accumulatedMs += cutoff - this.activeStart
    this.activeStart = null
    this.lastActivity = null
  }

  resume(now: number) {
    if (this.activeStart === null) {
      this.activeStart = now
      this.lastActivity = now
    }
  }

  activity(now: number) {
    if (this.activeStart === null) {
      this.resume(now)
      return
    }
    const last = this.lastActivity ?? now
    if (now - last > this.idlePauseMs) {
      const cutoff = last + this.idlePauseMs
      if (cutoff > this.activeStart) this.accumulatedMs += cutoff - this.activeStart
      this.activeStart = now
      this.lastActivity = now
      return
    }
    this.lastActivity = now
  }

  pause(now: number) {
    this.close(now)
  }

  reset(now: number | null = null) {
    this.accumulatedMs = 0
    this.activeStart = now
    this.lastActivity = now
  }

  snapshot(now: number): { effectiveMs: number; rawEffectiveMs: number; capped: boolean } {
    let total = this.accumulatedMs
    if (this.activeStart !== null) {
      const last = this.lastActivity ?? now
      const cutoff = Math.min(now, last + this.idlePauseMs)
      if (cutoff > this.activeStart) total += cutoff - this.activeStart
    }
    const capMs = this.capSeconds * 1000
    return {
      effectiveMs: Math.min(total, capMs),
      rawEffectiveMs: total,
      capped: total > capMs,
    }
  }
}
