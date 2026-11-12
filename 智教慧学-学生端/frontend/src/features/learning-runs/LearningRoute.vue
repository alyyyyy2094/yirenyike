<script setup lang="ts">
import { displayActivityTitle } from './displayTitle'
import { useLearningWorkspaceContext } from './workspaceContext'

const ws = useLearningWorkspaceContext()
const { currentRun, modeLabels } = ws

const activityState: Record<string, string> = {
  completed: '已完成', replaced: '已换题', in_progress: '当前', pending: '待完成',
}
</script>

<template>
  <div class="learning-route">
    <section v-if="currentRun" class="ws-card run-steps-card" aria-label="本次任务步骤">
      <div class="ws-card-head">
        <div>
          <p class="ws-eyebrow">任务进度</p>
          <h2>本次任务</h2>
        </div>
        <span class="ws-badge">{{ currentRun.activities.filter(item => item.status === 'completed').length }} / {{ currentRun.activities.length }}</span>
      </div>
      <ol class="run-steps">
        <li v-for="activity in currentRun.activities" :key="activity.id" :class="[activity.status, { current: activity.id === currentRun.current_activity_id }]">
          <span class="step-dot" aria-hidden="true" />
          <div>
            <strong>{{ displayActivityTitle(activity.title) }}</strong>
            <small>{{ modeLabels[activity.mode] }} · {{ activityState[activity.status] ?? activity.status }}</small>
          </div>
        </li>
      </ol>
    </section>
  </div>
</template>
