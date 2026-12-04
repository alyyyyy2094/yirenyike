/**
 * 今日复习队列状态：加载、筛选、定位、自评与回执恢复。
 * 账号切换由页面统一重置，组合式函数只负责队列本身。
 */
import { computed, onActivated, onMounted, ref, watch, type Ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  fetchReviewDue,
  fetchReviewForecast,
  gradeReviewItem,
  removeReviewItem,
  type ReviewItem,
} from '@/api/consolidation'
import { recoverLearningReceipt, type LearningWriteReceipt } from '@/api/learningReliability'
import {
  forgetPendingReceipt, newReceiptRequestId, receiptNeedsAttention, rememberPendingReceipt,
} from '@/features/learning-runs/learningReceipt'
import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'
import {
  DUE_PAGE_SIZE,
  FORECAST_DAYS,
  defaultDueFilter,
  filterDueItems,
  focusItemLimit,
  focusReviewIds,
  forecastBarHeight,
  forecastMaxCount,
  forecastTotal,
  groupDueItems,
  partitionReviewItems,
  reviewGradeSuccessMessage,
  shouldRenewReviewGradeRequest,
  type DueFilter,
  type ForecastDay,
  type ReviewRating,
} from './model'

interface UseReviewQueueOptions {
  focusIds: Ref<string[]>
  focusSectionName: Ref<string>
  /** 深链接定位展开后回调，由页面负责滚动。 */
  onFocusApplied?: () => void
}

export function useReviewQueue(options: UseReviewQueueOptions) {
  const loading = ref(true)
  const dueError = ref('')
  const forecastError = ref(false)
  const items = ref<ReviewItem[]>([])
  const forecast = ref<ForecastDay[]>([])
  const gradingId = ref<number | null>(null)
  const receiptNotice = ref<LearningWriteReceipt | null>(null)
  const receiptScope = ref<string | null>(null)
  const receiptBusy = ref(false)
  const gradeRequest = ref<{ itemId: number; rating: ReviewRating; requestId: string } | null>(null)
  const flippedIds = ref<Set<number>>(new Set())

  // ---- 逾期分层：默认先清逾期最久的，长列表可搜索/分段加载 ----
  const dueFilter = ref<DueFilter>('urgent')
  const dueSearch = ref('')
  const dueLimit = ref(DUE_PAGE_SIZE)
  const filterInitialized = ref(false)

  const partition = computed(() => partitionReviewItems(items.value))
  const practiceItems = computed(() => partition.value.practice)
  const cardItems = computed(() => partition.value.cards)
  const recallItems = computed(() => partition.value.recalls)

  const focusSet = computed(() =>
    focusReviewIds(items.value, options.focusIds.value, options.focusSectionName.value))
  const focusActive = computed(() =>
    focusSet.value.size > 0 || Boolean(options.focusSectionName.value))
  const focusFoundCount = computed(() =>
    items.value.filter(item => focusSet.value.has(String(item.id))).length)

  function isFocused(id: number) {
    return focusSet.value.has(String(id))
  }

  const dueTotal = computed(() => items.value.length)
  const practiceDueTotal = computed(() => practiceItems.value.length)
  const dueQuestionCount = computed(() =>
    practiceItems.value.filter(item => item.target_type === 'question').length)
  const dueNodeCount = computed(() =>
    practiceItems.value.filter(item => item.target_type === 'node').length)
  const overdueMax = computed(() =>
    Math.max(0, ...items.value.map(item => item.overdue_days || 0)))
  const forecastCount = computed(() => forecastTotal(forecast.value))
  const forecastPeak = computed(() => forecastMaxCount(forecast.value))

  const dueGroup = computed(() => groupDueItems(practiceItems.value))
  const urgentItems = computed(() => dueGroup.value.urgent)
  const weekItems = computed(() => dueGroup.value.week)
  const recentItems = computed(() => dueGroup.value.recent)

  const filteredDueItems = computed(() =>
    filterDueItems(practiceItems.value, dueFilter.value, dueSearch.value))
  const visibleDueItems = computed(() => filteredDueItems.value.slice(0, dueLimit.value))
  const remainingDue = computed(() =>
    Math.max(0, filteredDueItems.value.length - visibleDueItems.value.length))

  watch([dueFilter, dueSearch], () => {
    if (!focusActive.value) dueLimit.value = DUE_PAGE_SIZE
  })

  function setDueFilter(kind: DueFilter) {
    dueSearch.value = ''
    dueFilter.value = kind
  }

  function applyFocus() {
    if (!focusActive.value) return
    dueFilter.value = 'all'
    dueSearch.value = ''
    dueLimit.value = focusItemLimit(practiceItems.value, focusSet.value)
    options.onFocusApplied?.()
  }

  function toggleFlip(id: number) {
    const next = new Set(flippedIds.value)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    flippedIds.value = next
  }

  let loadVersion = 0

  async function load() {
    const version = ++loadVersion
    loading.value = true
    dueError.value = ''
    forecastError.value = false
    let account: ReturnType<typeof accountSnapshot> | undefined
    try {
      account = accountSnapshot()
      const [due, fc] = await Promise.allSettled([
        fetchReviewDue(),
        fetchReviewForecast(FORECAST_DAYS),
      ])
      if (version !== loadVersion || !isCurrentAccount(account)) return
      if (due.status === 'rejected') throw due.reason
      const dueIds = new Set(due.value.items.map(item => item.id))
      items.value = due.value.items
      forecast.value = fc.status === 'fulfilled' ? fc.value : []
      forecastError.value = fc.status === 'rejected'
      if (!filterInitialized.value) {
        dueFilter.value = defaultDueFilter(practiceItems.value)
        filterInitialized.value = true
      }
      flippedIds.value = new Set([...flippedIds.value].filter(id => dueIds.has(id)))
      applyFocus()
    } catch (error: any) {
      if (version !== loadVersion || (account && !isCurrentAccount(account))) return
      const detail = error?.response?.data?.detail
      dueError.value = typeof detail === 'string' && detail.trim() ? detail : '复习队列获取失败'
    } finally {
      if (version === loadVersion && (!account || isCurrentAccount(account))) loading.value = false
    }
  }

  onMounted(load)
  onActivated(() => {
    if (!loading.value) load()
  })

  async function grade(item: ReviewItem, rating: ReviewRating) {
    if (gradingId.value !== null) return false
    gradingId.value = item.id
    const scope = `${item.id}:${rating}`
    // 同一次自评重试复用请求号；换评分档位则换号，由 expected_due_date 防止重复排期。
    const requestId = gradeRequest.value?.itemId === item.id && gradeRequest.value.rating === rating
      ? gradeRequest.value.requestId
      : newReceiptRequestId()
    gradeRequest.value = { itemId: item.id, rating, requestId }
    rememberPendingReceipt('review_grade', scope, requestId)
    try {
      const updated = await gradeReviewItem(item.id, rating, {
        requestId,
        expectedDueDate: item.due_date,
      })
      if (updated.receipt && receiptNeedsAttention(updated.receipt)) {
        receiptNotice.value = updated.receipt
        receiptScope.value = scope
      } else {
        receiptNotice.value = null
        receiptScope.value = null
      }
      forgetPendingReceipt('review_grade', scope)
      gradeRequest.value = null
      ElMessage.success(reviewGradeSuccessMessage(rating))
      await load()
      return true
    } catch (error: any) {
      // 4xx 明确未落库时换号；网络超时和 409 保留原号，让同一档位重试沿用原命令。
      if (shouldRenewReviewGradeRequest(error?.response?.status)) {
        forgetPendingReceipt('review_grade', scope)
        gradeRequest.value = null
      }
      ElMessage.error(error?.response?.data?.detail || '评分失败')
      return false
    } finally {
      gradingId.value = null
    }
  }

  async function recoverReviewReceipt() {
    const requestId = receiptNotice.value?.request_id
    const scope = receiptScope.value
    if (!requestId || receiptBusy.value) return
    receiptBusy.value = true
    try {
      const saved = await recoverLearningReceipt(requestId)
      if (receiptNeedsAttention(saved.receipt)) {
        receiptNotice.value = saved.receipt
        ElMessage.warning('仍有记录未同步，可稍后再试')
        return
      }
      receiptNotice.value = null
      receiptScope.value = null
      if (scope) forgetPendingReceipt('review_grade', scope)
      ElMessage.success('未同步的复习记录已恢复')
      await load()
    } catch (error: any) {
      ElMessage.error(error?.response?.data?.detail || '恢复失败，请稍后重试')
    } finally {
      receiptBusy.value = false
    }
  }

  /** 概念卡移除（拍板：复用 DELETE /review/{id} 既有语义）——破坏性操作加确认。 */
  async function removeCard(item: ReviewItem) {
    try {
      await ElMessageBox.confirm(
        `将「${item.kg_node_name}」移出复习队列？该概念的复习进度会被删除。`,
        '移除概念卡',
        { confirmButtonText: '移除', cancelButtonText: '取消', type: 'warning' },
      )
    } catch {
      return
    }
    try {
      await removeReviewItem(item.id)
      ElMessage.success('概念卡已移除')
      await load()
    } catch (error: any) {
      ElMessage.error(error?.response?.data?.detail || '移除失败')
    }
  }

  /** 账号切换：取消在途响应并清空本账号视图；是否重新加载由页面决定。 */
  function reset() {
    loadVersion += 1
    items.value = []
    forecast.value = []
    dueError.value = ''
    forecastError.value = false
    flippedIds.value = new Set()
    filterInitialized.value = false
    loading.value = false
  }

  return {
    loading, dueError, forecastError, items, forecast,
    gradingId, receiptNotice, receiptScope, receiptBusy,
    flippedIds,
    dueFilter, dueSearch, dueLimit, filterInitialized,
    practiceItems, cardItems, recallItems,
    focusSet, focusActive, focusFoundCount, isFocused,
    dueTotal, practiceDueTotal, dueQuestionCount, dueNodeCount, overdueMax,
    forecastCount, forecastPeak,
    urgentItems, weekItems, recentItems,
    filteredDueItems, visibleDueItems, remainingDue,
    forecastBarHeight,
    setDueFilter, applyFocus, toggleFlip,
    load, grade, recoverReviewReceipt, removeCard, reset,
  }
}

export type ReviewQueueController = ReturnType<typeof useReviewQueue>
