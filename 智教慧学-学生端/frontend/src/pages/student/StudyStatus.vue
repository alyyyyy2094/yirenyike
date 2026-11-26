<script setup lang="ts">
import { onMounted } from 'vue'
import CourseStatusPanel from '@/features/study-plan/CourseStatusPanel.vue'
import EvidenceSnapshotPanel from '@/features/study-plan/EvidenceSnapshotPanel.vue'
import WeaknessProfilePanel from '@/features/study-plan/WeaknessProfilePanel.vue'
import StrategyAttributionPanel from '@/features/study-plan/StrategyAttributionPanel.vue'
import LearningMemoryPanel from '@/features/study-plan/LearningMemoryPanel.vue'
import ContractRoutePanel from '@/features/study-plan/ContractRoutePanel.vue'
import LearningSpineCard from '@/features/study-plan/LearningSpineCard.vue'
import SrlReflectionCard from '@/features/study-plan/SrlReflectionCard.vue'
import { useStudyPlan } from '@/features/study-plan/useStudyPlan'
import { formatCapturedAt, sectionNavigationLocation } from '@/features/study-plan/model'

const {
  router, courses, courseId, status, evidence, capturedAt, loading, statusError, windowDays,
  evidenceLoading, evidenceError,
  explanation, explaining, explainError,
  loadCourses, loadStatus, loadEvidence, setWindowDays, explainStatus,
} = useStudyPlan()

function openSection(section: Parameters<typeof sectionNavigationLocation>[1]) {
  if (!courseId.value) return
  void router.push(sectionNavigationLocation(courseId.value, section))
}

async function refresh() {
  await Promise.allSettled([loadStatus(), loadEvidence()])
}

onMounted(async () => {
  await loadCourses()
  if (courseId.value) await Promise.allSettled([loadStatus(), loadEvidence()])
})
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container study-page">
      <header class="page-head">
        <div>
          <h1 class="page-title">课程学情</h1>
          <p class="page-sub">
            这一页只回答“我现在处于什么状态、哪里会、哪里不会、证据够不够”。
            开始、继续、复习和本周安排在学习路线页。
          </p>
        </div>
        <div class="page-actions">
          <label v-if="courses.length" class="course-select">
            <span>课程</span>
            <select v-model="courseId" @change="loadStatus">
              <option v-for="course in courses" :key="course.course_id" :value="course.course_id">
                {{ course.course_name }}
              </option>
            </select>
          </label>
          <span v-if="capturedAt" class="captured mono">采集于 {{ formatCapturedAt(capturedAt) }}</span>
          <button class="aly-btn-ghost" :disabled="loading" @click="refresh">
            {{ loading ? '刷新中…' : '刷新学情' }}
          </button>
          <button class="aly-btn" @click="router.push('/student/route')">查看学习路线</button>
        </div>
      </header>

      <section v-if="!courses.length" class="aly-panel empty-state">
        <p>当前没有已就绪的课程目录。请先在知识库准备课程图谱与审核资源。</p>
        <router-link class="aly-btn-ghost" to="/student/library">去知识库</router-link>
      </section>

      <template v-else>
        <LearningSpineCard :course-id="courseId" />
        <SrlReflectionCard :course-id="courseId" />
        <CourseStatusPanel
          :status="status"
          :loading="loading"
          :error="statusError"
          :window-days="windowDays"
          :explanation="explanation"
          :explaining="explaining"
          :explain-error="explainError"
          @retry="loadStatus"
          @route="router.push('/student/route')"
          @window="setWindowDays"
          @open="openSection"
          @explain="explainStatus"
        />
        <EvidenceSnapshotPanel
          :snapshot="evidence"
          :loading="evidenceLoading"
          :error="evidenceError"
          @retry="loadEvidence"
        />
        <WeaknessProfilePanel :course-id="courseId" />
        <StrategyAttributionPanel :course-id="courseId" />
        <ContractRoutePanel :course-id="courseId" />
        <LearningMemoryPanel :course-id="courseId" />
        <section class="aly-panel study-next">
          <div>
            <h3>学情看完之后</h3>
            <p>路线页会根据这份学情生成可确认的章节/小节安排；计划只导航，不绑定任务。</p>
          </div>
          <button class="aly-btn" @click="router.push('/student/route')">去学习路线</button>
        </section>
      </template>
    </div>
  </div>
</template>

<style scoped lang="scss">
.study-page { display: flex; flex-direction: column; gap: 18px; }
.page-head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; flex-wrap: wrap; }
.page-title { margin: 0; font-size: 22px; font-weight: 800; color: var(--text-primary); }
.page-sub { margin: 6px 0 0; font-size: 12px; line-height: 1.7; color: var(--text-tertiary); max-width: 760px; }
.page-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.course-select { display: inline-flex; align-items: center; gap: 6px; font-size: 11px; color: var(--text-secondary); }
.course-select select { border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 5px 8px; background: var(--bg-content); color: var(--text-primary); font: inherit; }
.captured { font-size: 10px; color: var(--text-tertiary); }
.empty-state { display: flex; flex-direction: column; align-items: center; gap: 10px; padding: 40px 20px; color: var(--text-secondary); }
.study-next { display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
.study-next h3 { margin: 0 0 4px; font-size: 13px; color: var(--text-primary); }
.study-next p { margin: 0; font-size: 11px; line-height: 1.7; color: var(--text-tertiary); }
</style>
