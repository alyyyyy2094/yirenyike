<script setup lang="ts">
/**
 * 今日复习 —— SM-2 间隔重复队列（落地方案·方向四 4.2，已接真实接口 2026-10-08）。
 * 到期清单 + 概念闪卡（知识点闪卡立项 2026-10-11）+ 未来 7 天前瞻 + 三档回忆自评。
 * 到期清单与闪卡分区呈现（拍板：做题跳练习面板、翻卡在本页闭环，交互不同不混排）。
 * 入队来源：做题判分后自动入队（错题立即到期）/ 图谱节点「加入复习」生成概念卡（次日到期）。
 */
import { computed, nextTick, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useStudyTimer } from '@/composables/useStudyTimer'
import { emitProcessEvent } from '@/api/learningProcess'
import type { ReviewItem } from '@/api/consolidation'
import LearningReceiptNotice from '@/features/learning-runs/LearningReceiptNotice.vue'
import ReviewRecallCard from '@/features/learning-runs/ReviewRecallCard.vue'
import {
  DUE_PAGE_SIZE,
  reviewPracticeLocation,
  type ReviewRating,
} from '@/features/review/model'
import { useReviewQueue } from '@/features/review/useReviewQueue'
import { useReviewStudy } from '@/features/review/useReviewStudy'
import ReviewDuePanel from '@/features/review/ReviewDuePanel.vue'
import ReviewOverviewPanel from '@/features/review/ReviewOverviewPanel.vue'
import ReviewForecastPanel from '@/features/review/ReviewForecastPanel.vue'
import ReviewFlashCards from '@/features/review/ReviewFlashCards.vue'
import ReviewStudyDialog from '@/features/review/ReviewStudyDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { reviewTaskRoute } from '@/utils/learningSourceRoutes'
import { queryList } from '@/features/study-plan/model'

// 学习时长埋点在 useReviewStudy 下方挂载（读取当前打开的复习题 id）

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const focusIds = computed(() => queryList(route.query.focus_items))
const focusSectionName = computed(() =>
  typeof route.query.section_name === 'string' ? route.query.section_name : '')

async function scrollToFocus() {
  await nextTick()
  document.querySelector('.due-row.focus, .flash-card.focus, .recall-card.focus')
    ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

const {
  loading, dueError, forecastError, forecast,
  gradingId, receiptNotice, receiptBusy, flippedIds,
  dueFilter, dueSearch, dueLimit,
  cardItems, recallItems,
  focusSet, focusActive, focusFoundCount, isFocused,
  dueTotal, practiceDueTotal, dueQuestionCount, dueNodeCount, overdueMax,
  forecastCount, forecastPeak,
  urgentItems, weekItems, recentItems,
  filteredDueItems, visibleDueItems, remainingDue,
  setDueFilter, applyFocus, toggleFlip,
  load, grade, recoverReviewReceipt, removeCard, reset,
} = useReviewQueue({
  focusIds,
  focusSectionName,
  onFocusApplied: () => { void scrollToFocus() },
})

const {
  studyOpen, studyItem, study, studyLoading, studyError, studyReveal,
  openStudy, loadStudy, closeStudy, gradeFromStudy,
} = useReviewStudy({ grade })

function studyQuestionId(item: ReviewItem | null): number | null {
  if (!item) return null
  return item.target_type === 'question' && item.question_id ? item.question_id : null
}

const studyTimer = useStudyTimer('review', {
  questionId: () => (studyOpen.value ? studyQuestionId(studyItem.value) : null),
})
watch(
  () => (studyOpen.value ? studyQuestionId(studyItem.value) : null),
  (qid) => {
    studyTimer.setQuestion(qid)
    const item = studyItem.value
    if (qid && item) {
      emitProcessEvent({
        event_type: 'question_opened',
        source_type: 'review',
        source_id: qid,
        kg_node_name: item.kg_node_name,
        payload: { question_id: qid, view: 'review' },
      })
    }
  },
)

function clearFocus() {
  void router.replace({
    query: { ...route.query, focus_items: undefined, section_name: undefined },
  })
  dueLimit.value = DUE_PAGE_SIZE
}

watch([() => route.query.focus_items, () => route.query.section_name], () => {
  if (!loading.value && !dueError.value) applyFocus()
})

watch(() => auth.token, token => {
  reset()
  closeStudy()
  if (token) {
    queueMicrotask(() => { if (auth.token === token) void load() })
  }
}, { flush: 'sync' })

function loadMoreDue() {
  dueLimit.value += DUE_PAGE_SIZE
}

/** 普通到期项进回忆弹层；概念卡在本页翻面闭环。 */
function openDueStudy(item: ReviewItem) {
  if (item.target_type === 'card') {
    toggleFlip(item.id)
    return
  }
  openStudy(item)
}

/** 到期题/知识点：带入持续学习任务；课程、专题与身份由服务端核对 */
function goLearningTask(item: ReviewItem) {
  router.push(reviewTaskRoute(item.id))
}

/** 知识点复习项：直接去刷该知识点的题 */
function goPractice(item: ReviewItem) {
  const location = reviewPracticeLocation(item)
  if (location) router.push(location)
}

function studySwap(item: ReviewItem) {
  closeStudy()
  if (item.target_type === 'question') goLearningTask(item)
  else goPractice(item)
}

function gradeInDialog(rating: ReviewRating) {
  void gradeFromStudy(rating)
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
        <ReviewDuePanel
          v-model:due-search="dueSearch"
          :loading="loading"
          :practice-due-total="practiceDueTotal"
          :urgent-items="urgentItems"
          :week-items="weekItems"
          :recent-items="recentItems"
          :match-count="filteredDueItems.length"
          :visible-due-items="visibleDueItems"
          :remaining-due="remainingDue"
          :due-filter="dueFilter"
          :grading-id="gradingId"
          :focus-set="focusSet"
          @set-filter="setDueFilter"
          @open-study="openDueStudy"
          @go-learning-task="goLearningTask"
          @go-practice="goPractice"
          @grade="grade"
          @load-more="loadMoreDue"
        />

        <aside class="review-side">
          <ReviewOverviewPanel
            :loading="loading"
            :due-total="dueTotal"
            :overdue-max="overdueMax"
            :due-question-count="dueQuestionCount"
            :due-node-count="dueNodeCount"
            :card-count="cardItems.length + recallItems.length"
          />
          <ReviewForecastPanel
            :loading="loading"
            :forecast="forecast"
            :forecast-count="forecastCount"
            :forecast-peak="forecastPeak"
            :forecast-error="forecastError"
            @retry="load"
          />
          <ReviewFlashCards
            :loading="loading"
            :items="cardItems"
            :flipped-ids="flippedIds"
            :grading-id="gradingId"
            :focus-set="focusSet"
            @toggle="toggleFlip"
            @grade="grade"
            @remove="removeCard"
          />
        </aside>
      </div>
    </div>

    <ReviewStudyDialog
      :open="studyOpen"
      :item="studyItem"
      :study="study"
      :loading="studyLoading"
      :error="studyError"
      :reveal="studyReveal"
      :grading-id="gradingId"
      @close="closeStudy"
      @retry="loadStudy"
      @reveal="loadStudy(true)"
      @grade="gradeInDialog"
      @swap="studySwap"
    />
  </div>
</template>

<style scoped lang="scss">
.review-page {
  padding-inline: var(--page-gutter);
}

.review-container {
  gap: var(--section-gap);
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

.panel-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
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

.panel-sub {
  margin: 3px 0 0;
  font-size: 10.5px;
  color: var(--text-tertiary);
}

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

.overview-note {
  margin: 4px 0 0;
  font-size: 11px;
  color: var(--text-tertiary);
}

/* 独立复习卡区 */
.recall-panel {
  .panel-head {
    margin-bottom: 14px;
  }
}

.recall-card.focus {
  outline: 2px solid var(--accent-border);
  outline-offset: 3px;
  border-radius: 12px;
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
}
</style>
