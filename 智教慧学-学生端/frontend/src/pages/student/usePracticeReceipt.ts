import { watch, type Ref } from 'vue'
import type { Question } from '@/api/practice'
import { readMasteryEvidence } from '@/api/learningReliability'
import { pendingReceiptId } from '@/features/learning-runs/learningReceipt'
import { useWriteReceipt } from '@/composables/useWriteReceipt'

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
  const receiptState = useWriteReceipt<Record<string, unknown>>({
    kind: 'practice',
    successMessage: '未同步的学习记录已恢复',
    errorMessage: '恢复失败，请稍后重试',
  })
  const receiptNotice = receiptState.receipt
  const receiptBusy = receiptState.busy

  async function restorePracticeReceipt() {
    const question = options.currentQuestion()
    if (!question) return
    const requestId = pendingReceiptId('practice', question.question_id)
    if (!requestId) return
    // 404 或本机旧请求号：不再阻止当前作答；同知识点待同步由服务端 409 兜底。
    await receiptState.restore(requestId, (saved) => {
      const result = saved as { question_id?: number; do_stu_answer?: string } | null
      if (result && result.question_id === question.question_id) {
        options.lastRecord.value = saved as typeof options.lastRecord.value
        options.isAnswerSubmitted.value = true
        options.submittedAnswer.value = result.do_stu_answer ?? options.submittedAnswer.value
      }
    }, question.question_id)
  }

  /** 同知识点在另一标签/设备留下待同步回执时，服务端 409 后用证据读口找回原请求号。 */
  async function restoreNodePendingReceipt(): Promise<boolean> {
    const question = options.currentQuestion()
    if (!question?.kg_node_uid) return false
    try {
      const evidence = await readMasteryEvidence(question.course_id, question.kg_node_uid)
      const pending = evidence.pending_receipts[0]
      if (!pending) return false
      return await receiptState.restore(pending.request_id, () => undefined, question.question_id)
    } catch {
      return false
    }
  }

  async function recoverPracticeReceipt() {
    await receiptState.recover()
  }

  function clearReceipt() {
    receiptState.clear()
  }

  watch(() => options.currentQuestion()?.question_id, () => {
    receiptState.track(null)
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
