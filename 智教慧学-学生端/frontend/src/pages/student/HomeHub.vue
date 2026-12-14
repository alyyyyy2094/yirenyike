<script setup lang="ts">
import { STUDENT_LIBRARY, STUDENT_PLAN, STUDENT_PRACTICE, STUDENT_REVIEW, STUDENT_ROUTE, STUDENT_STUDY } from '@/router/paths'
import { computed, onMounted, onScopeDispose, ref } from 'vue'
import { ArrowRight, Bookmark, ChevronRight, Clock3 } from 'lucide-vue-next'
import type { RouteLocationRaw } from 'vue-router'
import { personalizationApi, type LearningSpine, type SpineActionKind } from '@/api/personalization'
import readingOil from '@/assets/reading-oil-1200.webp'
import readingOilSmall from '@/assets/reading-oil-640.webp'
import StudyFootprint from '@/features/study-plan/StudyFootprint.vue'
import { fetchLearningCalendar, fetchWeeklyReport, type LearningCalendar, type WeeklyReport } from '@/api/insights'
import HomeStudyDetails from '@/features/study-plan/HomeStudyDetails.vue'
import LearningSpineCard from '@/features/study-plan/LearningSpineCard.vue'
import { actionLabels, planStepLocation, reviewLocationFromRefs, sectionNavigationLocation } from '@/features/study-plan/model'
import { useStudyPlan } from '@/features/study-plan/useStudyPlan'
import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'

const {
  courses, courseId, status, loading, coursesLoading, planLoading, planError, statusError,
  activePlan, draftPlan, loadCourses, loadStatus, loadPlan,
} = useStudyPlan()

const account = accountSnapshot()
let requestVersion = 0
onScopeDispose(() => { requestVersion += 1 })

const spine = ref<LearningSpine | null>(null)
const spineLoading = ref(false)
const spineError = ref(false)
const ready = ref(false)
const showDetails = ref(false)

async function loadRecommendation(id: number) {
  const version = ++requestVersion
  spineLoading.value = true
  spineError.value = false
  try {
    const result = await personalizationApi.learningSpine(id)
    if (version === requestVersion && isCurrentAccount(account)) spine.value = result
  } catch {
    if (version === requestVersion && isCurrentAccount(account)) spineError.value = true
  } finally {
    if (version === requestVersion) spineLoading.value = false
  }
}

async function refreshHome() {
  planError.value = ''
  await loadCourses()
  ready.value = true
  if (courseId.value) {
    await Promise.all([loadStatus(), loadPlan(), loadRecommendation(courseId.value)])
  }
}

async function changeCourse() {
  spine.value = null
  if (courseId.value) await Promise.all([loadStatus(), loadPlan(), loadRecommendation(courseId.value)])
}

const courseName = computed(() => courses.value.find(course => course.course_id === courseId.value)?.course_name)
const courseQuery = computed(() => courseId.value ? { course_id: String(courseId.value) } : {})
const chapters = computed(() => status.value?.status === 'resolved' ? status.value.chapters : [])
const learner = computed(() => status.value?.status === 'resolved' ? status.value.learner : null)
const due = computed(() => spine.value?.status === 'resolved' ? spine.value.review_due : learner.value?.review_due)

const next = computed(() => {
  const step = activePlan.value?.next_step
  return step?.available && !step.completed ? step : null
})
const primary = computed(() => spine.value?.status === 'resolved' ? spine.value.primary_action : null)
const currentRow = computed(() => {
  const action = primary.value
  if (action?.kind === 'plan') return null
  const sections = chapters.value.flatMap(chapter => chapter.sections)
  if (action && action.kind !== 'none') {
    if (action.section_uid) return sections.find(section => section.section_uid === action.section_uid) ?? null
    // 续学有时只返回任务 ID。必须先核对小节归属，不能套用路线里另一节的标题。
    if (action.run_id) return sections.find(section => section.progress.run_id === action.run_id
      || section.methods?.some(method => method.progress.run_id === action.run_id)) ?? null
    return null
  }
  return sections.find(section => section.section_uid === next.value?.section_uid) ?? null
})

const labels: Record<SpineActionKind, string> = {
  continue_task: '继续学习', start_task: '开始学习', review: '去复习',
  verify: '独立验证', plan: '查看草案', none: '查看学情',
}
const primaryLink = computed<{ to: RouteLocationRaw, label: string } | null>(() => {
  const action = primary.value
  const id = courseId.value
  if (!id) return null
  if (!action || action.kind === 'none') {
    const plan = activePlan.value
    const step = next.value
    if (plan && step) return { to: planStepLocation(plan, step), label: actionLabels[step.action] }
    if (draftPlan.value) return { to: { path: STUDENT_ROUTE, query: courseQuery.value }, label: '查看草案' }
    return null
  }
  const label = labels[action.kind]
  if (action.kind === 'plan') return { label, to: { path: STUDENT_ROUTE, query: courseQuery.value } }
  if (action.kind === 'review') return { label, to: reviewLocationFromRefs(action.evidence_refs, action.section_uid ? action.title : null) }
  if (action.run_id) return { label, to: { path: STUDENT_PLAN, query: { ...courseQuery.value, task: action.run_id } } }
  if (action.section_uid) {
    return { label, to: sectionNavigationLocation(id, {
      ...action, section_uid: action.section_uid, chapter_uid: action.chapter_uid ?? '',
    }) }
  }
  return { label: '查看学情', to: { path: STUDENT_STUDY, query: courseQuery.value } }
})
const calendar = ref<LearningCalendar | null>(null)
const report = ref<WeeklyReport | null>(null)
const recordsLoading = ref(true)

async function loadRecords() {
  recordsLoading.value = true
  const [days, week] = await Promise.allSettled([fetchLearningCalendar(26), fetchWeeklyReport()])
  if (!isCurrentAccount(account)) return
  if (days.status === 'fulfilled') calendar.value = days.value
  if (week.status === 'fulfilled') report.value = week.value
  recordsLoading.value = false
}

onMounted(() => {
  void refreshHome()
  void loadRecords()
})

const bookmarkLoading = computed(() => !ready.value || coursesLoading.value || spineLoading.value || planLoading.value)
const action = computed(() => primary.value?.kind === 'none' ? null : primary.value)
const bookmarkLabel = computed(() => {
  if (action.value?.kind === 'continue_task' || (!action.value && next.value?.action === 'continue')) return '上次读到'
  return primaryLink.value ? '学习书签' : '我的课程'
})
function displayTitle(text: string) {
  return text.replace(/^\d+(?:\.\d+)+\s+/, '')
}
const bookmarkTitle = computed(() => {
  if (!courseId.value) return planError.value ? '课程目录暂不可用' : '暂无可学习的课程'
  if (action.value) return displayTitle(action.value.title)
  if (next.value) return displayTitle(next.value.section_name)
  return draftPlan.value ? '学习路线待确认' : courseName.value || '我的课程'
})
const minutes = computed(() => action.value?.minutes ?? next.value?.estimated_minutes)
const review = computed(() => {
  const attention = status.value?.attention?.find(item => item.target === 'review')
  if (attention) return { title: attention.title, minutes: attention.minutes, to: reviewLocationFromRefs(attention.evidence_refs, attention.title) }
  const sections = chapters.value.flatMap(chapter => chapter.sections)
  const step = activePlan.value?.this_week.find(item => item.action === 'review' && !item.completed && item.available
    && sections.some(section => section.section_uid === item.section_uid && section.evidence.review_due > 0))
  if (step && activePlan.value) return { title: step.section_name, minutes: step.estimated_minutes, to: planStepLocation(activePlan.value, step) }
  const section = sections.find(item => item.evidence.review_due > 0)
  return {
    title: section?.section_name || '到期复习',
    minutes: null,
    to: reviewLocationFromRefs(section?.evidence.refs, section?.section_name),
  }
})
</script>

<template>
  <div class="aly-page desk">
    <div class="desk-inner">
      <header class="mast">
        <h1>我的书桌</h1>
        <label v-if="courses.length > 1" class="picker">切换课程
          <select v-model="courseId" @change="changeCourse">
            <option v-for="course in courses" :key="course.course_id" :value="course.course_id">{{ course.course_name }}</option>
          </select>
        </label>
      </header>

      <section class="spread" aria-label="当前学习书签">
        <figure class="plate"><img :src="readingOil" :srcset="`${readingOilSmall} 640w, ${readingOil} 1200w`"
          sizes="(max-width: 720px) 92vw, 600px" alt="摊开的粉色油画书" width="1200" height="1200" /></figure>
        <article class="leaf">
          <span class="ribbon" aria-hidden="true"></span>
          <div class="bookmark"><Bookmark :size="16" />{{ bookmarkLabel }}</div>
          <p v-if="bookmarkLoading" role="status">正在读取学习书签…</p>
          <template v-else>
            <h2>{{ bookmarkTitle }}</h2>
            <p v-if="courseName && (currentRow || bookmarkTitle !== courseName)" class="chapter">
              {{ courseName }}<template v-if="currentRow">　/　{{ currentRow.chapter_name }}</template>
            </p>
            <p v-if="action?.description" class="intro">{{ action.description }}</p>
            <p v-else-if="!courseId" class="intro">{{ planError || '可先查看练习，或到学习资料准备课程。' }}</p>
            <p v-else-if="!primaryLink" class="intro">{{ planError || (spineError ? '学习书签暂不可用。' : '从学习路线选择下一步。') }}</p>
            <div class="actions">
              <RouterLink v-if="primaryLink" class="aly-btn" :to="primaryLink.to">{{ primaryLink.label }} <ArrowRight :size="16" /></RouterLink>
              <button v-else-if="planError || spineError" class="aly-btn" type="button" @click="refreshHome">重新读取</button>
              <RouterLink v-else-if="courseId" class="aly-btn" :to="{ path: STUDENT_ROUTE, query: courseQuery }">查看学习路线 <ArrowRight :size="16" /></RouterLink>
              <template v-else>
                <RouterLink class="aly-btn" :to="STUDENT_PRACTICE">题目练习 <ArrowRight :size="16" /></RouterLink>
                <RouterLink class="text-link" :to="STUDENT_LIBRARY">学习资料</RouterLink>
              </template>
              <span v-if="minutes && minutes > 0" class="minutes"><Clock3 :size="15" />约 {{ minutes }} 分钟</span>
            </div>
          </template>
        </article>
      </section>

      <div class="records">
        <StudyFootprint :calendar="calendar" :report="report" :loading="recordsLoading" @retry="loadRecords" />
        <aside class="notes">
          <section>
            <div class="section-head"><h2>课程进度</h2><span>{{ courseName }}</span></div>
            <p v-if="loading || coursesLoading || !ready" role="status">正在读取进度…</p>
            <p v-else-if="statusError" role="alert">{{ statusError }} <button class="text-link" @click="loadStatus">重试</button></p>
            <template v-else-if="learner && learner.total > 0">
              <RouterLink class="readout" :to="{ path: STUDENT_STUDY, query: courseQuery }" title="查看课程学情">
                <strong>{{ learner.verified }}</strong><small>/ {{ learner.total }} 小节已独立通过</small>
              </RouterLink>
              <progress class="course-progress" :value="learner.verified" :max="learner.total" aria-label="小节独立通过进度" />
            </template>
            <p v-else>暂无课程进度。</p>
          </section>
          <section class="review">
            <div class="section-head"><h2>今日复习</h2><span v-if="due && review.minutes">约 {{ review.minutes }} 分钟</span></div>
            <template v-if="due && due > 0">
              <div class="readout"><strong>{{ due }}</strong><small>项到期</small></div>
              <div class="review-foot"><RouterLink class="text-link" :title="displayTitle(review.title)" :to="review.to">开始复习 <ChevronRight :size="14" /></RouterLink></div>
            </template>
            <p v-else-if="bookmarkLoading || loading" role="status">正在读取复习安排…</p>
            <p v-else-if="due === 0">今天没有到期的复习。</p>
            <RouterLink v-else class="text-link" :to="STUDENT_REVIEW">查看复习队列 <ChevronRight :size="14" /></RouterLink>
          </section>
        </aside>
      </div>

      <details class="more-records" @toggle="showDetails ||= ($event.target as HTMLDetailsElement).open">
        <summary>更多学习记录与练习推荐</summary>
        <template v-if="showDetails">
          <HomeStudyDetails :course-id="courseId" :weekly="report" :calendar="calendar" />
          <LearningSpineCard v-if="courseId" :course-id="courseId" :spine="spine" :loading="spineLoading" :failed="spineError" @retry="loadRecommendation(courseId)" />
        </template>
      </details>
    </div>
  </div>
</template>

<style scoped lang="scss">
.desk {
  --desk-serif: "Noto Serif SC", "Songti SC", SimSun, serif;
  --desk-paper: #fffdf7;
  --desk-board: #f8f0e8;
  --desk-edge: #d9cfc4;
  padding-top: clamp(24px, 4vh, 42px);
}

.desk-inner { max-width: var(--page-width); margin: auto; }
.mast,.section-head,.review-foot,.readout,.actions,.bookmark,.minutes,.text-link,.picker { display: flex; align-items: center; gap: 8px; }
.mast,.section-head,.review-foot { justify-content: space-between; }
.mast { margin-bottom: clamp(20px, 3.5vh, 34px); flex-wrap: wrap; }
.desk h1,.desk h2,.desk h3 { font-family: var(--desk-serif); line-height: 1.3; color: var(--text-primary); font-weight: 600; }
.mast h1 { font-size: 38px; }
.picker { font-size: 13px; }
.picker select { max-width: 15em; background: var(--bg-secondary); border: 1px solid var(--border-strong); border-radius: 5px; padding: 5px; }
.spread {
  display: grid;
  grid-template-columns: minmax(0,.94fr) minmax(0,1.06fr);
  background: var(--desk-paper);
  border: 1px solid var(--desk-edge);
  border-radius: 5px 9px 9px 5px;
  box-shadow: 0 3px 0 -1px var(--desk-paper), 0 4px 0 -1px var(--desk-edge), 0 7px 0 -2px var(--desk-paper), 0 8px 0 -2px var(--desk-edge), var(--content-shadow);
}
.plate { padding: 15px; margin: 0; display: grid; align-items: center; border-right: 1px solid var(--desk-edge); background: var(--desk-board); }
.plate img { width: 100%; height: clamp(222px,min(20vw,35vh),310px); object-fit: cover; object-position: center 61%; }
.leaf {
  position: relative; padding: 30px clamp(22px,3.8vw,60px); display: grid; align-content: center; justify-items: start; overflow-wrap: anywhere;
  background: linear-gradient(90deg,var(--desk-board),transparent 7.5%);
}
.ribbon { position: absolute; top: -1px; right: 32px; width: 20px; height: 47px; background: #9a4c62; clip-path: polygon(0 0,100% 0,100% 100%,50% 83%,0 100%); }
.bookmark { color: var(--color-primary); font-size: 14px; margin-bottom: 13px; }
.bookmark::after { content: ''; width: 34px; height: 1px; background: var(--accent-border); }
.leaf h2 { font-size: clamp(32px,3vw,46px); }
.chapter,.minutes,.section-head > span,.review-foot small,.readout small { color: var(--text-tertiary); font-size: 13px; }
.chapter { margin-top: 6px; }
.intro { margin-top: 12px; font-size: 15px; line-height: 1.8; }
.actions { flex-wrap: wrap; gap: 15px; margin-top: 17px; }
.actions .aly-btn { gap: 16px; }
.text-link { display: inline-flex; color: var(--color-primary); font-size: 13px; font-weight: 650; }
.text-link:hover,.readout:hover small { text-decoration: underline; }
.records { display: grid; grid-template-columns: minmax(0,1.88fr) minmax(0,1fr); gap: clamp(22px,3.4vw,52px); margin-top: var(--section-gap); }
.notes { border-left: 1px solid var(--bg-divider); padding-left: clamp(20px,2.8vw,42px); }
.section-head { flex-wrap: wrap; align-items: baseline; }
.section-head h2 { font-size: 23px; }
.notes section > p { font-size: 14px; margin-top: 12px; }
.readout { align-items: baseline; flex-wrap: wrap; margin: 10px 0 8px; }
.readout strong { font: 36px/1.15 Georgia,serif; color: var(--text-primary); }
.notes .course-progress { height: 5px; }
.review { margin-top: 24px; padding-top: 17px; border-top: 1px solid var(--bg-divider); }
.review h3 { margin: 10px 0 4px; font-size: 19px; overflow-wrap: anywhere; }
.review-foot { flex-wrap: wrap; }
.more-records { margin-top: 24px; border-top: 1px solid var(--bg-divider); padding-top: 12px; font-size: 13px; }
.more-records > summary { cursor: pointer; color: var(--text-tertiary); }
.more-records > :last-child:not(summary) { margin-top: 14px; }
@media (max-width: 720px) {
  .desk { padding-top: 16px; }
  .mast { margin-bottom: 20px; }
  .mast h1 { font-size: 29px; }
  .spread,.records { grid-template-columns: minmax(0,1fr); }
  .plate { padding: 9px; border-right: 0; border-bottom: 1px solid var(--desk-edge); }
  .plate img { height: clamp(154px, 44vw, 230px); object-position: center 62%; }
  .leaf { padding: 17px 21px 21px; background: transparent; }
  .leaf h2 { font-size: 29px; }
  .ribbon { right: 22px; height: 29px; width: 15px; }
  .bookmark { margin-bottom: 8px; }
  .intro { margin-top: 8px; font-size: 14px; }
  .actions { margin-top: 12px; }
  .records { margin-top: 24px; gap: 23px; }
  .notes { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 16px; border: 0; border-top: 1px solid var(--bg-divider); padding: 14px 0 0; }
  .section-head { gap: 3px 8px; }
  .section-head h2 { font-size: 18px; }
  .review { margin: 0; padding: 0 0 0 14px; border: 0; border-left: 1px solid var(--bg-divider); }
  .readout strong { font-size: 29px; }
}

.mast { animation: rise 240ms var(--out); }
.plate img { animation: settle 480ms var(--out) 50ms backwards; }
.leaf { animation: rise 340ms var(--out) 90ms backwards; }
.records > * { animation: rise 340ms var(--out) 150ms backwards; }
.records > :last-child { animation-delay: 210ms; }
@media (min-width: 1000px) {
  .plate { padding: 22px; }
  .leaf { padding-block: clamp(26px, 4vh, 40px); }
  .records { margin-top: clamp(32px, 5vh, 48px); }
  .intro { line-height: 1.8; max-width: 32em; }
}

.desk-inner { container-type: inline-size; }
.notes { display: grid; grid-template-columns: repeat(2, minmax(0,1fr)); align-items: start; gap: var(--card-gap); }
.notes .review { margin: 0; padding: 0; border: 0; }
.notes .section-head { flex-wrap: wrap; justify-content: flex-start; gap: 4px 12px; }
.notes .readout { margin-block: 20px 14px; }
.notes .text-link { min-height: 34px; }
.records { grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr); gap: var(--section-gap); }
@container (max-width: 960px) {
  .records { grid-template-columns: minmax(0, 1fr); }
  .notes { order: -1; border: 0; padding: 0 0 24px; border-bottom: 1px solid var(--bg-divider); }
  .notes .review { padding-left: 16px; border-left: 1px solid var(--bg-divider); }
}
@container (max-width: 480px) {
  .notes .section-head { display: grid; }
  .notes .section-head h2 { font-size: 18px; }
  .notes .readout { margin-block: 10px; }
}

</style>

<!-- 深色主题变量需要落在 .desk 本身；scoped 下的 :global 会把规则提升到 html，覆写失效。 -->
<style lang="scss">
html[data-theme='dark'] body .desk {
  --desk-paper: #302831;
  --desk-board: #382e35;
  --desk-edge: #574653;
}
</style>
