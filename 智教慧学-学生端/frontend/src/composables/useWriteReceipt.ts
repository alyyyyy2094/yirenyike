/** 学习写入回执的唯一恢复入口：读取、恢复、待同步提示和本机请求号清理。 */
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  readLearningReceipt,
  recoverLearningReceipt,
  type LearningWriteReceipt,
} from '@/api/learningReliability'
import {
  forgetPendingReceipt,
  receiptNeedsAttention,
  type ReceiptKind,
} from '@/features/learning-runs/learningReceipt'

interface UseWriteReceiptOptions {
  kind: ReceiptKind
  successMessage?: string
  pendingMessage?: string
  errorMessage?: string
}

export function useWriteReceipt<T>(options: UseWriteReceiptOptions) {
  const receipt = ref<LearningWriteReceipt | null>(null)
  const busy = ref(false)
  const scope = ref<string | number | null>(null)
  const lastError = ref<any>(null)
  const lastPending = ref(false)

  function track(next: LearningWriteReceipt | null | undefined, nextScope: string | number | null = null) {
    const needsAttention = Boolean(next && receiptNeedsAttention(next))
    scope.value = nextScope
    receipt.value = needsAttention ? next! : null
    if (nextScope != null && !needsAttention) {
      forgetPendingReceipt(options.kind, nextScope)
    }
  }

  function clear() {
    if (scope.value != null) forgetPendingReceipt(options.kind, scope.value)
    receipt.value = null
    scope.value = null
  }

  /** 按请求号恢复已保存结果；只处理同 kind，换号或 404 时清理本机记录。 */
  async function restore(
    requestId: string,
    apply: (result: T) => void | Promise<void>,
    nextScope: string | number | null = null,
  ): Promise<boolean> {
    try {
      const saved = await readLearningReceipt<T>(requestId)
      if (saved.receipt.kind !== options.kind) {
        if (nextScope != null) forgetPendingReceipt(options.kind, nextScope)
        return false
      }
      await apply(saved.result)
      track(saved.receipt, nextScope ?? scope.value)
      return true
    } catch {
      if (nextScope != null) forgetPendingReceipt(options.kind, nextScope)
      return false
    }
  }

  /** 恢复当前待同步回执；apply 用于把服务端结果写回页面。 */
  async function recover(apply?: (result: T) => void | Promise<void>): Promise<boolean> {
    const requestId = receipt.value?.request_id
    if (!requestId || busy.value) return false
    busy.value = true
    lastError.value = null
    lastPending.value = false
    try {
      const saved = await recoverLearningReceipt<T>(requestId)
      if (receiptNeedsAttention(saved.receipt)) {
        lastPending.value = true
        receipt.value = saved.receipt
        if (options.pendingMessage !== '') {
          ElMessage.warning(options.pendingMessage ?? '仍有记录未同步，可稍后再试')
        }
        return false
      }
      const currentScope = scope.value
      receipt.value = null
      scope.value = null
      if (currentScope != null) forgetPendingReceipt(options.kind, currentScope)
      if (options.successMessage !== '') {
        ElMessage.success(options.successMessage ?? '未同步的学习记录已恢复')
      }
      if (apply) await apply(saved.result)
      return true
    } catch (error: any) {
      lastError.value = error
      if (options.errorMessage !== '') {
        ElMessage.error(error?.response?.data?.detail || options.errorMessage || '恢复失败，请稍后重试')
      }
      return false
    } finally {
      busy.value = false
    }
  }

  /** 证据抽屉等按列表里的 request_id 逐条恢复，不占用页面唯一回执状态。 */
  async function recoverById(
    requestId: string,
    apply: (result: T) => void | Promise<void>,
  ): Promise<boolean> {
    lastError.value = null
    lastPending.value = false
    try {
      const saved = await recoverLearningReceipt<T>(requestId)
      await apply(saved.result)
      lastPending.value = receiptNeedsAttention(saved.receipt)
      return !lastPending.value
    } catch (error: any) {
      lastError.value = error
      if (options.errorMessage !== '') {
        ElMessage.error(error?.response?.data?.detail || options.errorMessage || '恢复失败，请稍后重试')
      }
      return false
    }
  }

  return {
    receipt, busy, scope, lastError, lastPending,
    track, clear, restore, recover, recoverById,
  }
}
