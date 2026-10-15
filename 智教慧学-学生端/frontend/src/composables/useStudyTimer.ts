/**
 * 学习时长计时 composable（time-on-task 立项）——页面可见时长近似口径。
 *
 * 实现纪律：
 * - visibilitychange 可见性时钟：页面不可见即结算当前段（挂机不计）；
 * - 60s 心跳滚动上报（连续可见会话按分钟切段落库）；
 * - 上报走原生 fetch(keepalive)：页面卸载时请求可存活（axios 包装不保活）；
 *   失败安静丢弃、永不重试不弹错——埋点是非关键路径，绝不影响学习主链路；
 * - 本项目页面级无 KeepAlive（WorkbenchLayout 只有 Transition），路由切走即
 *   unmount → onUnmounted 收段上报即可，无需 onActivated/onDeactivated。
 * - 构造逻辑在 utils/studyTime.ts（纯函数，vitest 覆盖）。
 */
import { onMounted, onUnmounted } from 'vue'
import { buildTimeLog, type TimeLogPayload } from '@/utils/studyTime'
import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'

const HEARTBEAT_MS = 60_000

// 模块级合批队列：同页多实例/快速切换时尾段并入下一批上报
const pending: { log: TimeLogPayload; account: ReturnType<typeof accountSnapshot> }[] = []

async function sendPending() {
  if (!pending.length) return
  const entries = pending.splice(0, pending.length).filter(item => isCurrentAccount(item.account))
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

export function useStudyTimer(scene: TimeLogPayload['scene']) {
  const account = accountSnapshot()
  let visibleSince: number | null = null
  let heartbeat: number | null = null

  /** 结算当前可见段入队；满一段就尝试发送 */
  function settle() {
    if (!isCurrentAccount(account)) { visibleSince = null; return }
    if (visibleSince === null) return
    const log = buildTimeLog(scene, visibleSince, Date.now())
    visibleSince = Date.now()
    if (log) pending.push({ log, account })
    if (pending.length >= 3) sendPending()
  }

  function onVisibilityChange() {
    if (document.hidden) {
      settle()
      sendPending()
      visibleSince = null // 隐藏期间不计时，回可见重新起段
    } else if (visibleSince === null) {
      visibleSince = Date.now()
    }
  }

  onMounted(() => {
    visibleSince = Date.now()
    document.addEventListener('visibilitychange', onVisibilityChange)
    heartbeat = window.setInterval(() => {
      settle()
      sendPending()
    }, HEARTBEAT_MS)
  })

  onUnmounted(() => {
    settle()
    document.removeEventListener('visibilitychange', onVisibilityChange)
    if (heartbeat !== null) window.clearInterval(heartbeat)
    sendPending()
  })
}
