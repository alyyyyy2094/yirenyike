<script setup lang="ts">
import { onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import StudyPlanPanel from '@/features/study-plan/StudyPlanPanel.vue'
import CourseStatusPanel from '@/features/study-plan/CourseStatusPanel.vue'
import { useStudyPlan } from '@/features/study-plan/useStudyPlan'
import { formatCapturedAt, planProgressText } from '@/features/study-plan/model'

const {
  courses, courseId, status, visiblePlan, activePlan, capturedAt, loading, statusError,
  planError, generating, confirming, loadCourses, loadStatus, loadPlan, loadAll,
  generateDraft, confirmPlan, archiveDraft, openPlanStep, openSection,
} = useStudyPlan()

async function refresh() {
  await loadAll()
}

async function generate(payload: { goal: string; weeklyMinutes: number; deadline: string | null }) {
  const result = await generateDraft(payload.goal, payload.weeklyMinutes, payload.deadline)
  if (result) ElMessage.success('已生成学习路线草案，请核对后确认。')
}

async function confirm() {
  const result = await confirmPlan()
  if (result) ElMessage.success('学习路线已确认；可以从任一步进入对话工作台。')
}

async function archive() {
  const result = await archiveDraft()
  if (result) ElMessage.success('草案已归档，当前学习路线不受影响。')
}

function openStep(stepId: number) {
  if (visiblePlan.value) openPlanStep(visiblePlan.value, stepId)
}

onMounted(async () => {
  await loadCourses()
  if (!courseId.value) return
  await loadAll()
})
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container study-page">
      <header class="page-head">
        <div>
          <h1 class="page-title">课程学情</h1>
          <p class="page-sub">
            先看整门课的证据，再确认一条学习路线；计划只做导航，学习仍从对话工作台开始。
          </p>
        </div>
        <div class="page-actions">
          <label v-if="courses.length" class="course-select">
            <span>课程</span>
            <select v-model="courseId" @change="loadAll">
              <option v-for="course in courses" :key="course.course_id" :value="course.course_id">
                {{ course.course_name }}
              </option>
            </select>
          </label>
          <span v-if="capturedAt" class="captured mono">采集于 {{ formatCapturedAt(capturedAt) }}</span>
          <button class="aly-btn-ghost" :disabled="loading" @click="refresh">
            {{ loading ? '刷新中…' : '刷新学情' }}
          </button>
          <router-link class="aly-btn-ghost" to="/student/plan">进入对话工作台</router-link>
        </div>
      </header>

      <section v-if="!courses.length" class="aly-panel empty-state">
        <p>当前没有已就绪的课程目录。请先在知识库准备课程图谱与审核资源。</p>
        <router-link class="aly-btn-ghost" to="/student/library">去知识库</router-link>
      </section>

      <div v-else class="study-grid">
        <CourseStatusPanel
          :status="status"
          :loading="loading"
          :error="statusError"
          @section="openSection"
          @retry="loadStatus"
        />
        <div class="plan-column">
          <StudyPlanPanel
            :status="status"
            :plan="visiblePlan"
            :loading="loading"
            :generating="generating"
            :confirming="confirming"
            :error="planError"
            @generate="generate"
            @confirm="confirm"
            @archive="archive"
            @step="openStep($event.id)"
            @retry="loadPlan"
          />
          <section class="aly-panel plan-tip">
            <h3>路线怎么用</h3>
            <ul>
              <li>章级入口先展示该章可选小节；节级入口直接定位到具体小节和建议动作。</li>
              <li>已有匹配任务时进入「继续学习」；没有匹配任务时展示目标确认入口，不自动建任务。</li>
              <li>独立验证通过后，路线和首页会按同一批学习证据更新；BFS 通过不会把第 6 章整章标为完成。</li>
              <li>旧版「已有计划」仍可查看；旧计划项不参与新路线的启动、判分或完成校验。</li>
            </ul>
            <p v-if="activePlan" class="tip-progress">{{ planProgressText(activePlan) }}</p>
          </section>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped lang="scss">
.study-page { display: flex; flex-direction: column; gap: 18px; }
.page-head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; flex-wrap: wrap; }
.page-title { margin: 0; font-size: 22px; font-weight: 800; color: var(--text-primary); }
.page-sub { margin: 6px 0 0; font-size: 12px; line-height: 1.7; color: var(--text-tertiary); max-width: 720px; }
.page-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.course-select { display: inline-flex; align-items: center; gap: 6px; font-size: 11px; color: var(--text-secondary); }
.course-select select { border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 5px 8px; background: var(--bg-content); color: var(--text-primary); font: inherit; }
.captured { font-size: 10px; color: var(--text-tertiary); }
.study-grid { display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr); gap: 16px; align-items: start; }
.plan-column { display: flex; flex-direction: column; gap: 16px; }
.empty-state { display: flex; flex-direction: column; align-items: center; gap: 10px; padding: 40px 20px; color: var(--text-secondary); }
.plan-tip h3 { margin: 0 0 8px; font-size: 13px; color: var(--text-primary); }
.plan-tip ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; }
.plan-tip li { font-size: 11px; line-height: 1.7; color: var(--text-secondary); }
.tip-progress { margin: 10px 0 0; font-size: 11px; color: var(--color-primary); font-weight: 700; }
@media (max-width: 980px) {
  .study-grid { grid-template-columns: 1fr; }
}
</style>
