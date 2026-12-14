<script setup lang="ts">
import { STUDENT_EVIDENCE, STUDENT_LIBRARY, STUDENT_MISTAKES, STUDENT_PLAN, STUDENT_PRACTICE_PANEL, STUDENT_ROUTE, STUDENT_STUCK } from '@/router/paths'
import { computed, onMounted, ref, watch } from 'vue'
import { BookOpen, RefreshCw, Route } from 'lucide-vue-next'
import AttentionList from '@/features/study-plan/AttentionList.vue'
import CourseMap from '@/features/study-plan/CourseMap.vue'
import SectionEvidenceDrawer from '@/features/study-plan/SectionEvidenceDrawer.vue'
import StudyHeadline from '@/features/study-plan/StudyHeadline.vue'
import { reviewLocationFromRefs, sectionNavigationLocation } from '@/features/study-plan/model'
import { useStudyPlan } from '@/features/study-plan/useStudyPlan'
import type { CourseAttentionItem, SectionStatus } from '@/api/studyPlan'

const {
  router, courses, courseId, status, loading, coursesLoading, statusError,
  loadCourses, loadStatus, evidence, evidenceLoading, evidenceError, loadEvidence,
  explanation, explaining, explainError, clearExplanation, explainStatus,
} = useStudyPlan()

const attention = computed(() => status.value?.attention ?? [])
const chapters = computed(() => status.value?.chapters ?? [])
const selected = ref<SectionStatus | null>(null)
const drawerOpen = ref(false)
watch([courseId, drawerOpen], ([course, open]) => {
  if (course && open) void loadEvidence()
})

function findSection(uid: string | null): SectionStatus | null {
  if (!uid) return null
  for (const chapter of chapters.value) {
    const match = chapter.sections.find(section => section.section_uid === uid)
    if (match) return match
  }
  return null
}

function openAttention(item: CourseAttentionItem) {
  if (item.target === 'review') {
    void router.push(reviewLocationFromRefs(item.evidence_refs, item.section_uid ? item.title : null))
    return
  }
  if (item.target === 'route') {
    void router.push(STUDENT_ROUTE)
    return
  }
  if (!courseId.value) return
  if (item.run_id) {
    void router.push({ path: STUDENT_PLAN, query: { task: item.run_id } })
    return
  }
  if (item.section_uid) {
    void router.push(sectionNavigationLocation(courseId.value, {
      section_uid: item.section_uid,
      chapter_uid: item.chapter_uid || '',
      capability_id: item.capability_id,
      method: item.method,
    }))
    return
  }
  void router.push(STUDENT_ROUTE)
}

function reviewAttention(item: CourseAttentionItem) {
  void router.push(reviewLocationFromRefs(item.evidence_refs, item.title))
}

function archiveAttention(item: CourseAttentionItem) {
  void router.push({
    path: STUDENT_EVIDENCE,
    query: {
      tab: 'weakness',
      ...(item.section_uid ? { section_uid: item.section_uid } : {}),
    },
  })
}

function openArchiveSection(section: SectionStatus) {
  drawerOpen.value = false
  void router.push({
    path: STUDENT_EVIDENCE,
    query: {
      tab: 'weakness',
      ...(section.section_uid ? { section_uid: section.section_uid } : {}),
    },
  })
}

function openArchiveSelected() {
  if (selected.value) openArchiveSection(selected.value)
}

function openEvidence(item: CourseAttentionItem) {
  const section = findSection(item.section_uid)
  if (section) {
    clearExplanation()
    selected.value = section
    drawerOpen.value = true
    return
  }
  openAttention(item)
}

function openSection(section: SectionStatus) {
  clearExplanation()
  selected.value = section
  drawerOpen.value = true
}

function openFromDrawer(section: SectionStatus, method?: string | null) {
  if (!courseId.value) return
  drawerOpen.value = false
  void router.push(sectionNavigationLocation(courseId.value, {
    section_uid: section.section_uid,
    chapter_uid: section.chapter_uid,
    capability_id: section.capability_id,
    method: method ?? null,
  }))
}

function practiceNode(nodeName: string) {
  if (!courseId.value) return
  drawerOpen.value = false
  void router.push({
    path: STUDENT_PRACTICE_PANEL,
    query: { mode: 'flow', module: String(courseId.value), names: nodeName },
  })
}

function openReview() {
  const section = selected.value
  drawerOpen.value = false
  void router.push(reviewLocationFromRefs(section?.evidence.refs, section?.section_name))
}

function openStuck(id: string) {
  drawerOpen.value = false
  void router.push({ path: STUDENT_STUCK, query: { focus_stuck: id } })
}

function openMistakes() {
  const section = selected.value
  const nodes = (section?.evidence.nodes ?? [])
    .map(node => node.node_name)
    .filter(Boolean)
    .slice(0, 12)
  drawerOpen.value = false
  void router.push({
    path: STUDENT_MISTAKES,
    query: {
      ...(nodes.length ? { focus_nodes: nodes.join(',') } : {}),
      ...(section?.section_name ? { section_name: section.section_name } : {}),
    },
  })
}

function openRoute() {
  drawerOpen.value = false
  void router.push(STUDENT_ROUTE)
}

function openArchive() {
  void router.push(STUDENT_EVIDENCE)
}

function onCourseChange() {
  selected.value = null
  drawerOpen.value = false
  void loadStatus()
}

async function refresh() {
  await loadStatus()
}

onMounted(async () => {
  await loadCourses()
  if (courseId.value) await loadStatus()
})
</script>

<template>
  <div class="aly-page study-page">
    <div class="aly-container study-shell">
      <header class="study-topbar course-heading">
        <div class="topbar-title">
          <h1>课程学情</h1>
        </div>
        <div class="topbar-actions">
          <label v-if="courses.length" class="course-select">
            <span>课程</span>
            <select v-model="courseId" @change="onCourseChange">
              <option v-for="course in courses" :key="course.course_id" :value="course.course_id">
                {{ course.course_name }}
              </option>
            </select>
          </label>
          <button class="aly-btn-ghost" type="button" :disabled="loading || coursesLoading" @click="refresh">
            <RefreshCw :size="14" /> {{ loading || coursesLoading ? '刷新中…' : '刷新' }}
          </button>
          <router-link class="aly-btn-ghost" :to="STUDENT_ROUTE">
            <Route :size="14" /> 学习路线
          </router-link>
        </div>
      </header>

      <section v-if="coursesLoading && !courses.length" class="aly-panel loading-state" role="status">
        <span class="loading-spinner" />
        <p>正在读取课程目录…</p>
      </section>

      <section v-else-if="!courses.length" class="aly-panel empty-state">
        <p>当前没有已就绪的课程目录。请先在知识库准备课程图谱与审核资源。</p>
        <router-link class="aly-btn-ghost" :to="STUDENT_LIBRARY">去知识库</router-link>
      </section>

      <template v-else>
        <StudyHeadline
          :status="status"
          :loading="loading"
          :error="statusError"
          @retry="refresh"
          @route="router.push(STUDENT_ROUTE)"
          @archive="openArchive"
        />

        <template v-if="status">
          <div class="course-status-grid">
            <CourseMap :chapters="chapters" :next="status.next_step" @select="openSection" />
            <AttentionList
              :items="attention"
              :loading="loading"
              @open="openAttention"
              @evidence="openEvidence"
              @review="reviewAttention"
              @archive="archiveAttention"
              @route="router.push(STUDENT_ROUTE)"
            />
          </div>

          <footer class="study-foot">
            <span>只解释已有证据；掌握度、判分和任务进度仍按原账本。</span>
            <div class="foot-actions">
              <button class="aly-btn-ghost" type="button" @click="openArchive">
                <BookOpen :size="14" /> 完整证据与学习档案
              </button>
              <button class="aly-btn-ghost" type="button" @click="router.push(STUDENT_ROUTE)">
                <Route :size="14" /> 去学习路线
              </button>
            </div>
          </footer>
        </template>

        <section v-else-if="statusError" class="aly-panel error-state" role="alert">
          <p>{{ statusError }}</p>
          <button class="aly-btn-ghost" type="button" @click="refresh">重新读取</button>
        </section>
      </template>
    </div>

    <SectionEvidenceDrawer
      :open="drawerOpen"
      :section="selected"
      :diagnostics="evidence?.course_id === courseId && evidence.personalization_enabled ? evidence.diagnostics ?? [] : null"
      :course-id="courseId"
      :captured-at="status?.captured_at"
      :window-days="status?.window_days"
      :snapshot="evidence?.course_id === courseId ? evidence : null"
      :snapshot-loading="evidenceLoading"
      :snapshot-error="evidenceError"
      :explanation="explanation"
      :explaining="explaining"
      :explain-error="explainError"
      @close="drawerOpen = false"
      @open-section="openFromDrawer"
      @practice="practiceNode"
      @review="openReview"
      @stuck="openStuck"
      @mistakes="openMistakes"
      @archive="openArchiveSelected"
      @explain="explainStatus"
      @route="openRoute"
    />
  </div>
</template>

<style scoped lang="scss">
.course-status-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(285px, .78fr);
  align-items: start;
  gap: var(--card-gap);
}
@media (max-width: 980px) {
  .course-status-grid {
    display: flex;
    flex-direction: column;
  }

  /* 先给可执行事项，再看完整章节地图。 */
  .course-status-grid :deep(.attention-block) {
    order: -1;
  }
}
.study-page {
  padding-top: 24px;
}

.study-shell {
  gap: var(--section-gap);
}

.study-topbar {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding: 0 2px;
}

.topbar-eyebrow {
  margin: 0 0 3px;
  font-size: 10px;
  letter-spacing: .08em;
  color: var(--text-tertiary);
}

.topbar-title h1 {
  margin: 0;
  font-size: var(--page-heading-size);
  line-height: 1.2;
  font-weight: 800;
  color: var(--text-primary);
}

.topbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.course-select {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--text-tertiary);
}

.course-select > span {
  flex: none;
  white-space: nowrap;
}

.course-select select {
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  padding: 6px 10px;
  background: var(--bg-content);
  color: var(--text-primary);
  font: inherit;
  font-size: 11px;
}

.study-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 4px 2px 10px;
  border-top: 1px dashed var(--bg-divider);
  margin-top: 2px;
  padding-top: 14px;
}

.study-foot > span {
  font-size: 10px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.foot-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.loading-state {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 28px 20px;
  color: var(--text-secondary);
  font-size: 12px;
}

.loading-spinner {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: 2px solid var(--bg-divider);
  border-top-color: var(--color-primary);
  animation: study-spin .9s linear infinite;
}

@keyframes study-spin {
  to { transform: rotate(360deg); }
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 40px 20px;
  color: var(--text-secondary);
  text-align: center;
}

.error-state {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  color: var(--red);
  font-size: 12px;
}

.error-state p {
  margin: 0;
}

@media (max-width: 720px) {
  .study-page {
    padding-inline: var(--page-gutter);
  }

  .study-topbar {
    align-items: flex-start;
  }

  .topbar-actions {
    width: 100%;
  }

  .course-select {
    flex: 1;
  }

  .course-select select {
    width: 100%;
  }

  .study-foot {
    align-items: flex-start;
  }

  .foot-actions {
    width: 100%;
  }

  .foot-actions .aly-btn-ghost {
    flex: 1;
    justify-content: center;
  }
}
</style>
