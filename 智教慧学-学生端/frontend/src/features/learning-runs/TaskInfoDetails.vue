<script setup lang="ts">
import LearningDecisionHistory from './LearningDecisionHistory.vue'
import { useLearningWorkspaceContext } from './workspaceContext'

const { currentRun, disabled, tasks } = useLearningWorkspaceContext()
</script>

<template>
  <details v-if="currentRun && (currentRun.explanation || currentRun.agent_budget || currentRun.tutoring_budget || currentRun.decisions?.length || currentRun.scope.startsWith('node:'))"
    class="task-info conversation-tool">
    <summary>任务信息</summary>
    <div class="conversation-tool-body">
      <template v-if="currentRun.explanation">
        <h3>规划依据与安排</h3>
        <p v-for="line in currentRun.explanation.analysis" :key="line">{{ line }}</p>
        <p>{{ currentRun.explanation.arrangement }}</p>
        <p>{{ currentRun.explanation.completion }}</p>
        <small class="ws-muted">{{ currentRun.explanation.basis_status }}</small>
      </template>
      <LearningDecisionHistory :run="currentRun" :disabled="disabled" @adjust="tasks.adjust" />
      <p v-if="currentRun.tutoring_budget && !currentRun.tutoring_budget.unlimited" class="ws-muted">
        AI 辅导剩余 {{ currentRun.tutoring_budget.remaining }} 次。
      </p>
    </div>
  </details>
</template>
