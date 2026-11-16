<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { fetchCourses, type Course } from '@/api/practice'
import { studyPlanApi, type SectionStatus } from '@/api/studyPlan'
import { assistantApi, type AssistantAction, type AssistantAsk, type AssistantTurn } from '@/api/learningAssistant'

const route = useRoute(), router = useRouter(), auth = useAuthStore()
const courses = ref<Course[]>([]), sections = ref<SectionStatus[]>([])
const courseId = ref(0), sectionUid = ref(''), question = ref('我总在 BFS 入队时忘记标记，带我补一下。')
const result = ref<AssistantTurn | null>(null), error = ref(''), busy = ref(false), loading = ref(false)
const activeProbe = ref<AssistantAction | null>(null), prediction = ref('')
const probeResult = ref<Awaited<ReturnType<typeof assistantApi.probe>> | null>(null)
let epoch = 0
let pending: AssistantAsk | null = null
let pendingProbe: { request_id: string; action_id: string; prediction: string } | null = null
const actions = computed(() => [...(result.value?.actions || [])].sort((a, b) =>
  Number(b.id === result.value?.selected_action_id) - Number(a.id === result.value?.selected_action_id)))
const labels: Record<string, string> = { read_learning_evidence: '核对本人学习证据', list_resumable_runs: '查找可以继续的任务',
  find_reference: '查教材来源', find_exercise: '找对应题型', simulate_example: '准备规则检查题', resolve_learning_target: '核对可用资源和任务入口' }
const message = (e: any) => typeof e?.response?.data?.detail === 'string' ? e.response.data.detail : '请求未完成，请查询已保存的结果；不要反复生成。'
onBeforeUnmount(() => { epoch++ })
function clearTurn() {
  result.value = null; activeProbe.value = null; probeResult.value = null; pending = null; pendingProbe = null
  void router.replace({ path: '/student/agent' })
}

async function loadCourses() {
  const current = ++epoch
  loading.value = true; error.value = ''
  try {
    const rows = await fetchCourses()
    if (current !== epoch) return
    courses.value = rows; courseId.value = rows[0]?.course_id || 0
  } catch (e) { if (current === epoch) error.value = message(e) }
  finally { if (current === epoch) loading.value = false }
}
watch(courseId, async value => {
  const current = ++epoch
  sections.value = []; sectionUid.value = ''; error.value = ''; pending = null
  if (!value) return
  loading.value = true
  try {
    const status = await studyPlanApi.courseStatus(value)
    if (current !== epoch) return
    sections.value = status.chapters.flatMap(chapter => chapter.sections)
    sectionUid.value = sections.value.find(section => section.section_name.startsWith('6.3'))?.section_uid || sections.value[0]?.section_uid || ''
  } catch (e) { if (current === epoch) error.value = message(e) }
  finally { if (current === epoch) loading.value = false }
})
watch(() => auth.token, () => {
  epoch++; result.value = null; activeProbe.value = null; probeResult.value = null; pending = null; pendingProbe = null
  busy.value = false; error.value = ''; sections.value = []; courseId.value = 0
  void router.replace({ path: '/student/agent' }); void loadCourses()
})

async function ask(previousProbe?: string) {
  if (busy.value || loading.value || !courseId.value || !sectionUid.value || !question.value.trim()) return
  const current = epoch
  busy.value = true; error.value = ''; activeProbe.value = null; probeResult.value = null
  pending = { request_id: crypto.randomUUID(), course_id: courseId.value, section_uid: sectionUid.value,
    question: question.value.trim(), ...(previousProbe ? { previous_probe: previousProbe } : {}) }
  await router.replace({ path: '/student/agent', query: { turn: pending.request_id } })
  try {
    const saved = await assistantApi.ask(pending)
    if (current === epoch) result.value = saved
  } catch (e) { if (current === epoch) error.value = message(e) }
  finally { if (current === epoch) busy.value = false }
}
async function restore() {
  const id = typeof route.query.turn === 'string' ? route.query.turn : pending?.request_id
  if (!id || busy.value) return
  const current = epoch
  busy.value = true; error.value = ''
  try {
    const saved = await assistantApi.read(id)
    if (current === epoch) result.value = saved
  } catch (e) { if (current === epoch) error.value = message(e) }
  finally { if (current === epoch) busy.value = false }
}
async function adopt(action: AssistantAction) {
  if (busy.value || result.value?.status !== 'completed') return
  if (action.kind === 'probe') { activeProbe.value = action; prediction.value = ''; probeResult.value = null; pendingProbe = null; return }
  const current = epoch
  busy.value = true; error.value = ''
  try {
    const value = await assistantApi.adopt(result.value.id, action.id)
    if (current === epoch && value.route.path === '/student/plan') await router.push(value.route)
  } catch (e) { if (current === epoch) error.value = message(e) }
  finally { if (current === epoch) busy.value = false }
}
async function submitProbe() {
  if (busy.value || !result.value || !activeProbe.value || !prediction.value.trim()) return
  const current = epoch
  busy.value = true; error.value = ''
  if (!pendingProbe || pendingProbe.prediction !== prediction.value.trim()) pendingProbe = {
    request_id: crypto.randomUUID(), action_id: activeProbe.value.id, prediction: prediction.value.trim() }
  try {
    const saved = await assistantApi.probe(result.value.id, pendingProbe)
    if (current === epoch) probeResult.value = saved
  } catch (e) { if (current === epoch) error.value = message(e) }
  finally { if (current === epoch) busy.value = false }
}
onMounted(async () => { await loadCourses(); if (route.query.turn) await restore() })
</script>

<template>
  <main class="assistant-page">
    <header><p class="eyebrow">一人一课 · 学习助手</p><h1>先看你的情况，再决定怎么学</h1>
      <p>查证据、找练习、接续任务。建议由 AI 提出，资源与学习结果由系统核对。</p></header>
    <section class="assistant-card">
      <div class="selectors"><label>课程<select v-model="courseId" :disabled="busy || loading" @change="clearTurn"><option v-for="course in courses" :key="course.course_id" :value="course.course_id">{{ course.course_name }}</option></select></label>
        <label>本次学习范围<select v-model="sectionUid" :disabled="busy || loading" @change="clearTurn"><option v-for="section in sections" :key="section.section_uid" :value="section.section_uid">{{ section.section_name }}</option></select></label></div>
      <p v-if="loading" role="status">正在读取可见课程和小节…</p><p v-else-if="!courses.length">还没有可用课程，请先导入或选择课程资料。</p>
      <label>你希望解决什么问题？<textarea v-model="question" maxlength="1000" rows="3" :disabled="busy" placeholder="例如：我总在 BFS 入队时忘记标记，带我补一下。" /></label>
      <p class="note">会读取本范围内你的错题、卡点及任务进度。个性化关闭时不会发送这些记录；每日最多 8 次，失败也计入。</p>
      <div class="buttons"><button class="primary" :disabled="busy || loading || !sectionUid || !question.trim()" @click="ask()">{{ busy ? '正在查询，请稍候…' : '根据证据给我建议' }}</button>
        <button v-if="route.query.turn" :disabled="busy" @click="restore">查询已保存结果</button><button @click="router.push('/student/plan')">继续原学习任务</button></div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
    </section>
    <section v-if="result" class="assistant-card" aria-live="polite"><p class="eyebrow">{{ result.section_name }} · {{ result.status === 'completed' ? '本次建议' : '请求状态' }}</p><h2>{{ result.message }}</h2>
      <p v-if="result.status === 'running'" class="note">结果已保存，查询不会重新调用模型。若请求中断，请稍后查询状态。</p>
      <div v-if="result.status === 'completed'" class="buttons"><button v-for="action in actions" :key="action.id" :class="{ primary: action.id === result.selected_action_id }" :disabled="busy" @click="adopt(action)">{{ action.label }}</button></div>
      <details><summary>查看工具调用记录（{{ result.trace.length }} 步）</summary><ol><li v-for="(step, index) in result.trace" :key="index">{{ labels[step.tool] || step.tool }}</li></ol><p class="note">这里只展示已执行的工具步骤，不展示模型内部推理。</p></details>
    </section>
    <section v-if="activeProbe" class="assistant-card"><p class="eyebrow">不计分检查 · 不改变掌握度</p><p>{{ activeProbe.question?.description }}</p>
      <p v-if="activeProbe.question?.graph">边：{{ activeProbe.question.graph.edges.map(edge => edge.join('—')).join('，') }}</p><h2>{{ activeProbe.question?.question }}</h2>
      <form class="buttons" @submit.prevent="submitProbe"><input v-model="prediction" maxlength="40" aria-label="你的预测" placeholder="先写下你的预测" :disabled="busy" /><button class="primary" :disabled="busy || !prediction.trim()">核对预测</button></form>
      <div v-if="probeResult"><p>{{ probeResult.feedback.correct ? '这次预测正确。' : `这次需要调整，规则复算结果为：${probeResult.feedback.expected}` }}</p><p class="note">这是一道检查题，不能替代正式任务的独立验证。</p><button :disabled="busy" @click="ask(probeResult.id)">根据本次检查再给建议</button></div>
    </section>
  </main>
</template>

<style scoped>
.assistant-page{max-width:960px;margin:auto;padding:32px 24px 80px;color:var(--text-main,#292733)}header{margin-bottom:28px}h1{font-size:clamp(24px,4vw,34px);line-height:1.35;margin:10px 0}header>p:last-child,.note{color:var(--text-muted,#76717e);line-height:1.8}.eyebrow{font-size:13px;color:var(--text-muted,#76717e)}.assistant-card{background:var(--bg-card,#fff);border:1px solid var(--border-color,#e8e3e8);border-radius:18px;padding:24px;margin-bottom:20px}.selectors{display:grid;grid-template-columns:1fr 2fr;gap:18px;margin-bottom:20px}label{display:block;font-size:14px;line-height:1.7}input,textarea,select{box-sizing:border-box;display:block;width:100%;margin:8px 0;padding:12px;border-radius:10px;border:1px solid var(--border-color,#ddd5df);background:var(--bg-main,#faf8fb);color:inherit;font:inherit}h2{font-size:18px;line-height:1.8;font-weight:600;white-space:pre-wrap}.buttons{display:flex;gap:12px;flex-wrap:wrap;margin-top:16px}.buttons input{max-width:360px;margin:0}button{border:1px solid var(--border-color,#dcd4de);border-radius:10px;padding:11px 16px;background:var(--bg-card,#fff);color:inherit;cursor:pointer;font:inherit}.primary{background:#efbfd4;color:#362439;border-color:#efbfd4}button:disabled{opacity:.55;cursor:wait}.error{color:#ae344e;line-height:1.7}.note{font-size:13px}details{margin-top:20px;font-size:14px;line-height:1.9}summary{cursor:pointer}button:focus-visible,select:focus-visible,input:focus-visible,textarea:focus-visible{outline:3px solid #d989ac;outline-offset:3px}@media(max-width:600px){.assistant-page{padding:22px 14px}.assistant-card{padding:18px}.selectors{grid-template-columns:1fr;gap:8px}.buttons{gap:8px}}
</style>
