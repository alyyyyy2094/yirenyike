<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { learningRunsApi, type ConfirmedGoalRoute, type ConfirmedGoalStep } from '@/api/learningRuns'
import { useLearningWorkspaceContext } from './workspaceContext'

const ws = useLearningWorkspaceContext()
const { goalSession, currentRun, disabled, startConfirmedStep } = ws
const route = ref<ConfirmedGoalRoute | null>(null)
const loading = ref(false)
const error = ref('')
const showAll = ref(false)
const states: Record<string, string> = {
  done: '已完成', continue: '进行中', start: '待开始', later: '后续', blocked: '暂不可安排',
}
const steps = computed(() => route.value?.steps ?? [])
const visibleSteps = computed(() => {
  const all = steps.value
  if (showAll.value || all.length <= 4) return all
  const current = all.findIndex(step => step.run_id && step.run_id === currentRun.value?.id)
  const next = all.findIndex(step => step.state === 'start' || step.state === 'continue')
  const focus = current >= 0 ? current : next >= 0 ? next : 0
  return all.slice(Math.max(0, focus - 1), focus + 3)
})
const canExpand = computed(() => steps.value.length > 4)

async function load() {
  const session = goalSession.value
  if (!session?.confirmed) {
    route.value = null
    return
  }
  loading.value = true
  error.value = ''
  try {
    route.value = await learningRunsApi.confirmedGoalRoute(session.id, session.confirmed.version)
  } catch {
    route.value = null
    error.value = '读取学习路线失败，请重试。'
  } finally {
    loading.value = false
  }
}

function begin(step: ConfirmedGoalStep) {
  if (disabled.value) return
  void startConfirmedStep(step)
}

watch([
  () => goalSession.value?.id,
  () => goalSession.value?.confirmed?.version,
  () => currentRun.value?.id,
  () => currentRun.value?.status,
  () => currentRun.value?.independent_passed,
], () => { void load() }, { immediate: true })
</script>

<template>
  <section v-if="route?.steps.length" class="ws-card confirmed-route" aria-label="已确认学习路线">
    <div class="ws-card-head">
      <div>
        <p class="ws-eyebrow">学习路线</p>
        <h2>已确认安排</h2>
      </div>
      <span class="ws-badge">{{ route.steps.filter(item => item.state === 'done').length }} / {{ route.steps.length }}</span>
    </div>
    <ol class="confirmed-route-steps">
      <li v-for="step in visibleSteps" :key="`${step.section_uid}:${step.action_option_id ?? ''}:${step.method}`" :class="{ current: step.run_id && step.run_id === currentRun?.id }">
        <div>
          <strong>{{ step.title }}</strong>
          <small>{{ states[step.state] ?? step.state }}</small>
        </div>
        <button v-if="step.state === 'start' || step.state === 'continue'" :disabled="disabled" @click="begin(step)">
          {{ step.state === 'continue' ? '继续' : '开始' }}
        </button>
      </li>
    </ol>
    <div v-if="canExpand" class="ws-actions">
      <button class="ws-btn small" @click="showAll = !showAll">{{ showAll ? '收起路线' : `查看全部 ${route.steps.length} 步` }}</button>
    </div>
    <p v-if="error" class="ws-note ws-danger">{{ error }}</p>
    <div v-if="error" class="ws-actions"><button class="ws-btn small" :disabled="loading" @click="load">重试读取路线</button></div>
    <p v-if="loading" class="ws-muted">正在读取路线…</p>
  </section>
</template>
