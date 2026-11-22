<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import {
  RuntimeApiError,
  runtimeRequestId,
  teachingRuntimeApi,
  type RuntimeCommand,
  type RuntimeTurnSnapshot,
} from '@/api/teachingRuntime'
import {
  extractRuntimeReply,
  runtimeChatCommand,
  runtimeStatusLabel,
  type RuntimeChatKind,
  type RuntimeTaskContext,
} from './runtimeChat'

const props = defineProps<{
  courseId: number | null
  taskContext?: RuntimeTaskContext | null
}>()
const emit = defineEmits<{
  openHistory: []
  openDiagnosis: [attemptId: string]
}>()

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  at: string
  meta?: string
}

const messages = ref<ChatMessage[]>([])
const draft = ref('')
const kind = ref<RuntimeChatKind>('auto')
const busy = ref(false)
const error = ref('')
const waitId = ref('')
const waitPrompt = ref('')
const waitAnswer = ref('')
const lastStatus = ref('')
const log = ref<HTMLElement | null>(null)

function uid(): string {
  return typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function add(role: ChatMessage['role'], text: string, meta?: string) {
  messages.value.push({
    id: uid(),
    role,
    text,
    at: new Date().toISOString(),
    meta,
  })
  void nextTick(() => {
    if (log.value) log.value.scrollTop = log.value.scrollHeight
  })
}

async function waitForTurn(turnId: string): Promise<RuntimeTurnSnapshot> {
  const deadline = Date.now() + 90000
  let snapshot: RuntimeTurnSnapshot | null = null
  while (Date.now() < deadline) {
    snapshot = await teachingRuntimeApi.snapshot(turnId)
    lastStatus.value = runtimeStatusLabel(snapshot.status)
    if (['finished', 'failed', 'cancelled', 'waiting'].includes(snapshot.status)) return snapshot
    await new Promise(resolve => setTimeout(resolve, 400))
  }
  if (snapshot) return snapshot
  throw new Error('运行时回合超时，请稍后刷新。')
}

function present(snapshot: RuntimeTurnSnapshot) {
  const reply = extractRuntimeReply(snapshot)
  lastStatus.value = runtimeStatusLabel(snapshot.status)
  if (reply.waiting) {
    waitId.value = reply.waitId || ''
    waitPrompt.value = reply.waitPrompt || '请补充信息后继续。'
    add('assistant', `需要补充：${waitPrompt.value}`, '等待恢复')
  } else if (reply.error) {
    error.value = reply.error
  } else if (reply.text) {
    add('assistant', reply.text)
  } else {
    add('assistant', '运行时已完成，但没有返回可展示文本。', '无文本结果')
  }
}

async function runCommand(command: RuntimeCommand, label: string, clearDraft = false) {
  if (busy.value) return
  if (!props.courseId) {
    error.value = '请先选择课程。'
    return
  }
  error.value = ''
  busy.value = true
  waitId.value = ''
  waitPrompt.value = ''
  add('user', label)
  try {
    const accepted = await teachingRuntimeApi.accept({
      course_id: props.courseId,
      request_id: runtimeRequestId('preview-chat'),
      message: label,
      command,
    })
    lastStatus.value = runtimeStatusLabel(accepted.status)
    const snapshot = await waitForTurn(accepted.turn_id)
    present(snapshot)
    if (clearDraft) draft.value = ''
  } catch (exc) {
    error.value = exc instanceof RuntimeApiError ? exc.message : String(exc)
  } finally {
    busy.value = false
  }
}

async function send() {
  const content = draft.value.trim()
  if (!content) return
  await runCommand(runtimeChatCommand(kind.value, content), content, true)
}

function readEvidence() {
  const sectionUid = props.taskContext?.sectionUid
  if (sectionUid) {
    void runCommand(
      { kind: 'read_learning_evidence', arguments: { section_uid: sectionUid } },
      '读取本人小节证据',
    )
  }
}

function readSource() {
  const sectionUid = props.taskContext?.sectionUid
  if (sectionUid) {
    void runCommand(
      { kind: 'read_visible_source', arguments: { section_uid: sectionUid } },
      '读取本节可见教材',
    )
  }
}

function listRuns() {
  void runCommand({ kind: 'list_resumable_runs', arguments: {} }, '查本人可续接任务')
}

function openDiagnosis() {
  const attemptId = props.taskContext?.attemptId
  if (attemptId) emit('openDiagnosis', attemptId)
}

function openHistory() {
  emit('openHistory')
}

async function resumeWait() {
  const answer = waitAnswer.value.trim()
  if (!answer || !waitId.value || busy.value) return
  busy.value = true
  error.value = ''
  try {
    const resumed = await teachingRuntimeApi.resume(waitId.value, {
      request_id: runtimeRequestId('preview-chat-resume'),
      answer,
    })
    waitId.value = ''
    waitPrompt.value = ''
    waitAnswer.value = ''
    const snapshot = await waitForTurn(resumed.turn_id)
    present(snapshot)
  } catch (exc) {
    error.value = exc instanceof RuntimeApiError ? exc.message : String(exc)
  } finally {
    busy.value = false
  }
}

function reset() {
  messages.value = []
  error.value = ''
  waitId.value = ''
  waitPrompt.value = ''
  lastStatus.value = ''
}

watch(() => props.courseId, () => reset())
</script>

<template>
  <section class="runtime-chat" aria-label="运行时对话预览">
    <header class="runtime-chat-head">
      <div>
        <p class="runtime-chat-eyebrow">Phase 1 预览</p>
        <h2>运行时对话</h2>
        <p class="runtime-chat-sub">预览中旧主对话记录默认隐藏；学习目标输入框保留在下方，任务内旧记录可点右上角“旧对话/记录”，目标、路线、阅读、练习和验证仍由旧工作台负责。</p>
      </div>
      <div class="runtime-chat-actions">
        <span class="runtime-chat-status" role="status">{{ busy ? '执行中…' : (lastStatus || '待发送') }}</span>
        <router-link class="runtime-chat-link" to="/student/runtime">调试页</router-link>
        <router-link class="runtime-chat-link" to="/student/plan?entry=legacy">退出预览</router-link>
        <button type="button" class="runtime-chat-icon" title="清空本次预览" @click="reset">清空</button>
      </div>
    </header>

    <section v-if="props.taskContext" class="runtime-task" aria-label="运行时任务上下文">
      <div class="runtime-task-head">
        <strong>{{ props.taskContext.goal }}</strong>
        <span>{{ props.taskContext.status }} · {{ props.taskContext.activityTitle || '无当前活动' }}</span>
      </div>
      <div class="runtime-task-actions">
        <button type="button" :disabled="busy || !props.taskContext.sectionUid" @click="readEvidence">读本人证据</button>
        <button type="button" :disabled="busy || !props.taskContext.sectionUid" @click="readSource">读可见教材</button>
        <button type="button" :disabled="busy" @click="listRuns">查可续接任务</button>
        <button type="button" :disabled="!props.taskContext.attemptId" @click="openDiagnosis">打开诊断</button>
        <button type="button" @click="openHistory">打开任务历史</button>
      </div>
      <small>这些是运行时只读动作或旧工作台抽屉；求助/换题/提交等写动作仍不在这里放开。</small>
    </section>

    <div ref="log" class="runtime-chat-log" role="log" aria-live="polite">
      <p v-if="!messages.length" class="runtime-chat-empty">
        先问一个知识点或让运行时读一条证据。它不会创建任务、判分或写掌握度。
      </p>
      <article v-for="item in messages" :key="item.id" class="runtime-chat-message" :class="item.role">
        <strong>{{ item.role === 'user' ? '你' : '运行时' }}</strong>
        <p>{{ item.text }}</p>
        <small v-if="item.meta">{{ item.meta }}</small>
      </article>
    </div>

    <p v-if="error" class="runtime-chat-error" role="alert">{{ error }}</p>
    <div v-if="waitId" class="runtime-chat-wait">
      <p>{{ waitPrompt }}</p>
      <div class="runtime-chat-row">
        <input v-model="waitAnswer" :disabled="busy" placeholder="补充回答后继续" @keyup.enter="resumeWait">
        <button type="button" :disabled="busy || !waitAnswer.trim()" @click="resumeWait">继续</button>
      </div>
    </div>

    <form class="runtime-chat-composer" @submit.prevent="send">
      <div class="runtime-chat-row">
        <select v-model="kind" :disabled="busy" aria-label="运行时动作">
          <option value="auto">自动（教学运行时）</option>
          <option value="note">记录备注</option>
        </select>
        <input v-model="draft" :disabled="busy || !courseId" maxlength="4000"
          placeholder="问运行时：例如“给我一个 BFS 的提示”" aria-label="运行时对话输入">
        <button type="submit" :disabled="busy || !draft.trim() || !courseId">发送</button>
      </div>
      <small>
        当前课程：{{ courseId ?? '未选择' }}。运行时开关未开启时，回复可能是只读安全回执。
      </small>
    </form>
  </section>
</template>

<style scoped>
.runtime-chat {
  border: 1px solid var(--aly-border, #313244);
  border-radius: 14px;
  background: var(--aly-panel, #181825);
  padding: 14px;
  margin-bottom: 16px;
}
.runtime-chat-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }
.runtime-chat-eyebrow { margin: 0 0 2px; font-size: 11px; letter-spacing: .08em; color: var(--aly-muted, #a6adc8); text-transform: uppercase; }
.runtime-chat h2 { margin: 0; font-size: 16px; }
.runtime-chat-sub { margin: 4px 0 0; color: var(--aly-muted, #a6adc8); font-size: 12px; }
.runtime-chat-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.runtime-chat-status { font-size: 12px; color: var(--aly-muted, #a6adc8); }
.runtime-chat-link, .runtime-chat-icon { font-size: 12px; color: var(--aly-accent, #f5c2e7); background: transparent; border: 0; cursor: pointer; text-decoration: underline; }
.runtime-task { border: 1px solid var(--aly-border, #313244); border-radius: 10px; padding: 10px; margin-top: 10px; background: rgba(255,255,255,.03); }
.runtime-task-head { display: flex; justify-content: space-between; gap: 10px; font-size: 13px; }
.runtime-task-head span { color: var(--aly-muted, #a6adc8); }
.runtime-task-actions { display: flex; gap: 6px; flex-wrap: wrap; margin: 8px 0; }
.runtime-task-actions button { padding: 5px 9px; border-radius: 7px; border: 1px solid var(--aly-border, #313244); background: transparent; color: inherit; font-size: 12px; }
.runtime-task-actions button:disabled { opacity: .45; }
.runtime-task small { color: var(--aly-muted, #a6adc8); font-size: 11px; }
.runtime-chat-log { max-height: 260px; overflow: auto; display: flex; flex-direction: column; gap: 8px; margin: 10px 0; }
.runtime-chat-empty { color: var(--aly-muted, #a6adc8); font-size: 13px; margin: 0; }
.runtime-chat-message { border-radius: 10px; padding: 8px 10px; background: rgba(255,255,255,.04); }
.runtime-chat-message.user { background: rgba(245,194,231,.10); }
.runtime-chat-message strong { font-size: 11px; color: var(--aly-muted, #a6adc8); }
.runtime-chat-message p { margin: 3px 0; white-space: pre-wrap; }
.runtime-chat-message small { color: var(--aly-muted, #a6adc8); }
.runtime-chat-error { color: #f38ba8; font-size: 13px; }
.runtime-chat-wait { border-left: 3px solid #f9e2af; padding-left: 10px; margin: 8px 0; }
.runtime-chat-row { display: flex; gap: 8px; }
.runtime-chat-row input, .runtime-chat-row select { min-width: 0; flex: 1; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--aly-border, #313244); background: #11111b; color: inherit; }
.runtime-chat-row select { flex: 0 0 170px; }
.runtime-chat-row button { padding: 8px 14px; border-radius: 8px; border: 1px solid var(--aly-border, #313244); background: var(--aly-accent, #f5c2e7); color: #11111b; font-weight: 600; }
.runtime-chat-row button:disabled { opacity: .5; }
.runtime-chat-composer small { display: block; margin-top: 6px; color: var(--aly-muted, #a6adc8); }
@media (max-width: 640px) {
  .runtime-chat-head { flex-direction: column; }
  .runtime-chat-row { flex-wrap: wrap; }
  .runtime-chat-row select { flex: 1 1 100%; }
}
</style>
