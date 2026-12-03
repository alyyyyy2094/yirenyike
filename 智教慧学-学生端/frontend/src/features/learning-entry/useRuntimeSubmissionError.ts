import { type Ref } from 'vue'
import { runtimeHttpError, type RuntimeConversation } from '@/api/teachingRuntime'

interface RuntimeSubmissionErrorOptions {
  scopeVersion: () => number
  error: Ref<string>
  hasPendingRequest: () => boolean
  conversation: Ref<string>
  syncConversationInfo: (id: string, expectedScope: number) => Promise<RuntimeConversation | null>
}

/**
 * 提交/恢复失败时的用户提示。
 *
 * 只有版本冲突且存在待恢复请求时才重新拉对话信息，避免把普通网络错误
 * 误判成对话状态问题，也保留原草稿。
 */
export function useRuntimeSubmissionError(options: RuntimeSubmissionErrorOptions) {
  async function handleSubmissionError(exc: unknown, expectedScope: number) {
    if (expectedScope !== options.scopeVersion()) return
    const problem = runtimeHttpError(exc)
    options.error.value = problem?.message ?? String(exc)
    if (problem?.code !== 'CONFLICT_STALE_REVISION' || !options.hasPendingRequest()) return
    try {
      const row = await options.syncConversationInfo(options.conversation.value, expectedScope)
      if (row?.archived_at && expectedScope === options.scopeVersion()) options.error.value = ''
    } catch {
      // 保留服务器原来的失败原因及输入草稿。
    }
  }

  return { handleSubmissionError }
}
