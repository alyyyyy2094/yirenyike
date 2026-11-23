<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import {
  RuntimeApiError,
  runtimeRequestId,
  teachingRuntimeApi,
  type RuntimeCommand,
  type RuntimeCapability,
  type RuntimeTraceEntry,
  type RuntimeTurnSnapshot,
  type RuntimeUsage,
  type RuntimeWaitOption,
} from '@/api/teachingRuntime'
import {
  capabilityLabel,
  extractRuntimeReply,
  formalCommandForAction,
  isEchoedAnswer,
  runtimeChatCommand,
  runtimeStatusLabel,
  runtimeSubmitAnswer,
  type RuntimeChatKind,
  type RuntimeFormalAction,
  type RuntimeTaskContext,
  type RuntimeToolResult,
} from './runtimeChat'
import { getMethod, listMethods, type MethodDetail, type MethodSummary } from '@/api/learningMethods'
import ShortestPathDrawing from '@/features/learning-runs/ShortestPathDrawing.vue'
import MethodVisual from '@/features/learning-runs/MethodVisual.vue'
import ExampleVisual from '@/features/learning-runs/ExampleVisual.vue'
import LinkedListVisual from '@/features/learning-runs/LinkedListVisual.vue'
import GraphCanvas from '@/features/learning-runs/GraphCanvas.vue'
import TreeCanvas from '@/features/learning-runs/TreeCanvas.vue'
import StructureTableEditor from '@/features/learning-runs/StructureTableEditor.vue'
import RandomExampleCard from '@/features/learning-runs/RandomExampleCard.vue'
import type { VisualSpec } from '@/api/learningExamples'
import MasteryStageView from '@/features/learning-runs/MasteryStageView.vue'
import RuntimeWaitCard from './RuntimeWaitCard.vue'
import RuntimeTracePanel from './RuntimeTracePanel.vue'
import LearningHistoryPanel from './LearningHistoryPanel.vue'
import ManualExampleForm from './ManualExampleForm.vue'
import { manualAlgorithmLabel, type ManualExamplePayload } from './manualExample'

const props = defineProps<{
  courseId: number | null
  taskContext?: RuntimeTaskContext | null
}>()
const emit = defineEmits<{
  openHistory: []
  openDiagnosis: [attemptId: string]
  taskChanged: []
}>()

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  at: string
  meta?: string
  tool?: RuntimeToolResult | null
  method?: MethodDetail | null
  linkedList?: string[] | null
  capability?: string
  trace?: RuntimeTraceEntry[]
  usage?: RuntimeUsage | null
}

const messages = ref<ChatMessage[]>([])
const draft = ref('')
const kind = ref<RuntimeChatKind>('auto')
const capability = ref('auto')
const capabilities = ref<RuntimeCapability[]>([])
const capabilityState = ref<Record<string, unknown>>({})
const busy = ref(false)
const error = ref('')
const waitId = ref('')
const waitPrompt = ref('')
const waitOptions = ref<RuntimeWaitOption[]>([])
const waitAllowFreeText = ref(true)
const waitFreeTextLabel = ref('以上都不合适，自己说')
const canvasTab = ref<'graph' | 'tree' | 'structure'>('graph')
const lastStatus = ref('')
const lastStrategy = ref('')
const currentCapabilityText = computed(() => capabilityLabel(String(capabilityState.value.capability || capability.value)))
const log = ref<HTMLElement | null>(null)
const formalEnabled = ref(false)
const formalPending = ref<RuntimeFormalAction | ''>('')
const formalActions: Array<{ action: RuntimeFormalAction; label: string; needsAttempt: boolean }> = [
  { action: 'submit', label: '提交答案', needsAttempt: true },
  { action: 'help', label: '求助', needsAttempt: true },
  { action: 'replace', label: '换验证题', needsAttempt: true },
  { action: 'retry_practice', label: '错后补练', needsAttempt: true },
  { action: 'pause', label: '暂停任务', needsAttempt: false },
  { action: 'resume', label: '继续任务', needsAttempt: false },
  { action: 'end', label: '结束任务', needsAttempt: false },
]
const submitChoice = ref('')
const submitFields = reactive<Record<string, string>>({})
const submitTreeOrder = ref('')
const submitText = ref('')
const submitAnswer = computed(() => {
  const context = props.taskContext
  if (!context) return ''
  return runtimeSubmitAnswer(context, {
    choice: submitChoice.value,
    fields: submitFields,
    treeOrder: submitTreeOrder.value,
    text: submitText.value,
  })
})
const emptyPrompt = computed(() => props.taskContext ? '关于当前任务，想先做什么？' : '有什么可以帮你？')
const submitFieldLabels = computed(() => props.taskContext?.answerFields ?? [])
const submitOptions = computed(() => props.taskContext?.answerOptions ?? [])
const submitReady = computed(() => {
  const context = props.taskContext
  if (!context) return false
  if (context.answerFormat === 'fields' && submitFieldLabels.value.length) {
    return submitFieldLabels.value.every(label => (submitFields[label] ?? '').trim())
  }
  if (context.answerFormat === 'tree_order') return !!submitTreeOrder.value.trim()
  if (submitOptions.value.length) return !!submitChoice.value
  return !!submitText.value.trim()
})
const methodChoices = ref<MethodSummary[]>([])
const methodChoice = ref('')
const methodLoading = ref(false)
const methodError = ref('')
const methodsLoaded = ref(false)
const methodGroups = computed(() => {
  const groups: Record<string, MethodSummary[]> = {}
  for (const item of methodChoices.value) {
    ;(groups[item.section_code] ||= []).push(item)
  }
  return Object.entries(groups).map(([section, items]) => ({ section, items }))
})

function chooseDefaultMethod() {
  const preferred = props.taskContext?.methods ?? []
  const found = preferred.find(method => methodChoices.value.some(item => item.method === method))
  methodChoice.value = found || methodChoices.value[0]?.method || ''
}

async function loadMethods() {
  if (methodsLoaded.value || methodLoading.value) return
  methodLoading.value = true
  methodError.value = ''
  try {
    methodChoices.value = (await listMethods()).methods
    methodsLoaded.value = true
    chooseDefaultMethod()
  } catch (cause) {
    methodError.value = cause instanceof Error ? cause.message : '加载方法目录失败'
  } finally {
    methodLoading.value = false
  }
}

async function showMethod(method: string) {
  if (!method || methodLoading.value) return
  methodLoading.value = true
  methodError.value = ''
  try {
    const detail = await getMethod(method)
    add('assistant', detail.summary || detail.description, '方法演示', null, detail)
  } catch (cause) {
    methodError.value = cause instanceof Error ? cause.message : '加载方法演示失败'
  } finally {
    methodLoading.value = false
  }
}

function onMethodToggle(event: Event) {
  if ((event.target as HTMLDetailsElement).open) void loadMethods()
}

async function runManual(payload: ManualExamplePayload) {
  if (payload.linkedList) {
    add(
      'assistant',
      `单链表：head → ${payload.linkedList.join(' → ')} → NULL`,
      '手动绘图', null, null, payload.linkedList,
    )
    return
  }
  if (!payload.arguments) return
  await runCommand(
    { kind: 'simulate_example', arguments: payload.arguments },
    `手动演算：${manualAlgorithmLabel(payload.algorithm)}`,
  )
}



function clearSubmitAnswer() {
  submitChoice.value = ''
  for (const label of Object.keys(submitFields)) delete submitFields[label]
  submitTreeOrder.value = ''
  submitText.value = ''
}

function uid(): string {
  return typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function add(role: ChatMessage['role'], text: string, meta?: string,
             tool?: RuntimeToolResult | null, method?: MethodDetail | null,
             linkedList?: string[] | null, extra?: Partial<ChatMessage>) {
  messages.value.push({
    id: uid(),
    role,
    text,
    at: new Date().toISOString(),
    meta,
    tool,
    method,
    linkedList,
    ...extra,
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
  capabilityState.value = snapshot.capability_state || {}
  lastStrategy.value = snapshot.strategy || ''
  if (reply.waiting) {
    waitId.value = reply.waitId || ''
    waitPrompt.value = reply.waitPrompt || '请补充信息后继续。'
    waitOptions.value = reply.waitOptions || []
    waitAllowFreeText.value = reply.allowFreeText
    waitFreeTextLabel.value = reply.freeTextLabel
    add('assistant', `需要补充：${waitPrompt.value}`, '等待恢复', null, null, null, {
      capability: reply.capability,
    })
  } else if (reply.error) {
    error.value = reply.error
  } else if (reply.text) {
    add('assistant', reply.text, capabilityLabel(reply.capability), reply.tool, null, null, {
      capability: reply.capability, trace: reply.trace, usage: reply.usage,
    })
  } else {
    add('assistant', '运行时已完成，但没有返回可展示文本。', '无文本结果', reply.tool, null, null, {
      capability: reply.capability, trace: reply.trace, usage: reply.usage,
    })
  }
}

async function runCommand(command: RuntimeCommand, label: string, clearDraft = false,
                          visualSpec: Record<string, unknown> | null = null,
                          forcedCapability?: string, exampleId: string | null = null): Promise<boolean> {
  if (busy.value) return false
  if (!props.courseId) {
    error.value = '请先选择课程。'
    return false
  }
  error.value = ''
  busy.value = true
  waitId.value = ''
  waitPrompt.value = ''
  waitOptions.value = []
  add('user', label, capabilityLabel(forcedCapability || capability.value))
  try {
    const accepted = await teachingRuntimeApi.accept({
      course_id: props.courseId,
      request_id: runtimeRequestId('preview-chat'),
      message: label,
      capability: forcedCapability || capability.value,
      visual_spec: visualSpec,
      example_id: exampleId,
      command,
      run_id: props.taskContext?.runId ?? null,
      section_uid: props.taskContext?.sectionUid ?? null,
    })
    lastStatus.value = runtimeStatusLabel(accepted.status)
    const snapshot = await waitForTurn(accepted.turn_id)
    present(snapshot)
    if (clearDraft) draft.value = ''
    return !error.value
  } catch (exc) {
    error.value = exc instanceof RuntimeApiError ? exc.message : String(exc)
    return false
  } finally {
    busy.value = false
  }
}

async function send() {
  const content = draft.value.trim()
  if (!content) return
  await runCommand(runtimeChatCommand(kind.value, content), content, true)
}

async function loadCapabilities() {
  try {
    const result = await teachingRuntimeApi.capabilities()
    capabilities.value = result.caps
  } catch {
    capabilities.value = []
  }
}

async function runVisual(payload: {
  spec: VisualSpec
  arguments: Record<string, unknown>
  mode: 'practice' | 'demo'
}) {
  const label = payload.mode === 'practice' ? '用画布数据出一道题' : '用画布数据演示'
  await runCommand(
    { kind: 'auto', arguments: {} }, label, false,
    payload.spec as unknown as Record<string, unknown>, payload.mode,
  )
}

function practiceExample(example: { example_id: string; title: string }) {
  void runCommand(
    { kind: 'auto', arguments: {} },
    `练习随机示例：${example.title}（${example.example_id}）`,
    false, null, 'practice', example.example_id,
  )
}

function demoExample(example: { example_id: string; title: string }) {
  void runCommand(
    { kind: 'auto', arguments: {} },
    `演示随机示例：${example.title}（${example.example_id}）`,
    false, null, 'demo', example.example_id,
  )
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

async function resumeWait(payload?: { selectedOption: string | null; answer: string }) {
  const answer = (payload?.answer ?? '').trim()
  const selected = payload?.selectedOption ?? null
  if ((!answer && !selected) || !waitId.value || busy.value) return
  const pendingWaitId = waitId.value
  const pendingPrompt = waitPrompt.value
  busy.value = true
  error.value = ''
  // 恢复回合也要先显示成学生消息；不能把回显的答案显示成 AI 回复。
  add('user', answer || waitOptions.value.find(item => item.id === selected)?.label || '继续', '补充回答')
  waitId.value = ''
  waitPrompt.value = ''
  waitOptions.value = []
  try {
    const resumed = await teachingRuntimeApi.resume(pendingWaitId, {
      request_id: runtimeRequestId('preview-chat-resume'),
      ...(selected ? { selected_option: selected } : {}),
      ...(answer ? { answer } : {}),
    })
    const snapshot = await waitForTurn(resumed.turn_id)
    const reply = extractRuntimeReply(snapshot)
    if (!reply.waiting && !reply.error && isEchoedAnswer(reply.text, answer)) {
      error.value = '补充已提交，但运行时只回显了答案，没有返回新的说明。请重试或继续提问。'
      lastStatus.value = runtimeStatusLabel(snapshot.status)
      return
    }
    present(snapshot)
  } catch (exc) {
    // 失败时恢复等待框，允许学生直接重试。
    waitId.value = pendingWaitId
    waitPrompt.value = pendingPrompt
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
  waitOptions.value = []
  waitAllowFreeText.value = true
  waitFreeTextLabel.value = '以上都不合适，自己说'
  lastStatus.value = ''
  formalPending.value = ''
  capabilityState.value = {}
  clearSubmitAnswer()
}

async function loadFormalRollout() {
  if (!props.courseId) {
    formalEnabled.value = false
    return
  }
  try {
    const rollout = await teachingRuntimeApi.rollout(props.courseId)
    formalEnabled.value = rollout.formal_command_version === 'p5' && !rollout.drain_enabled
  } catch {
    formalEnabled.value = false
  }
}

function formalLabel(action: RuntimeFormalAction): string {
  return formalActions.find(item => item.action === action)?.label || action
}

function formalAttemptAvailable(action: RuntimeFormalAction): boolean {
  const context = props.taskContext
  if (!context) return false
  return action === 'retry_practice'
    ? !!(context.attemptId || context.lastAttemptId)
    : !!context.attemptId
}

function requestFormal(action: RuntimeFormalAction) {
  if (!formalEnabled.value || busy.value) return
  formalPending.value = action
}

async function executeFormal() {
  const action = formalPending.value
  const context = props.taskContext
  if (!action || !context || busy.value) return
  const command = formalCommandForAction(action, context, action === 'submit' ? submitAnswer.value : null)
  formalPending.value = ''
  if (!command) {
    error.value = action === 'submit'
      ? '请先按当前题型填写完整答案，再提交。'
      : '当前活动没有可用的作答尝试，无法执行该操作。'
    return
  }
  const ok = await runCommand(command, `正式操作：${formalLabel(action)}`)
  if (ok) {
    if (action === 'submit') clearSubmitAnswer()
    emit('taskChanged')
  }
}

onMounted(() => {
  void loadCapabilities()
  void loadFormalRollout()
})
watch(() => props.courseId, () => {
  reset()
  formalEnabled.value = false
  methodChoices.value = []
  methodsLoaded.value = false
  methodChoice.value = ''
  void loadCapabilities()
  void loadFormalRollout()
})
watch(() => props.taskContext?.methods?.join(','), () => {
  if (methodsLoaded.value) chooseDefaultMethod()
})
watch(() => props.taskContext?.attemptId, () => {
  formalPending.value = ''
  clearSubmitAnswer()
})
</script>

<template>
  <section class="runtime-chat" aria-label="学习助手">
    <header class="runtime-chat-head">
      <div class="runtime-chat-head-main">
        <span class="runtime-chat-eyebrow">学习助手</span>
        <div class="runtime-chat-mode">
          <label>
            <span>模式</span>
            <select v-model="capability" :disabled="busy" aria-label="教学能力模式">
              <option value="auto">自动（推荐）</option>
              <option v-for="item in capabilities" :key="item.id" :value="item.id">{{ item.label }}</option>
              <option v-if="!capabilities.length" value="tutor">讲解</option>
              <option v-if="!capabilities.length" value="practice">出题带练</option>
              <option v-if="!capabilities.length" value="demo">演示</option>
            </select>
          </label>
          <span class="runtime-chat-chip">{{ currentCapabilityText }}</span>
        </div>
      </div>
      <div class="runtime-chat-actions">
        <span class="runtime-chat-status" role="status">{{ busy ? '执行中…' : (lastStatus || '待发送') }}</span>
        <button type="button" class="runtime-chat-icon" title="清空本次对话" @click="reset">清空</button>
      </div>
    </header>

    <div ref="log" class="runtime-chat-log" role="log" aria-live="polite">
      <p v-if="!messages.length" class="runtime-chat-empty">{{ emptyPrompt }}</p>
      <article v-for="item in messages" :key="item.id" class="runtime-chat-message" :class="item.role">
        <span class="runtime-chat-avatar" aria-hidden="true">{{ item.role === 'user' ? '你' : 'AI' }}</span>
        <div class="runtime-chat-bubble">
          <p>{{ item.text }}</p>
          <small v-if="item.meta">{{ item.meta }}</small>
          <div v-if="item.tool" class="runtime-chat-tool">
            <span class="runtime-chat-tool-kind">工具结果 · {{ item.tool.label }}</span>
            <span v-if="item.tool.sectionName">{{ item.tool.sectionName }}</span>
            <span v-if="item.tool.title">{{ item.tool.title }}</span>
            <span v-if="item.tool.algorithm">算法：{{ item.tool.algorithm }}</span>
            <span v-if="item.tool.stepCount != null">步骤：{{ item.tool.stepCount }} 步</span>
            <span v-if="item.tool.sourceCount != null">来源：{{ item.tool.sourceCount }} 条</span>
            <span v-if="item.tool.exerciseCount != null">题型：{{ item.tool.exerciseCount }} 条</span>
            <span v-if="item.tool.runCount != null">可续接：{{ item.tool.runCount }} 条</span>
            <span v-if="item.tool.status">状态：{{ item.tool.status }}</span>
            <div v-if="item.tool?.type === 'simulate_example' && item.tool.raw" class="runtime-chat-drawing">
              <ShortestPathDrawing v-if="item.tool.graph && item.tool.trace?.length" :graph="item.tool.graph" :trace="item.tool.trace" />
              <ExampleVisual v-else :algorithm="item.tool.algorithm || 'example'" :data="item.tool.raw" compact />
            </div>
          </div>
          <div v-if="item.method" class="runtime-chat-method">
            <MethodVisual :detail="item.method" compact />
          </div>
          <div v-if="item.linkedList" class="runtime-chat-method">
            <LinkedListVisual :values="item.linkedList" label="单链表" />
          </div>
          <RuntimeTracePanel v-if="item.trace?.length" :trace="item.trace" :usage="item.usage || null" />
        </div>
      </article>
    </div>

    <p v-if="error" class="runtime-chat-error" role="alert">{{ error }}</p>
    <RuntimeWaitCard
      v-if="waitId"
      :prompt="waitPrompt"
      :options="waitOptions"
      :allow-free-text="waitAllowFreeText"
      :free-text-label="waitFreeTextLabel"
      :disabled="busy"
      @resume="resumeWait"
    />

    <slot />

    <div class="runtime-chat-dock">
      <form class="runtime-chat-composer" @submit.prevent="send">
        <div class="runtime-chat-row">
          <input v-model="draft" :disabled="busy || !courseId" maxlength="4000"
            placeholder="问学习助手：例如“给我一个 BFS 的提示”" aria-label="学习助手输入">
          <button type="submit" :disabled="busy || !draft.trim() || !courseId">发送</button>
        </div>
      </form>

      <div v-if="props.taskContext" class="runtime-chat-tools">
        <details class="runtime-tool runtime-task">
          <summary>当前任务</summary>
          <div class="runtime-tool-body">
            <p class="runtime-task-goal">
              <strong>{{ props.taskContext.goal }}</strong>
              <span>{{ props.taskContext.status }} · {{ props.taskContext.activityTitle || '无当前活动' }}</span>
            </p>
            <div class="runtime-task-actions">
              <button type="button" :disabled="busy || !props.taskContext.sectionUid" @click="readEvidence">读本人证据</button>
              <button type="button" :disabled="busy || !props.taskContext.sectionUid" @click="readSource">读可见教材</button>
              <button type="button" :disabled="busy" @click="listRuns">查可续接任务</button>
              <button type="button" :disabled="!props.taskContext.attemptId" @click="openDiagnosis">打开诊断</button>
              <button type="button" @click="openHistory">打开任务历史</button>
            </div>
            <small>只读动作或任务历史/诊断；正式写入在“更多任务操作”中。</small>
            <MasteryStageView :capability="String(capabilityState.capability || capability)"
              :strategy="lastStrategy" />
          </div>
        </details>

        <details class="runtime-tool runtime-history">
          <summary>学习历史</summary>
          <div class="runtime-tool-body">
            <LearningHistoryPanel :course-id="courseId" />
          </div>
        </details>

        <details class="runtime-tool runtime-random">
          <summary>随机示例</summary>
          <div class="runtime-tool-body">
            <RandomExampleCard
              :method="props.taskContext.methods?.[0] || undefined"
              :capability="'practice'"
              :disabled="busy"
              @practice="practiceExample"
              @demo="demoExample"
            />
          </div>
        </details>

        <details class="runtime-tool runtime-canvas">
          <summary>画布/表格输入</summary>
          <div class="runtime-tool-body">
            <div class="runtime-canvas-tabs" role="tablist" aria-label="输入原语">
              <button type="button" role="tab" :aria-selected="canvasTab === 'graph'" @click="canvasTab = 'graph'">图</button>
              <button type="button" role="tab" :aria-selected="canvasTab === 'tree'" @click="canvasTab = 'tree'">树</button>
              <button type="button" role="tab" :aria-selected="canvasTab === 'structure'" @click="canvasTab = 'structure'">线性/数组</button>
            </div>
            <GraphCanvas v-if="canvasTab === 'graph'" :disabled="busy" @submit="runVisual" />
            <TreeCanvas v-else-if="canvasTab === 'tree'" :disabled="busy" @submit="runVisual" />
            <StructureTableEditor v-else :disabled="busy" @submit="runVisual" />
          </div>
        </details>

        <details class="runtime-tool runtime-methods" @toggle="onMethodToggle">
          <summary>方法演示</summary>
          <div class="runtime-tool-body">
            <p class="runtime-method-hint">选择方法查看确定性步骤与图示（P6 26 个方法）。</p>
            <div class="runtime-method-row">
              <select v-model="methodChoice" :disabled="methodLoading" aria-label="选择方法">
                <optgroup v-for="group in methodGroups" :key="group.section" :label="group.section">
                  <option v-for="item in group.items" :key="item.method" :value="item.method">{{ item.label }}</option>
                </optgroup>
              </select>
              <button type="button" :disabled="methodLoading || !methodChoice" @click="showMethod(methodChoice)">
                {{ methodLoading ? '加载中…' : '查看演示' }}
              </button>
            </div>
            <p v-if="methodError" class="runtime-method-error" role="alert">{{ methodError }}</p>
          </div>
        </details>

        <details class="runtime-tool runtime-manual">
          <summary>手动演算</summary>
          <div class="runtime-tool-body">
            <ManualExampleForm :disabled="busy" @submit="runManual" />
          </div>
        </details>

        <details class="runtime-tool runtime-formal">
          <summary>更多任务操作</summary>
          <div class="runtime-tool-body">
            <p v-if="!formalEnabled" class="runtime-formal-off">
              正式命令未启用（需 `TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED=true`）；当前只能走旧活动按钮。
            </p>
            <template v-else>
              <div class="runtime-task-actions">
                <button
                  v-for="item in formalActions"
                  :key="item.action"
                  type="button"
                  :disabled="busy || (item.needsAttempt && !formalAttemptAvailable(item.action))"
                  @click="requestFormal(item.action)"
                >{{ item.label }}</button>
              </div>
              <div v-if="formalPending === 'submit'" class="runtime-submit">
                <p v-if="props.taskContext.questionDescription">{{ props.taskContext.questionDescription }}</p>
                <template v-if="props.taskContext.answerFormat === 'fields' && submitFieldLabels.length">
                  <label v-for="label in submitFieldLabels" :key="label">
                    <span>{{ props.taskContext.fieldInput === 'integer' ? label : label + ' 的编码' }}</span>
                    <input v-model="submitFields[label]" type="text" :inputmode="props.taskContext.fieldInput === 'integer' ? 'numeric' : 'text'"
                      :maxlength="props.taskContext.fieldInput === 'integer' ? 2 : 16" autocomplete="off" :disabled="busy">
                  </label>
                </template>
                <label v-else-if="props.taskContext.answerFormat === 'tree_order'">
                  <span>访问顺序（用英文逗号分隔）</span>
                  <input v-model="submitTreeOrder" type="text" autocomplete="off" :disabled="busy"
                    placeholder="例如 A,B,C">
                </label>
                <template v-else-if="submitOptions.length">
                  <label v-for="option in submitOptions" :key="option.key" class="runtime-submit-option">
                    <input v-model="submitChoice" type="radio" name="runtime-submit-answer" :value="option.key" :disabled="busy">
                    <span>{{ option.key }}. {{ option.text }}</span>
                  </label>
                </template>
                <label v-else>
                  <span>答案</span>
                  <input v-model="submitText" type="text" autocomplete="off" :disabled="busy">
                </label>
              </div>
              <div v-if="formalPending" class="runtime-formal-confirm" role="alert">
                <span v-if="formalPending === 'submit'">确认提交答案？会走原判分和回执账本。</span>
                <span v-else>确认执行“{{ formalLabel(formalPending) }}”？会走原任务/作答账本。</span>
                <button type="button" :disabled="busy || (formalPending === 'submit' && !submitReady)" @click="executeFormal">确认</button>
                <button type="button" :disabled="busy" @click="formalPending = ''">取消</button>
              </div>
            </template>
            <small>正式命令由 P5 效果账本幂等；失败/未知状态会显式提示，不自动重放。</small>
          </div>
        </details>
      </div>
    </div>
  </section>
</template>

<style scoped>
.runtime-chat {
  border: 0;
  border-radius: 0;
  background: transparent;
  padding: 0;
  margin-bottom: 10px;
  display: flex;
  flex: 1 0 auto;
  min-height: 360px;
  flex-direction: column;
}
.runtime-chat-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.runtime-chat-head-main { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.runtime-chat-mode { display: flex; align-items: center; gap: 8px; }
.runtime-chat-mode label { display: flex; align-items: center; gap: 5px; font-size: 12px; color: var(--aly-muted, #a6adc8); }
.runtime-chat-mode select { padding: 5px 8px; border-radius: 7px; border: 1px solid var(--aly-border, #313244); background: #11111b; color: inherit; font-size: 12px; }
.runtime-chat-chip { display: inline-flex; padding: 2px 8px; border-radius: 999px; border: 1px solid var(--accent-border, #f5c2e766); background: var(--accent-soft, #f5c2e71a); color: var(--color-primary, #f5c2e7); font-size: 11px; }
.runtime-canvas-tabs { display: flex; gap: 6px; margin-bottom: 8px; }
.runtime-canvas-tabs button { padding: 5px 10px; border-radius: 999px; border: 1px solid var(--aly-border, #313244); background: transparent; color: inherit; font-size: 12px; }
.runtime-canvas-tabs button[aria-selected="true"] { border-color: var(--accent-border, #f5c2e766); background: var(--accent-soft, #f5c2e71a); color: var(--color-primary, #f5c2e7); }
.runtime-chat-eyebrow { margin: 0; font-size: 12px; color: var(--aly-muted, #a6adc8); }
.runtime-chat h2 { margin: 0; font-size: 16px; }
.runtime-chat-sub { margin: 4px 0 0; color: var(--aly-muted, #a6adc8); font-size: 12px; }
.runtime-chat-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.runtime-chat-status { font-size: 12px; color: var(--aly-muted, #a6adc8); }
.runtime-chat-link, .runtime-chat-icon { font-size: 12px; color: var(--aly-accent, #f5c2e7); background: transparent; border: 0; cursor: pointer; text-decoration: underline; }
.runtime-task-actions { display: flex; gap: 6px; flex-wrap: wrap; margin: 8px 0; }
.runtime-task-actions button { padding: 5px 9px; border-radius: 7px; border: 1px solid var(--aly-border, #313244); background: transparent; color: inherit; font-size: 12px; }
.runtime-task-actions button:disabled { opacity: .45; }
.runtime-task-goal { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; margin: 0; font-size: 12px; }
.runtime-task-goal strong { font-size: 13px; font-weight: 600; }
.runtime-task-goal span { color: var(--aly-muted, #a6adc8); }
.runtime-task small { color: var(--aly-muted, #a6adc8); font-size: 11px; }
.runtime-chat-tools { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 8px; padding: 2px 0 0; }
.runtime-tool { border: 1px solid var(--aly-border, #313244); border-radius: 999px; background: transparent; padding: 0; }
.runtime-tool > summary {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 11px;
  color: var(--aly-muted, #a6adc8);
  font-size: 12px;
  line-height: 1.4;
  list-style: none;
  cursor: pointer;
}
.runtime-tool > summary::-webkit-details-marker { display: none; }
.runtime-tool > summary::before { content: '▸'; color: var(--aly-muted, #a6adc8); font-size: 10px; transition: transform .16s ease; }
.runtime-tool[open] > summary::before { transform: rotate(90deg); }
.runtime-tool[open] {
  flex: 1 1 100%;
  border-radius: 12px;
  background: rgba(255, 255, 255, .025);
}
.runtime-tool[open] > summary { color: inherit; padding-bottom: 2px; }
.runtime-tool-body { max-height: min(46vh, 390px); overflow: auto; padding: 2px 12px 10px; }
.runtime-formal[open] { border-color: #f9e2af55; background: rgba(249,226,175,.04); }
.runtime-formal > summary { color: #f9e2af; }
.runtime-formal-off { margin: 8px 0; color: var(--aly-muted, #a6adc8); font-size: 12px; }
.runtime-submit { display: grid; gap: 8px; margin: 8px 0; padding: 8px; border-radius: 8px; background: rgba(255,255,255,.03); font-size: 12px; }
.runtime-submit p { margin: 0; color: var(--aly-muted, #a6adc8); }
.runtime-submit label { display: grid; gap: 4px; }
.runtime-submit label span { overflow-wrap: anywhere; }
.runtime-submit input[type="text"] { padding: 7px 9px; border-radius: 7px; border: 1px solid var(--aly-border, #313244); background: #11111b; color: inherit; }
.runtime-submit-option { display: flex !important; align-items: flex-start; gap: 6px; }
.runtime-formal-confirm { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin: 8px 0; color: #f9e2af; font-size: 12px; }
.runtime-formal-confirm button { padding: 5px 10px; border-radius: 7px; border: 1px solid var(--aly-border, #313244); background: transparent; color: inherit; }
.runtime-formal small { display: block; color: var(--aly-muted, #a6adc8); font-size: 11px; margin-top: 4px; }
.runtime-chat-log { display: flex; flex: 1; flex-direction: column; gap: 20px; min-height: 220px; padding: 12px 0; margin: 0; }
.runtime-chat-empty { margin: auto; padding: 64px 0 40px; text-align: center; color: var(--text-secondary, #a6adc8); font-size: 22px; font-weight: 600; }
.runtime-chat-message { display: flex; gap: 10px; align-items: flex-start; padding: 0; background: transparent; }
.runtime-chat-message.user { flex-direction: row-reverse; }
.runtime-chat-avatar { flex: none; width: 30px; height: 30px; display: grid; place-items: center; border-radius: 50%; border: 1px solid var(--bg-divider, #313244); background: var(--bg-container, #181825); color: var(--text-secondary, #a6adc8); font-size: 11px; font-weight: 600; }
.runtime-chat-message.user .runtime-chat-avatar { border-color: var(--accent-border, #f5c2e766); background: var(--accent-soft, #f5c2e71a); color: var(--color-primary, #f5c2e7); }
.runtime-chat-bubble { max-width: min(78%, 620px); padding: 10px 14px; border: 1px solid var(--bg-divider, #313244); border-radius: 16px; background: var(--bg-container, #181825); }
.runtime-chat-message.user .runtime-chat-bubble { border-color: var(--accent-border, #f5c2e766); border-bottom-right-radius: 4px; background: var(--accent-soft, #f5c2e71a); }
.runtime-chat-message:not(.user) .runtime-chat-bubble { border-bottom-left-radius: 4px; }
.runtime-chat-bubble p { margin: 0; line-height: 1.7; white-space: pre-wrap; }
.runtime-chat-bubble small { display: block; margin-top: 4px; color: var(--text-secondary, #a6adc8); font-size: 11px; }
.runtime-chat-tool { display: flex; flex-wrap: wrap; gap: 4px 10px; margin-top: 8px; padding: 6px 9px; border: 1px solid var(--bg-divider, #313244); border-radius: 8px; background: rgba(255, 255, 255, .02); color: var(--text-secondary, #a6adc8); font-size: 11.5px; line-height: 1.5; }
.runtime-chat-tool-kind { color: var(--color-primary, #f5c2e7); font-weight: 600; }
.runtime-chat-drawing { flex: 1 1 100%; min-width: 0; }
.runtime-chat-method { margin-top: 8px; min-width: 0; }
.runtime-method-hint { margin: 0 0 6px; color: var(--aly-muted, #a6adc8); font-size: 11.5px; }
.runtime-method-row { display: flex; flex-wrap: wrap; gap: 6px; }
.runtime-method-row select { min-width: 0; flex: 1 1 220px; padding: 6px 8px; border: 1px solid var(--aly-border, #313244); border-radius: 7px; background: #11111b; color: inherit; font-size: 12px; }
.runtime-method-row button { padding: 6px 10px; border: 1px solid var(--aly-border, #313244); border-radius: 7px; background: transparent; color: inherit; font-size: 12px; }
.runtime-method-row button:disabled { opacity: .45; }
.runtime-method-error { margin: 6px 0 0; color: #f38ba8; font-size: 11.5px; }
.runtime-chat-error { color: #f38ba8; font-size: 13px; }
.runtime-chat-wait { border-left: 3px solid #f9e2af; padding-left: 10px; margin: 8px 0; }
.runtime-chat-row { display: flex; gap: 8px; }
.runtime-chat-row input { min-width: 0; flex: 1; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--aly-border, #313244); background: #11111b; color: inherit; }
.runtime-chat-row button { padding: 8px 14px; border-radius: 8px; border: 1px solid var(--aly-border, #313244); background: var(--aly-accent, #f5c2e7); color: #11111b; font-weight: 600; }
.runtime-chat-row button:disabled { opacity: .5; }
.runtime-chat-dock { position: sticky; bottom: 0; z-index: 2; padding: 8px 0 2px; background: var(--bg-primary, #11111b); }
.runtime-chat-composer { padding: 0; }
.runtime-chat-composer .runtime-chat-row { align-items: center; padding: 5px 5px 5px 14px; border: 1px solid var(--bg-divider, #313244); border-radius: 24px; background: var(--bg-container, #181825); }
.runtime-chat-composer .runtime-chat-row input { border: 0; background: transparent; padding: 8px 0; min-height: 24px; }
.runtime-chat-composer .runtime-chat-row button { height: 34px; min-width: 58px; padding: 0 14px; border: 0; border-radius: 18px; background: var(--color-primary, #f5c2e7); }
.runtime-chat-composer small { display: block; margin-top: 6px; color: var(--aly-muted, #a6adc8); }
@media (max-width: 640px) {
  .runtime-chat-head { flex-direction: column; }
  .runtime-chat-row { flex-wrap: wrap; }
  .runtime-chat-row select { flex: 1 1 100%; }
}
</style>
