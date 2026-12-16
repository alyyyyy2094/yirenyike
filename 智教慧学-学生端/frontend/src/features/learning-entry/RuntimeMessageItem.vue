<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, ref, watch } from 'vue'
import { layout, type LessonBlock, type Steps } from './lesson/layout'
import type { RuntimeTurnSnapshot, RuntimeVisualFocus } from '@/api/teachingRuntime'
import type { VisualSpec } from '@/api/learningExamples'
import type { MethodDetail } from '@/api/learningMethods'
import type { RuntimeChatMessage } from './runtimeChat'
import { frameIndex, recallFrame, rememberFrame } from './runtimeFrameFocus'
import { formatUtcDateTime } from '@/utils/datetime'
import RuntimeMarkdown from './RuntimeMarkdown.vue'
import ExecutionTracePanel from './ExecutionTracePanel.vue'
import RuntimeTracePanel from './RuntimeTracePanel.vue'
import ScenarioPractice from './ScenarioPractice.vue'
import ShortestPathDrawing from '@/features/learning-runs/ShortestPathDrawing.vue'
import ExampleVisual from '@/features/learning-runs/ExampleVisual.vue'
import MethodVisual from '@/features/learning-runs/MethodVisual.vue'
import ProcessVisual from '@/features/learning-runs/ProcessVisual.vue'
import GeneratedVisual from './generated/GeneratedVisual.vue'

const PartitionLesson = defineAsyncComponent(() => import('./lesson/PartitionLesson.vue'))
const TraversalLesson = defineAsyncComponent(() => import('./lesson/TraversalLesson.vue'))
const PathLesson = defineAsyncComponent(() => import('./lesson/PathLesson.vue'))
const QuickSortLesson = defineAsyncComponent(() => import('./lesson/QuickSortLesson.vue'))
const SequentialListLesson = defineAsyncComponent(() => import('./lesson/SequentialListLesson.vue'))
const StepsLesson = defineAsyncComponent(() => import('./lesson/StepsLesson.vue'))
const CourseNeighborhood = defineAsyncComponent(() => import('./lesson/CourseNeighborhood.vue'))
const props = defineProps<{
  courseId: number | null
  item: RuntimeChatMessage
  waitId: string
  busy: boolean
  historyBusy: boolean
  archived: boolean
  taskMode: boolean
  canStartGoal: boolean
  canActivateWait: (snapshot: RuntimeTurnSnapshot) => boolean
  visualPending?: boolean
  visualError?: string
}>()
const emit = defineEmits<{
  ask: [question:string, focus?: RuntimeVisualFocus]
  verifyBfs: []
  activateWait: [snapshot: RuntimeTurnSnapshot]
  editScenario: [turnId: string, changes: Record<string, unknown>, focus?: RuntimeVisualFocus]
  applyScenario: [turnId: string, changes: Record<string, unknown>, focus?: RuntimeVisualFocus]
  practiceScenario: [turnId: string, form: string]
  openCanvas: [turnId: string, spec: VisualSpec]
  restoreScenario: [turnId: string, focus?: RuntimeVisualFocus]
  generateVisual: [turnId: string, payload: { anchor_quote: string; selected_text?: string }]
  retryVisual: [turnId: string]
}>()
const suppressExamples = computed(() => {
  const hints = props.item.renderHints
  return !!hints && typeof hints === 'object' && ('lesson' in hints || 'text_only' in hints)
})
const interactive = computed(() => !props.archived && !props.waitId && !props.busy && !props.taskMode)
const LEGACY_VISUAL_TOOLS = new Set([
  'simulate_example', 'example_comparison', 'demonstrate_method', 'demonstrate_process', 'licensed_example',
])
const rawBlocks = computed(() => layout(props.item.role === 'assistant' ? props.item.text : '', props.item.tools, props.item.renderHints))
const blocks = computed(() => {
  const source = rawBlocks.value
  if (props.item.visualMode !== 'generated_only') return source
  return source.flatMap(block => {
    if (block.generated) return [block]
    const tools = (block.tools ?? []).filter(tool => !LEGACY_VISUAL_TOOLS.has(tool.type))
    if (!block.text && block.query === undefined && !tools.length) return []
    return [{ ...block, diagram: undefined, controlsOnly: false, tools }]
  })
})
const openGenerated = ref<string | null>(null)
watch(blocks, list => {
  const generated = list.filter(block => block.generated)
  if (openGenerated.value && !generated.some(block => block.key === openGenerated.value)) {
    openGenerated.value = null
  }
  if (!openGenerated.value) {
    openGenerated.value = generated.find(block => block.generated?.defaultOpen)?.key ?? null
  }
}, { immediate: true })
function toggleGenerated(key: string) {
  openGenerated.value = openGenerated.value === key ? null : key
}
function onGenerateVisual(payload: { anchor_quote: string; selected_text?: string }) {
  if (props.item.scenarioTurn) emit('generateVisual', props.item.scenarioTurn, payload)
}
const single = computed(() => {
  const scenes = blocks.value.filter(b=>b.diagram)
  return scenes.length === 1 ? scenes[0] : undefined
})
const views: Record<string, { seek:(index:number)=>void; frameId?:()=>string; preview?:(index:number|null)=>void }> = {}
const markdowns: Record<string, { focusFrame:(frameId:string)=>void }> = {}
const restoredViews = new Set<string>()
function blockForView(key:string) {
  return blocks.value.find(block => block.key === key)
    ?? (single.value?.key === key ? single.value : undefined)
}
function setView(key:string, view:unknown) {
  if (!view) return
  const registered = view as { seek:(index:number)=>void; frameId?:()=>string; preview?:(index:number|null)=>void }
  views[key] = registered
  const block = blockForView(key)
  if (!block?.diagram || !props.item.scenarioTurn) return
  const frameId = recallFrame(props.item.scenarioTurn, block.diagram.artifact_id)
  const index = frameIndex(block.diagram.frames, frameId)
  if (index < 0 || registered.frameId?.() === frameId) return
  restoredViews.add(key)
  void nextTick(() => registered.seek(index))
}
function onFrame(block: LessonBlock, frameId: string) {
  if (restoredViews.delete(block.key)) return
  focusReading(block.key, frameId)
  if (props.item.scenarioTurn && block.diagram) {
    rememberFrame(props.item.scenarioTurn, block.diagram.artifact_id, frameId)
  }
}
function setMarkdown(key:string, view:unknown) {
  if (view) markdowns[key] = view as { focusFrame:(frameId:string)=>void }
}
function sceneFor(block: LessonBlock) {
  if (block.diagram) return block.diagram
  if (block.visualId) return blocks.value.find(item => item.key === block.visualId)?.diagram
  return single.value?.diagram
}
function isSequentialListScene(block: LessonBlock) {
  return block.diagram?.kind === 'steps' && block.diagram.algorithm === 'sequential_list'
}
function sequentialScene(block: LessonBlock): Steps {
  const diagram = block.diagram
  return diagram && diagram.kind === 'steps'
    ? diagram
    : { kind: 'steps', algorithm: '', artifact_id: '', frames: [] }
}
function stepsScene(block: LessonBlock): Steps {
  return sequentialScene(block)
}
function stepData(tool: { type: string; raw?: Record<string, unknown> }) {
  const raw = tool.raw
  if (!raw) return {}
  if (tool.type === 'example_comparison' && raw.after && typeof raw.after === 'object') {
    return raw.after as Record<string, unknown>
  }
  return raw
}
function visualKey(block: LessonBlock) {
  return block.diagram ? block.key : block.visualId || single.value?.key
}
function replay(block: LessonBlock, index:number) {
  const key = visualKey(block)
  if (key) views[key]?.seek(index)
}
function hoverReplay(block: LessonBlock, index:number|null) {
  const key = visualKey(block)
  if (key) views[key]?.preview?.(index)
}
function focusReading(key:string, frameId:string) {
  const text = blocks.value.find(block => block.visualId === key && block.text !== undefined)
    ?? (single.value?.key === key ? blocks.value.find(block => block.text !== undefined) : undefined)
  if (text) markdowns[text.key]?.focusFrame(frameId)
}
function visualFocus(block: LessonBlock, frameId?: string, entityIds?: string[]): RuntimeVisualFocus | undefined {
  if (!props.item.scenarioTurn || !block.diagram) return undefined
  return {
    base_turn_id: props.item.scenarioTurn,
    artifact_id: block.diagram.artifact_id,
    ...(frameId ? { frame_id: frameId } : {}),
    ...(entityIds?.length ? { entity_ids: entityIds } : {}),
  }
}
function applyVisual(block: LessonBlock, changes: Record<string, unknown>, frameId?: string) {
  if (!props.item.scenarioTurn) return
  emit('applyScenario', props.item.scenarioTurn, changes, visualFocus(block, frameId))
}
function restoreVisual(block: LessonBlock) {
  if (!props.item.scenarioTurn) return
  emit('restoreScenario', props.item.scenarioTurn, visualFocus(block))
}
function askVisual(block: LessonBlock, question:string, entities:string[], frameId:string) {
  emit('ask', question, visualFocus(block, frameId, entities))
}
function askMarkdown(block: LessonBlock, question:string, focus?: RuntimeVisualFocus) {
  if (focus && props.item.scenarioTurn) {
    emit('ask', question, { base_turn_id: props.item.scenarioTurn, ...focus })
    return
  }
  emit('ask', question)
}

const prerequisiteStatusLabels: Record<string, string> = {
  weak: '薄弱', unseen: '未确认', developing: '发展中', mastered: '已掌握', ambiguous: '身份待核对',
}
const prerequisiteDecisionLabels: Record<string, string> = {
  probe_prerequisite: '先做一道前置检查题',
  review_prerequisite: '先回看或补练前置',
  explain_only: '只解释，先确认前置是否空白',
  keep_current: '继续当前知识点',
}
function prerequisiteStatusLabel(value: string) {
  return prerequisiteStatusLabels[value] || value
}
function prerequisiteDecisionLabel(value: string) {
  return prerequisiteDecisionLabels[value] || value
}
</script>

<template>
  <article class="runtime-chat-message" :class="props.item.role">
    <div class="runtime-chat-bubble">
      <time v-if="props.item.role === 'user' && props.item.at" class="runtime-message-time" :datetime="props.item.at">{{ formatUtcDateTime(props.item.at) }}</time>
      <p v-if="props.item.role === 'user'">{{ props.item.text }}</p>
      <template v-for="block in blocks" :key="block.key">
        <RuntimeMarkdown v-if="block.text" :ref="el => setMarkdown(block.key, el)" :text="block.text"
          :course-id="courseId" :scene="sceneFor(block)" :turn-id="props.item.scenarioTurn"
          :visual-id="sceneFor(block)?.artifact_id" @seek="replay(block, $event)"
          @preview="index => hoverReplay(block, index)"
          :preview="suppressExamples" :can-ask="interactive"
          @ask="(question, focus) => askMarkdown(block, question, focus)"
          @generate-visual="onGenerateVisual" />
        <CourseNeighborhood v-if="block.query !== undefined && courseId" :course-id="courseId"
          :turn-id="props.item.scenarioTurn" :query="block.query" :node-id="block.nodeId"
          :graph-name="block.graphName" :node-name="block.nodeName" :can-ask="interactive"
          @ask="(question, focus) => emit('ask', question, focus)" />
        <GeneratedVisual v-if="block.generated" :scene="block.generated"
          :active="openGenerated === block.key" @toggle="toggleGenerated(block.key)" />
        <div v-for="tool in block.tools" :key="tool.id" class="runtime-chat-tool" :class="{ 'visual-result': tool.raw || tool.process }">
          <template v-if="!tool.raw && !tool.process && !tool.prerequisite">
            <span class="runtime-chat-tool-kind">{{ tool.label }}</span>
            <span v-if="tool.title || tool.sectionName">{{ tool.title || tool.sectionName }}</span>
            <span v-if="tool.runCount != null">{{ tool.runCount }} 条可续接</span>
          </template>
          <div v-if="tool.prerequisite" class="runtime-chat-prerequisite">
            <div class="prerequisite-head">
              <span class="runtime-chat-tool-kind">{{ tool.label }}</span>
              <span v-if="tool.prerequisite.currentName || tool.prerequisite.prerequisiteName">
                {{ tool.prerequisite.currentName || '当前知识点' }}
                <span aria-hidden="true"> → </span>
                {{ tool.prerequisite.prerequisiteName || '前置知识点' }}
              </span>
              <span v-if="tool.prerequisite.correct === true" class="prerequisite-ok">检查通过</span>
              <span v-else-if="tool.prerequisite.correct === false" class="prerequisite-warn">检查未通过</span>
              <span v-else-if="tool.prerequisite.probeIssued" class="prerequisite-pending">已发一道检查题</span>
            </div>
            <div v-if="tool.prerequisite.masteryStatus" class="prerequisite-line">
              前置掌握度 {{ tool.prerequisite.masteryDegree ?? 0 }}/5
              <template v-if="tool.prerequisite.answered != null">（答过 {{ tool.prerequisite.answered }} 次）</template>
              · {{ prerequisiteStatusLabel(tool.prerequisite.masteryStatus) }}
            </div>
            <div v-if="tool.prerequisite.evidence" class="prerequisite-line">证据：{{ tool.prerequisite.evidence }}</div>
            <div v-if="tool.prerequisite.why" class="prerequisite-line">为什么：{{ tool.prerequisite.why }}</div>
            <div v-else-if="tool.prerequisite.kind === 'gap' && tool.prerequisite.prerequisiteName" class="prerequisite-line">
              教材未登记这条依赖的用法说明，不补写。
            </div>
            <div v-if="tool.prerequisite.where" class="prerequisite-line">在哪一步：{{ tool.prerequisite.where }}</div>
            <div v-if="tool.prerequisite.whatIf" class="prerequisite-line">不补会怎样：{{ tool.prerequisite.whatIf }}</div>
            <div v-if="tool.prerequisite.recommended" class="prerequisite-line">
              建议：{{ prerequisiteDecisionLabel(tool.prerequisite.recommended) }}
            </div>
            <div v-if="tool.prerequisite.branch" class="prerequisite-line">
              {{ tool.prerequisite.branch === 'return_to_current'
                ? '已回到当前知识点继续补练'
                : '先补这个前置，再回到当前知识点' }}
            </div>
            <div v-if="tool.prerequisite.recordedGrade === false" class="prerequisite-note">
              检查不计分、不写掌握度。
            </div>
          </div>
          <ul v-if="tool.links?.length" class="runtime-chat-sources">
            <li v-for="source in tool.links" :key="source.url">
              <strong v-if="tool.type === 'find_reference'">{{ source.title }}</strong>
              <a v-else :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }}</a>
              <span v-if="source.publisher"> · {{ source.publisher }}</span>
              <span v-if="source.reviewStatus === 'discovered'"> · 在线发现，待核</span>
              <span v-else-if="source.reviewStatus === 'catalogued'"> · 原站链接</span>
              <div v-if="source.guide">{{ source.guide }}</div>
              <a v-if="tool.type === 'find_reference'" :href="source.url" target="_blank" rel="noopener noreferrer"
                :aria-label="`打开原文：${source.title}`">打开原文</a>
              <div v-if="source.license">
                {{ source.license }}
                <a v-if="source.licenseUrl" :href="source.licenseUrl" target="_blank" rel="noopener noreferrer">许可说明</a>
              </div>
              <a v-if="source.alternateUrl" :href="source.alternateUrl" target="_blank" rel="noopener noreferrer">备用入口</a>
            </li>
          </ul>
          <div v-if="tool.review?.length" class="runtime-chat-review">
            <p>待人工复核</p>
            <ol>
              <li v-for="entry in tool.review" :key="entry.id">
                <strong>{{ entry.label }}</strong>
                <div v-if="entry.expectation">{{ entry.expectation }}</div>
                <blockquote v-if="entry.quote">{{ entry.quote }}</blockquote>
                <div>{{ entry.suggestion }}</div>
              </li>
            </ol>
          </div>
          <ul v-if="tool.quotes?.length" class="runtime-chat-sources">
            <li v-for="entry in tool.quotes" :key="entry.quote">
              <q>{{ entry.quote }}</q>
              <span v-if="entry.found && entry.lineStart !== null">
                · 摘录第 {{ entry.lineStart }}<template v-if="entry.lineEnd !== entry.lineStart">–{{ entry.lineEnd }}</template> 行
              </span>
              <span v-else> · 摘录中未找到</span>
            </li>
          </ul>
          <div v-if="!block.controlsOnly && tool.raw && (tool.type === 'simulate_example' || (tool.type === 'example_comparison' && block.diagram))" class="runtime-chat-drawing">
            <div v-if="tool.type === 'example_comparison' && Number(tool.raw.revision || 0) > 0" class="lesson-version">
              <b>V{{ tool.raw.revision }}</b>
              <span>{{ tool.raw.applied ? '已应用，可继续追问' : '版本对照' }}</span>
              <button v-if="props.item.scenarioTurn" type="button" :disabled="!interactive"
                @click="restoreVisual(block)">恢复改动前条件</button>
            </div>
            <div v-if="tool.initial" class="pit-question" aria-label="快排待答初态">
              <span v-for="(value,i) in tool.initial.values" :key="i" :class="{pivot:i===tool.initial.pivot}">
                {{ value }}<small>{{ i===tool.initial.pivot?'枢轴':i }}</small>
              </span>
            </div>
            <PartitionLesson v-else-if="block.diagram?.kind === 'partition'" :ref="el => setView(block.key, el)"
              :scene="block.diagram" :can-act="interactive"
              @apply="(changes, frameId) => applyVisual(block, changes, frameId)"
              @ask="(question, entities, frameId) => askVisual(block, question, entities, frameId)"
              @frame="onFrame(block, $event)" />
            <TraversalLesson v-else-if="block.diagram?.kind === 'traversal'" :ref="el => setView(block.key, el)"
              :scene="block.diagram" :can-act="interactive"
              @apply="(changes, frameId) => applyVisual(block, changes, frameId)"
              @ask="(question, entities, frameId) => askVisual(block, question, entities, frameId)"
              @frame="onFrame(block, $event)" />
            <PathLesson v-else-if="block.diagram?.kind === 'path'" :ref="el => setView(block.key, el)"
              :scene="block.diagram" :can-act="interactive"
              @apply="(changes, frameId) => applyVisual(block, changes, frameId)"
              @ask="(question, entities, frameId) => askVisual(block, question, entities, frameId)"
              @frame="onFrame(block, $event)" />
            <QuickSortLesson v-else-if="block.diagram?.kind === 'quicksort'" :ref="el => setView(block.key, el)"
              :scene="block.diagram" :can-act="interactive"
              @apply="(changes, frameId) => applyVisual(block, changes, frameId)"
              @ask="(question, entities, frameId) => askVisual(block, question, entities, frameId)"
              @frame="onFrame(block, $event)" />
            <SequentialListLesson v-else-if="isSequentialListScene(block)" :ref="el => setView(block.key, el)"
              :scene="sequentialScene(block)" :can-act="interactive"
              @apply="(changes, frameId) => applyVisual(block, changes, frameId)"
              @frame="onFrame(block, $event)" />
            <StepsLesson v-else-if="block.diagram?.kind === 'steps'" :ref="el => setView(block.key, el)"
              :scene="stepsScene(block)" :data="stepData(tool)" :can-act="interactive"
              @apply="(changes, frameId) => applyVisual(block, changes, frameId)"
              @ask="(question, entities, frameId) => askVisual(block, question, entities, frameId)"
              @frame="onFrame(block, $event)" />
            <ShortestPathDrawing :initial-step="block.step" v-else-if="tool.graph && tool.trace?.length" :graph="tool.graph" :trace="tool.trace" compact />
            <ExampleVisual :initial-step="block.step" v-else :algorithm="tool.algorithm || 'example'" :data="tool.raw" compact />
          </div>
          <ScenarioPractice v-if="tool.raw && !block.diagram && props.item.scenarioTurn && (tool.type === 'example_comparison' || tool.raw.parameters)"
            :result="tool.raw" :disabled="props.busy || props.historyBusy || !!props.waitId || props.taskMode"
            @edit="props.item.scenarioTurn && emit('editScenario', props.item.scenarioTurn, $event)"
            @practice="props.item.scenarioTurn && emit('practiceScenario', props.item.scenarioTurn, $event)"
            @canvas="props.item.scenarioTurn && emit('openCanvas', props.item.scenarioTurn, $event)"
            @restore="props.item.scenarioTurn && emit('restoreScenario', props.item.scenarioTurn)" />
          <div v-if="tool.type === 'demonstrate_method' && tool.raw" class="runtime-chat-method">
            <MethodVisual :initial-step="block.step" :detail="tool.raw as unknown as MethodDetail" compact />
          </div>
          <ProcessVisual :initial-step="block.step" v-if="tool.process" :process="tool.process" />
        </div>
      </template>
      <p v-if="props.visualPending" class="runtime-visual-pending" role="status">正在生成互动图示…</p>
      <p v-if="props.visualError" class="runtime-visual-error" role="alert">
        {{ props.visualError }}
        <button type="button" @click="emit('retryVisual', props.item.scenarioTurn || '')">重试生成</button>
      </p>
      <small v-if="props.item.meta">{{ props.item.meta }}</small>
      <button v-if="props.item.offerBfsVerification && props.canStartGoal" type="button" class="runtime-chat-icon"
        @click="emit('verifyBfs')">去做正式验证</button>
      <button v-if="props.item.suspendedWait && props.canActivateWait(props.item.suspendedWait) && props.item.suspendedWait.wait?.wait_id !== props.waitId"
        type="button" class="runtime-chat-icon" :disabled="props.busy || !!props.waitId || props.archived"
        @click="emit('activateWait', props.item.suspendedWait)">回到这题</button>
      <RuntimeTracePanel v-if="props.item.activity?.length || (props.item.tokens ?? 0) > 0"
        :steps="props.item.activity ?? []" :tokens="props.item.tokens" />
      <ExecutionTracePanel v-if="props.item.role === 'assistant' && props.item.scenarioTurn"
        :key="props.item.scenarioTurn" :turn-id="props.item.scenarioTurn" />
    </div>
  </article>
</template>

<style scoped>
.runtime-chat-tool + .runtime-markdown { margin-top: 1.25rem; }
.runtime-message-time { display: block; margin-bottom: 4px; color: var(--text-secondary); font-size: 11px; }
.runtime-chat-message { animation: rise 190ms var(--out); display: flex; gap: 10px; align-items: flex-start; padding: 0; background: transparent; }
.runtime-chat-message.user { flex-direction: row-reverse; }
.runtime-chat-bubble { min-width: 0; max-width: min(100%, 70ch); color: var(--text-primary); }
.assistant .runtime-chat-bubble { width: 100%; max-width: 900px; }
.assistant .runtime-markdown { max-width: 46rem; }
.runtime-chat-message.user .runtime-chat-bubble {
  max-width: min(82%, 64ch); border-radius: 14px; padding: 8px 13px;
  background: var(--accent-soft, var(--bg-container));
}
.runtime-chat-bubble > p { margin: 0; font-size: 16px; line-height: 1.8; white-space: pre-wrap; overflow-wrap: anywhere; }
.runtime-chat-bubble small { display: block; margin-top: 4px; color: var(--text-secondary, #a6adc8); font-size: 11px; }
.runtime-chat-tool { display: flex; flex-wrap: wrap; gap: 4px 10px; margin-top: 8px; padding: 6px 9px; border: 1px solid var(--bg-divider, #313244); border-radius: 8px; background: var(--bg-secondary); color: var(--text-secondary, #a6adc8); font-size: 11.5px; line-height: 1.5; }
.runtime-chat-tool-kind { color: var(--color-primary, #f5c2e7); font-weight: 600; }
.runtime-chat-tool.visual-result { display: block; margin-block: 20px; border: 0; padding: 0; background: transparent; font-size: 14px; min-width: 0; max-width: 100%; }
.runtime-chat-tool.visual-result .runtime-chat-method { margin-top: 0; }
.runtime-chat-sources { flex: 1 1 100%; margin: 4px 0; padding-inline-start: 20px; font-size: 13px; }
.runtime-chat-sources li + li { margin-top: 6px; }
.runtime-chat-sources strong { color: var(--text-primary); }
.runtime-chat-sources a { color: var(--color-primary); text-decoration: underline; }
.runtime-chat-review { flex: 1 1 100%; min-width: 0; overflow-wrap: anywhere; font-size: 13px; }
.runtime-chat-review p { margin: 4px 0; }
.runtime-chat-review ol { margin: 0; padding-inline-start: 22px; }
.runtime-chat-review li + li { margin-top: 8px; }
.runtime-chat-review blockquote { margin: 4px 0; padding-inline-start: 8px; border-inline-start: 2px solid var(--bg-divider); }
.runtime-chat-drawing { flex: 1 1 100%; min-width: 0; }
.lesson-version { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 10px; margin-bottom: 6px; font-size: 12px; color: var(--text-secondary); }
.lesson-version b { color: var(--color-primary); }
.lesson-version button { padding: 3px 7px; border: 0; border-radius: 6px; background: var(--accent-soft); color: var(--color-primary); font: 600 12px var(--font-sans); cursor: pointer; }
.runtime-chat-method { margin-top: 8px; min-width: 0; }
.pit-question { display:flex; gap:4px; overflow-x:auto; padding:4px 0; }
.pit-question span { flex:1; padding:6px; min-width:34px; max-width:70px; font-weight:600; text-align:center; background:var(--bg-content); border-radius:8px; }
.pit-question .pivot { color:var(--color-primary); background:var(--accent-soft); }
.runtime-chat-prerequisite {
  flex: 1 1 100%; min-width: 0; margin-top: 2px; padding: 8px 10px;
  border: 1px solid var(--bg-divider, #313244); border-radius: 8px;
  background: var(--bg-container, var(--bg-secondary)); color: var(--text-primary);
  font-size: 12.5px; line-height: 1.6;
}
.prerequisite-head { display: flex; flex-wrap: wrap; gap: 4px 8px; align-items: baseline; }
.prerequisite-line { overflow-wrap: anywhere; }
.prerequisite-ok { color: var(--color-success, #a6e3a1); font-weight: 600; }
.prerequisite-warn { color: var(--color-warning, #f9e2af); font-weight: 600; }
.prerequisite-pending { color: var(--color-primary, #f5c2e7); font-weight: 600; }
.prerequisite-note { color: var(--text-secondary, #a6adc8); }
.runtime-visual-pending, .runtime-visual-error { margin: 8px 0 0; font-size: 12.5px; color: var(--text-secondary); }
.runtime-visual-error { color: var(--orange); }
.runtime-visual-error button { margin-left: 6px; padding: 3px 8px; border: 0; border-radius: 6px; background: var(--accent-soft); color: var(--color-primary); font: 600 12px var(--font-sans); cursor: pointer; }
</style>
