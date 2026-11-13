<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, provide, ref, watch } from 'vue'
import { ArrowRight, History } from 'lucide-vue-next'
import GoalConversation from './GoalConversation.vue'
import GoalCard from './GoalCard.vue'
import LearningToolPanel from './LearningToolPanel.vue'
import ConfirmedRoutePanel from './ConfirmedRoutePanel.vue'
import ActivityWorkspace from './ActivityWorkspace.vue'
import DiagnosisDrawer from './DiagnosisDrawer.vue'
import TutoringDrawer from './TutoringDrawer.vue'
import TaskHistoryDrawer from './TaskHistoryDrawer.vue'
import { learningWorkspaceKey } from './workspaceContext'
import { useLearningWorkspace } from './useLearningWorkspace'
import { WORKSPACE_STAGES } from './workspaceStage'
import './learningWorkspace.css'

const workspace = useLearningWorkspace()
provide(learningWorkspaceKey, workspace)
const {
  router, tasks, currentRun, goalSession, error, catalogError, listError, notice,
  busy, busyText, pending, loading, reading, requestedTask, resumableRun, mobileTab, stage,
  diagnosisOpen, tutoringOpen, historyOpen, closeDrawers, openHistory, selectMobileTab,
  statusLabel,
} = workspace

const stageIndex = computed(() => WORKSPACE_STAGES.findIndex(item => item.id === stage.value))
const stageLabel = computed(() => WORKSPACE_STAGES[stageIndex.value]?.label)
const resumeAction = computed(() => {
  const run = resumableRun.value
  if (run?.status === 'paused') return '恢复学习'
  if (run?.status === 'awaiting_confirmation') return '确认学习安排'
  return run?.next_activity_mode === 'learn' ? '继续阅读'
    : run?.next_activity_mode === 'practice' ? '继续练习'
    : run?.next_activity_mode === 'independent_check' ? '继续独立验证' : '继续当前活动'
})
const tabs = [{ id: 'chat', label: '目标' }, { id: 'route', label: '路线' }, { id: 'study', label: '学习' }] as const
const drawerOpen = computed(() => diagnosisOpen.value || tutoringOpen.value || historyOpen.value)
const root = ref<HTMLElement | null>(null)
const drawerHost = ref<HTMLElement | null>(null)
const focusable = 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'
let opener: HTMLElement | null = null
let inertBackground: HTMLElement | null = null
let previousInert = false

function releaseBackground() {
  if (inertBackground) inertBackground.inert = previousInert
  inertBackground = null
}

function drawerControls() {
  return [...(drawerHost.value?.querySelectorAll<HTMLElement>(focusable) ?? [])]
    .filter(element => element.getClientRects().length)
}

function onWorkspaceKeydown(event: KeyboardEvent) {
  if (!drawerOpen.value) return
  if (event.key === 'Escape') {
    event.preventDefault()
    closeDrawers()
    return
  }
  if (event.key !== 'Tab') return
  const controls = drawerControls()
  if (!controls.length) return
  const first = controls[0]
  const last = controls[controls.length - 1]
  const active = document.activeElement
  if (!drawerHost.value?.contains(active) || (event.shiftKey ? active === first : active === last)) {
    event.preventDefault()
    ;(event.shiftKey ? last : first).focus()
  }
}

watch(drawerOpen, async open => {
  if (open) {
    opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    inertBackground = root.value?.closest<HTMLElement>('.shell') ?? root.value
    previousInert = inertBackground?.inert ?? false
    if (inertBackground) inertBackground.inert = true
    await nextTick()
    if (drawerOpen.value) drawerControls()[0]?.focus()
    return
  }
  releaseBackground()
  await nextTick()
  if (drawerOpen.value) return
  if (opener?.isConnected && opener.getClientRects().length) opener.focus({ preventScroll: true })
  else root.value?.querySelector<HTMLElement>('h1')?.focus({ preventScroll: true })
  opener = null
})

onMounted(() => window.addEventListener('keydown', onWorkspaceKeydown))
onBeforeUnmount(() => {
  releaseBackground()
  window.removeEventListener('keydown', onWorkspaceKeydown)
})
</script>

<template>
  <div ref="root" class="learning-workspace" :data-mobile-tab="mobileTab" :data-has-run="!!currentRun">
    <div class="ws-content">
      <header class="ws-topbar">
        <div>
          <h1 tabindex="-1">{{ currentRun ? (stage === 'ended' ? '已结束的学习任务' : stage === 'complete' ? '学习结果' : '专注当前学习') : '学习工作台' }}</h1>
          <p class="ws-subtitle">{{ currentRun?.goal || goalSession?.original_goal || '说出想学的内容，核对范围后开始。' }}</p>
        </div>
        <button class="ws-btn" @click="openHistory"><History :size="14" />历史任务</button>
      </header>

      <ol v-if="stage !== 'ended'" class="ws-stage-rail" aria-label="学习阶段">
        <li v-for="(item, index) in WORKSPACE_STAGES" :key="item.id" :aria-current="stage === item.id ? 'step' : undefined" :class="{ active: stage === item.id, done: stageIndex > index }">
          <span class="stage-index">{{ index + 1 }}</span>
          <div><strong>{{ item.label }}</strong><small>{{ item.hint }}</small></div>
        </li>
      </ol>
      <p v-if="stageLabel" class="ws-stage-compact">当前：{{ stageLabel }}</p>

      <p v-if="error" class="ws-note ws-danger" role="alert">{{ error }}</p>
      <div v-if="catalogError || listError" class="ws-note" role="alert">
        <p v-if="catalogError">{{ catalogError }}</p><p v-if="listError">{{ listError }}</p>
        <button :disabled="busy || loading || reading" @click="tasks.load">重新读取目录和列表</button>
      </div>
      <p v-if="notice" class="ws-note" role="status">{{ notice }}</p>
      <p v-if="busy" class="ws-note" role="status">{{ busyText }}</p>
      <div v-if="pending && !busy" class="ws-note pending" role="alert">
        <span>上一次操作尚未确认，重试会沿用同一个请求。</span>
        <button @click="tasks.retry">重试未确认操作</button>
      </div>
      <p v-if="(loading || reading) && !currentRun" class="ws-muted" role="status">正在读取学习任务…</p>

      <section v-if="requestedTask && !currentRun && !loading && !reading" class="ws-card">
        <h2>暂时无法打开这个任务</h2><p>请重试读取，或返回学习目标。</p>
        <div class="ws-actions">
          <button :disabled="busy" @click="tasks.load">重新读取任务</button>
          <button @click="router.push('/student/plan')">返回学习目标</button>
        </div>
      </section>

      <div v-else-if="!requestedTask && !currentRun" class="ws-grid discover">
        <section class="ws-col conversation-col">
          <section v-if="resumableRun && !goalSession?.plan" class="ws-card resume-task" aria-label="继续上次学习">
            <div>
              <p class="ws-eyebrow">继续上次学习 · {{ statusLabel(resumableRun) }}</p>
              <h2>{{ resumableRun.goal }}</h2>
            </div>
            <button class="ws-btn primary" @click="tasks.open(resumableRun)">{{ resumeAction }}<ArrowRight :size="14" /></button>
          </section>
          <GoalCard v-if="goalSession?.plan" mode="confirm" />
          <GoalConversation v-else />
          <LearningToolPanel />
        </section>
      </div>

      <div v-else-if="currentRun" class="ws-grid execute">
        <aside class="ws-col side-col" aria-label="目标与路线">
          <GoalCard mode="summary" />
          <ConfirmedRoutePanel />
        </aside>
        <section class="ws-col activity-col" aria-label="学习活动">
          <ActivityWorkspace />
        </section>
      </div>
    </div>

    <nav v-if="currentRun" class="ws-mobile-tabs" aria-label="工作台视图">
      <button v-for="tab in tabs" :key="tab.id" :aria-pressed="mobileTab === tab.id" :class="{ active: mobileTab === tab.id }" @click="selectMobileTab(tab.id)">
        {{ tab.label }}
      </button>
    </nav>

    <Teleport to="body">
      <div v-if="drawerOpen" ref="drawerHost" class="learning-workspace-layer">
        <div class="ws-backdrop" @click="closeDrawers" />
        <DiagnosisDrawer v-if="diagnosisOpen" />
        <TutoringDrawer v-else-if="tutoringOpen" />
        <TaskHistoryDrawer v-else-if="historyOpen" />
      </div>
    </Teleport>
  </div>
</template>
