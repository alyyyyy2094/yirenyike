<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { fetchDailyToday, type DailyToday } from '@/api/daily'
import { fetchLearningCalendar, fetchWeeklyReport, type LearningCalendar, type WeeklyReport } from '@/api/insights'
import { fetchDashboardNewQuestion, fetchDashboardRecordQuestion } from '@/api/practice'

const props = defineProps<{ courseId: number | null }>()
type PracticePreview = Awaited<ReturnType<typeof fetchDashboardNewQuestion>>
const daily = ref<DailyToday | null>(null)
const calendar = ref<LearningCalendar | null>(null)
const weekly = ref<WeeklyReport | null>(null)
const recommended = ref<PracticePreview | null>(null)
const recent = ref<PracticePreview | null>(null)
const loading = ref(true)
const failed = ref(false)

async function load(id: number | null, signal: AbortSignal) {
  loading.value = true
  failed.value = false
  const results = await Promise.allSettled([
    fetchDailyToday(), fetchLearningCalendar(26), fetchWeeklyReport(0),
    id ? fetchDashboardNewQuestion(id) : null,
    id ? fetchDashboardRecordQuestion(id) : null,
  ])
  if (signal.aborted) return
  const [dailyResult, calendarResult, weeklyResult, recommendedResult, recentResult] = results
  daily.value = dailyResult.status === 'fulfilled' ? dailyResult.value : null
  calendar.value = calendarResult.status === 'fulfilled' ? calendarResult.value : null
  weekly.value = weeklyResult.status === 'fulfilled' ? weeklyResult.value : null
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

const columns = computed(() => {
  const days = calendar.value?.days ?? []
  return Array.from({ length: Math.ceil(days.length / 7) }, (_, index) => days.slice(index * 7, index * 7 + 7))
})
const question = computed(() => daily.value?.question)
const courseDaily = computed(() => daily.value?.profile?.courses.find(course => course.course_id === props.courseId))
const todayMinutes = computed(() => calendar.value?.days.slice(-1)[0]?.minutes)
const previews = computed(() => [
  { label: '推荐练习', action: '去练习', result: recommended.value },
  { label: '继续巩固', action: '重做一道历史题', result: recent.value },
])

function questionRoute(questionId: number, courseId: number, index = 0, ids = [questionId]) {
  return { path: '/student/practice/panel', query: {
    questionId: String(questionId), module: String(courseId), randomIndex: String(index), idList: ids.join(','),
  } }
}

function weakRoute(name: string, courseId: number) {
  return { path: '/student/practice/panel', query: { mode: 'flow', module: String(courseId), names: name } }
}

function heatLevel(answered: number) {
  if (answered >= 6) return 3
  if (answered >= 3) return 2
  return answered > 0 ? 1 : 0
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
      <header><h2>学习节奏</h2><span v-if="calendar">连续 {{ calendar.streak }} 天</span></header>
      <div v-if="calendar && columns.length" class="calendar-wrap">
        <div class="heatmap" role="img" aria-label="近 26 周每天的作答量，颜色越深表示作答越多">
          <div v-for="(column, index) in columns" :key="index">
            <span v-for="day in column" :key="day.date" class="heat-cell" :class="'heat-' + heatLevel(day.answered)"
              :title="day.date + ' · 作答 ' + day.answered + ' 题 · 答对 ' + day.correct + ' 题'" />
          </div>
        </div>
      </div>
      <dl v-if="weekly" class="report">
        <div><dt>本周做题</dt><dd>{{ weekly.this_week.answered }} 题</dd></div>
        <div><dt>正确率</dt><dd>{{ correctRate(weekly.this_week.answered, weekly.this_week.correct) }}</dd></div>
        <div><dt>学习时长</dt><dd>{{ weekly.this_week.minutes }} 分</dd></div>
      </dl>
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
      <RouterLink class="study-link" to="/student/practice?tab=records">查看做题记录</RouterLink>
    </section>
  </div>
</template>

<style scoped lang="scss">
.insight-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 14px; margin-top: 14px; }
.insight-grid > p { grid-column: 1 / -1; }
.insight-section { border-top: 1px solid var(--bg-divider); padding-top: 13px; min-width: 0; }
header { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; font-size: 13px; }
h2 { font-size: 16px; font-weight: 680; color: var(--text-primary); }
.calendar-wrap { overflow-x: auto; padding-block: 10px; }
.heatmap { display: grid; grid-auto-flow: column; width: max-content; gap: 3px; }
.heatmap > div { display: grid; align-content: start; gap: 3px; }
.heat-cell { width: 11px; height: 11px; border-radius: 2px; background: var(--bg-content-hover); border: 1px solid var(--bg-divider); }
.heat-1 { background: color-mix(in srgb, var(--color-primary) 26%, var(--bg-secondary)); }
.heat-2 { background: color-mix(in srgb, var(--color-primary) 55%, var(--bg-secondary)); }
.heat-3 { background: var(--color-primary); }
.report { display: flex; flex-wrap: wrap; gap: 12px 19px; }
.report dt,.full-report,.insight-note { font-size: 13px; color: var(--text-tertiary); }
.report dd { color: var(--text-primary); font-size: 17px; font-weight: 690; }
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
