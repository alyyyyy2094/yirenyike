/**
 * 学习时长计时 composable（EP-1 扩展）——页面可见时长近似 + 题目级有效时间。
 *
 * 实现纪律：
 * - visibilitychange 可见性时钟：页面不可见即结算当前段（挂机不计）；
 * - 60s 心跳滚动上报（连续可见会话按分钟切段落库）；
 * - 有效时间：监听 pointerdown/mousemove/keydown/touchstart/wheel/scroll
 *   只重置空闲计时（不记录内容）；60 秒无操作或切标签暂停，回来继续；
 *   单题最多 600 秒；超出标 effective_capped 并封顶；
 * - 页面级（无 questionId）保持旧载荷与旧行为；
 * - 上报走原生 fetch(keepalive)：页面卸载时请求可存活；失败安静丢弃。
 * - 构造逻辑在 utils/studyTime.ts（纯函数，vitest 覆盖）。
 */
import { onMounted, onUnmounted } from 'vue'
import {
  buildQuestionTimeLog, buildTimeLog, EffectiveTimeAccumulator,
  EFFECTIVE_CAP_SECONDS, IDLE_PAUSE_SECONDS, type TimeLogPayload,
} from '@/utils/studyTime'
import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'
import {
  isProcessRecordingEnabled, isProcessRecordingReady, subscribeProcessRecording,
} from '@/utils/processRecording'

const HEARTBEAT_MS = 60_000
const ACTIVITY_EVENTS = ['pointerdown', 'mousemove', 'keydown', 'touchstart', 'wheel', 'scroll'] as const

// 模块级合批队列：同页多实例/快速切换时尾段并入下一批上报
const pending: { log: TimeLogPayload; account: ReturnType<typeof accountSnapshot> }[] = []

async function sendPending() {
  if (!pending.length) return
  const entries = pending.splice(0, pending.length).filter(
    item => isCurrentAccount(item.account)
      && (isProcessRecordingEnabled() || item.log.question_id == null),
  )
  if (!entries.length) return
  const batch = entries.map(item => item.log)
  try {
    const token = entries[0].account.token
    await fetch('/api/learning/time-log', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ logs: batch }),
      keepalive: true,
    })
  } catch {
    /* 安静丢弃：时长是下界近似，丢失不补偿不重试 */
  }
}

export interface StudyTimerOptions {
  /** 当前题目 id 读取器；提供后启用题目级有效计时。 */
  questionId?: () => number | null | undefined
}

export interface StudyTimerHandle {
  setQuestion: (questionId: number | null | undefined, options?: { reset?: boolean }) => void
  pauseQuestion: () => void
  flush: () => void
}

function normalizeQuestionId(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? Math.floor(value) : null
}

export function useStudyTimer(
  scene: TimeLogPayload['scene'],
  options: StudyTimerOptions = {},
): StudyTimerHandle {
  const account = accountSnapshot()
  let visibleSince: number | null = null
  let heartbeat: number | null = null
  let currentQuestionId: number | null = null
  let questionPaused = false
  let lastReportedEffectiveMs = 0
  let questionCapped = false
  const effective = new EffectiveTimeAccumulator({
    idlePauseMs: IDLE_PAUSE_SECONDS * 1000,
    capSeconds: EFFECTIVE_CAP_SECONDS,
  })

  function readQuestion(): number | null {
    if (!options.questionId) return null
    try {
      return normalizeQuestionId(options.questionId())
    } catch {
      return null
    }
  }

  /** 结算当前可见段入队；满一段就尝试发送 */
  function settle(now = Date.now()) {
    if (!isCurrentAccount(account)) { visibleSince = null; return }
    if (visibleSince === null) return
    const started = visibleSince
    const effectiveAllowed = currentQuestionId !== null && !questionPaused
      && isProcessRecordingEnabled() && isProcessRecordingReady()
    let log: TimeLogPayload | null
    if (effectiveAllowed) {
      const snap = effective.snapshot(now)
      const deltaMs = Math.max(0, snap.effectiveMs - lastReportedEffectiveMs)
      log = buildQuestionTimeLog(scene, currentQuestionId as number, started, now, deltaMs, {
        capped: questionCapped || snap.capped,
      })
      if (log) {
        lastReportedEffectiveMs = snap.effectiveMs
        if (snap.capped) questionCapped = true
      }
    } else {
      log = buildTimeLog(scene, started, now)
    }
    visibleSince = now
    if (log) pending.push({ log, account })
    if (pending.length >= 3) sendPending()
  }

  function setQuestion(questionId: number | null | undefined, options: { reset?: boolean } = {}) {
    const next = normalizeQuestionId(questionId)
    if (next === currentQuestionId && !options.reset) return
    const now = Date.now()
    settle(now)
    currentQuestionId = next
    questionPaused = false
    lastReportedEffectiveMs = 0
    questionCapped = false
    effective.reset(now)
    if (document.hidden || !isProcessRecordingEnabled() || !isProcessRecordingReady()) {
      effective.pause(now)
    } else {
      effective.resume(now)
    }
    if (visibleSince !== null) visibleSince = now
  }

  function pauseQuestion() {
    if (currentQuestionId === null) return
    const now = Date.now()
    settle(now)
    questionPaused = true
    effective.pause(now)
  }

  function syncQuestion() {
    if (options.questionId) setQuestion(readQuestion())
  }

  function onActivity() {
    if (document.hidden || questionPaused) return
    if (!isProcessRecordingEnabled() || !isProcessRecordingReady()) return
    effective.activity(Date.now())
  }

  function onVisibilityChange() {
    const now = Date.now()
    if (document.hidden) {
      effective.pause(now)
      settle(now)
      sendPending()
      visibleSince = null // 隐藏期间不计时，回可见重新起段
    } else if (visibleSince === null) {
      visibleSince = now
      if (!questionPaused && isProcessRecordingEnabled() && isProcessRecordingReady()) {
        effective.resume(now)
      }
    }
  }

  function clearListeners() {
    document.removeEventListener('visibilitychange', onVisibilityChange)
    for (const name of ACTIVITY_EVENTS) {
      document.removeEventListener(name, onActivity, name === 'scroll')
    }
  }

  onMounted(() => {
    const now = Date.now()
    currentQuestionId = readQuestion()
    if (document.hidden) {
      visibleSince = null
      effective.pause(now)
    } else {
      visibleSince = now
      if (isProcessRecordingEnabled() && isProcessRecordingReady()) {
        effective.resume(now)
      } else {
        effective.reset(now)
        effective.pause(now)
      }
    }
    document.addEventListener('visibilitychange', onVisibilityChange)
    for (const name of ACTIVITY_EVENTS) {
      if (name === 'scroll') document.addEventListener(name, onActivity, true)
      else document.addEventListener(name, onActivity, { passive: true })
    }
    heartbeat = window.setInterval(() => {
      syncQuestion()
      settle()
      sendPending()
    }, HEARTBEAT_MS)
  })

  const unsubscribe = subscribeProcessRecording((enabledNow) => {
    const now = Date.now()
    if (!enabledNow) {
      effective.reset(now)
      effective.pause(now)
      lastReportedEffectiveMs = 0
      questionCapped = false
      for (let i = pending.length - 1; i >= 0; i -= 1) {
        if (pending[i].log.question_id != null) pending.splice(i, 1)
      }
      return
    }
    if (!document.hidden && !questionPaused && currentQuestionId !== null) {
      effective.reset(now)
      effective.pause(now)
      effective.resume(now)
    }
  })

  onUnmounted(() => {
    const now = Date.now()
    effective.pause(now)
    settle(now)
    clearListeners()
    unsubscribe()
    if (heartbeat !== null) window.clearInterval(heartbeat)
    sendPending()
  })

  return {
    setQuestion,
    pauseQuestion,
    flush: () => { settle(); sendPending() },
  }
}
