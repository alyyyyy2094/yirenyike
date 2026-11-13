<script setup lang="ts">
import { RefreshCw, X } from 'lucide-vue-next'
import { useLearningWorkspaceContext } from './workspaceContext'

const ws = useLearningWorkspaceContext()
const {
  currentRun, visibleRuns, finished, statusLabel, checkCount, tasks, loading, busy,
  reading, listError, catalogError, closeHistory, runsHasMore, loadingMore,
} = ws

function openRun(run: Parameters<typeof tasks.open>[0]) {
  closeHistory()
  void tasks.open(run)
}

</script>

<template>
  <aside class="ws-drawer" role="dialog" aria-modal="true" aria-label="历史学习任务">
    <header class="ws-drawer-head">
      <div>
        <p class="ws-eyebrow">任务抽屉</p>
        <h2>历史学习任务</h2>
      </div>
      <button class="ws-icon-btn" aria-label="关闭历史任务" @click="closeHistory"><X :size="18" /></button>
    </header>
    <div class="ws-drawer-body">
      <div class="ws-actions history-toolbar">
        <div class="segmented">
          <button :class="{ active: !finished }" @click="finished = false">进行中</button>
          <button :class="{ active: finished }" @click="finished = true">已完成 / 已结束</button>
        </div>
        <button :disabled="busy || loading || reading" @click="tasks.load"><RefreshCw :size="13" />刷新</button>
      </div>
      <p v-if="catalogError" class="ws-note ws-danger">{{ catalogError }}</p>
      <p v-if="listError" class="ws-note ws-danger">{{ listError }}</p>
      <p v-if="!visibleRuns.length && !loading" class="ws-muted">这里还没有任务。</p>
      <button v-for="run in visibleRuns" :key="run.id" class="ws-task-card" :class="{ current: run.id === currentRun?.id }" @click="openRun(run)">
        <div>
          <strong>{{ run.goal }}</strong>
          <span class="ws-badge" :class="{ accent: run.id === currentRun?.id }">{{ statusLabel(run) }}</span>
        </div>
        <small v-if="run.completion_policy.completion_mode === 'learned'">阅读/练习完成</small>
        <small v-else>独立验证 {{ run.independent_passed }} / {{ checkCount(run) }}</small>
      </button>
      <button v-if="runsHasMore" class="ws-btn small" :disabled="loadingMore" @click="tasks.loadMore">
        {{ loadingMore ? '正在加载…' : '加载更多任务' }}
      </button>
    </div>
  </aside>
</template>
