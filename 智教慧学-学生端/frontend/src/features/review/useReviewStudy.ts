/** 先回忆 → 核对 → 自评弹层的状态；评分的重试与回执仍由 useReviewQueue 负责。 */
import { ref } from 'vue'
import { readReviewStudy, type ReviewItem, type ReviewStudy } from '@/api/consolidation'
import { emitProcessEvent } from '@/api/learningProcess'
import type { ReviewRating } from './model'

interface UseReviewStudyOptions {
  grade: (item: ReviewItem, rating: ReviewRating) => Promise<boolean>
}

export function useReviewStudy(options: UseReviewStudyOptions) {
  const studyOpen = ref(false)
  const studyItem = ref<ReviewItem | null>(null)
  const study = ref<ReviewStudy | null>(null)
  const studyLoading = ref(false)
  const studyError = ref('')
  const studyReveal = ref(false)
  let studyVersion = 0

  async function load(reveal: boolean) {
    const item = studyItem.value
    if (!item || studyLoading.value) return
    const version = studyVersion
    studyLoading.value = true
    studyError.value = ''
    studyReveal.value = reveal
    try {
      const result = await readReviewStudy(item.id, reveal)
      if (version === studyVersion) {
        study.value = result
        if (reveal) {
          emitProcessEvent({
            event_type: 'review_recalled',
            source_type: 'review',
            source_id: item.id,
            kg_node_name: item.kg_node_name,
            payload: { result: 'revealed', item_id: item.id },
          })
        }
      }
    } catch (error: any) {
      if (version === studyVersion) {
        studyError.value = error?.response?.data?.detail || '复习内容读取失败，请重试'
      }
    } finally {
      if (version === studyVersion) studyLoading.value = false
    }
  }

  function close() {
    studyVersion += 1
    studyOpen.value = false
    studyItem.value = null
    study.value = null
    studyLoading.value = false
    studyError.value = ''
  }

  /** 普通到期项：先只看题干回忆，再揭示参考内容，最后按真实感受自评。 */
  function open(item: ReviewItem) {
    close()
    studyItem.value = item
    studyOpen.value = true
    void load(false)
  }

  async function gradeFromStudy(rating: ReviewRating) {
    const item = studyItem.value
    if (!item) return
    const version = studyVersion
    const saved = await options.grade(item, rating)
    if (saved && version === studyVersion) close()
  }

  return {
    studyOpen, studyItem, study, studyLoading, studyError, studyReveal,
    openStudy: open, loadStudy: load, closeStudy: close, gradeFromStudy,
  }
}
