<script setup lang="ts">
import { computed } from 'vue'
import { displayActivityTitle } from './displayTitle'
import { useLearningWorkspaceContext } from './workspaceContext'

const props = defineProps<{ compact?: boolean }>()
const emit = defineEmits<{ review: [activityId: string]; result: [attemptId: string] }>()
const { currentRun, currentActivity, busy, reading, resultLoading, disabled,
  openDiagnosis, openTutoring, diagnosesFor, tutorsFor } = useLearningWorkspaceContext()
const activityStatus: Record<string, string> = {
  completed: '已完成', replaced: '已换题', in_progress: '当前活动', pending: '待完成',
}
const finished = computed(() => (currentRun.value?.activities ?? []).filter(item =>
  item.status === 'completed' || item.status === 'replaced' || item.attempt?.answer_saved))
const shown = computed(() => props.compact ? finished.value : currentRun.value?.activities ?? [])
</script>

<template>
  <component :is="compact ? 'details' : 'section'" v-if="currentRun?.activities.length"
    class="ws-card task-progress" :class="{ 'conversation-history': compact }">
    <summary v-if="compact">活动记录（{{ finished.length }}）</summary>
    <div v-else class="ws-card-head">
      <h2>任务进度</h2>
      <span class="ws-badge">{{ currentRun.activities.filter(item => item.status === 'completed').length }} / {{ currentRun.activities.length }}</span>
    </div>
    <p v-if="compact && !shown.length" class="ws-muted">完成的活动会显示在这里。</p>
    <p v-if="compact && currentActivity" class="ws-muted">当前在学：{{ displayActivityTitle(currentActivity.title) }}</p>
    <ol v-if="shown.length" class="activity-list">
      <li v-for="activity in shown" :key="activity.id">
        <div class="activity-main">
          <span>{{ currentRun.status === 'ended' && ['in_progress', 'pending'].includes(activity.status) ? '未完成' : activityStatus[activity.status] }}</span>
          <strong>{{ displayActivityTitle(activity.title) }}</strong>
          <small v-if="activity.attempt?.status === 'replaced'">使用过帮助 · 未提交</small>
          <small v-else-if="activity.attempt?.answer_saved">{{ activity.attempt.assisted ? '使用过帮助' : '未使用本题帮助' }} · {{ activity.attempt.correct ? '正确' : '需练习' }}</small>
        </div>
        <div class="ws-actions">
          <button v-if="activity.mode === 'learn' && activity.status === 'completed'"
            :disabled="busy || reading" @click="emit('review', activity.id)">回看资料</button>
          <button v-if="activity.attempt?.answer_saved" :disabled="busy || reading || resultLoading" @click="emit('result', activity.attempt.id)">
            {{ resultLoading ? '正在读取…' : '查看结果' }}
          </button>
          <button v-if="activity.attempt?.answer_saved && activity.answer_format !== 'fields' && !activity.diagnostic_check" :disabled="disabled" @click="openDiagnosis(activity.attempt.id)">
            诊断{{ diagnosesFor(activity.attempt.id).length ? ` (${diagnosesFor(activity.attempt.id).length})` : '' }}
          </button>
          <button v-if="!activity.attempt?.answer_saved || activity.answer_format !== 'fields'" @click="openTutoring(activity.id)">
            {{ activity.diagnostic_check ? '辅导和小测' : '辅导' }}{{ tutorsFor(activity.id).length ? ` (${tutorsFor(activity.id).length})` : '' }}
          </button>
        </div>
      </li>
    </ol>
  </component>
</template>
