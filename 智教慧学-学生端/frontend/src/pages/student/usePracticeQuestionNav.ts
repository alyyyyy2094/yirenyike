import { ref, type Ref } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchQuestionById, type Question } from '@/api/practice'

interface PracticeQuestionNavOptions {
  questions: Ref<Question[]>
  currentIndex: Ref<number>
  submitting: Ref<boolean>
  captureAskForStuck: () => void
  resetAnswer: () => void
}

/**
 * 普通练习的上/下一题与仪表盘 ID 列表切换。
 *
 * 连点时用请求序号丢弃过期响应，避免慢返回覆盖新题。
 */
export function usePracticeQuestionNav(options: PracticeQuestionNavOptions) {
  const cachedIdList = ref<number[]>([])
  const cachedIndex = ref(0)
  let loadSeq = 0

  async function loadQuestionByCachedIndex() {
    const targetId = cachedIdList.value[cachedIndex.value]
    if (!targetId) return
    const seq = ++loadSeq
    try {
      const question = await fetchQuestionById(targetId)
      if (seq !== loadSeq) return
      if (question) {
        options.questions.value = [question]
        options.currentIndex.value = 0
        options.resetAnswer()
        ElMessage.success(`已切换至第 ${cachedIndex.value + 1} 题`)
      }
    } catch (error) {
      if (seq !== loadSeq) return
      console.error('切换题目失败:', error)
      ElMessage.error('切换题目失败')
    }
  }

  async function prevQuestion() {
    if (options.submitting.value) return
    options.captureAskForStuck()
    if (cachedIdList.value.length > 0) {
      if (cachedIndex.value > 0) {
        cachedIndex.value--
        await loadQuestionByCachedIndex()
      } else {
        ElMessage.warning('已经是第一题了')
      }
    } else if (options.currentIndex.value > 0) {
      options.currentIndex.value--
      options.resetAnswer()
      ElMessage.success('已切换至上一题')
    } else {
      ElMessage.warning('已经是第一题了')
    }
  }

  async function nextQuestion() {
    if (options.submitting.value) return
    options.captureAskForStuck()
    if (cachedIdList.value.length > 0) {
      if (cachedIndex.value < cachedIdList.value.length - 1) {
        cachedIndex.value++
        await loadQuestionByCachedIndex()
      } else {
        ElMessage.warning('已经是最后一题了')
      }
    } else if (options.currentIndex.value < options.questions.value.length - 1) {
      options.currentIndex.value++
      options.resetAnswer()
      ElMessage.success('已切换至下一题')
    } else {
      ElMessage.warning('已经是最后一题了')
    }
  }

  return {
    cachedIdList,
    cachedIndex,
    prevQuestion,
    nextQuestion,
    loadQuestionByCachedIndex,
  }
}
