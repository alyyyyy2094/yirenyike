/**
 * 学习时长纯函数（time-on-task 立项）——composable 只做 DOM/定时器接线，
 * 构造逻辑在此（node 环境可测，与 skillTree 同结构）。
 *
 * 口径（立项拍板）：
 * - "学习时长" = 页面可见时长近似（visibilitychange 时钟），界面不宣称"专注时长"；
 * - 三闸防虚增：单段 <5s 丢弃（噪声）/ 单段 ≥30min 封顶切新段 / 服务端 clamp ≤3600s；
 * - ended_at 按 started_at + 封顶后时长推导（与服务端账目一致，不取原始挂钟）。
 */

export interface TimeLogPayload {
  scene: 'practice' | 'review' | 'knowledge'
  duration_seconds: number
  started_at: string
  ended_at: string
}

export const SEGMENT_CAP_SECONDS = 30 * 60
export const MIN_REPORT_SECONDS = 5

/** 由可见时段构造上报载荷；不足阈值或非法时段返回 null（安静丢弃） */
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
