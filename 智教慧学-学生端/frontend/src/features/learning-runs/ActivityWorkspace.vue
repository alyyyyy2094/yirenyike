<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import chickOriginal from '@/assets/ip/chick-original.jpg'
import { BookOpen, CheckCircle2, MessageCircle, RotateCcw, Stethoscope } from 'lucide-vue-next'
import { displayActivityTitle } from './displayTitle'
import LearningMarkdown from './LearningMarkdown.vue'
import LearningDecisionHistory from './LearningDecisionHistory.vue'
import ReadingPane from './ReadingPane.vue'
import LearningStudyPointCard from './LearningStudyPointCard.vue'
import PracticePane from './PracticePane.vue'
import VerificationPane from './VerificationPane.vue'
import BfsActivitySupport from './BfsActivitySupport.vue'
import LearningTree from './LearningTree.vue'
import TutoringDiagnosticCheck from './TutoringDiagnosticCheck.vue'
import WorkspaceActivityHistory from './WorkspaceActivityHistory.vue'
import { useLearningWorkspaceContext } from './workspaceContext'

const ws = useLearningWorkspaceContext()
const props = defineProps<{ conversation?: boolean }>()
const {
  currentRun, currentActivity, view, busy, resultLoading, pendingEffects,
  lastResult, resultActivity, diagnosisFocusText, modeLabels, checkCount,
  effectLabels, disabled, tasks, readingActionLabel,
  openTutoring, openDiagnosis, openCurrentSectionDiagnosis, tutoringOpen, closeTutoringDrawer,
  returnToSource, returnRunLabel, returning, sourceConfirm,
  canOpenRunDiagnosis, boundGoal, showRoute, overview,
} = ws

const resultElement = ref<HTMLElement | null>(null)
const completionElement = ref<HTMLElement | null>(null)
const isBfsTask = computed(() => {
  const plan = currentRun.value?.confirmed_goal?.plan
  return plan?.method === 'bfs' && plan.scope.kind === 'section' && /^6\.3\s/.test(plan.scope.section_name ?? '')
})
const showBfsReview = computed(() => !props.conversation && isBfsTask.value && currentRun.value?.status === 'active'
  && resultActivity.value?.mode === 'practice' && lastResult.value?.receipt.correct === false
  && lastResult.value.receipt.status === 'synced' && currentActivity.value?.status === 'pending'
  && currentActivity.value.position === resultActivity.value.position + 1)
const wrongPath = ref('')
const focusedPath = computed(() => {
  const paths = lastResult.value?.diagnosis?.path_feedback
  return paths?.find(item => item.label === wrongPath.value) ?? paths?.[0]
})
const reviewRequested = ref(false)
const openResult = ref<string>()
const showInlineQuiz = computed(() => props.conversation
  && currentRun.value?.status === 'active' && lastResult.value?.receipt.status === 'synced'
  && lastResult.value.receipt.correct === false && resultActivity.value?.diagnostic_check === 'bfs')
const previousBfsQuiz = computed(() => {
  if (!props.conversation || !isBfsTask.value || lastResult.value || view.value || tutoringOpen.value
    || currentRun.value?.status !== 'active') return null
  const previous = currentRun.value.activities.find(item => item.position === (currentActivity.value?.position ?? 0) - 1)
  return previous?.diagnostic_check === 'bfs' ? previous.attempt : null
})
async function continueActivity() {
  closeTutoringDrawer()
  const result = await tasks.enter()
  if (result && props.conversation) {
    await nextTick()
    document.getElementById('conversation-current-activity')?.focus()
  }
}
const lastWrong = computed(() => {
  const wrong = currentRun.value?.activities.filter(item => item.attempt?.correct === false) ?? []
  return wrong[wrong.length - 1]?.attempt
})
async function readResult(attemptId: string) {
  reviewRequested.value = true
  openResult.value = attemptId
  try { await tasks.readResult(attemptId) } finally { reviewRequested.value = false }
}
watch(() => ws.lastResult.value, async value => {
  if (!value) return
  wrongPath.value = ''
  const focusCompletion = !reviewRequested.value && currentRun.value?.status === 'completed'
  await nextTick()
  const target = focusCompletion ? completionElement.value : resultElement.value
  target?.focus({ preventScroll: true })
  target?.scrollIntoView({ block: 'start' })
})

const activityStatus: Record<string, string> = { completed: '已完成', replaced: '已换题', in_progress: '当前活动', pending: '待完成' }
</script>

<template>
  <div class="activity-workspace">
    <section v-if="currentRun?.source" class="ws-card run-source-card" aria-label="任务学习来源">
      <p v-if="currentRun.source.kind === 'skill_tree'">原目标：{{ currentRun.source.target_name }} · 当前站：{{ currentRun.source.node_name }}。{{ currentRun.source.message }}</p>
      <p v-else-if="currentRun.source.kind === 'review_item'">来源复习项：{{ currentRun.source.node_name }}。{{ currentRun.source.message }}</p>
      <p v-else-if="currentRun.source.kind === 'plan_item'">来源计划项：{{ currentRun.source.node_name }}。{{ currentRun.source.message }}</p>
      <p v-else>来源卡点：{{ currentRun.source.node_name }}。{{ currentRun.source.message }}</p>
      <div class="ws-actions">
        <button :disabled="returning" @click="returnToSource"><RotateCcw :size="13" />{{ returning ? '正在核对原目标…' : returnRunLabel }}</button>
      </div>
      <p v-if="currentRun.source.kind === 'skill_tree' && currentRun.status === 'completed'" class="ws-muted">本次当前站验证通过；整条路径是否达标，以返回后的最新掌握度为准。</p>
      <p v-if="['review_item', 'plan_item'].includes(currentRun.source.kind) && currentRun.status === 'completed'" class="ws-muted">本次验证通过；复习进度与计划核销仍以对应页面为准。</p>
      <template v-if="currentRun.source.kind === 'stuck_point' && currentRun.source.can_resolve">
        <p>本次验证通过。请根据自己的理解，确认原来的困惑是否已经解决。</p>
        <label class="ws-confirm-check"><input v-model="sourceConfirm" type="checkbox" :disabled="disabled" />我确认原卡点已解决</label>
        <button :disabled="disabled || !sourceConfirm" @click="tasks.resolveSource">标记原卡点已解决</button>
      </template>
    </section>

    <section v-if="currentRun?.status === 'awaiting_confirmation' && currentRun.proposal" class="ws-card">
      <div class="ws-card-head">
        <h2>本次安排</h2>
        <span class="ws-badge accent">待确认</span>
      </div>
      <p>{{ currentRun.proposal.goal_summary }}</p>
      <ol class="activity-list">
        <li v-for="(activity, index) in currentRun.proposal.activities" :key="index"><span>{{ modeLabels[activity.mode] }}</span>{{ displayActivityTitle(activity.title) }}</li>
      </ol>
      <button class="ws-btn primary" :disabled="disabled" @click="tasks.control('confirm')"><CheckCircle2 :size="14" />确认并开始</button>
    </section>

    <section v-if="currentRun?.status === 'planning'" class="ws-card">
      <h2>正在生成安排</h2>
      <p>任务已保存，稍后刷新可读取结果。</p>
      <div class="ws-actions">
        <button :disabled="busy" @click="tasks.readCurrent">读取最新结果</button>
        <button v-if="(currentRun.agent_budget?.roles.planning ?? (4 - currentRun.planning_requests)) > 0" :disabled="disabled" @click="tasks.control('replan')">超时后重新规划</button>
      </div>
    </section>

    <section v-if="currentRun?.gaps.length" class="ws-card">
      <h2>需要处理</h2>
      <p v-for="gap in currentRun.gaps" :key="gap">{{ gap }}</p>
      <button v-if="!currentRun.activities.length && (currentRun.agent_budget?.roles.planning ?? (4 - currentRun.planning_requests)) > 0" :disabled="disabled" @click="tasks.control('replan')">重新规划</button>
    </section>

    <section v-if="pendingEffects.length" class="ws-card">
      <h2>答案已保存，部分结果待同步</h2>
      <p>恢复只补齐缺失的学习记录与进度。</p>
      <button v-for="activity in pendingEffects" :key="activity.id" :disabled="disabled" @click="tasks.recover(activity.attempt!.id)">恢复「{{ displayActivityTitle(activity.title) }}」结果</button>
    </section>

    <section v-if="currentRun && ['completed', 'ended'].includes(currentRun.status)" ref="completionElement" tabindex="-1" class="ws-card completion-card">
      <div>
        <p class="ws-eyebrow">{{ currentRun.status === 'completed' ? '本次完成' : '已结束' }}</p>
        <h2>{{ currentRun.status === 'completed' ? (currentRun.completion_policy.completion_mode === 'learned' ? '本次学习完成' : '本次范围独立验证通过') : '本次任务已结束' }}</h2>
        <p v-if="currentRun.status === 'ended'">已保留这次的学习和作答记录；未完成的活动不会计为完成。</p>
        <p v-else-if="currentRun.completion_policy.completion_mode === 'learned'">已完成安排的阅读或练习，本次不计独立验证通过。</p>
        <template v-else>
          <p>{{ currentRun.confirmed_goal?.plan?.evidence || currentRun.goal }}</p>
          <p>独立验证：{{ currentRun.independent_passed }} / {{ checkCount(currentRun) }}</p>
          <p class="ws-muted">这是本次的作答结果。过一段时间再做一次，检查是否还记得方法。</p>
        </template>
        <div class="ws-actions">
          <button v-if="currentRun.status === 'completed' && lastWrong" class="ws-btn primary" :disabled="busy || resultLoading" @click="readResult(lastWrong.id)">回看易错题</button>
          <router-link v-if="currentRun.status === 'completed'" class="ws-btn" :class="{ primary: !lastWrong }" to="/student/review">查看复习</router-link>
          <button v-if="boundGoal" class="ws-btn" @click="showRoute">查看学习路线</button>
          <button class="ws-btn" @click="overview">开始新目标</button>
        </div>
      </div>
      <img v-if="currentRun.status === 'completed'" class="completion-chick" :src="chickOriginal" alt="" />
    </section>

    <section v-if="lastResult" ref="resultElement" tabindex="-1" class="ws-card result-card" aria-live="polite">
      <div class="ws-card-head">
        <h2>{{ lastResult.receipt.correct ? '本次作答正确' : '本次作答还需练习' }}</h2>
        <span class="ws-badge" :class="lastResult.receipt.correct ? 'green' : 'orange'">{{ lastResult.receipt.correct ? '正确' : '待练习' }}</span>
      </div>
      <p v-if="resultActivity" class="ws-muted">对应活动：{{ displayActivityTitle(resultActivity.title) }}</p>
      <p v-if="lastResult.receipt.assisted">本题使用过帮助，保留练习结果，独立验证需要另换新题。</p>
      <p v-if="lastResult.diagnosis?.checkpoint_deviation" class="ws-note">
        首个有偏差的检查值是 <strong>{{ lastResult.diagnosis.checkpoint_deviation.label }}</strong>。
        你填的是 {{ lastResult.diagnosis.checkpoint_deviation.chosen }}，应为 {{ lastResult.diagnosis.checkpoint_deviation.expected }}。
      </p>
      <details v-if="lastResult.diagnosis?.study_point" :key="lastResult.receipt.id" class="conversation-result-details">
        <summary>回看教材 · {{ lastResult.diagnosis.study_point.title }}</summary>
        <LearningStudyPointCard :point="lastResult.diagnosis.study_point" />
      </details>
      <component :is="conversation ? 'details' : 'div'" class="conversation-result-details"
        v-bind="conversation && openResult === lastResult.receipt.id ? { open: true } : {}">
        <summary v-if="conversation">查看本题解析</summary>
        <LearningMarkdown :content="lastResult.explanation" />
        <div v-if="lastResult.diagnosis" class="diagnosis-block">
        <h3>规则诊断</h3>
        <p v-if="lastResult.diagnosis.question">{{ lastResult.diagnosis.question }}</p>
        <p v-if="lastResult.diagnosis.focus !== 'correct'">你的答案：{{ lastResult.diagnosis.student_answer_text || lastResult.diagnosis.student_answer || '—' }}；正确答案：{{ lastResult.diagnosis.correct_answer_text || lastResult.diagnosis.correct_answer || '—' }}</p>
        <LearningTree v-if="lastResult.diagnosis.diagram && focusedPath"
          :diagram="lastResult.diagnosis.diagram"
          :paths="[focusedPath.expected]" :chosen="focusedPath.chosen"
          label="题目原图：高亮正确路径，虚线标出你的不同路径" />
        <p v-if="focusedPath" class="ws-muted">粉色是正确路径，虚线是你的不同路径。走到叶子就停止。</p>
        <div v-if="lastResult.diagnosis.path_feedback?.length" class="ws-actions">
          <button v-for="item in lastResult.diagnosis.path_feedback" :key="item.label" :aria-pressed="focusedPath?.label === item.label" @click="wrongPath = item.label">
            {{ item.label }}：{{ item.chosen }} → {{ item.expected }}
          </button>
        </div>
        <p v-if="lastResult.diagnosis.focus !== 'correct'">{{ lastResult.canRetryPractice ? '可以先用另一道练习题试试，再开始独立验证。' : resultActivity?.mode === 'practice' ? '对照解析，核对本题哪里出错，再继续当前安排。' : diagnosisFocusText }}</p>
        <p>方法：{{ lastResult.diagnosis.method || '见上方解析' }}</p>
        </div>
      </component>
      <p v-if="lastResult.receipt.status === 'synced'" class="ws-muted">已保存</p>
      <details v-else class="effects">
        <summary>已保存答案，部分进度待同步</summary>
        <span v-for="(state, effect) in lastResult.receipt.effects" :key="effect">{{ effectLabels[effect] ?? effect }}：{{ state === 'success' ? '已同步' : '待同步' }}</span>
      </details>
      <BfsActivitySupport v-if="showBfsReview" :key="lastResult.receipt.id" review />
      <TutoringDiagnosticCheck v-if="showInlineQuiz" :key="lastResult.receipt.id" :attempt-id="lastResult.receipt.id"
        inline @finish="continueActivity" />
      <div class="ws-actions">
        <button v-if="lastResult.canRetryPractice && currentRun?.status === 'active' && !showInlineQuiz" class="ws-btn primary" :disabled="disabled" @click="tasks.retryPractice(lastResult.receipt.id)">再练一题</button>
        <button v-if="currentRun?.status === 'active' && currentActivity && !pendingEffects.length" class="ws-btn" :class="{ primary: !lastResult.canRetryPractice && !showInlineQuiz }" :disabled="disabled" @click="continueActivity">
          {{ currentActivity.mode === 'independent_check' ? (showInlineQuiz ? '直接去验证' : conversation ? '继续独立验证' : lastResult.canRetryPractice ? '直接去验证' : '进入下一题验证') : currentActivity.mode === 'practice' ? '进入下一题练习' : '进入下一活动' }}
        </button>
        <button v-if="!resultActivity?.diagnostic_check && lastResult.receipt.correct === false && resultActivity?.answer_format !== 'fields'" :disabled="disabled" @click="openDiagnosis(lastResult.receipt.id)">查看作答诊断</button>
        <button v-if="lastResult.receipt.status === 'synced' && resultActivity && resultActivity.answer_format !== 'fields'"
          @click="openTutoring(resultActivity.id)"><MessageCircle :size="14" />{{ conversation ? '问 AI' : resultActivity.diagnostic_check ? '问 AI 找卡点' : '问 AI 讲解这次作答' }}</button>
      </div>
    </section>

    <section v-if="currentRun?.status === 'active' && currentActivity && !pendingEffects.length && !lastResult"
      id="conversation-current-activity" tabindex="-1" class="ws-card focus-card">
      <div class="ws-card-head">
        <div>
          <p class="ws-eyebrow"><BookOpen :size="13" /> {{ modeLabels[currentActivity.mode] }}</p>
          <h2>{{ displayActivityTitle(currentActivity.title) }}</h2>
        </div>
        <span class="ws-badge">{{ activityStatus[currentActivity.status] ?? currentActivity.status }}</span>
      </div>
      <details v-if="previousBfsQuiz" class="conversation-result-details">
        <summary>继续上一题的小测和补练</summary>
        <TutoringDiagnosticCheck :key="previousBfsQuiz.id" :attempt-id="previousBfsQuiz.id" inline @finish="continueActivity" />
      </details>
      <template v-if="view && view.activityId === currentActivity.id">
        <ReadingPane v-if="view.content.body" :key="view.activityId" :body="view.content.body"
          :example="view.content.worked_example" :guide="view.content.public_guide" :study-points="view.content.study_points"
          :label="readingActionLabel" :disabled="disabled" @acknowledge="tasks.acknowledgeAndEnter">
          <BfsActivitySupport v-if="isBfsTask && currentActivity.mode === 'learn'" />
        </ReadingPane>
        <VerificationPane v-else-if="currentActivity.mode === 'independent_check'" :activity="currentActivity" :content="view.content" :disabled="disabled" :conversation="conversation" />
        <PracticePane v-else :activity="currentActivity" :content="view.content" :disabled="disabled" :conversation="conversation" />
      </template>
      <button v-else class="ws-btn primary" :disabled="disabled" @click="tasks.enter">
        {{ currentActivity.status === 'in_progress' ? '继续当前活动' : '进入活动' }}
      </button>
      <div class="focus-actions">
        <button v-if="!conversation" @click="openTutoring(currentActivity.id)"><MessageCircle :size="14" />问 AI / 查看辅导</button>
        <button v-if="currentActivity.attempt?.answer_saved" @click="openDiagnosis(currentActivity.attempt.id)"><Stethoscope :size="14" />查看诊断</button>
        <button v-if="canOpenRunDiagnosis && !conversation" @click="openCurrentSectionDiagnosis"><Stethoscope :size="14" />{{ currentRun.section_uid ? '诊断本节' : '查看上次作答诊断' }}</button>
      </div>
    </section>

    <WorkspaceActivityHistory v-if="!conversation" @result="readResult" />

    <details v-if="currentRun && (currentRun.explanation || currentRun.agent_budget || currentRun.tutoring_budget || currentRun.decisions?.length || currentRun.scope.startsWith('node:'))" class="ws-card task-info">
      <summary>任务信息</summary>
      <template v-if="currentRun.explanation">
        <h3>规划依据与安排</h3>
        <p v-for="line in currentRun.explanation.analysis" :key="line">{{ line }}</p>
        <p>{{ currentRun.explanation.arrangement }}</p>
        <p>{{ currentRun.explanation.completion }}</p>
        <small class="ws-muted">{{ currentRun.explanation.basis_status }}</small>
      </template>
      <LearningDecisionHistory :run="currentRun" :disabled="disabled" @adjust="tasks.adjust" />
      <p v-if="currentRun.tutoring_budget" class="ws-muted">AI 辅导剩余 {{ currentRun.tutoring_budget.remaining }} 次。</p>
    </details>
  </div>
</template>
