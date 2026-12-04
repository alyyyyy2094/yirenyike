<script setup lang="ts">
import { practiceRoute, STUDENT_PRACTICE_PANEL } from '@/router/paths'
import { computed, ref, watch } from 'vue'
import { fetchDailyToday, type DailyToday } from '@/api/daily'
import type { LearningCalendar, WeeklyReport } from '@/api/insights'
import { fetchDashboardNewQuestion, fetchDashboardRecordQuestion } from '@/api/practice'

const props = defineProps<{ courseId: number | null; weekly: WeeklyReport | null; calendar: LearningCalendar | null }>()
type PracticePreview = Awaited<ReturnType<typeof fetchDashboardNewQuestion>>
const daily = ref<DailyToday | null>(null)
const recommended = ref<PracticePreview | null>(null)
const recent = ref<PracticePreview | null>(null)
const loading = ref(true)
const failed = ref(false)

async function load(id: number | null, signal: AbortSignal) {
  loading.value = true
  failed.value = false
  const results = await Promise.allSettled([
    fetchDailyToday(),
    id ? fetchDashboardNewQuestion(id) : null,
    id ? fetchDashboardRecordQuestion(id) : null,
  ])
  if (signal.aborted) return
  const [dailyResult, recommendedResult, recentResult] = results
  daily.value = dailyResult.status === 'fulfilled' ? dailyResult.value : null
  recommended.value = recommendedResult.status === 'fulfilled' ? recommendedResult.value : null
  recent.value = recentResult.status === 'fulfilled' ? recentResult.value : null
  failed.value = results.some(result => result.status === 'rejected')
  loading.value = false
}

watch(() => props.courseId, (id, _, cleanup) => {
  const request = new AbortController()
  cleanup(() => request.abort())
  void load(id, request.signal)
}, { immediate: true })

const question = computed(() => daily.value?.question)
const courseDaily = computed(() => daily.value?.profile?.courses.find(course => course.course_id === props.courseId))
const todayMinutes = computed(() => props.calendar?.days.slice(-1)[0]?.minutes)
const previews = computed(() => [
  { label: '推荐练习', action: '去练习', result: recommended.value },
  { label: '继续巩固', action: '重做一道历史题', result: recent.value },
])

function questionRoute(questionId: number, courseId: number, index = 0, ids = [questionId]) {
  return { path: STUDENT_PRACTICE_PANEL, query: {
    questionId: String(questionId), module: String(courseId), randomIndex: String(index), idList: ids.join(','),
  } }
}

function weakRoute(name: string, courseId: number) {
  return { path: STUDENT_PRACTICE_PANEL, query: { mode: 'flow', module: String(courseId), names: name } }
}

function correctRate(answered: number, correct: number) {
  return answered > 0 ? Math.round(correct / answered * 100) + '%' : '暂无'
}
</script>

<template>
  <p v-if="loading" class="insight-note" role="status">正在读取学习记录…</p>
  <div v-else class="insight-grid">
    <p v-if="failed" class="insight-note" role="status">部分记录暂不可用。</p>
    <section v-if="calendar || weekly" class="insight-section">
      <header><h2>学习周报</h2></header>
      <p v-if="todayMinutes != null" class="insight-note">今日专注 {{ todayMinutes }} 分</p>
      <details v-if="weekly">
        <summary>完整周报</summary>
        <dl class="full-report">
          <div><dt>上周</dt><dd>{{ weekly.last_week.answered }} 题 · {{ correctRate(weekly.last_week.answered, weekly.last_week.correct) }} 正确率 · {{ weekly.last_week.minutes }} 分</dd></div>
          <div><dt>新掌握</dt><dd>{{ weekly.this_week.mastered_nodes }} · 上周 {{ weekly.last_week.mastered_nodes }}</dd></div>
          <div><dt>解决卡点</dt><dd>{{ weekly.this_week.stuck_resolved }} · 上周 {{ weekly.last_week.stuck_resolved }}</dd></div>
          <div><dt>完成复习</dt><dd>{{ weekly.this_week.review_done }} · 上周 {{ weekly.last_week.review_done }}</dd></div>
        </dl>
        <p class="insight-note">新掌握为作答过且当前达到掌握门槛的近似统计。时长按页面可见时间计算。</p>
      </details>
    </section>
    <section class="insight-section">
      <header><h2>今日练习</h2><span v-if="courseDaily">已答 {{ courseDaily.answered_today }} 题</span></header>
      <article v-if="question" class="preview">
        <span>{{ question.answered_today ? '每日一题 · 已完成' : '每日一题' }}</span>
        <p>{{ question.question_description }}</p>
        <RouterLink v-if="!question.answered_today" class="study-link" :to="questionRoute(question.question_id, question.course_id)">去答今天的题</RouterLink>
        <RouterLink v-else-if="question.kg_node_name" class="study-link" :to="weakRoute(question.kg_node_name, question.course_id)">再练一道同考点</RouterLink>
      </article>
      <div v-if="courseDaily?.weak_top.length" class="weak">
        <RouterLink v-for="node in courseDaily.weak_top" :key="node.node" :to="weakRoute(node.node, courseDaily.course_id)">
          {{ node.node }} · {{ Math.round(node.mastery * 100) }}%
        </RouterLink>
      </div>
      <template v-for="item in previews" :key="item.label">
        <article v-if="item.result?.question && courseId" class="preview">
          <span>{{ item.label }}</span><p>{{ item.result.question.question_description }}</p>
          <RouterLink class="study-link" :to="questionRoute(item.result.question.question_id, courseId, item.result.random_index, item.result.id_list)">{{ item.action }}</RouterLink>
        </article>
      </template>
      <p v-if="!question && !recommended?.question && !recent?.question" class="insight-note">暂无推荐题目。</p>
      <RouterLink class="study-link" :to="practiceRoute({ tab: 'records' })">查看做题记录</RouterLink>
    </section>
  </div>
</template>

<style scoped lang="scss">
.insight-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 14px; margin-top: 14px; }
.insight-grid > p { grid-column: 1 / -1; }
.insight-section { border-top: 1px solid var(--bg-divider); padding-top: 13px; min-width: 0; }
header { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; font-size: 13px; }
h2 { font-size: 16px; font-weight: 680; color: var(--text-primary); }
.full-report > div { display: flex; gap: 7px; padding-block: 4px; }
.insight-note,details,.study-link { margin-top: 8px; }
summary { cursor: pointer; font-size: 14px; }
.preview { padding: 8px 0; border-bottom: 1px solid var(--bg-divider); font-size: 14px; }
.preview span { font-weight: 700; color: var(--text-primary); }
.preview p { overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow-wrap: anywhere; }
.study-link,.weak a { display: inline-block; color: var(--color-primary); font-size: 13px; font-weight: 640; }
.study-link:hover,.weak a:hover { text-decoration: underline; }
.weak { display: flex; flex-wrap: wrap; gap: 6px; padding-block: 8px; }
.weak a { background: var(--accent-soft); padding: 4px 8px; border-radius: var(--radius-sm); }
@media (max-width: 710px) { .insight-grid { grid-template-columns: minmax(0,1fr); } }
</style>
