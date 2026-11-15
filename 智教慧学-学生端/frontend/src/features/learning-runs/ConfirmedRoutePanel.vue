<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { learningRunsApi, type ConfirmedGoalRoute } from '@/api/learningRuns'
import { useLearningWorkspaceContext } from './workspaceContext'

const { boundGoal, currentRun, disabled, startConfirmedStep } = useLearningWorkspaceContext()
const route = ref<ConfirmedGoalRoute | null>(null)
const loading = ref(false)
const error = ref('')
const archived = ref(false)
const showAll = ref(false)
const states = { done: '已完成', continue: '可继续', start: '待开始', later: '后续', blocked: '暂不可安排' }
const steps = computed(() => route.value?.steps ?? [])
const doneCount = computed(() => steps.value.filter(item => item.state === 'done').length)
const progress = computed(() => steps.value.length ? Math.round(doneCount.value / steps.value.length * 100) : 0)
const visibleSteps = computed(() => {
  const all = steps.value
  if (showAll.value || all.length <= 4) return all
  const next = all.findIndex(step => step === route.value?.next_step
    || (step.state === 'start' || step.state === 'continue'))
  const current = all.findIndex(step => step.run_id && step.run_id === currentRun.value?.id)
  const focus = next >= 0 ? next : Math.max(0, current)
  return all.slice(Math.max(0, focus - 1), focus + 3)
})
const bindingKey = computed(() => boundGoal.value ? [boundGoal.value.id, boundGoal.value.version].join(':') : '')
let epoch = 0

async function load() {
  const binding = boundGoal.value
  const started = ++epoch
  error.value = ''
  archived.value = false
  if (!binding) { route.value = null; loading.value = false; return }
  loading.value = true
  try {
    const result = await learningRunsApi.confirmedGoalRoute(binding.id, binding.version)
    if (started === epoch) route.value = result
  } catch (failure) {
    if (started !== epoch) return
    const status = (failure as { response?: { status?: number } })?.response?.status
    archived.value = status === 404 || status === 409
    route.value = null
    if (!archived.value) error.value = '学习路线暂时无法读取。'
  } finally {
    if (started === epoch) loading.value = false
  }
}
watch(bindingKey, () => { route.value = null; showAll.value = false }, { flush: 'sync' })
watch([
  bindingKey,
  () => currentRun.value?.id,
  () => currentRun.value?.status,
  () => currentRun.value?.independent_passed,
], () => { void load() }, { immediate: true })
onBeforeUnmount(() => { epoch++ })
</script>

<template>
  <section id="workspace-route" tabindex="-1" class="ws-card confirmed-route" aria-label="学习路线">
    <div class="ws-card-head">
      <h2>学习路线</h2>
      <span v-if="steps.length" class="ws-badge">{{ doneCount }} / {{ steps.length }}</span>
    </div>
    <div v-if="steps.length" class="route-progress" aria-hidden="true"><span :style="{ width: progress + '%' }"></span></div>
    <p v-if="loading && !steps.length" class="ws-muted" role="status">正在读取本任务的路线…</p>
    <template v-else-if="error">
      <p class="ws-note ws-danger" role="alert">{{ error }}</p>
      <button :disabled="loading" @click="load">重试读取路线</button>
    </template>
    <template v-else-if="archived">
      <p>这个任务绑定的目标版本已不可继续安排，原任务与学习记录仍可查看。</p>
      <p v-if="currentRun?.confirmed_goal?.plan?.scope.section_name" class="ws-muted">
        当时确认：{{ currentRun.confirmed_goal.plan.scope.section_name }}
      </p>
    </template>
    <p v-else-if="!boundGoal" class="ws-muted">这是独立任务，没有关联的学习路线。可在「学习」查看活动与结果。</p>
    <p v-else-if="!steps.length" class="ws-muted">这条路线暂无可展示的步骤。</p>
    <ol v-else class="confirmed-route-steps">
      <li v-for="step in visibleSteps" :key="[step.section_uid, step.action_option_id, step.method].join(':')" :class="['state-' + step.state, { current: step.run_id && step.run_id === currentRun?.id }]">
        <div>
          <strong>{{ step.title }}</strong>
          <small>{{ step.run_id && step.run_id === currentRun?.id ? '当前任务' : states[step.state] }}</small>
          <small v-if="step.state === 'blocked'">{{ step.reason }}</small>
        </div>
        <button v-if="step.state === 'start' || step.state === 'continue'" :class="{ primary: step.run_id !== currentRun?.id }"
          :disabled="disabled || loading" @click="startConfirmedStep(step)">
          {{ step.run_id && step.run_id === currentRun?.id ? '回到学习' : step.state === 'continue' ? '继续这一步' : '开始下一步' }}
        </button>
      </li>
    </ol>
    <ul v-if="route?.gaps.length" class="ws-muted">
      <li v-for="gap in route.gaps" :key="gap">{{ gap }}</li>
    </ul>
    <div v-if="steps.length > 4" class="ws-actions">
      <button class="ws-btn small" @click="showAll = !showAll">{{ showAll ? '收起路线' : '查看全部 ' + steps.length + ' 步' }}</button>
    </div>
  </section>
</template>
