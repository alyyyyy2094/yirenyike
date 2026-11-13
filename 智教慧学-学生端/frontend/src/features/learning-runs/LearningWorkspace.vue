<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, provide, watch } from 'vue'
import { History, RefreshCw, Sparkles, Target, Wrench } from 'lucide-vue-next'
import GoalConversation from '@/features/learning-runs/GoalConversation.vue'
import GoalCard from '@/features/learning-runs/GoalCard.vue'
import ConfirmedRoutePanel from '@/features/learning-runs/ConfirmedRoutePanel.vue'
import ActivityWorkspace from '@/features/learning-runs/ActivityWorkspace.vue'
import DiagnosisDrawer from '@/features/learning-runs/DiagnosisDrawer.vue'
import TutoringDrawer from '@/features/learning-runs/TutoringDrawer.vue'
import TaskHistoryDrawer from '@/features/learning-runs/TaskHistoryDrawer.vue'
import { learningWorkspaceKey } from '@/features/learning-runs/workspaceContext'
import { useLearningWorkspace } from '@/features/learning-runs/useLearningWorkspace'
import { WORKSPACE_STAGES, type WorkspaceStage } from '@/features/learning-runs/workspaceStage'
import '@/features/learning-runs/learningWorkspace.css'

const workspace = useLearningWorkspace()
provide(learningWorkspaceKey, workspace)
const {
  router, tasks, currentRun, goal, goalSession, error, catalogError, listError, notice,
  busy, busyText, pending, loading, reading, requestedTask, runs, mobileTab, stage,
  diagnosisOpen, tutoringOpen, historyOpen, closeDrawers, openHistory, selectMobileTab,
  statusLabel,
} = workspace

const stageIndex = computed(() => WORKSPACE_STAGES.findIndex(item => item.id === (stage.value as WorkspaceStage)))
const recentRuns = computed(() => runs.value.slice(0, 3))
const tabs = computed<{ id: 'chat' | 'route' | 'study' | 'diagnosis'; label: string }[]>(() => [
  { id: 'chat', label: currentRun.value ? '目标' : '对话' }, { id: 'route', label: '路线' },
  { id: 'study', label: '学习' }, { id: 'diagnosis', label: '诊断' },
])
const drawerOpen = computed(() => diagnosisOpen.value || tutoringOpen.value || historyOpen.value)

function focusFirstDrawerControl() {
  const drawer = document.querySelector('.ws-drawer')
  const control = drawer?.querySelector<HTMLElement>(
    'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
  )
  control?.focus()
}

function onWorkspaceKeydown(event: KeyboardEvent) {
  if (!drawerOpen.value) return
  if (event.key === 'Escape') {
    event.preventDefault()
    closeDrawers()
    return
  }
  if (event.key !== 'Tab') return
  const drawer = document.querySelector('.ws-drawer')
  if (!drawer) return
  const controls = [...drawer.querySelectorAll<HTMLElement>(
    'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
  )]
  if (!controls.length) return
  const first = controls[0]
  const last = controls[controls.length - 1]
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

watch([diagnosisOpen, tutoringOpen, historyOpen], async () => {
  if (!drawerOpen.value) return
  await nextTick()
  focusFirstDrawerControl()
})

onMounted(() => window.addEventListener('keydown', onWorkspaceKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onWorkspaceKeydown))
</script>

<template>
  <div class="learning-workspace" :data-mobile-tab="mobileTab">
    <header class="ws-topbar">
      <div>
        <p class="ws-eyebrow"><Sparkles :size="13" /> 一人一课</p>
        <h1>{{ currentRun ? '专注当前学习' : '学习工作台' }}</h1>
        <p class="ws-subtitle">{{ currentRun?.goal || goalSession?.original_goal || goal || '用自己的话说目标，系统会先理解再请你确认。' }}</p>
      </div>
      <div class="ws-actions">
        <button :disabled="busy || loading || reading" @click="tasks.load"><RefreshCw :size="14" />刷新</button>
        <button @click="openHistory"><History :size="14" />历史任务</button>
        <button @click="router.push('/student/practice')"><Wrench :size="14" />去练习</button>
      </div>
    </header>

    <ol class="ws-stage-rail" aria-label="学习阶段">
      <li v-for="(item, index) in WORKSPACE_STAGES" :key="item.id" :class="{ active: stage === item.id, done: stageIndex > index }">
        <span class="stage-index">{{ index + 1 }}</span>
        <div><strong>{{ item.label }}</strong><small>{{ item.hint }}</small></div>
      </li>
    </ol>

    <p v-if="error" class="ws-note ws-danger" role="alert">{{ error }}</p>
    <div v-if="catalogError || listError" class="ws-note" role="alert">
      <p v-if="catalogError">{{ catalogError }}</p><p v-if="listError">{{ listError }}</p>
      <button :disabled="busy || loading || reading" @click="tasks.load">重新读取目录和列表</button>
    </div>
    <p v-if="notice" class="ws-note" role="status">{{ notice }}</p>
    <p v-if="busy" class="ws-note" role="status">{{ busyText }}</p>
    <div v-if="pending && !busy" class="ws-note pending" role="alert">
      <span>上一次操作尚未确认，重试会沿用同一个请求。</span>
      <button :disabled="busy" @click="tasks.retry">{{ busy ? '正在处理…' : '重试未确认操作' }}</button>
    </div>
    <p v-if="loading || reading" class="ws-muted" role="status">正在读取服务端学习任务…</p>

    <section v-if="requestedTask && !currentRun" class="ws-card">
      <template v-if="!loading && !reading"><h2>暂时无法打开这个任务</h2><p>请重试读取，或返回目标重新开始。</p></template>
      <div class="ws-actions">
        <button :disabled="busy || loading || reading" @click="tasks.load">重新读取任务</button>
        <button @click="router.push('/student/plan')">返回学习目标</button>
      </div>
    </section>

    <main v-else-if="!currentRun" class="ws-grid discover">
      <section class="ws-col conversation-col">
        <GoalCard v-if="goalSession?.plan" mode="confirm" />
        <GoalConversation v-else />
        <section v-if="recentRuns.length" class="ws-card recent-tasks" aria-label="最近任务">
          <div class="ws-card-head">
            <div>
              <p class="ws-eyebrow"><Target :size="13" /> 最近任务</p>
              <h2>接着上次继续</h2>
            </div>
            <button class="ws-btn small" @click="openHistory">全部任务</button>
          </div>
          <button v-for="run in recentRuns" :key="run.id" class="ws-task-card" @click="tasks.open(run)">
            <div><strong>{{ run.goal }}</strong><span class="ws-badge">{{ statusLabel(run) }}</span></div>
          </button>
        </section>
      </section>
      <section v-if="mobileTab === 'route' || mobileTab === 'study' || mobileTab === 'diagnosis'" class="ws-card mobile-placeholder">
        <p class="ws-eyebrow">{{ mobileTab === 'route' ? '路线' : mobileTab === 'study' ? '学习' : '诊断' }}</p>
        <p v-if="mobileTab === 'route'">确认目标后显示学习路线。</p>
        <p v-else-if="mobileTab === 'study'">确认目标后进入学习活动。</p>
        <p v-else>提交作答后可查看诊断。</p>
        <button class="ws-btn primary" @click="selectMobileTab('chat')">回到对话</button>
      </section>
    </main>

    <main v-else class="ws-grid execute">
      <aside class="ws-col side-col">
        <GoalCard mode="summary" />
        <ConfirmedRoutePanel />
      </aside>
      <section class="ws-col activity-col">
        <ActivityWorkspace />
      </section>
    </main>

    <nav class="ws-mobile-tabs" aria-label="工作台视图">
      <button v-for="tab in tabs" :key="tab.id" :class="{ active: mobileTab === tab.id }" @click="selectMobileTab(tab.id)">
        {{ tab.label }}
      </button>
    </nav>

    <div v-if="diagnosisOpen || tutoringOpen || historyOpen" class="ws-backdrop" @click="closeDrawers" />
    <DiagnosisDrawer v-if="diagnosisOpen" />
    <TutoringDrawer v-if="tutoringOpen" />
    <TaskHistoryDrawer v-if="historyOpen" />
  </div>
</template>
