<script setup lang="ts">
/**
 * 今日复习 —— SM-2 间隔重复队列（落地方案·方向四 4.2，已接真实接口 2026-10-08）。
 * 到期清单 + 概念闪卡（知识点闪卡立项 2026-10-11）+ 未来 7 天前瞻 + 三档回忆自评。
 * 到期清单与闪卡分区呈现（拍板：做题跳练习面板、翻卡在本页闭环，交互不同不混排）。
 * 入队来源：做题判分后自动入队（错题立即到期）/ 图谱节点「加入复习」生成概念卡（次日到期）。
 */
import { computed, nextTick, onActivated, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useStudyTimer } from '@/composables/useStudyTimer'
import {
  fetchReviewDue,
  fetchReviewForecast,
  gradeReviewItem,
  readReviewStudy,
  removeReviewItem,
  type ReviewItem,
  type ReviewStudy,
} from '@/api/consolidation'
import { recoverLearningReceipt, type LearningWriteReceipt } from '@/api/learningReliability'
import LearningReceiptNotice from '@/features/learning-runs/LearningReceiptNotice.vue'
import ReviewRecallCard from '@/features/learning-runs/ReviewRecallCard.vue'
import {
  forgetPendingReceipt, newReceiptRequestId, receiptNeedsAttention, rememberPendingReceipt,
} from '@/features/learning-runs/learningReceipt'
import { useAuthStore } from '@/stores/auth'
import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'
import { reviewTaskRoute } from '@/utils/learningSourceRoutes'
import { queryList } from '@/features/study-plan/model'

// 学习时长埋点（time-on-task）：页面可见时长近似，卸载/隐藏时安静上报
useStudyTimer('review')

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const focusIds = computed(() => queryList(route.query.focus_items))
const focusSectionName = computed(() =>
  typeof route.query.section_name === 'string' ? route.query.section_name : '')
const focusSet = computed(() => {
  if (focusIds.value.length) return new Set(focusIds.value)
  const section = focusSectionName.value
  if (!section) return new Set<string>()
  const code = section.split(/\s+/)[0]
  return new Set(items.value
    .filter(item => item.kg_node_name && (
      item.kg_node_name === section
      || item.kg_node_name.includes(section)
      || section.includes(item.kg_node_name)
      || item.kg_node_name.startsWith(code)))
    .map(item => String(item.id)))
})
const focusActive = computed(() => focusSet.value.size > 0 || Boolean(focusSectionName.value))
const focusFoundCount = computed(() =>
  items.value.filter(item => focusSet.value.has(String(item.id))).length)

function isFocused(id: number) {
  return focusSet.value.has(String(id))
}

function clearFocus() {
  void router.replace({
    query: { ...route.query, focus_items: undefined, section_name: undefined },
  })
  dueLimit.value = 12
}

async function scrollToFocus() {
  await nextTick()
  document.querySelector('.due-row.focus, .flash-card.focus, .recall-card.focus')
    ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

const loading = ref(true)
const dueError = ref('')
const forecastError = ref(false)
const items = ref<ReviewItem[]>([])
const forecast = ref<{ date: string; count: number }[]>([])
const gradingId = ref<number | null>(null)
const receiptNotice = ref<LearningWriteReceipt | null>(null)
const receiptScope = ref<string | null>(null)
const receiptBusy = ref(false)
const gradeRequest = ref<{ itemId: number; rating: 'forget' | 'hard' | 'good'; requestId: string } | null>(null)
const studyOpen = ref(false)
const studyItem = ref<ReviewItem | null>(null)
const study = ref<ReviewStudy | null>(null)
const studyLoading = ref(false)
const studyError = ref('')
const studyReveal = ref(false)
let studyVersion = 0

/** 拍板：卡与题分区——题/知识点跳练习，卡在复习页翻卡闭环 */
const practiceItems = computed(() => items.value.filter((i) => i.target_type !== 'card'))
const isRecall = (item: ReviewItem) => item.card_meta?.kind === 'learning_recall' || item.card_meta?.kind === 'method_recall'
const cardItems = computed(() => items.value.filter(item => item.target_type === 'card' && !isRecall(item)))
const recallItems = computed(() => items.value.filter(isRecall))
const flippedIds = ref<Set<number>>(new Set())

const dueTotal = computed(() => items.value.length)
const practiceDueTotal = computed(() => practiceItems.value.length)
const dueQuestionCount = computed(() => practiceItems.value.filter((i) => i.target_type === 'question').length)
const dueNodeCount = computed(() => practiceItems.value.filter((i) => i.target_type === 'node').length)
const overdueMax = computed(() => Math.max(0, ...items.value.map((i) => i.overdue_days || 0)))
const forecastTotal = computed(() => forecast.value.reduce((sum, d) => sum + d.count, 0))
const forecastMax = computed(() => Math.max(1, ...forecast.value.map((d) => d.count)))
const forecastBarHeight = (count: number) => `${Math.max(count > 0 ? 16 : 5, Math.round((count / forecastMax.value) * 100))}%`

// ---- 逾期分层：默认先清逾期最久的，长列表可搜索/分段加载 ----
type DueFilter = 'urgent' | 'week' | 'recent' | 'all'
const dueFilter = ref<DueFilter>('urgent')
const dueSearch = ref('')
const dueLimit = ref(12)
const filterInitialized = ref(false)

const urgentItems = computed(() => practiceItems.value.filter((i) => (i.overdue_days || 0) >= 30))
const weekItems = computed(() => practiceItems.value.filter((i) => (i.overdue_days || 0) >= 7 && (i.overdue_days || 0) < 30))
const recentItems = computed(() => practiceItems.value.filter((i) => (i.overdue_days || 0) < 7))

const filteredDueItems = computed(() => {
  const keyword = dueSearch.value.trim().toLowerCase()
  if (keyword) {
    return practiceItems.value.filter((i) =>
      itemTitle(i).toLowerCase().includes(keyword) || (i.kg_node_name ?? '').toLowerCase().includes(keyword),
    )
  }
  if (dueFilter.value === 'urgent') return urgentItems.value
  if (dueFilter.value === 'week') return weekItems.value
  if (dueFilter.value === 'recent') return recentItems.value
  return practiceItems.value
})

const visibleDueItems = computed(() => filteredDueItems.value.slice(0, dueLimit.value))
const remainingDue = computed(() => Math.max(0, filteredDueItems.value.length - visibleDueItems.value.length))

watch([dueFilter, dueSearch], () => {
  if (!focusActive.value) dueLimit.value = 12
})

function setDueFilter(kind: DueFilter) {
  dueSearch.value = ''
  dueFilter.value = kind
}

function applyFocus() {
  if (!focusActive.value) return
  dueFilter.value = 'all'
  dueSearch.value = ''
  dueLimit.value = practiceItems.value.reduce(
    (limit, item, index) => isFocused(item.id) ? Math.max(limit, index + 1) : limit, 12,
  )
  void scrollToFocus()
}

watch([() => route.query.focus_items, () => route.query.section_name], () => {
  if (!loading.value && !dueError.value) applyFocus()
})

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
      fetchReviewForecast(7),
    ])
    if (version !== loadVersion || !isCurrentAccount(account)) return
    if (due.status === 'rejected') throw due.reason
    const dueIds = new Set(due.value.items.map(item => item.id))
    items.value = due.value.items
    forecast.value = fc.status === 'fulfilled' ? fc.value : []
    forecastError.value = fc.status === 'rejected'
    if (!filterInitialized.value) {
      dueFilter.value = urgentItems.value.length ? 'urgent' : weekItems.value.length ? 'week' : recentItems.value.length ? 'recent' : 'all'
      filterInitialized.value = true
    }
    flippedIds.value = new Set([...flippedIds.value].filter((id) => dueIds.has(id)))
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
watch(() => auth.token, token => {
  loadVersion += 1
  closeStudy()
  items.value = []
  forecast.value = []
  dueError.value = ''
  forecastError.value = false
  flippedIds.value = new Set()
  filterInitialized.value = false
  if (token) {
    queueMicrotask(() => { if (auth.token === token) void load() })
  } else {
    loading.value = false
  }
}, { flush: 'sync' })

function itemTitle(it: ReviewItem): string {
  if (it.target_type === 'question') return it.question_stem || `题目 #${it.question_id}`
  return it.kg_node_name || '未知知识点'
}

function itemBadge(it: ReviewItem): string {
  if (it.target_type === 'question') return '题'
  if (it.target_type === 'card') return '概念卡'
  return '知识点'
}

function itemMeta(it: ReviewItem): string {
  const round = it.reps > 0 ? `第 ${it.reps + 1} 轮` : '首轮'
  const overdue = it.overdue_days > 0 ? ` · 逾期 ${it.overdue_days} 天` : ''
  return `隔 ${it.interval_days} 天 · ${round}${overdue}`
}

async function grade(it: ReviewItem, rating: 'forget' | 'hard' | 'good') {
  if (gradingId.value !== null) return false
  gradingId.value = it.id
  const scope = `${it.id}:${rating}`
  // 同一次自评重试复用请求号；换评分档位则换号，由 expected_due_date 防止重复排期。
  const requestId = gradeRequest.value?.itemId === it.id && gradeRequest.value.rating === rating
    ? gradeRequest.value.requestId
    : newReceiptRequestId()
  gradeRequest.value = { itemId: it.id, rating, requestId }
  rememberPendingReceipt('review_grade', scope, requestId)
  try {
    const updated = await gradeReviewItem(it.id, rating, { requestId, expectedDueDate: it.due_date })
    if (updated.receipt && receiptNeedsAttention(updated.receipt)) {
      receiptNotice.value = updated.receipt
      receiptScope.value = scope
    } else {
      receiptNotice.value = null
      receiptScope.value = null
    }
    forgetPendingReceipt('review_grade', scope)
    gradeRequest.value = null
    const label = rating === 'forget' ? '忘了' : rating === 'hard' ? '费劲' : '顺利'
    ElMessage.success(`「${label}」已记录——${rating === 'forget' ? '明天重来' : '已排入下一间隔'}`)
    await load()
    return true
  } catch (e: any) {
    // 4xx 明确未落库时换号；网络超时和 409 保留原号，让同一档位重试沿用原命令。
    if ([400, 401, 403, 404, 422].includes(e?.response?.status)) {
      forgetPendingReceipt('review_grade', scope)
      gradeRequest.value = null
    }
    ElMessage.error(e?.response?.data?.detail || '评分失败')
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

/** 普通到期项：先只看题干回忆，再揭示参考内容，最后按真实感受自评。 */
function openStudy(it: ReviewItem) {
  if (it.target_type === 'card') {
    toggleFlip(it.id)
    return
  }
  closeStudy()
  studyItem.value = it
  studyOpen.value = true
  void loadStudy(false)
}

async function loadStudy(reveal: boolean) {
  const it = studyItem.value
  if (!it || studyLoading.value) return
  const version = studyVersion
  studyLoading.value = true
  studyError.value = ''
  studyReveal.value = reveal
  try {
    const result = await readReviewStudy(it.id, reveal)
    if (version === studyVersion) study.value = result
  } catch (error: any) {
    if (version === studyVersion) {
      studyError.value = error?.response?.data?.detail || '复习内容读取失败，请重试'
    }
  } finally {
    if (version === studyVersion) studyLoading.value = false
  }
}

function closeStudy() {
  studyVersion += 1
  studyOpen.value = false
  studyItem.value = null
  study.value = null
  studyLoading.value = false
  studyError.value = ''
}

async function gradeFromStudy(rating: 'forget' | 'hard' | 'good') {
  const it = studyItem.value
  if (!it) return
  const version = studyVersion
  const saved = await grade(it, rating)
  if (saved && version === studyVersion) closeStudy()
}

function studySwapLabel(it: ReviewItem): string {
  return it.target_type === 'question' ? '带入学习任务，换题验证' : '去练该知识点的同类题'
}

function studySwap(it: ReviewItem) {
  closeStudy()
  if (it.target_type === 'question') goLearningTask(it)
  else goPractice(it)
}

/** 概念卡移除（拍板：复用 DELETE /review/{id} 既有语义）——破坏性操作加确认 */
async function removeCard(it: ReviewItem) {
  try {
    await ElMessageBox.confirm(
      `将「${it.kg_node_name}」移出复习队列？该概念的复习进度会被删除。`,
      '移除概念卡',
      { confirmButtonText: '移除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await removeReviewItem(it.id)
    ElMessage.success('概念卡已移除')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '移除失败')
  }
}

/** 到期题/知识点：带入持续学习任务；课程、专题与身份由服务端核对 */
function goLearningTask(it: ReviewItem) {
  router.push(reviewTaskRoute(it.id))
}

/** 知识点复习项：直接去刷该知识点的题 */
function goPractice(it: ReviewItem) {
  if (it.target_type === 'question' && it.question_id) {
    router.push({
      path: '/student/practice/panel',
      // 面板按 questionId 加载即可，无需 module（ReviewItem 无课程字段，不硬编码）
      query: { questionId: String(it.question_id) },
    })
    return
  }
  if (it.kg_node_name) {
    router.push({
      path: '/student/practice',
      query: { kg_node_name: it.kg_node_name },
    })
  }
}
</script>

<template>
  <div class="aly-page review-page">
    <div class="aly-container review-container">
      <header class="page-head course-heading">
        <div class="page-heading">
          <h1 class="page-title">今日复习</h1>
          <p class="page-sub">先回忆，再核对与自评。下一次复习会按自评结果安排。</p>
        </div>
      </header>

      <section v-if="dueError" class="home-panel overview-panel">
        <div class="overview-copy" role="alert">
          <h2 class="panel-title">暂时无法加载今日复习</h2>
          <p class="overview-note">{{ dueError }}</p>
        </div>
        <button class="aly-btn-ghost" type="button" @click="load">重试</button>
      </section>

      <section v-else-if="focusActive && !loading" class="home-panel focus-banner">
        <div>
          <strong>已定位相关复习</strong>
          <p>
            {{ focusSectionName || '相关小节' }} ·
            <template v-if="focusFoundCount">找到 {{ focusFoundCount }} 项到期复习，已高亮。</template>
            <template v-else>当前到期列表没有对应复习项，可能已复习或尚未到期。</template>
          </p>
        </div>
        <button class="aly-btn-ghost" type="button" @click="clearFocus">显示全部复习项</button>
      </section>

      <!-- 独立复习：需要换一组操作复验的卡，单独成区，不和普通到期项混排 -->
      <section v-if="!dueError && recallItems.length" class="home-panel recall-panel">
        <header class="panel-head">
          <div class="panel-heading">
            <h2 class="panel-title">到期独立复习</h2>
            <p class="panel-sub">{{ recallItems.length }} 项需要换一组操作复验</p>
          </div>
        </header>
        <ReviewRecallCard v-for="item in recallItems" :key="item.id" :item="item" :class="{ focus: isFocused(item.id) }" @done="load" />
      </section>

      <LearningReceiptNotice :receipt="receiptNotice" :busy="receiptBusy" @recover="recoverReviewReceipt" />

      <div v-if="!dueError" class="review-layout">
        <!-- 到期项：一个面板内的紧凑行，不再一条一张卡 -->
        <section class="home-panel due-panel">
          <header class="panel-head">
            <div class="panel-heading">
              <h2 class="panel-title">到期项</h2>
              <p class="panel-sub">逾期越久越靠前</p>
            </div>
            <span class="count-chip mono">{{ practiceDueTotal }}</span>
          </header>

          <!-- 逾期分布：分布条和筛选共用一组计数，避免再放一排重复按钮 -->
          <div v-if="practiceDueTotal && !loading" class="due-visual">
            <div class="visual-head">
              <span class="visual-title">逾期分布</span>
              <span class="visual-sub">共 {{ practiceDueTotal }} 项</span>
            </div>
            <div class="status-distribution" aria-hidden="true">
              <span v-if="urgentItems.length" class="chart-fill chart-high" :style="{ flexGrow: urgentItems.length }" />
              <span v-if="weekItems.length" class="chart-fill chart-medium" :style="{ flexGrow: weekItems.length }" />
              <span v-if="recentItems.length" class="chart-fill chart-low" :style="{ flexGrow: recentItems.length }" />
            </div>
            <div class="visual-foot">
              <div class="filter-chips" role="group" aria-label="按逾期时间筛选">
                <button class="filter-chip chart-high" :class="{ active: !dueSearch && dueFilter === 'urgent' }" type="button" :aria-pressed="!dueSearch && dueFilter === 'urgent'" @click="setDueFilter('urgent')"><i class="chart-key chart-fill chart-high" aria-hidden="true" />30+ 天 <span>{{ urgentItems.length }}</span></button>
                <button class="filter-chip chart-medium" :class="{ active: !dueSearch && dueFilter === 'week' }" type="button" :aria-pressed="!dueSearch && dueFilter === 'week'" @click="setDueFilter('week')"><i class="chart-key chart-fill chart-medium" aria-hidden="true" />7-29 天 <span>{{ weekItems.length }}</span></button>
                <button class="filter-chip chart-low" :class="{ active: !dueSearch && dueFilter === 'recent' }" type="button" :aria-pressed="!dueSearch && dueFilter === 'recent'" @click="setDueFilter('recent')"><i class="chart-key chart-fill chart-low" aria-hidden="true" />0-6 天 <span>{{ recentItems.length }}</span></button>
                <button class="filter-chip" :class="{ active: !dueSearch && dueFilter === 'all' }" type="button" :aria-pressed="!dueSearch && dueFilter === 'all'" @click="setDueFilter('all')">全部 <span>{{ practiceDueTotal }}</span></button>
              </div>
              <div class="toolbar-search">
                <span v-if="dueSearch" class="result-count">找到 {{ filteredDueItems.length }} 项</span>
                <input v-model="dueSearch" class="search-input" type="search" placeholder="搜索题目或知识点" aria-label="搜索复习项" />
              </div>
            </div>
          </div>

          <div v-if="loading" class="skel-list">
            <div v-for="i in 3" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - i * 8 + '%' }" />
          </div>
          <div v-else-if="!practiceDueTotal" class="aly-empty due-empty">
            <span>今天没有到期的题目复习。做错的题会自动加入队列。</span>
          </div>
          <div v-else-if="!filteredDueItems.length" class="aly-empty compact-empty">
            <span>{{ dueSearch ? '没有匹配的复习项，换个关键词试试。' : '这组已清空，换个分组继续。' }}</span>
          </div>
          <ul v-else class="due-list">
            <li v-for="it in visibleDueItems" :key="it.id" class="due-row" :class="{ focus: isFocused(it.id) }">
              <span
                class="type-mark"
                :class="it.target_type"
                :title="itemBadge(it)"
                :aria-label="itemBadge(it)"
              >{{ it.target_type === 'question' ? '题' : '知' }}</span>
              <div class="due-main">
                <p class="due-title" :title="itemTitle(it)">{{ itemTitle(it) }}</p>
                <div class="due-meta">
                  <span>{{ itemMeta(it) }}</span>
                  <span v-if="it.target_type === 'question' && it.kg_node_name" class="task-node">{{ it.kg_node_name }}</span>
                  <button class="meta-link" type="button" @click="openStudy(it)">先回忆</button>
                  <button class="meta-link" type="button" @click="goLearningTask(it)">带入学习</button>
                </div>
              </div>
              <div class="due-actions">
                <div class="grade-group" role="group" aria-label="复习自评">
                  <button class="grade-btn forget" type="button" :disabled="gradingId !== null" @click="grade(it, 'forget')">忘了</button>
                  <button class="grade-btn hard" type="button" :disabled="gradingId !== null" @click="grade(it, 'hard')">费劲</button>
                  <button class="grade-btn good" type="button" :disabled="gradingId !== null" @click="grade(it, 'good')">顺利</button>
                </div>
                <button class="go-btn" type="button" @click="goPractice(it)">
                  去做
                  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
                </button>
              </div>
            </li>
          </ul>

          <div v-if="remainingDue" class="load-more">
            <button class="aly-btn-ghost" type="button" @click="dueLimit += 12">
              显示更多（剩余 {{ remainingDue }}）
            </button>
          </div>
        </section>

        <aside class="review-side">
          <section class="home-panel overview-panel" :aria-busy="loading">
            <div class="overview-copy">
              <span class="overview-kicker">今日待清</span>
              <div v-if="!loading" class="overview-number">
                <strong class="mono">{{ dueTotal }}</strong>
                <span>项</span>
              </div>
              <p class="overview-note">
                {{ loading ? '正在读取复习队列…' : dueTotal ? (overdueMax > 0 ? `最长逾期 ${overdueMax} 天` : '都在今天到期') : '到期项已清空' }}
              </p>
            </div>
            <div v-if="!loading" class="overview-metrics">
              <div class="overview-metric">
                <span>题目</span>
                <strong class="mono">{{ dueQuestionCount }}</strong>
              </div>
              <div class="overview-metric">
                <span>知识点</span>
                <strong class="mono">{{ dueNodeCount }}</strong>
              </div>
              <div class="overview-metric">
                <span>复习卡</span>
                <strong class="mono">{{ cardItems.length + recallItems.length }}</strong>
              </div>
            </div>
          </section>
          <section class="home-panel forecast-panel">
            <header class="panel-head">
              <div class="panel-heading">
                <h2 class="panel-title">未来 7 天</h2>
                <p class="panel-sub">按当前间隔排期</p>
              </div>
            </header>
            <div v-if="loading" class="skel-list">
              <div v-for="i in 2" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - i * 12 + '%' }" />
            </div>
            <div v-else-if="forecastTotal" class="forecast-chart" role="img" aria-label="未来 7 天复习排期">
              <div v-for="d in forecast" :key="d.date" class="forecast-day" :class="{ has: d.count > 0 }">
                <span class="fc-count mono">{{ d.count }}</span>
                <div class="fc-bar-wrap">
                  <span class="fc-bar" :style="{ height: forecastBarHeight(d.count) }" />
                </div>
                <span class="fc-date mono">{{ d.date.slice(5) }}</span>
              </div>
            </div>
            <div v-else-if="forecastError" class="panel-empty">
              <p>暂时无法加载未来排期</p>
              <button class="aly-btn-ghost" type="button" @click="load">重试排期</button>
            </div>
            <p v-else class="panel-empty">未来 7 天暂无排期</p>
          </section>

          <section v-if="!loading && !cardItems.length" class="home-panel tip-panel">
            <span class="tip-kicker">概念卡</span>
            <p>暂无到期的概念卡。<br>在知识图谱节点详情点「加入复习」，次日进入队列。</p>
          </section>

          <section v-else-if="cardItems.length" class="home-panel cards-panel">
            <header class="panel-head">
              <div class="panel-heading">
                <h2 class="panel-title">概念闪卡</h2>
                <p class="panel-sub">点击翻面回忆</p>
              </div>
              <span class="count-chip mono">{{ cardItems.length }}</span>
            </header>
            <div class="card-grid">
              <div v-for="it in cardItems" :key="it.id" class="flash-card" :class="{ flipped: flippedIds.has(it.id), focus: isFocused(it.id) }">
                <button class="flash-inner" type="button" :aria-pressed="flippedIds.has(it.id)" @click="toggleFlip(it.id)">
                  <span class="flash-face flash-front" :aria-hidden="flippedIds.has(it.id)">
                    <span class="flash-round mono">{{ itemMeta(it) }}</span>
                    <span class="flash-name">{{ it.kg_node_name }}</span>
                    <span class="flash-hint">点击翻面 · 先自己回忆</span>
                  </span>
                  <span class="flash-face flash-back" :aria-hidden="!flippedIds.has(it.id)">
                    <span class="flash-desc">{{ it.card_meta?.description || '生成时该节点暂无描述' }}</span>
                    <span v-if="it.card_meta?.chapter_path" class="flash-src">{{ it.card_meta.chapter_path }}</span>
                    <span class="flash-snap">生成时点快照 · 仅供参考</span>
                  </span>
                </button>
                <div class="flash-actions">
                  <button class="grade-btn forget" type="button" :disabled="gradingId !== null" @click.stop="grade(it, 'forget')">忘了</button>
                  <button class="grade-btn hard" type="button" :disabled="gradingId !== null" @click.stop="grade(it, 'hard')">费劲</button>
                  <button class="grade-btn good" type="button" :disabled="gradingId !== null" @click.stop="grade(it, 'good')">顺利</button>
                  <button class="flash-remove" type="button" :disabled="gradingId !== null" @click.stop="removeCard(it)">移除</button>
                </div>
              </div>
            </div>
          </section>
        </aside>
      </div>
    </div>

    <Teleport to="body">
      <Transition name="study-fade">
        <div v-if="studyOpen" class="study-backdrop" @click.self="closeStudy">
          <section class="study-card" role="dialog" aria-modal="true" :aria-label="`先回忆：${studyItem ? itemTitle(studyItem) : ''}`">
            <header class="study-head">
              <div>
                <p class="study-kicker mono">先回忆 · 再核对</p>
                <h2>{{ studyItem ? itemTitle(studyItem) : '复习' }}</h2>
              </div>
              <button class="study-close" type="button" aria-label="关闭" @click="closeStudy">×</button>
            </header>

            <div v-if="studyLoading" class="study-loading" role="status">正在准备回忆内容…</div>
            <div v-else-if="studyError" class="study-error" role="alert">
              <p>{{ studyError }}</p>
              <button class="aly-btn-ghost" type="button" @click="loadStudy(studyReveal)">重新读取</button>
            </div>
            <template v-else-if="study">
              <p class="study-step">第一步 · 只看题干，先自己回忆</p>
              <p class="study-prompt">{{ study.prompt }}</p>

              <template v-if="study.stage === 'recall'">
                <div class="study-actions">
                  <button class="aly-btn" type="button" :disabled="studyLoading" @click="loadStudy(true)">显示参考内容</button>
                  <button class="aly-btn-ghost" type="button" @click="closeStudy">先不看了</button>
                </div>
              </template>
              <template v-else>
                <div class="study-reference">
                  <p v-if="study.reference?.text"><strong>参考内容：</strong>{{ study.reference.text }}</p>
                  <p v-if="study.reference?.explanation"><strong>解释：</strong>{{ study.reference.explanation }}</p>
                  <p v-if="study.reference?.chapter_path" class="study-source">{{ study.reference.chapter_path }}</p>
                  <p v-else-if="study.stage === 'reference_unavailable'" class="study-source">
                    暂无可用参考内容；请按真实感受自评，不会因此伪造掌握度或完成记录。
                  </p>
                </div>

                <p class="study-step">第二步 · 核对后按真实感受自评</p>
                <div class="study-grade">
                  <button class="grade-btn forget" type="button" :disabled="gradingId !== null" @click="gradeFromStudy('forget')">忘了</button>
                  <button class="grade-btn hard" type="button" :disabled="gradingId !== null" @click="gradeFromStudy('hard')">费劲</button>
                  <button class="grade-btn good" type="button" :disabled="gradingId !== null" @click="gradeFromStudy('good')">顺利</button>
                </div>
                <div class="study-actions">
                  <button class="aly-btn-ghost" type="button" @click="studyItem && studySwap(studyItem)">{{ studyItem ? studySwapLabel(studyItem) : '换题验证' }}</button>
                  <button class="aly-btn-ghost" type="button" @click="closeStudy">稍后再评</button>
                </div>
              </template>
            </template>
          </section>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped lang="scss">
.review-page {
  padding-inline: var(--page-gutter);
}

.review-container {
  gap: 20px;
}

.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;

  .page-title {
    margin: 0;
    font-size: 24px;
    font-weight: 700;
    color: var(--text-primary);
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .page-sub {
    margin: 6px 0 0;
    max-width: 620px;
    font-size: 12px;
    color: var(--text-tertiary);
    line-height: 1.7;
  }
}

.home-panel {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 20px;
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.panel-heading {
  min-width: 0;
}

.panel-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
}

.panel-sub {
  margin: 3px 0 0;
  font-size: 10.5px;
  color: var(--text-tertiary);
}

.count-chip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 26px;
  height: 24px;
  padding: 0 8px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 700;
}

/* 概览条 */
.overview-panel {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 13px;
  padding: 17px;
  background: var(--bg-secondary);
}

.overview-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.overview-kicker {
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.1em;
  color: var(--text-tertiary);
}

.overview-number {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-top: 2px;

  strong {
    font-size: 34px;
    line-height: 1.05;
    font-weight: 800;
    color: var(--color-primary);
  }

  span {
    font-size: 12px;
    font-weight: 600;
    color: var(--text-tertiary);
  }
}

.overview-note {
  margin: 4px 0 0;
  font-size: 11px;
  color: var(--text-tertiary);
}

.overview-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  flex-shrink: 0;
}

.overview-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 0 10px;
  border-left: 1px solid var(--bg-divider);

  &:first-child { padding-left: 0; border-left: 0; }

  span {
    font-size: 10.5px;
    color: var(--text-tertiary);
    white-space: nowrap;
  }

  strong {
    font-size: 20px;
    line-height: 1.1;
    font-weight: 700;
    color: var(--text-primary);
  }
}

/* 独立复习卡区 */
.recall-panel {
  .panel-head {
    margin-bottom: 14px;
  }
}

/* 主区双栏 */
.review-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.85fr) minmax(300px, 1fr);
  gap: 16px;
  align-items: start;
}

.review-side {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

/* 逾期分布 + 筛选 */
.due-visual {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 10px;
  padding: 12px 14px;
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  background: var(--bg-container);
}

.visual-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.visual-title {
  color: var(--text-primary);
  font-size: 13px;
  font-weight: 700;
}

.visual-sub {
  color: var(--text-tertiary);
  font-size: 12px;
}

.visual-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.filter-chips {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 3px;
}

.filter-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 28px;
  padding: 3px 8px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;

  span { color: var(--text-primary); font-variant-numeric: tabular-nums; }
  &:hover { background: var(--bg-secondary); }
  &.active { border-color: var(--chart-fill, var(--color-primary)); background: var(--bg-secondary); }
}

.toolbar-search {
  display: flex;
  align-items: center;
  gap: 8px;
}

.result-count {
  color: var(--text-tertiary);
  font-size: 9.5px;
  white-space: nowrap;
}

.search-input {
  width: 160px;
  padding: 5px 9px;
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  background: var(--bg-secondary);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 11px;
  outline: none;
  transition: border-color 0.15s ease;

  &::placeholder {
    color: var(--text-tertiary);
  }

  &:focus {
    border-color: var(--accent-border);
  }
}

.load-more {
  display: flex;
  justify-content: center;
  padding: 12px 0 2px;
  border-top: 1px solid var(--bg-divider);
}

.compact-empty {
  padding: 24px 16px;
  border: 0;
}

/* 到期项列表 */
.due-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.due-row {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) auto;
  gap: 12px;
  align-items: center;
  padding: 13px 8px;
  margin: 0 -8px;
  border-radius: 10px;
  border-top: 1px solid var(--bg-divider);
  transition: background 0.15s ease;

  &:first-child {
    border-top: none;
  }

  &:hover {
    background: var(--bg-container);
  }

  &.focus {
    background: var(--accent-soft);
    box-shadow: inset 3px 0 0 var(--color-primary);
  }
}

.focus-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding: 14px 16px;
  border-color: var(--accent-border);
  background:
    linear-gradient(135deg, var(--accent-soft), transparent 60%),
    var(--bg-container);
}

.focus-banner strong {
  font-size: 12px;
  color: var(--color-primary);
}

.focus-banner p {
  margin: 4px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.type-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 9px;
  font-size: 11px;
  font-weight: 700;
  flex-shrink: 0;
  background: var(--bg-content);
  color: var(--text-secondary);

  &.question {
    background: var(--accent-soft);
    color: var(--color-primary);
  }
}

.due-main {
  min-width: 0;
}

.due-title {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin: 0;
  font-size: 12.5px;
  line-height: 1.5;
  font-weight: 600;
  color: var(--text-primary);
}

.due-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  margin-top: 3px;
  font-size: 10px;
  color: var(--text-tertiary);

  .task-node {
    padding: 1px 6px;
    border-radius: 999px;
    background: var(--accent-soft);
    color: var(--color-primary);
    font-size: 9.5px;
    white-space: nowrap;
  }
}

.meta-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 10px;
  text-decoration: underline;
  text-underline-offset: 2px;
  cursor: pointer;

  &:hover {
    color: var(--color-primary);
  }
}

.due-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

/* 评分：三档收进一条轻量分段控件 */
.grade-group {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 9px;
  background: var(--bg-container);
}

.grade-btn {
  padding: 5px 8px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--text-secondary);
  font-family: var(--font-sans);
  font-size: 10.5px;
  font-weight: 600;
  transition: all 0.15s ease;

  &.forget:hover {
    color: var(--orange);
    background: color-mix(in srgb, var(--orange) 12%, transparent);
  }

  &.hard:hover {
    color: var(--text-primary);
    background: var(--bg-secondary);
  }

  &.good:hover {
    color: var(--green);
    background: color-mix(in srgb, var(--green) 12%, transparent);
  }

  &:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }
}

.go-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 5px 0;
  border: 0;
  background: transparent;
  color: var(--color-primary);
  font-family: var(--font-sans);
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
  cursor: pointer;

  svg {
    width: 13px;
    height: 13px;
    transition: transform 0.15s ease;
  }

  &:hover svg {
    transform: translateX(2px);
  }
}

/* 未来 7 天：柱形排期，替代整行空格子 */
.forecast-chart {
  display: flex;
  align-items: flex-end;
  gap: 5px;
  padding-top: 2px;
}

.forecast-day {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}

.fc-count {
  font-size: 10.5px;
  color: var(--text-tertiary);
}

.forecast-day.has .fc-count {
  color: var(--color-primary);
  font-weight: 700;
}

.fc-bar-wrap {
  display: flex;
  align-items: flex-end;
  justify-content: center;
  width: 100%;
  height: 84px;
}

.fc-bar {
  width: 100%;
  max-width: 18px;
  min-height: 4px;
  border-radius: 5px 5px 2px 2px;
  background: var(--bg-content);
  transition: height 0.3s ease;
}

.forecast-day.has .fc-bar {
  background: linear-gradient(180deg, var(--color-primary), color-mix(in srgb, var(--color-primary) 45%, var(--bg-secondary)));
}

.fc-date {
  font-size: 9px;
  color: var(--text-tertiary);
}

.panel-empty {
  margin: 8px 0 0;
  font-size: 11px;
  color: var(--text-tertiary);
}

/* 概念卡/提示 */
.tip-panel {
  padding: 16px 18px;

  .tip-kicker {
    font-size: 11px;
    font-weight: 700;
    color: var(--text-secondary);
  }

  p {
    margin: 5px 0 0;
    font-size: 11px;
    line-height: 1.65;
    color: var(--text-tertiary);
  }
}

.card-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 12px;
}

.flash-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.flash-card.focus .flash-inner,
.recall-card.focus {
  outline: 2px solid var(--accent-border);
  outline-offset: 3px;
  border-radius: 12px;
}

.flash-inner {
  position: relative;
  min-height: 150px;
  cursor: pointer;
  perspective: 900px;
}

.flash-face {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--bg-divider);
  background: var(--bg-container);
  backface-visibility: hidden;
  transition: transform 0.35s ease, border-color 0.2s ease, background 0.2s ease;
  text-align: center;
}

.flash-inner:hover .flash-face {
  border-color: var(--accent-border);
}

.flash-back {
  transform: rotateY(180deg);
  background: var(--bg-content);
}

.flash-card.flipped .flash-front {
  transform: rotateY(180deg);
}

.flash-card.flipped .flash-back {
  transform: rotateY(0deg);
}

.flash-name {
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
}

.flash-round {
  font-size: 10px;
  color: var(--text-tertiary);
}

.flash-hint {
  font-size: 10px;
  color: var(--text-tertiary);
}

.flash-desc {
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-primary);
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 5;
  -webkit-box-orient: vertical;
}

.flash-src {
  font-size: 10px;
  color: var(--color-primary);
}

.flash-snap {
  font-size: 9px;
  color: var(--text-tertiary);
  opacity: 0.8;
}

.flash-actions {
  display: flex;
  gap: 6px;
  align-items: center;
}

.flash-remove {
  margin-left: auto;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid transparent;
  background: none;
  font-size: 11px;
  color: var(--text-tertiary);
  transition: all 0.2s ease;

  &:hover {
    color: var(--red);
    border-color: var(--red);
  }
}

/* 清空态 */
.due-empty {
  position: relative;
  padding: 30px 0;
  border: 0;

  > span {
    position: relative;
    z-index: 1;
  }
}

/* 加载骨架行 */
.skel-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.skel-row {
  height: 46px;
}

/* 响应式 */
@media (max-width: 1120px) {
  .review-layout {
    grid-template-columns: 1fr;
  }

  .review-side {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    align-items: start;
  }
}

@media (max-width: 900px) {
  .review-page {
    padding-inline: var(--page-gutter);
  }

  .overview-panel {
    align-items: flex-start;
    flex-direction: column;
    gap: 16px;
  }

  .overview-metrics {
    width: 100%;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .overview-metric {
    padding: 0 14px;

    &:first-child {
      padding-left: 0;
      border-left: 0;
    }
  }
}

@media (max-width: 740px) {
  .review-page {
    padding-inline: var(--page-gutter);
  }

  .home-panel {
    padding: 16px;
    border-radius: 14px;
  }

  .page-title {
    font-size: 22px;
  }

  .review-side {
    display: flex;
  }

  .due-visual {
    padding: 10px 12px;
  }

  .visual-foot {
    align-items: flex-start;
  }

  .toolbar-search {
    width: 100%;
  }

  .search-input {
    width: auto;
    flex: 1;
  }

  .due-row {
    grid-template-columns: 30px minmax(0, 1fr);
    gap: 10px;
    align-items: start;
  }

  .due-actions {
    grid-column: 2;
    justify-content: space-between;
    width: 100%;
    margin-top: 2px;
  }
}
/* 先回忆 → 再核对 → 自评 */
.study-backdrop {
  position: fixed;
  inset: 0;
  z-index: 90;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgba(0, 0, 0, 0.55);
  backdrop-filter: blur(6px);
}

.study-card {
  width: min(640px, 100%);
  max-height: 82vh;
  overflow: auto;
  padding: 20px 22px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  background: var(--bg-secondary);
  box-shadow: 0 24px 70px rgba(0, 0, 0, 0.35);
}

.study-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 12px;

  h2 {
    margin: 3px 0 0;
    font-size: 16px;
    color: var(--text-primary);
    overflow-wrap: anywhere;
  }
}

.study-kicker {
  margin: 0;
  font-size: 10px;
  letter-spacing: 0.08em;
  color: var(--color-primary);
}

.study-close {
  flex: 0 0 auto;
  width: 30px;
  height: 30px;
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
}

.study-close:hover {
  color: var(--text-primary);
  border-color: var(--accent-border);
}

.study-loading,
.study-error {
  padding: 18px 0;
  font-size: 12px;
  color: var(--text-secondary);
}

.study-error p {
  margin: 0 0 10px;
}

.study-step {
  margin: 14px 0 6px;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: var(--text-tertiary);
}

.study-prompt {
  margin: 0;
  padding: 12px 14px;
  border: 1px solid var(--bg-divider);
  border-radius: 10px;
  background: var(--bg-container);
  font-size: 13px;
  line-height: 1.75;
  color: var(--text-primary);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.study-reference {
  margin-top: 10px;
  padding: 12px 14px;
  border: 1px solid var(--accent-border);
  border-radius: 10px;
  background: var(--accent-soft);
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-secondary);
  overflow-wrap: anywhere;

  p {
    margin: 0 0 6px;
  }

  p:last-child {
    margin-bottom: 0;
  }
}

.study-source {
  color: var(--text-tertiary);
  font-size: 10.5px;
}

.study-grade,
.study-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}

.study-fade-enter-active,
.study-fade-leave-active {
  transition: opacity 0.16s ease;
}

.study-fade-enter-from,
.study-fade-leave-to {
  opacity: 0;
}

@media (max-width: 560px) {
  .study-backdrop {
    align-items: flex-end;
    padding: 12px;
  }

  .study-card {
    max-height: 88vh;
  }
}
</style>
