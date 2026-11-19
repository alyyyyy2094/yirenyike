<script setup lang="ts">
import { computed, onScopeDispose, ref, watch } from 'vue'
import { assistantApi, type AssistantAction, type AssistantTurn } from '@/api/learningAssistant'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{ turn: AssistantTurn; disabled: boolean }>()
const emit = defineEmits<{
  updated: [turn: AssistantTurn]
  navigate: [route: { path: string; query: Record<string, string> }]
  followup: [value: { sectionUid: string; probeId: string }]
}>()
const auth = useAuthStore()
const busy = ref(false), error = ref(''), active = ref(''), prediction = ref('')
let epoch = 0
let pending: { request_id: string; action_id: string; prediction: string } | undefined
onScopeDispose(() => { epoch++ })
watch(() => [props.turn.id, auth.token], () => {
  epoch++; busy.value = false; error.value = ''; active.value = ''; prediction.value = ''; pending = undefined
})
const actions = computed(() => [...props.turn.actions].sort((a, b) =>
  Number(b.id === props.turn.selected_action_id) - Number(a.id === props.turn.selected_action_id)))
const activeId = computed(() => active.value || props.turn.probes?.slice(-1)[0]?.action_id || '')
const probe = computed(() => props.turn.actions.find(action => action.id === activeId.value && action.kind === 'probe'))
const feedback = computed(() => [...(props.turn.probes ?? [])].reverse().find(item => item.action_id === activeId.value))
const labels: Record<string, string> = {
  read_learning_evidence: '核对本人学习证据', list_resumable_runs: '查找可继续的任务',
  find_reference: '查教材来源', find_exercise: '查对应题型',
  simulate_example: '准备规则检查题', resolve_learning_target: '核对学习资源与入口',
}
async function perform(work: () => Promise<void>) {
  if (props.disabled || busy.value) return
  const started = epoch, token = auth.token
  busy.value = true; error.value = ''
  try { await work() } catch (failure) {
    if (started !== epoch || token !== auth.token) return
    const detail = (failure as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
    error.value = typeof detail === 'string' ? detail : '本次操作未确认，请查询已保存结果。'
  } finally { if (started === epoch && token === auth.token) busy.value = false }
}
async function refresh() {
  const started = epoch, token = auth.token, id = props.turn.id
  const saved = await assistantApi.read(id)
  if (started === epoch && token === auth.token && id === props.turn.id) emit('updated', saved)
}
function adopt(action: AssistantAction) {
  if (props.disabled || busy.value || props.turn.status !== 'completed') return
  if (action.kind === 'probe') { active.value = action.id; prediction.value = ''; pending = undefined; return }
  void perform(async () => {
    const started = epoch, token = auth.token
    const result = await assistantApi.adopt(props.turn.id, action.id)
    if (started === epoch && token === auth.token && result.route.path === '/student/plan') emit('navigate', result.route)
  })
}
function submit() {
  if (!probe.value || !prediction.value.trim()) return
  void perform(async () => {
    const started = epoch, token = auth.token
    if (!pending || pending.action_id !== activeId.value || pending.prediction !== prediction.value.trim()) {
      pending = { request_id: crypto.randomUUID(), action_id: activeId.value, prediction: prediction.value.trim() }
    }
    await assistantApi.probe(props.turn.id, pending)
    if (started === epoch && token === auth.token) await refresh()
  })
}
</script>

<template>
  <section class="assistant-turn" aria-label="按学情生成的建议">
    <p class="ws-eyebrow">学情建议 · {{ turn.section_name }}</p>
    <p class="assistant-message">{{ turn.message }}</p>
    <p v-if="turn.status === 'running'" class="ws-muted" role="status">建议正在生成，查询已保存结果不会重新调用模型。</p>
    <p v-else-if="turn.status !== 'completed'" class="ws-muted">本次尚未生成完整建议，已执行的工具记录仍可查看。</p>
    <div v-if="turn.status === 'completed'" class="ws-actions">
      <button v-for="action in actions" :key="action.id" type="button" class="ws-btn"
        :class="{ primary: action.id === turn.selected_action_id }" :disabled="disabled || busy" @click="adopt(action)">{{ action.label }}</button>
    </div>
    <button type="button" class="ws-btn assistant-refresh" :disabled="disabled || busy" @click="perform(refresh)">查询已保存结果</button>
    <details v-if="turn.trace.length" class="conversation-result-details">
      <summary>查看工具调用记录（{{ turn.trace.length }} 步）</summary>
      <ol><li v-for="(step, index) in turn.trace" :key="index">{{ labels[step.tool] || step.tool }}</li></ol>
    </details>
    <div v-if="probe" class="assistant-probe">
      <p class="ws-eyebrow">不计分检查</p>
      <p>{{ probe.question?.description }}</p>
      <p v-if="probe.question?.graph">边：{{ probe.question.graph.edges.map(edge => edge.join('—')).join('，') }}</p>
      <p>{{ probe.question?.question }}</p>
      <form class="ws-actions" @submit.prevent="submit">
        <input v-model="prediction" aria-label="你的检查题预测" placeholder="先写下你的预测" maxlength="40" :disabled="disabled || busy" />
        <button type="submit" class="ws-btn" :disabled="disabled || busy || !prediction.trim()">核对预测</button>
      </form>
      <template v-if="feedback">
        <p role="status">{{ feedback.feedback.correct ? '这次预测正确。' : `规则复算结果为：${feedback.feedback.expected}` }}</p>
        <button type="button" class="ws-btn" :disabled="disabled || busy"
          @click="emit('followup', { sectionUid: turn.section_uid, probeId: feedback.id })">根据这次检查再给建议</button>
      </template>
      <p class="ws-muted">检查只保存对话回执，不改变掌握度，也不替代正式独立验证。</p>
    </div>
    <p v-if="error" class="ws-note ws-danger" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.assistant-message{white-space:pre-wrap}.assistant-refresh{margin-top:12px}.assistant-probe{margin-top:16px;padding:16px;border:1px solid var(--border-color,#ddd5df);border-radius:12px}.assistant-probe input{min-width:0;max-width:100%;padding:10px;border:1px solid var(--border-color,#ddd5df);border-radius:8px;background:var(--bg-card,#fff);color:inherit;font:inherit}.assistant-probe input:focus-visible{outline:2px solid var(--accent,#c36c96);outline-offset:3px}
</style>
