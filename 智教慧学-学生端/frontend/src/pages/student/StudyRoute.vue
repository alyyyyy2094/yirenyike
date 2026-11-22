<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import StudyPlanPanel from '@/features/study-plan/StudyPlanPanel.vue'
import RouteRevisionPanel from '@/features/study-plan/RouteRevisionPanel.vue'
import { useStudyPlan } from '@/features/study-plan/useStudyPlan'
import {
  evidenceCoverageText, formatCapturedAt, formatPercent, formatPoints,
  masteryScore, planProgressText, verificationCoverageText,
} from '@/features/study-plan/model'

const {
  router, courses, courseId, status, visiblePlan, activePlan, history, capturedAt,
  loading, planError, generating, confirming, loadCourses, loadAll, loadPlan,
  proposal, proposalLoading, proposalError, loadProposal,
  generateDraft, confirmPlan, archiveDraft, endPlan: endCurrentPlan, openPlanStep,
} = useStudyPlan()
const ending = ref(false)

async function endPlan() {
  if (!activePlan.value || ending.value) return
  try {
    await ElMessageBox.confirm(
      '结束后当前路线会保留在版本历史中，首页不再把它作为当前路线。确定结束吗？',
      '结束当前路线',
      { confirmButtonText: '结束路线', cancelButtonText: '保留', type: 'warning' },
    )
  } catch {
    return
  }
  ending.value = true
  try {
    const result = await endCurrentPlan(activePlan.value)
    if (result) ElMessage.success('当前路线已结束，可在版本历史中查看。')
  } finally {
    ending.value = false
  }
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

async function regenerateFromProposal() {
  const plan = activePlan.value
  if (!plan || generating.value) return
  const result = await generateDraft(plan.goal_text || '按当前证据复习薄弱小节',
    plan.weekly_minutes, plan.deadline)
  if (result) ElMessage.success('已按当前证据生成新草案，请核对后确认。')
}

function openStep(stepId: number) {
  if (visiblePlan.value) openPlanStep(visiblePlan.value, stepId)
}

onMounted(async () => {
  await loadCourses()
  if (courseId.value) await loadAll()
})
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container route-page">
      <header class="page-head">
        <div>
          <h1 class="page-title">学习路线</h1>
          <p class="page-sub">
            路线只负责“先学什么、每周怎么排”；阅读、练习、独立验证和掌握度仍由对话工作台与现有学习账本决定。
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
          <span v-if="capturedAt" class="captured mono">学情采集于 {{ formatCapturedAt(capturedAt) }}</span>
          <router-link class="aly-btn-ghost" to="/student/study">看完整学情</router-link>
          <button class="aly-btn-ghost" :disabled="loading" @click="loadAll">
            {{ loading ? '刷新中…' : '刷新' }}
          </button>
        </div>
      </header>

      <section v-if="status" class="aly-panel evidence-strip" aria-label="学情依据">
        <div class="strip-main">
          <p class="strip-eyebrow mono">学情依据</p>
          <p class="strip-conclusion">{{ status.conclusions?.[0] || status.message }}</p>
        </div>
        <div class="strip-metrics">
          <span>{{ evidenceCoverageText(status.learner) }}</span>
          <span>{{ verificationCoverageText(status.learner) }}</span>
          <span>掌握度 {{ masteryScore(status.learner.average_mastery) }}</span>
          <span>近期正确率 {{ formatPercent(status.learner.recent_accuracy) }}</span>
          <span>趋势 {{ formatPoints(status.learner.accuracy_delta) }}</span>
          <span v-if="activePlan">{{ planProgressText(activePlan) }}</span>
        </div>
      </section>

      <section v-if="!courses.length" class="aly-panel empty-state">
        <p>当前没有已就绪的课程目录。请先在知识库准备课程图谱与审核资源。</p>
        <router-link class="aly-btn-ghost" to="/student/library">去知识库</router-link>
      </section>

      <div v-else class="route-grid">
        <StudyPlanPanel
          :status="status"
          :plan="visiblePlan"
          :history="history"
          :loading="loading"
          :generating="generating"
          :confirming="confirming"
          :ending="ending"
          :error="planError"
          @generate="generate"
          @confirm="confirm"
          @archive="archive"
          @end="endPlan"
          @step="openStep($event.id)"
          @retry="loadPlan"
        />
        <RouteRevisionPanel
          :proposal="proposal"
          :loading="proposalLoading"
          :error="proposalError"
          :can-regenerate="Boolean(activePlan)"
          @retry="loadProposal"
          @regenerate="regenerateFromProposal"
        />
        <section class="aly-panel route-tip">
          <h3>路线怎么用</h3>
          <ul>
            <li>章级入口先展示该章可选小节；节级入口直接定位到具体小节和建议动作。</li>
            <li>已有匹配任务时进入「继续学习」；没有匹配任务时展示目标确认入口，不自动建任务。</li>
            <li>独立验证通过后，学情页和路线页按同一批学习证据更新；BFS 通过不会把第 6 章整章标为完成。</li>
            <li>旧版 AI 规划入口与数据已删除；新路线只按当前学情导航，不绑定任务。</li>
          </ul>
          <p class="tip-note">如果觉得当前路线不合适当前状态，先回学情页确认证据，再重新生成草案。</p>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped lang="scss">
.route-page { display: flex; flex-direction: column; gap: 18px; }
.page-head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; flex-wrap: wrap; }
.page-title { margin: 0; font-size: 22px; font-weight: 800; color: var(--text-primary); }
.page-sub { margin: 6px 0 0; font-size: 12px; line-height: 1.7; color: var(--text-tertiary); max-width: 760px; }
.page-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.course-select { display: inline-flex; align-items: center; gap: 6px; font-size: 11px; color: var(--text-secondary); }
.course-select select { border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 5px 8px; background: var(--bg-content); color: var(--text-primary); font: inherit; }
.captured { font-size: 10px; color: var(--text-tertiary); }
.evidence-strip { display: flex; justify-content: space-between; gap: 14px; flex-wrap: wrap; align-items: center; }
.strip-main { min-width: 260px; flex: 1; }
.strip-eyebrow { margin: 0 0 4px; font-size: 10px; color: var(--text-tertiary); letter-spacing: .04em; }
.strip-conclusion { margin: 0; font-size: 12px; line-height: 1.7; color: var(--text-secondary); }
.strip-metrics { display: flex; gap: 10px; flex-wrap: wrap; font-size: 10px; color: var(--text-tertiary); }
.strip-metrics span { padding: 3px 8px; border-radius: 999px; background: var(--bg-content); border: 1px solid var(--bg-divider); }
.route-grid { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr); gap: 16px; align-items: start; }
.empty-state { display: flex; flex-direction: column; align-items: center; gap: 10px; padding: 40px 20px; color: var(--text-secondary); }
.route-tip h3 { margin: 0 0 8px; font-size: 13px; color: var(--text-primary); }
.route-tip ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; }
.route-tip li { font-size: 11px; line-height: 1.7; color: var(--text-secondary); }
.tip-note { margin: 10px 0 0; font-size: 11px; line-height: 1.7; color: var(--text-tertiary); }
@media (max-width: 980px) {
  .route-grid { grid-template-columns: 1fr; }
}
</style>
