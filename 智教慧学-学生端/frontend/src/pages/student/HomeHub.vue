<script setup lang="ts">
import { computed, onMounted, onScopeDispose, ref, watch } from 'vue'
import { ArrowRight, BookOpen, CalendarDays, ChevronRight, CircleHelp, RotateCcw } from 'lucide-vue-next'
import type { RouteLocationRaw } from 'vue-router'
import { personalizationApi, type LearningSpine, type SpineActionKind } from '@/api/personalization'
import type { SectionStatus } from '@/api/studyPlan'
import CourseTimeline from '@/features/study-plan/CourseTimeline.vue'
import HomeStudyDetails from '@/features/study-plan/HomeStudyDetails.vue'
import LearningSpineCard from '@/features/study-plan/LearningSpineCard.vue'
import { actionLabels, planStepLocation, planStepTitle, reviewLocationFromRefs, sectionNavigationLocation } from '@/features/study-plan/model'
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
const timeline = ref<InstanceType<typeof CourseTimeline> | null>(null)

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
  await loadCourses()
  ready.value = true
  if (courseId.value) {
    await Promise.all([loadStatus(), loadPlan(), loadRecommendation(courseId.value)])
  }
}
onMounted(refreshHome)

async function changeCourse() {
  spine.value = null
  if (courseId.value) await Promise.all([loadStatus(), loadPlan(), loadRecommendation(courseId.value)])
}

const courseName = computed(() => courses.value.find(course => course.course_id === courseId.value)?.course_name)
const courseQuery = computed(() => courseId.value ? { course_id: String(courseId.value) } : {})
const chapters = computed(() => status.value?.status === 'resolved' ? status.value.chapters : [])
const verified = computed(() => status.value?.learner?.verified ?? 0)
const total = computed(() => status.value?.learner?.total ?? 0)
const due = computed(() => spine.value?.review_due ?? status.value?.learner?.review_due)
const weekly = computed(() => activePlan.value?.this_week ?? [])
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
  return sections.find(section => section.section_uid === activePlan.value?.next_step?.section_uid) ?? null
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
    const next = plan?.next_step
    if (plan && next?.available && !next.completed) return { to: planStepLocation(plan, next), label: actionLabels[next.action] }
    if (draftPlan.value) return { to: { path: '/student/route', query: courseQuery.value }, label: '查看草案' }
    return null
  }
  const label = labels[action.kind]
  if (action.kind === 'plan') return { label, to: { path: '/student/route', query: courseQuery.value } }
  if (action.kind === 'review') return { label, to: reviewLocationFromRefs(action.evidence_refs, action.section_uid ? action.title : null) }
  if (action.run_id) return { label, to: { path: '/student/plan', query: { ...courseQuery.value, task: action.run_id } } }
  if (action.section_uid) {
    return { label, to: sectionNavigationLocation(id, {
      ...action, section_uid: action.section_uid, chapter_uid: action.chapter_uid ?? '',
    }) }
  }
  return { label: '查看学情', to: { path: '/student/study', query: courseQuery.value } }
})
const primaryTitle = computed(() => primary.value?.kind !== 'none' && primary.value?.title
  || activePlan.value?.next_step?.section_name
  || (draftPlan.value ? '学习路线待确认' : '继续当前课程'))

function sectionLink(section: SectionStatus) {
  return sectionNavigationLocation(courseId.value!, section)
}

</script>

<template>
  <div class="aly-page course-home">
    <div class="aly-container">
      <header class="course-heading home-heading">
        <div>
          <h1>{{ courseName || '我的课程' }}</h1>
          <p v-if="courseName" class="home-subtitle">学习路线</p>
        </div>
        <label v-if="courses.length > 1" class="course-picker">
          切换课程
          <select v-model="courseId" @change="changeCourse">
            <option v-for="course in courses" :key="course.course_id" :value="course.course_id">{{ course.course_name }}</option>
          </select>
        </label>
      </header>
      <section v-if="!ready || coursesLoading" class="aly-panel course-state" role="status">正在读取课程…</section>
      <section v-else-if="!courseId" class="aly-panel course-state">
        <template v-if="planError">
          <p role="alert">{{ planError }}</p>
          <button type="button" class="aly-btn-ghost" @click="refreshHome">重试</button>
        </template>
        <template v-else>
          <h2>暂无可学习的课程</h2>
          <p>可先查看练习，或到学习资料准备课程图谱。</p>
          <div class="state-actions">
            <RouterLink class="aly-btn" to="/student/practice">题目练习 <ArrowRight :size="16" /></RouterLink>
            <RouterLink class="aly-btn-ghost" to="/student/library">学习资料</RouterLink>
          </div>
        </template>
      </section>
      <div v-else class="home-grid">
        <section class="course-column" aria-label="课程进度和章节">
          <div v-if="total" class="aly-panel progress-panel">
            <div>
              <h2>课程进度</h2>
              <span><strong>{{ verified }}</strong> / {{ total }} 小节已独立通过</span>
            </div>
            <progress class="course-progress" :value="verified" :max="total" aria-label="已独立通过的小节">{{ verified }} / {{ total }}</progress>
          </div>

          <div v-if="primaryLink && !currentRow" class="home-next aly-panel">
            <div><p>下一步</p><h2>{{ primaryTitle }}</h2><small v-if="primary?.description">{{ primary.description }}</small></div>
            <RouterLink class="aly-btn" :to="primaryLink.to">{{ primaryLink.label }} <ArrowRight :size="17" /></RouterLink>
          </div>

          <div class="chapter-heading">
            <h2>课程章节</h2>
            <button v-if="primaryLink && currentRow" class="quiet-link" type="button" @click="timeline?.revealCurrent()">
              跳到下一步 <ChevronRight :size="16" />
            </button>
          </div>
          <p v-if="loading && !chapters.length" class="aly-panel course-state" role="status">正在读取课程章节…</p>
          <div v-else-if="statusError" class="aly-panel course-state" role="alert">
            <p>{{ statusError }}</p>
            <button type="button" class="aly-btn-ghost" @click="loadStatus">重新读取章节</button>
          </div>
          <CourseTimeline v-else-if="chapters.length" ref="timeline" :chapters="chapters"
            :current-chapter="currentRow?.chapter_uid" :current-section="currentRow?.section_uid" focus-current>
            <template #current-meta>
              <small v-if="primary?.minutes" class="current-meta">
                {{ primary.title !== currentRow?.section_name ? primary.title + ' · ' : '' }}约 {{ primary.minutes }} 分钟
              </small>
            </template>
            <template #section="{ section, current }">
              <RouterLink v-if="current && primaryLink" :to="primaryLink.to" class="aly-btn">
                {{ primaryLink.label }} <ArrowRight :size="16" />
              </RouterLink>
              <RouterLink v-else :to="sectionLink(section)" class="quiet-link">
                {{ section.status === 'verified' ? '回看本节' : '查看小节' }} <ChevronRight :size="14" />
              </RouterLink>
            </template>
          </CourseTimeline>
          <p v-else class="aly-panel course-state">{{ status?.message || '暂无可展示的课程章节。' }}</p>
        </section>

        <aside class="home-aside" aria-label="本周安排与学习依据">
          <section class="aly-panel agenda">
            <h2><CalendarDays :size="19" />本周安排</h2>
            <p v-if="planLoading" role="status" class="aside-line">正在读取学习路线…</p>
            <p v-else-if="planError" role="alert" class="aside-line">{{ planError }}</p>
            <ul v-else-if="weekly.length && activePlan" class="agenda-list">
              <li v-for="step in weekly" :key="step.id">
                <span class="agenda-marker" :class="{ passed: step.completed, next: step.id === activePlan.next_step?.id }" aria-hidden="true"></span>
                <div>
                  <RouterLink v-if="step.available && !step.completed && step.id !== activePlan.next_step?.id" :to="planStepLocation(activePlan, step)">
                    {{ planStepTitle(step) }}
                  </RouterLink>
                  <strong v-else>{{ planStepTitle(step) }}</strong>
                  <small>{{ step.completed ? '已通过' : !step.available ? '暂不可用' : (step.id === activePlan.next_step?.id ? '下一步 · ' : '') + '约 ' + step.estimated_minutes + ' 分钟' }}</small>
                </div>
              </li>
            </ul>
            <p v-else class="aside-line">{{ draftPlan ? '确认草案后会显示本周安排。' : '当前没有已确认的本周安排。' }}</p>
            <RouterLink class="quiet-link" :to="{ path: '/student/route', query: courseQuery }">{{ activePlan ? '查看完整路线' : draftPlan ? '查看学习路线' : '制定学习路线' }} <ChevronRight :size="16" /></RouterLink>
            <RouterLink v-if="due !== undefined && due > 0" class="review-link" to="/student/review">
              <RotateCcw :size="17" />{{ due }} 项到期复习 <ChevronRight :size="16" />
            </RouterLink>
          </section>
          <LearningSpineCard :course-id="courseId" :spine="spine" :loading="spineLoading" :failed="spineError" @retry="loadRecommendation(courseId)" />
          <div class="course-references">
            <RouterLink :to="{ path: '/student/study', query: courseQuery }"><CircleHelp :size="17" />课程学情</RouterLink>
            <RouterLink :to="{ path: '/student/knowledge', query: { module: courseId } }"><BookOpen :size="17" />教材目录</RouterLink>
            <RouterLink :to="{ path: '/student/evidence', query: courseQuery }">学习档案</RouterLink>
          </div>
        </aside>
      </div>

      <details class="aly-panel insights" @toggle="showDetails ||= ($event.target as HTMLDetailsElement).open">
        <summary>学习记录与练习推荐</summary>
        <HomeStudyDetails v-if="showDetails" :course-id="courseId" />
      </details>
    </div>
  </div>
</template>

<style scoped lang="scss">
.home-heading { display: flex; justify-content: space-between; align-items: end; }
.home-subtitle { font-size: 15px; color: var(--text-tertiary); margin-top: 5px; }
.course-picker { display: flex; align-items: center; gap: 8px; font-size: 13px; }
.course-picker select { border: 1px solid var(--border-strong); background: var(--bg-secondary); color: var(--text-primary); border-radius: var(--radius-sm); padding: 7px 10px; }
.home-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(240px, 290px); align-items: start; gap: clamp(16px, 2.2vw, 30px); }
.course-column,.home-aside { display: grid; align-content: start; gap: 14px; min-width: 0; }
.progress-panel { padding: 15px 17px 18px; }
.progress-panel > div,.chapter-heading,.home-next { display: flex; justify-content: space-between; flex-wrap: wrap; align-items: baseline; gap: 8px 12px; }
.progress-panel h2,.chapter-heading h2,.home-next h2,.agenda h2,.course-state h2 { font-size: 18px; color: var(--text-primary); font-weight: 730; }
.progress-panel span { color: var(--text-tertiary); font-size: 13px; }
.progress-panel span strong { font-size: 20px; color: var(--color-primary); }
.progress-panel progress { margin-top: 11px; }
.chapter-heading { padding: 4px 0 8px; border-bottom: 1px solid var(--bg-divider); margin-bottom: -8px; }
.current-meta { margin-left: 8px; }
.quiet-link { display: inline-flex; align-items: center; gap: 3px; padding: 5px 0; min-height: 34px; color: var(--color-primary); font-size: 13px; font-weight: 670; }
.quiet-link:hover { text-decoration: underline; text-underline-offset: 3px; }
.home-next { align-items: center; background: var(--accent-soft); padding: 13px 16px; }
.home-next p { font-size: 12px; color: var(--color-primary); font-weight: 700; }
.home-next small { display: block; color: var(--text-secondary); margin-top: 4px; }
.agenda { padding: 15px 16px; }
.agenda h2 { display: flex; align-items: center; gap: 8px; padding-bottom: 10px; border-bottom: 1px solid var(--bg-divider); }
.agenda h2 svg { color: var(--color-primary); }
.agenda-list { list-style: none; padding: 0; }
.agenda-list li { display: flex; align-items: baseline; gap: 9px; padding: 10px 0; border-bottom: 1px solid var(--bg-divider); font-size: 14px; overflow-wrap: anywhere; }
.agenda-list li :is(a,strong) { color: var(--text-primary); font-weight: 670; }
.agenda-list li a:hover { color: var(--color-primary); text-decoration: underline; }
.agenda-marker { flex: 0 0 8px; height: 8px; border: 1px solid var(--border-strong); border-radius: 50%; }
.agenda-marker.passed { background: var(--green); border-color: var(--green); }
.agenda-marker.next { background: var(--color-primary); border-color: var(--color-primary); }
.agenda-list small { display: block; font-size: 12px; color: var(--text-tertiary); margin-top: 3px; }
.aside-line { padding: 12px 0 4px; font-size: 14px; }
.review-link { display: flex; gap: 7px; align-items: center; border-top: 1px solid var(--bg-divider); padding: 9px 0 0; font-size: 13px; font-weight: 630; color: var(--text-primary); }
.review-link svg:last-child { margin-left: auto; }
.review-link:hover { color: var(--color-primary); }
.course-references { display: flex; align-items: center; flex-wrap: wrap; gap: 9px 15px; padding-inline: 3px; }
.course-references a { display: inline-flex; align-items: center; gap: 4px; color: var(--color-primary); font-size: 13px; padding: 3px 0; }
.course-references a:hover { text-decoration: underline; }
.course-state { display: grid; justify-items: start; gap: 9px; padding: 18px; }
.state-actions { display: flex; gap: 9px; flex-wrap: wrap; }
.insights { padding: 13px 16px; }
.insights > summary { cursor: pointer; font-weight: 700; color: var(--text-primary); }
@media (max-width: 1120px) { .home-grid { grid-template-columns: minmax(0,1fr) minmax(210px, 240px); } }
@media (max-width: 760px) { .home-grid { grid-template-columns: minmax(0,1fr); } }
</style>
