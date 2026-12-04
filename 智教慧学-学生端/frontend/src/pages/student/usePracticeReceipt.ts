import { ref, watch, type Ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { Question } from '@/api/practice'
import {
  readLearningReceipt,
  readMasteryEvidence,
  recoverLearningReceipt,
  type LearningWriteReceipt,
} from '@/api/learningReliability'
import {
  forgetPendingReceipt,
  pendingReceiptId,
  receiptNeedsAttention,
} from '@/features/learning-runs/learningReceipt'

interface PracticeReceiptOptions {
  currentQuestion: () => Question | null
  isAnswerSubmitted: Ref<boolean>
  submittedAnswer: Ref<string>
  lastRecord: Ref<{
    do_isTrue?: boolean | null
    do_score?: number | null
    misconception?: string | null
    misconception_id?: string | null
  } | null>
}

/**
 * 普通练习的持久回执：刷新或超时后按请求号恢复已保存的判分与待同步效果。
 */
export function usePracticeReceipt(options: PracticeReceiptOptions) {
  const receiptNotice = ref<LearningWriteReceipt | null>(null)
  const receiptBusy = ref(false)

  function practiceReceiptScope(): number | null {
    return options.currentQuestion()?.question_id ?? null
  }

  async function restorePracticeReceipt() {
    const question = options.currentQuestion()
    if (!question) return
    const requestId = pendingReceiptId('practice', question.question_id)
    if (!requestId) return
    try {
      const saved = await readLearningReceipt<Record<string, unknown>>(requestId)
      if (saved.receipt.kind !== 'practice') {
        forgetPendingReceipt('practice', question.question_id)
        return
      }
      const result = saved.result as { question_id?: number; do_stu_answer?: string } | null
      if (result && result.question_id === question.question_id) {
        options.lastRecord.value = saved.result as typeof options.lastRecord.value
        options.isAnswerSubmitted.value = true
        options.submittedAnswer.value = result.do_stu_answer ?? options.submittedAnswer.value
      }
      if (receiptNeedsAttention(saved.receipt)) {
        receiptNotice.value = saved.receipt
      } else {
        receiptNotice.value = null
        forgetPendingReceipt('practice', question.question_id)
      }
    } catch {
      // 404 或本机旧请求号：不再阻止当前作答；同知识点待同步由服务端 409 兜底。
      forgetPendingReceipt('practice', question.question_id)
    }
  }

  /** 同知识点在另一标签/设备留下待同步回执时，服务端 409 后用证据读口找回原请求号。 */
  async function restoreNodePendingReceipt(): Promise<boolean> {
    const question = options.currentQuestion()
    if (!question?.kg_node_uid) return false
    try {
      const evidence = await readMasteryEvidence(question.course_id, question.kg_node_uid)
      const pending = evidence.pending_receipts[0]
      if (!pending) return false
      const saved = await readLearningReceipt<Record<string, unknown>>(pending.request_id)
      receiptNotice.value = saved.receipt
      return true
    } catch {
      return false
    }
  }

  async function recoverPracticeReceipt() {
    const requestId = receiptNotice.value?.request_id
    const scope = practiceReceiptScope()
    if (!requestId || scope === null || receiptBusy.value) return
    receiptBusy.value = true
    try {
      const saved = await recoverLearningReceipt<Record<string, unknown>>(requestId)
      if (receiptNeedsAttention(saved.receipt)) {
        receiptNotice.value = saved.receipt
        ElMessage.warning('仍有记录未同步，可稍后再试')
        return
      }
      receiptNotice.value = null
      forgetPendingReceipt('practice', scope)
      ElMessage.success('未同步的学习记录已恢复')
    } catch (error: any) {
      ElMessage.error(error?.response?.data?.detail || '恢复失败，请稍后重试')
    } finally {
      receiptBusy.value = false
    }
  }

  function clearReceipt() {
    receiptNotice.value = null
  }

  watch(() => options.currentQuestion()?.question_id, () => {
    receiptNotice.value = null
    void restorePracticeReceipt()
  })

  return {
    receiptNotice,
    receiptBusy,
    restorePracticeReceipt,
    restoreNodePendingReceipt,
    recoverPracticeReceipt,
    clearReceipt,
  }
}
