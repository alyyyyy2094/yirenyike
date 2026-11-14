<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { Send, X } from 'lucide-vue-next'
import type { LearningTutoring } from '@/api/learningRuns'
import { displayActivityTitle } from './displayTitle'
import LearningTutoringHistory from './LearningTutoringHistory.vue'
import TutoringDiagnosticCheck from './TutoringDiagnosticCheck.vue'
import { matchesTutoringMode, tutoringAvailability, tutoringMode } from './tutoringFeedback'
import { useLearningWorkspaceContext } from './workspaceContext'

const props = defineProps<{ inline?: boolean }>()
const {
  currentRun, tutoringActivity, questions, relatedSources, tutorDisabled,
  followup, retryTutoring, tutorsFor, pending, busy, reading, error,
  tasks, closeTutoringDrawer, modeLabels,
} = useLearningWorkspaceContext()

const activity = tutoringActivity
const mode = computed(() => currentRun.value && activity.value ? tutoringMode(currentRun.value, activity.value) : null)
const records = computed(() => activity.value ? tutorsFor(activity.value.id) : [])
const draftKey = computed(() => activity.value ? [activity.value.id, activity.value.attempt?.id ?? '', mode.value ?? ''].join(':') : '')
const draft = computed({
  get: () => questions.value[draftKey.value] ?? '',
  set: value => { if (draftKey.value) questions.value[draftKey.value] = value },
})
const replyId = ref<string | null>(null)
const newQuestion = ref(false)
const compatible = computed(() => activity.value ? records.value.filter(record => matchesTutoringMode(record, activity.value!, mode.value)) : [])
const latestReply = computed(() => [...compatible.value].reverse().find(record => record.status === 'completed' && record.result))
const reply = computed(() => newQuestion.value ? undefined :
  compatible.value.find(record => record.id === replyId.value && record.status === 'completed' && record.result) ?? latestReply.value)
const availability = computed(() => activity.value ? tutoringAvailability(currentRun.value, activity.value.id) : '')
const targetPath = computed(() => {
  const item = activity.value
  if (!item) return ''
  return item.attempt ? '/learning/attempts/' + item.attempt.id + '/tutor' : '/learning/activities/' + item.id + '/tutor'
})
const pendingHere = computed(() => !!targetPath.value && pending.value?.path === targetPath.value)
const pendingRecord = computed(() => [...compatible.value].reverse().find(record => record.status === 'pending'))
const pendingFresh = ref(false)
watch(pendingRecord, (record, _, cleanup) => {
  const remaining = record ? Date.parse(record.created_at) + 90_000 - Date.now() : 0
  pendingFresh.value = remaining > 0
  if (pendingFresh.value) {
    const timer = setTimeout(() => { pendingFresh.value = false }, remaining)
    cleanup(() => clearTimeout(timer))
  }
}, { immediate: true })
const canCompose = computed(() => !!activity.value && !!mode.value && !tutorDisabled(activity.value.id) && !pendingFresh.value)
const submitting = ref(false)
const sending = computed(() => submitting.value || (pendingHere.value && busy.value))
const outgoing = computed(() => {
  const question = pendingHere.value && busy.value ? pending.value?.body.student_question : null
  return typeof question === 'string' && !pendingFresh.value ? question : ''
})
const attemptWarning = computed(() => mode.value === 'hint' && activity.value?.mode === 'independent_check'
  ? (activity.value.attempt?.assisted
    ? '这题已使用帮助，作答后系统会换新题做独立验证。'
    : '发送提示请求后，本题会记为辅助练习；作答后系统会换一道新题做独立验证。')
  : '')
const starter = computed(() => ({
  reading: '能用一个例子解释这段内容吗？',
  hint: '这一步该先看什么？请给我一个思考方向。',
  submitted: '能结合我的答案讲讲这题吗？',
}[mode.value ?? 'reading']))
const placeholder = computed(() => mode.value === 'hint' ? '说说你卡在哪一步…' :
  mode.value === 'submitted' ? '说说你想回顾的地方…' : '问问这段内容…')
const input = ref<HTMLTextAreaElement | null>(null)
const scroll = ref<HTMLElement | null>(null)
const localError = ref('')

watch(draftKey, () => { replyId.value = null; newQuestion.value = false; localError.value = '' })
watch(() => [records.value.length, records.value[records.value.length - 1]?.status, sending.value], async () => {
  await nextTick()
  if (scroll.value && !props.inline) scroll.value.scrollTop = scroll.value.scrollHeight
}, { immediate: true, flush: 'post' })

function replyTo(record: LearningTutoring) {
  if (!compatible.value.includes(record)) return
  newQuestion.value = false
  replyId.value = record.id
  input.value?.focus()
}

async function submit(question = draft.value) {
  const item = activity.value
  const selectedMode = mode.value
  const text = question.trim()
  if (!item || !selectedMode || !text || !canCompose.value || sending.value) return
  const key = draftKey.value
  const previousDraft = draft.value
  const parent = reply.value
  localError.value = ''
  submitting.value = true
  try {
    const result = parent ? await followup(parent, text) : await tasks.tutor(
      item.attempt?.id ?? item.id, item.attempt ? 'attempts' : 'activities',
      selectedMode === 'hint' ? 'hint' : 'explanation', text, relatedSources.value)
    if (result && key === draftKey.value) {
      if (draft.value === previousDraft) draft.value = ''
      replyId.value = null
      newQuestion.value = false
    } else if (key === draftKey.value) {
      if (!draft.value) draft.value = text
      if (!pendingHere.value) localError.value = error.value || '这次没能发送，请再试一次。'
    }
  } finally { submitting.value = false }
}

async function retry(record: LearningTutoring) {
  if (!canCompose.value || sending.value || !compatible.value.includes(record)) return
  localError.value = ''
  submitting.value = true
  try {
    const result = await retryTutoring(record)
    if (!result && !pendingHere.value) localError.value = error.value || '这次没能发送，请再试一次。'
  } finally { submitting.value = false }
}
</script>

<template>
  <section :class="inline ? 'ws-card inline-tutor' : 'ws-drawer tutor-drawer'"
    :role="inline ? undefined : 'dialog'" :aria-modal="inline ? undefined : true"
    :tabindex="inline ? -1 : undefined" aria-label="AI 辅导">
    <header class="ws-drawer-head">
      <div class="tutor-heading">
        <p class="ws-eyebrow">AI 辅导</p>
        <h2 v-if="activity">{{ displayActivityTitle(activity.title) }}</h2>
        <h2 v-else>当前内容</h2>
        <p v-if="activity" class="tutor-context">{{ mode === 'submitted' ? '已提交作答 · 讲解' : modeLabels[activity.mode] }}</p>
      </div>
      <button class="ws-icon-btn" aria-label="关闭辅导" @click="closeTutoringDrawer"><X :size="18" /></button>
    </header>

    <div ref="scroll" class="ws-drawer-body tutor-scroll" role="log" aria-label="辅导对话" tabindex="0">
      <template v-if="activity && currentRun">
        <p v-if="!records.length" class="tutor-empty">{{ mode === 'hint' ? '我可以提示思路。你卡在哪一步？' :
          mode === 'submitted' ? '可以一起回顾这次作答。你想先看哪里？' :
          mode === 'reading' ? '我们一起看这段内容。哪一步让你卡住了？' : '这个活动还没有辅导记录。' }}</p>
        <LearningTutoringHistory :records="records" :replyable="compatible" :disabled="!canCompose || sending"
          :show-examples="mode === 'reading' || mode === 'submitted'"
          @followup="replyTo" @retry="retry" />
        <TutoringDiagnosticCheck v-if="!inline && mode === 'submitted' && activity.diagnostic_check && activity.attempt"
          :key="activity.attempt.id" :attempt-id="activity.attempt.id" />
        <p v-if="outgoing" class="tutor-outgoing"><small>你</small>{{ outgoing }}</p>
        <p v-if="sending && !pendingFresh" class="tutor-empty" role="status">正在准备回复…</p>
      </template>
      <p v-else class="ws-muted">请先选择要辅导的学习活动。</p>
    </div>

    <form v-if="activity && currentRun" class="tutor-composer" @submit.prevent="submit()">
      <p v-if="attemptWarning" id="tutor-help-warning" class="tutor-warning">{{ attemptWarning }}</p>
      <p v-if="pendingHere && !busy" class="tutor-warning" role="alert">
        上一次发送结果还未确认。<button type="button" class="tutor-link" @click="tasks.retry">重试同一次发送</button>
      </p>
      <p v-else-if="pendingFresh && !sending" class="tutor-context">
        正在等待已发送的回复。<button type="button" class="tutor-link" :disabled="reading" @click="tasks.readCurrent">读取最新对话</button>
      </p>
      <p v-else-if="pendingRecord && !sending" class="tutor-context">
        上一条回复还未确认。<button type="button" class="tutor-link" :disabled="reading" @click="tasks.readCurrent">读取最新对话</button>
        也可以主动发送新请求，新请求会使用一次辅导额度。
      </p>
      <p v-else-if="!mode && !availability" class="tutor-context">可查看已保存的对话。进入当前活动或等作答结果同步后可提问。</p>
      <p v-if="localError && !pendingHere" class="tutor-warning" role="alert">{{ localError }}</p>
      <template v-if="mode">
        <div v-if="reply || newQuestion" class="tutor-reply">
          <span v-if="reply">追问：{{ reply.student_question }}</span>
          <span v-else>新问题</span>
          <button v-if="reply" type="button" class="tutor-link" @click="newQuestion = true">另问一个</button>
          <button v-else-if="latestReply" type="button" class="tutor-link" @click="newQuestion = false">继续追问</button>
        </div>
        <button v-if="!records.length && !draft && canCompose && !sending" type="button" class="tutor-starter" @click="submit(starter)">{{ starter }}</button>
        <div class="tutor-input-row">
          <textarea ref="input" v-model="draft" aria-label="输入辅导问题" :aria-describedby="attemptWarning ? 'tutor-help-warning' : undefined"
            :placeholder="placeholder" :disabled="!canCompose || sending" maxlength="1000" rows="2" />
          <button class="ws-btn primary" type="submit" :disabled="!canCompose || sending || !draft.trim()">
            <Send :size="15" />{{ sending ? '发送中' : '发送' }}
          </button>
        </div>
      </template>
      <div class="tutor-meta">
        <label v-if="mode && mode !== 'hint'"><input v-model="relatedSources" type="checkbox" :disabled="sending || !canCompose" /> 参考相关资料</label>
        <small v-if="availability">{{ availability }}</small>
      </div>
    </form>
  </section>
</template>

<style scoped>
.tutor-heading { min-width: 0; overflow-wrap: anywhere; }
.tutor-context { margin: 4px 0 0; color: var(--text-secondary); font-size: 12px; }
.tutor-scroll { padding-bottom: 14px; overscroll-behavior: contain; }
.tutor-empty { width: fit-content; max-width: 90%; margin: 0 0 14px; padding: 10px 14px; border-radius: 12px 12px 12px 3px; background: var(--bg-container); }
.tutor-outgoing { width: fit-content; max-width: 86%; margin: 0 0 10px auto; padding: 9px 13px; border-radius: 12px 12px 3px 12px; background: var(--accent-soft); overflow-wrap: anywhere; }
.tutor-outgoing small { display: block; color: var(--text-secondary); }
.tutor-composer { flex: 0 0 auto; display: grid; gap: 7px; padding: 10px 18px max(12px, env(safe-area-inset-bottom)); border-top: 1px solid var(--bg-divider); background: var(--bg-secondary); }
.tutor-input-row, .tutor-reply, .tutor-meta { display: flex; align-items: center; gap: 8px; min-width: 0; }
.tutor-input-row { align-items: end; }
.tutor-input-row textarea { flex: 1; width: 100%; min-width: 0; resize: vertical; max-height: 10em; }
.tutor-reply { justify-content: space-between; color: var(--text-secondary); font-size: 12px; }
.tutor-reply span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.tutor-meta { flex-wrap: wrap; color: var(--text-secondary); font-size: 12px; }
.tutor-meta label { white-space: nowrap; }
.tutor-warning { margin: 0; padding: 5px 8px; border-left: 2px solid var(--color-primary); font-size: 12px; color: var(--text-primary); }
.tutor-link, .tutor-starter { font: inherit; cursor: pointer; color: var(--color-primary); }
.tutor-link { padding: 0; border: 0; background: transparent; white-space: nowrap; }
.tutor-starter { justify-self: start; padding: 5px 9px; border: 1px solid var(--bg-divider); background: var(--bg-container); border-radius: 8px; font-size: 12px; text-align: left; }
.inline-tutor { margin: 14px 0; scroll-margin-top: 16px; }
.inline-tutor .ws-drawer-head { padding: 0 0 12px; }
.inline-tutor .tutor-scroll { padding: 12px 0; }
.inline-tutor .tutor-composer { background: transparent; padding: 10px 0 0; }
@media (max-width: 600px) {
  .tutor-composer { padding-inline: 12px; }
  .tutor-input-row textarea { font-size: 16px; }
}
</style>
