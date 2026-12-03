import { ref } from 'vue'
import { extractStuckCandidates, type StuckCandidate } from '@/api/consolidation'
import type { PracticeAskSnapshot } from './usePracticeAsk'

/**
 * 换题时从刚结束的题目问答中提炼卡点候选。
 *
 * 只生成候选并等待学生确认，不自动落库；提炼失败安静降级。
 */
export function usePracticeStuck() {
  const stuckVisible = ref(false)
  const stuckCandidates = ref<StuckCandidate[]>([])
  const stuckNodeName = ref('')
  const stuckKgId = ref<number>()
  let stuckSeq = 0

  async function requestStuckExtract(snap: PracticeAskSnapshot) {
    const seq = ++stuckSeq
    try {
      const resp = await extractStuckCandidates({
        kg_node_name: snap.nodeName || undefined,
        question_context: snap.questionContext,
        chat_history: snap.history,
      })
      if (seq !== stuckSeq) return
      if (resp.stuck_points?.length) {
        stuckCandidates.value = resp.stuck_points
        stuckNodeName.value = snap.nodeName
        stuckKgId.value = snap.kgId
        stuckVisible.value = true
      }
    } catch {
      // 安静降级：提炼失败不出候选
    }
  }

  return {
    stuckVisible,
    stuckCandidates,
    stuckNodeName,
    stuckKgId,
    requestStuckExtract,
  }
}
