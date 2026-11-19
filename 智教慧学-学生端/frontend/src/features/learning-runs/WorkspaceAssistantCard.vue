<script setup lang="ts">
import { computed, onScopeDispose, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { assistantApi, type AssistantAction, type AssistantTurn } from '@/api/learningAssistant'
import { useAuthStore } from '@/stores/auth'
import { accountSnapshot, accountStorageKey, isCurrentAccount } from '@/utils/accountSession'

const props = defineProps<{ turnId: string; refreshVersion?: number;
  scope?: { courseId: number; question: string; options: { section_uid: string; section_name: string }[] } }>()
const router = useRouter(), auth = useAuthStore()
const result = ref<AssistantTurn>(), error = ref(''), busy = ref(false)
const active = ref<AssistantAction>(), prediction = ref('')
const feedback = ref<Awaited<ReturnType<typeof assistantApi.probe>>>()
const started = ref(!props.scope), section = ref('')
type ProbeBody = { request_id: string; action_id: string; prediction: string }
let pendingProbe: ProbeBody | undefined
let shownId = props.turnId, generation = 0
const actions = computed(() => [...(result.value?.actions ?? [])].sort((a, b) =>
  Number(b.id === result.value?.selected_action_id) - Number(a.id === result.value?.selected_action_id)))
const key = () => accountStorageKey('workspace-assistant:v1:' + props.turnId)
const describe = (e: any) => typeof e?.response?.data?.detail === 'string' ? e.response.data.detail
  : '暂未收到结果。可查询已保存结果，无需重新生成建议。'
function persist() {
  try { const storage = key(); if (storage) sessionStorage.setItem(storage, JSON.stringify({ shownId, pendingProbe, started: started.value })) } catch { /* 不影响本次作答。 */ }
}
function guard() {
  const account = accountSnapshot(), epoch = generation
  return () => epoch === generation && isCurrentAccount(account)
}
onScopeDispose(() => { generation++ })
async function restore() {
  if (busy.value || !started.value) return
  const current = guard()
  const revision = props.refreshVersion
  busy.value = true; error.value = ''
  try {
    const saved = await assistantApi.read(shownId)
    if (!current()) return
    result.value = saved
    if (saved.status === 'completed' && pendingProbe) {
      active.value = saved.actions.find(action => action.id === pendingProbe?.action_id && action.kind === 'probe')
      if (active.value) {
        prediction.value = pendingProbe.prediction
        // 相同请求号只读取既有检查回执，不会重复计分，也不会请求模型。
        const receipt = await assistantApi.probe(saved.id, pendingProbe)
        if (current()) feedback.value = receipt
      }
    }
  } catch (e) { if (current()) error.value = describe(e) }
  finally {
    if (current()) {
      busy.value = false
      if (revision !== props.refreshVersion) void restore()
    }
  }
}
watch([() => props.turnId, () => auth.token], () => {
  generation++; busy.value = false; result.value = undefined; active.value = undefined; feedback.value = undefined
  prediction.value = ''; pendingProbe = undefined; shownId = props.turnId; started.value = !props.scope
  try {
    const storage = key(), saved = JSON.parse(storage ? sessionStorage.getItem(storage) ?? '{}' : '{}')
    if (typeof saved.shownId === 'string') shownId = saved.shownId
    if (saved.started === true) started.value = true
    if (saved.pendingProbe?.request_id && saved.pendingProbe.action_id && typeof saved.pendingProbe.prediction === 'string') pendingProbe = saved.pendingProbe
  } catch { /* 仍可读回根回执。 */ }
  void restore()
}, { immediate: true })
watch(() => props.refreshVersion, () => { if (!busy.value) void restore() })

async function start() {
  if (!props.scope || !section.value || busy.value || started.value) return
  const current = guard()
  started.value = true; persist(); busy.value = true; error.value = ''
  try {
    const saved = await assistantApi.ask({ request_id: shownId, course_id: props.scope.courseId,
      section_uid: section.value, question: props.scope.question })
    if (current()) result.value = saved
  } catch (e) { if (current()) error.value = describe(e) }
  finally { if (current()) busy.value = false }
}

async function open(action: AssistantAction) {
  if (busy.value || result.value?.status !== 'completed') return
  if (action.kind === 'probe') {
    active.value = action; prediction.value = ''; feedback.value = undefined; pendingProbe = undefined; persist(); return
  }
  const current = guard()
  busy.value = true; error.value = ''
  try {
    const response = await assistantApi.adopt(result.value.id, action.id)
    if (current() && response.route.path === '/student/plan') await router.push(response.route)
  } catch (e) { if (current()) error.value = describe(e) }
  finally { if (current()) busy.value = false }
}
async function submit() {
  if (busy.value || !result.value || !active.value || !prediction.value.trim()) return
  const current = guard()
  busy.value = true; error.value = ''
  if (!pendingProbe || pendingProbe.prediction !== prediction.value.trim()) pendingProbe = {
    request_id: crypto.randomUUID(), action_id: active.value.id, prediction: prediction.value.trim() }
  persist()
  try {
    const receipt = await assistantApi.probe(result.value.id, pendingProbe)
    if (current()) feedback.value = receipt
  } catch (e) { if (current()) error.value = describe(e) }
  finally { if (current()) busy.value = false }
}
async function followup() {
  if (busy.value || !result.value || !feedback.value) return
  const current = guard(), parent = result.value
  busy.value = true; error.value = ''
  shownId = crypto.randomUUID(); pendingProbe = undefined; persist()
  try {
    const saved = await assistantApi.ask({ request_id: shownId, course_id: parent.course_id, section_uid: parent.section_uid,
      question: '根据我刚提交的检查和当前学习证据，安排下一步学习。', previous_probe: feedback.value.id })
    if (current()) { result.value = saved; active.value = undefined; feedback.value = undefined; prediction.value = '' }
  } catch (e) { if (current()) { result.value = undefined; active.value = undefined; feedback.value = undefined; error.value = describe(e) } }
  finally { if (current()) busy.value = false }
}
</script>

<template>
  <section class="workspace-assistant" aria-label="个人补练建议" aria-live="polite">
    <p v-if="scope && !started">请确认本次补练的小节，再查询你的学习证据。</p>
    <form v-if="scope && !started" @submit.prevent="start">
      <label>本次补练范围<select v-model="section" required><option value="">请选择课程小节</option>
        <option v-for="option in scope.options" :key="option.section_uid" :value="option.section_uid">{{ option.section_name }}</option></select></label>
      <button class="ws-btn" :disabled="!section || busy">按此范围查询补练</button>
    </form>
    <p v-if="result">{{ result.message }}</p>
    <p v-if="result?.status === 'running'">查询仍在进行，稍后点击“查询已保存结果”。刷新不会重新请求模型。</p>
    <p v-if="busy" role="status">正在核对，请稍候…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <div v-if="result?.status === 'completed'" class="assistant-buttons">
      <button v-for="action in actions" :key="action.id" class="ws-btn" :disabled="busy" @click="open(action)">{{ action.label }}</button>
    </div>
    <button v-if="started" class="ws-btn" :disabled="busy" @click="restore">查询已保存结果</button>
    <div v-if="active" class="assistant-probe">
      <p>不计分检查 · 不改变掌握度</p>
      <p>{{ active.question?.description }}</p>
      <p v-if="active.question?.graph">边：{{ active.question.graph.edges.map(edge => edge.join('—')).join('，') }}</p>
      <p>{{ active.question?.question }}</p>
      <form @submit.prevent="submit">
        <label>你的预测<input v-model="prediction" maxlength="40" :disabled="busy" placeholder="先写下你的预测" /></label>
        <button class="ws-btn" :disabled="busy || !prediction.trim()">核对预测</button>
      </form>
      <template v-if="feedback">
        <p>{{ feedback.feedback.correct ? '这次预测正确。' : `这次需要调整，规则复算结果为：${feedback.feedback.expected}` }}</p>
        <p>检查结果已保存；正式练习与独立验证仍需在原任务中完成。</p>
        <button class="ws-btn" :disabled="busy" @click="followup">根据本次检查安排下一步</button>
      </template>
    </div>
  </section>
</template>

<style scoped>
.workspace-assistant{display:grid;gap:12px;line-height:1.8}.workspace-assistant p{margin:0;white-space:pre-wrap}.assistant-buttons,form{display:flex;flex-wrap:wrap;gap:10px;align-items:end}.assistant-probe{display:grid;gap:12px;border-top:1px solid var(--border-color,#ddd);padding-top:16px}label{display:grid;gap:6px}input,select{font:inherit;color:inherit;background:var(--bg-card,#171719);border:1px solid var(--border-color,#555);border-radius:8px;padding:8px;max-width:100%}[role=alert]{color:var(--color-danger,#af3657)}
</style>
