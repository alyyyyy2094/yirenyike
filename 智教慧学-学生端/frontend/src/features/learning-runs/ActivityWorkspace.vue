<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import chickOriginal from '@/assets/ip/chick-original.jpg'
import { BookOpen, CheckCircle2, MessageCircle, RotateCcw, Stethoscope } from 'lucide-vue-next'
import LearningMarkdown from './LearningMarkdown.vue'
import LearningDecisionHistory from './LearningDecisionHistory.vue'
import ReadingPane from './ReadingPane.vue'
import PracticePane from './PracticePane.vue'
import VerificationPane from './VerificationPane.vue'
import { useLearningWorkspaceContext } from './workspaceContext'

const ws = useLearningWorkspaceContext()
const {
  currentRun, currentActivity, view, busy, reading, resultLoading, pendingEffects,
  lastResult, resultActivity, diagnosisFocusText, modeLabels, statusLabel, checkCount,
  effectLabels, disabled, tasks, end, endConfirm, readingActionLabel,
  openTutoring, openDiagnosis, diagnosesFor, diagnosisLabels,
  returnToSource, returnRunLabel, returning, sourceConfirm,
} = ws

const resultElement = ref<HTMLElement | null>(null)
watch(() => ws.lastResult.value, async value => {
  if (!value) return
  await nextTick()
  resultElement.value?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
})

const activityStatus: Record<string, string> = { completed: '已完成', replaced: '已换题', in_progress: '当前活动', pending: '待完成' }
function tutoringCount(activityId: string) {
  return (currentRun.value?.tutorings ?? []).filter(item => item.activity_id === activityId).length
}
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
        <li v-for="(activity, index) in currentRun.proposal.activities" :key="index"><span>{{ modeLabels[activity.mode] }}</span>{{ activity.title }}</li>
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
      <button v-for="activity in pendingEffects" :key="activity.id" :disabled="disabled" @click="tasks.recover(activity.attempt!.id)">恢复「{{ activity.title }}」结果</button>
    </section>

    <section v-if="lastResult" ref="resultElement" class="ws-card result-card" aria-live="polite">
      <div class="ws-card-head">
        <h2>{{ lastResult.receipt.correct ? '本次作答正确' : '本次作答还需练习' }}</h2>
        <span class="ws-badge" :class="lastResult.receipt.correct ? 'green' : 'orange'">{{ lastResult.receipt.correct ? '正确' : '待练习' }}</span>
      </div>
      <p v-if="resultActivity" class="ws-muted">对应活动：{{ resultActivity.title }}</p>
      <p v-if="lastResult.receipt.assisted">本题使用过帮助，保留练习结果，独立验证需要另换新题。</p>
      <LearningMarkdown :content="lastResult.explanation" />
      <div v-if="lastResult.diagnosis" class="diagnosis-block">
        <h3>规则诊断</h3>
        <p>{{ diagnosisFocusText }}</p>
        <p v-if="lastResult.diagnosis.focus !== 'correct'">你的答案：{{ lastResult.diagnosis.student_answer || '—' }}；正确答案：{{ lastResult.diagnosis.correct_answer || '—' }}</p>
        <p>方法：{{ lastResult.diagnosis.method || '见上方解析' }}</p>
      </div>
      <div class="effects">
        <span v-for="(state, effect) in lastResult.receipt.effects" :key="effect">{{ effectLabels[effect] ?? effect }}：{{ state === 'success' ? '已同步' : '待同步' }}</span>
      </div>
    </section>

    <section v-if="currentRun?.status === 'active' && currentActivity && !pendingEffects.length" class="ws-card focus-card">
      <div class="ws-card-head">
        <div>
          <p class="ws-eyebrow"><BookOpen :size="13" /> {{ modeLabels[currentActivity.mode] }}</p>
          <h2>{{ currentActivity.title }}</h2>
        </div>
        <span class="ws-badge">{{ activityStatus[currentActivity.status] ?? currentActivity.status }}</span>
      </div>
      <template v-if="view && view.activityId === currentActivity.id">
        <ReadingPane v-if="view.content.body" :body="view.content.body" :label="readingActionLabel" :disabled="disabled" @acknowledge="tasks.acknowledge" />
        <VerificationPane v-else-if="currentActivity.mode === 'independent_check'" :activity="currentActivity" :content="view.content" :disabled="disabled" />
        <PracticePane v-else :activity="currentActivity" :content="view.content" :disabled="disabled" />
      </template>
      <button v-else class="ws-btn primary" :disabled="disabled" @click="tasks.enter">
        {{ currentActivity.status === 'in_progress' ? '继续当前活动' : '进入活动' }}
      </button>
      <div class="focus-actions">
        <button @click="openTutoring(currentActivity.id)"><MessageCircle :size="14" />问 AI / 查看辅导</button>
        <button v-if="currentActivity.attempt?.answer_saved" @click="openDiagnosis(currentActivity.attempt.id)"><Stethoscope :size="14" />查看诊断</button>
      </div>
    </section>

    <section v-if="currentRun && ['completed', 'ended'].includes(currentRun.status)" class="ws-card completion-card">
      <div>
        <p class="ws-eyebrow">{{ currentRun.status === 'completed' ? '本次完成' : '已结束' }}</p>
        <h2>{{ currentRun.status === 'completed' ? (currentRun.completion_policy.completion_mode === 'learned' ? '本次学习完成' : '本次范围独立验证通过') : '本次任务已结束' }}</h2>
        <p v-if="currentRun.confirmed_goal?.reading_only">已按确认范围完成阅读，本次不计独立通过。</p>
        <p v-else-if="currentRun.completion_policy.completion_mode === 'learned'">本次只完成阅读/练习；独立验证规则未接入，未判定独立验证通过。</p>
        <p v-else>独立验证：{{ currentRun.independent_passed }} / {{ checkCount(currentRun) }}</p>
        <p class="ws-muted">此结论保留本次学习证据，长期掌握仍需后续复习。</p>
      </div>
      <img v-if="currentRun.status === 'completed'" class="completion-chick" :src="chickOriginal" alt="" />
    </section>

    <section v-if="currentRun?.activities.length" class="ws-card task-progress">
      <div class="ws-card-head">
        <h2>任务进度</h2>
        <span class="ws-badge">{{ currentRun.activities.filter(item => item.status === 'completed').length }} / {{ currentRun.activities.length }}</span>
      </div>
      <ol class="activity-list">
        <li v-for="activity in currentRun.activities" :key="activity.id">
          <div class="activity-main">
            <span>{{ activity.status === 'completed' ? '已完成' : activity.status === 'replaced' ? '已换题' : activity.status === 'in_progress' ? '当前活动' : '待完成' }}</span>
            <strong>{{ activity.title }}</strong>
            <small v-if="activity.attempt?.answer_saved">{{ activity.attempt.assisted ? '使用过帮助' : '未使用本题帮助' }} · {{ activity.attempt.correct ? '正确' : '需练习' }}</small>
          </div>
          <div class="ws-actions">
            <button v-if="activity.attempt?.answer_saved" :disabled="busy || reading || resultLoading" @click="tasks.readResult(activity.attempt.id)">
              {{ resultLoading ? '正在读取…' : '查看结果' }}
            </button>
            <button v-if="activity.attempt?.answer_saved" :disabled="disabled" @click="openDiagnosis(activity.attempt.id)">
              诊断{{ diagnosesFor(activity.attempt.id).length ? ` (${diagnosesFor(activity.attempt.id).length})` : '' }}
            </button>
            <button @click="openTutoring(activity.id)">辅导{{ tutoringCount(activity.id) ? ` (${tutoringCount(activity.id)})` : '' }}</button>
          </div>
        </li>
      </ol>
    </section>

    <details v-if="currentRun && (currentRun.explanation || currentRun.agent_budget || currentRun.tutoring_budget || currentRun.decisions?.length || currentRun.scope.startsWith('node:'))" class="ws-card task-info">
      <summary>任务信息、额度与补习建议</summary>
      <template v-if="currentRun.explanation">
        <h3>规划依据与安排</h3>
        <p v-for="line in currentRun.explanation.analysis" :key="line">{{ line }}</p>
        <p>{{ currentRun.explanation.arrangement }}</p>
        <p>{{ currentRun.explanation.completion }}</p>
        <small class="ws-muted">{{ currentRun.explanation.basis_status }}</small>
        <p v-if="currentRun.scope === 'stack.lifo'" class="ws-muted">这份安排不能确定具体卡点；作答后可在诊断中核验相关前置能力，再查看针对性建议。</p>
      </template>
      <LearningDecisionHistory :run="currentRun" :disabled="disabled" @adjust="tasks.adjust" />
      <p v-if="currentRun.tutoring_budget" class="ws-muted">本任务 AI 辅导还可请求 {{ currentRun.tutoring_budget.remaining }} 次<span v-if="currentRun.tutoring_budget.activity_limit">，每活动调用上限 {{ currentRun.tutoring_budget.activity_limit }} 次</span>；失败、超时及待确认请求均占调用额度。</p>
      <p v-if="currentRun.tutoring_budget?.reserved !== undefined" class="ws-muted">已预留 {{ currentRun.tutoring_budget.reserved }} 次 · 已保存回答 {{ currentRun.tutoring_budget.completed }} 条 · 失败或过期 {{ currentRun.tutoring_budget.failed }} 次 · 待确认 {{ currentRun.tutoring_budget.pending }} 次。已知实际模型请求 {{ currentRun.tutoring_budget.known_model_requests }} 次，另有 {{ currentRun.tutoring_budget.unknown_reservations }} 次预留尚无可核验用量。已保存回答不代表已经掌握。</p>
      <p v-if="currentRun.scope.startsWith('node:')" class="ws-muted">通用任务辅导只使用当前活动、已提交回执和同图本人可见教材/审核资源；模型回答不代表已掌握，独立验证仍按 2 道未受助变式。</p>
    </details>
  </div>
</template>
