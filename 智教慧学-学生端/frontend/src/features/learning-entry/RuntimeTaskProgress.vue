<script setup lang="ts">
import MasteryStageView from '@/features/learning-runs/MasteryStageView.vue'
import LearningHistoryPanel from './LearningHistoryPanel.vue'
import type { RuntimeTaskContext } from './runtimeChat'

const props = defineProps<{
  task: RuntimeTaskContext
  busy: boolean
  capabilityState: Record<string, unknown>
  lastStrategy: string
  courseId: number | null
}>()
const emit = defineEmits<{
  readEvidence: []
  readSource: []
  listRuns: []
  openDiagnosis: []
  openHistory: []
}>()
</script>

<template>
  <details class="runtime-tool runtime-task">
    <summary>学习进度</summary>
    <div class="runtime-tool-body">
      <p class="runtime-task-goal">
        <strong>{{ props.task.goal }}</strong>
        <span>{{ props.task.status }} · {{ props.task.activityTitle || '无当前活动' }}</span>
      </p>
      <div class="runtime-task-actions">
        <button type="button" :disabled="props.busy || !props.task.sectionUid" @click="emit('readEvidence')">读本人证据</button>
        <button type="button" :disabled="props.busy || !props.task.sectionUid" @click="emit('readSource')">读可见教材</button>
        <button type="button" :disabled="props.busy" @click="emit('listRuns')">查可续接任务</button>
        <button type="button" :disabled="!props.task.attemptId" @click="emit('openDiagnosis')">打开诊断</button>
        <button type="button" @click="emit('openHistory')">打开任务历史</button>
      </div>
      <MasteryStageView :capability="String(props.capabilityState.capability || 'tutor')"
        :strategy="props.lastStrategy" />
      <details>
        <summary>学习历史</summary>
        <LearningHistoryPanel :course-id="props.courseId" />
      </details>
    </div>
  </details>
</template>

<style scoped>
.runtime-task-actions { display: flex; gap: 6px; flex-wrap: wrap; margin: 8px 0; }
.runtime-task-actions button { padding: 5px 9px; border-radius: 7px; border: 1px solid var(--bg-divider); background: transparent; color: inherit; font-size: 12px; }
.runtime-task-actions button:disabled { opacity: .45; }
.runtime-task-goal { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; margin: 0; font-size: 12px; }
.runtime-task-goal strong { font-size: 13px; font-weight: 600; }
.runtime-task-goal span { color: var(--text-secondary); }
.runtime-tool-body { max-height: min(46vh, 390px); overflow: auto; padding: 2px 12px 10px; }
</style>
