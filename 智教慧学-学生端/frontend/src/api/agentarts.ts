import axios from 'axios'
import request from '@/utils/request'
import type {
  AgentArtsActionOut as AgentArtsAction,
  AgentArtsChatResponse,
  AgentArtsGraphVisualOut as AgentArtsGraphVisual,
  AgentArtsHashVisualOut as AgentArtsHashVisual,
  AgentArtsMatrixVisualOut as AgentArtsMatrixVisual,
  AgentArtsRuntimeOut as AgentArtsRuntime,
  AgentArtsSequenceVisualOut as AgentArtsSequenceVisual,
  AgentArtsTableVisualOut as AgentArtsTableVisual,
  AgentArtsToolCallOut as AgentArtsToolCall,
  AgentArtsTreeVisualOut as AgentArtsTreeVisual,
} from '@/types/api-generated'

export type {
  AgentArtsAction,
  AgentArtsChatResponse,
  AgentArtsGraphVisual,
  AgentArtsHashVisual,
  AgentArtsMatrixVisual,
  AgentArtsRuntime,
  AgentArtsSequenceVisual,
  AgentArtsTableVisual,
  AgentArtsToolCall,
  AgentArtsTreeVisual,
}

export type AgentArtsVisual =
  | AgentArtsGraphVisual
  | AgentArtsTreeVisual
  | AgentArtsSequenceVisual
  | AgentArtsTableVisual
  | AgentArtsHashVisual
  | AgentArtsMatrixVisual

/** AgentArts 竞赛学生网页的浏览器侧契约；云凭据只存在 backend。 */

const TRUE_VALUES = new Set(['1', 'true', 'yes', 'on'])

/** 前后端开关默认都关闭；只有比赛演示构建显式设置 VITE_AGENTARTS_DEMO_ENABLED=true。 */
export function isAgentArtsDemoEnabled(
  value: unknown = import.meta.env.VITE_AGENTARTS_DEMO_ENABLED,
): boolean {
  return typeof value === 'string' && TRUE_VALUES.has(value.trim().toLowerCase())
}

/** 生成不含敏感信息的演示会话名；后端会再按学生 JWT 做命名空间隔离。 */
export function newAgentArtsSessionId(): string {
  const cryptoApi = globalThis.crypto
  if (cryptoApi && typeof cryptoApi.randomUUID === 'function') return cryptoApi.randomUUID()
  return `demo-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}

export function sendAgentArtsMessage(
  message: string,
  sessionId: string,
  signal?: AbortSignal,
): Promise<AgentArtsChatResponse> {
  return request.post<AgentArtsChatResponse>(
    '/agentarts/chat',
    { message, session_id: sessionId },
    { signal, timeout: 125_000 },
  )
}

function responseDetail(data: unknown): string {
  if (!data || typeof data !== 'object') return ''
  const detail = (data as { detail?: unknown }).detail
  if (typeof detail === 'string') return detail.trim()
  if (!Array.isArray(detail)) return ''
  return detail
    .map(item => {
      if (!item || typeof item !== 'object') return ''
      const message = (item as { msg?: unknown }).msg
      return typeof message === 'string' ? message : ''
    })
    .filter(Boolean)
    .join('；')
}

/** 后端已把上游错误映射为可读 detail；这里再兜底网络中断与超时。 */
export function agentArtsErrorMessage(error: unknown): string {
  if (!axios.isAxiosError(error)) return '本次回答失败，请稍后重试。'
  if (error.code === 'ERR_CANCELED') return '已取消本次请求。'
  const detail = responseDetail(error.response?.data)
  if (detail) return detail
  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
    return '等待 AgentArts 回答超时；运行时可能在冷启动，请稍后重试。'
  }
  if (!error.response) return '无法连接后端服务，请确认 backend 已启动。'
  if (error.response.status === 404) return 'AgentArts 竞赛演示入口未开启。'
  if (error.response.status === 422) return '问题格式不符合要求，请调整后重试。'
  return 'AgentArts 本次回答失败，请稍后重试。'
}
