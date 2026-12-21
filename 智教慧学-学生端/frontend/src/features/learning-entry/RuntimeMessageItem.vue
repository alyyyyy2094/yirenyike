<script setup lang="ts">
import VisualLab from '@/features/visual-apps/VisualLab.vue'
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { layout, type LessonBlock, LEGACY_VISUAL_TOOLS } from './lesson/layout'
import type { RuntimeTurnSnapshot, RuntimeVisualFallback, RuntimeVisualFocus } from '@/api/teachingRuntime'
import type { RuntimeChatMessage, RuntimeToolResult } from './runtimeChat'
import { answerBasisLabel, replySourceLabels } from './runtimeChat'
import { formatUtcDateTime } from '@/utils/datetime'
import RuntimeMarkdown from './RuntimeMarkdown.vue'
import ExecutionTracePanel from './ExecutionTracePanel.vue'
import RuntimeTracePanel from './RuntimeTracePanel.vue'
import GeneratedVisual from './generated/GeneratedVisual.vue'
import GeneratedFallback from './generated/GeneratedFallback.vue'
import CheckpointResult from './CheckpointResult.vue'
import {
  workspaceCandidateLabel,
  workspaceTargetLabel,
  type WorkspaceCandidate,
  type WorkspaceTarget,
} from './workspaceTarget'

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
  labTrigger?: {auto?:boolean; selection?:string; jobId?:string}
  visualPending?: boolean
  visualError?: string
  visualFallback?: RuntimeVisualFallback | null
  workspaceTarget?: WorkspaceTarget | null
  workspaceCandidates?: WorkspaceCandidate[]
  workspaceLoading?: boolean
  workspaceBusy?: boolean
}>()
const emit = defineEmits<{
  ask: [question: string, focus?: RuntimeVisualFocus]
  verifyBfs: []
  activateWait: [snapshot: RuntimeTurnSnapshot]
  generateVisual: [turnId: string, payload: { anchor_quote: string; selected_text?: string }]
  retryVisual: [turnId: string]
  inspectTargets: [turnId: string]
  selectTarget: [candidate: WorkspaceCandidate]
  clearTarget: []
}>()
const targetsOpen = ref(false)
const targetForTurn = computed(() => {
  const target = props.workspaceTarget
  const turn = props.item.scenarioTurn
  return target && turn && target.sourceTurn === turn ? target : null
})
const targetListLabel = computed(() => `本回合实验（${props.item.scenarioTurn || ''}）`)
function toggleTargets() {
  const turn = props.item.scenarioTurn
  if (!turn) return
  targetsOpen.value = !targetsOpen.value
  if (targetsOpen.value) emit('inspectTargets', turn)
}
function isCurrentTarget(candidate: WorkspaceCandidate) {
  const target = props.workspaceTarget
  return !!target && target.sourceTurn === candidate.sourceTurn
    && target.appId === candidate.appId && target.version === candidate.version
}
function selectTarget(candidate: WorkspaceCandidate) {
  targetsOpen.value = false
  emit('selectTarget', candidate)
}
const interactive = computed(() => !props.archived && !props.waitId && !props.busy && !props.taskMode)

function record(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : undefined
}

function checkpointData(tool: RuntimeToolResult): Record<string, unknown> | undefined {
  const marker = record(record(tool.raw)?.frame_checkpoint)
  return marker ? tool.raw : undefined
}

const rawBlocks = computed(() => layout(props.item.role === 'assistant' ? props.item.text : '', props.item.tools, props.item.renderHints))
const blocks = computed(() => rawBlocks.value.flatMap(block => {
  if (block.generated) return [block]
  const tools = (block.tools ?? []).filter(tool => checkpointData(tool) || !LEGACY_VISUAL_TOOLS.has(tool.type))
  if (!block.text && block.query === undefined && !tools.length) return []
  return [{ ...block, tools }]
}))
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
function askMarkdown(block: LessonBlock, question: string, focus?: RuntimeVisualFocus) {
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
const answerBasisText = computed(() => answerBasisLabel(props.item.answerBasis?.mode))
const sourceLabels = computed(() => props.item.role === 'assistant' ? replySourceLabels(props.item.text) : [])
</script>

<template>
  <article class="runtime-chat-message" :class="props.item.role">
    <div class="runtime-chat-bubble">
      <time v-if="props.item.role === 'user' && props.item.at" class="runtime-message-time" :datetime="props.item.at">{{ formatUtcDateTime(props.item.at) }}</time>
      <p v-if="props.item.role === 'user'">{{ props.item.text }}</p>
      <p v-else-if="answerBasisText" class="runtime-answer-basis" data-testid="answer-basis">
        {{ answerBasisText }}
      </p>
      <div v-if="sourceLabels.length" class="runtime-source-labels" data-testid="personal-source-labels">
        <span v-for="label in sourceLabels" :key="label" class="runtime-source-label">{{ label }}</span>
      </div>
      <template v-for="block in blocks" :key="block.key">
        <RuntimeMarkdown v-if="block.text" :text="block.text"
          :course-id="courseId" :turn-id="props.item.scenarioTurn" :can-ask="interactive"
          @ask="(question, focus) => askMarkdown(block, question, focus)"
          @generate-visual="onGenerateVisual" />
        <CourseNeighborhood v-if="block.query !== undefined && courseId" :course-id="courseId"
          :turn-id="props.item.scenarioTurn" :query="block.query" :node-id="block.nodeId"
          :graph-name="block.graphName" :node-name="block.nodeName" :can-ask="interactive"
          @ask="(question, focus) => emit('ask', question, focus)" />
        <GeneratedVisual v-if="block.generated" :scene="block.generated"
          :active="openGenerated === block.key" @toggle="toggleGenerated(block.key)" />
        <div v-for="tool in block.tools" :key="tool.id" class="runtime-chat-tool" :class="{ 'visual-result': tool.raw || tool.process }">
          <CheckpointResult v-if="checkpointData(tool)" :data="checkpointData(tool)!" />
          <template v-else-if="!tool.raw && !tool.process && !tool.prerequisite">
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
        </div>
      </template>
      <div v-if="item.role === 'assistant' && item.scenarioTurn && !archived" class="runtime-workspace-target" data-testid="workspace-target-controls">
        <button type="button" class="runtime-workspace-target-toggle" :aria-expanded="targetsOpen" @click="toggleTargets">
          {{ targetsOpen ? '收起修改目标' : '选择修改目标' }}
        </button>
        <span v-if="targetForTurn" class="runtime-workspace-target-current" :data-testid="`workspace-target-turn-${item.scenarioTurn}`">
          当前修改目标：{{ workspaceTargetLabel(targetForTurn) }}
        </span>
        <span v-if="workspaceBusy && targetForTurn" class="runtime-workspace-target-busy" role="status">修改处理中…</span>
        <button v-if="targetForTurn" type="button" class="runtime-chat-icon runtime-workspace-target-clear" @click="emit('clearTarget')">取消目标</button>
        <ul v-if="targetsOpen" class="runtime-workspace-target-list" :aria-label="targetListLabel">
          <li v-for="candidate in workspaceCandidates || []" :key="candidate.sourceTurn + ':' + candidate.appId + ':' + candidate.version">
            <button type="button" :aria-pressed="isCurrentTarget(candidate)" @click="selectTarget(candidate)">
              {{ workspaceCandidateLabel(candidate) }}
            </button>
          </li>
        </ul>
        <p v-if="targetsOpen && !(workspaceCandidates && workspaceCandidates.length)" class="runtime-workspace-target-empty" role="status">
          {{ workspaceLoading ? '正在读取本回合实验…' : '本回合暂无可选实验' }}
        </p>
      </div>
      <VisualLab v-if="item.role==='assistant' && item.scenarioTurn" kind="workspace"
        :key="item.scenarioTurn" :id="item.scenarioTurn" :trigger="labTrigger" :disabled="!!waitId || archived" />
      <p v-if="props.visualPending" class="runtime-visual-pending" role="status">正在生成互动图示…</p>
      <GeneratedFallback v-if="props.visualFallback" :fallback="props.visualFallback"
        @retry="emit('retryVisual', props.item.scenarioTurn || '')" />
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
.runtime-chat-sources { flex: 1 1 100%; margin: 4px 0; padding-inline-start: 20px; font-size: 13px; }
.runtime-chat-sources li + li { margin-top: 6px; }
.runtime-chat-sources strong { color: var(--text-primary); }
.runtime-chat-sources a { color: var(--color-primary); text-decoration: underline; }
.runtime-chat-review { flex: 1 1 100%; min-width: 0; overflow-wrap: anywhere; font-size: 13px; }
.runtime-chat-review p { margin: 4px 0; }
.runtime-chat-review ol { margin: 0; padding-inline-start: 22px; }
.runtime-chat-review li + li { margin-top: 8px; }
.runtime-chat-review blockquote { margin: 4px 0; padding-inline-start: 8px; border-inline-start: 2px solid var(--bg-divider); }
.runtime-chat-prerequisite {
  flex: 1 1 100%; min-width: 0; margin-top: 2px; padding: 8px 10px;
  border: 1px solid var(--bg-divider, #313244); border-radius: 8px;
  background: var(--bg-container, var(--bg-secondary)); color: var(--text-primary);
  font-size: 12.5px; line-height: 1.6;
}
.runtime-answer-basis {
  display: inline-block; margin: 0 0 6px; padding: 2px 8px; border-radius: 999px;
  border: 1px solid var(--bg-divider, #313244); background: var(--bg-secondary);
  color: var(--text-secondary, #a6adc8); font-size: 11.5px; line-height: 1.5;
}
.runtime-source-labels { display: flex; flex-wrap: wrap; gap: 6px; margin: 0 0 6px; }
.runtime-source-label {
  display: inline-block; padding: 2px 8px; border-radius: 999px;
  border: 1px solid var(--accent-border, #313244); background: var(--accent-soft, var(--bg-secondary));
  color: var(--color-primary, #f5c2e7); font-size: 11.5px; line-height: 1.5;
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
.runtime-workspace-target { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; min-width: 0; margin: 8px 0 0; font-size: 12.5px; line-height: 1.5; }
.runtime-workspace-target button:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
.runtime-workspace-target-toggle, .runtime-workspace-target-list button {
  box-sizing: border-box; max-width: 100%; min-height: 28px; padding: 4px 9px;
  border: 1px solid var(--bg-divider, #313244); border-radius: 8px;
  background: transparent; color: inherit; font: inherit; cursor: pointer; overflow-wrap: anywhere;
}
.runtime-workspace-target-toggle[aria-expanded='true'] {
  border-color: var(--color-primary); background: var(--accent-soft);
}
.runtime-workspace-target-current {
  min-width: 0; padding: 2px 8px; border-radius: 999px;
  border: 1px solid var(--accent-border, #313244); background: var(--accent-soft, var(--bg-secondary));
  color: var(--color-primary, #f5c2e7); overflow-wrap: anywhere;
}
.runtime-workspace-target-busy { color: var(--text-secondary); }
.runtime-workspace-target-list {
  flex: 1 1 100%; display: flex; flex-wrap: wrap; gap: 6px;
  list-style: none; margin: 0; padding: 0; min-width: 0;
}
.runtime-workspace-target-list li { min-width: 0; max-width: 100%; }
.runtime-workspace-target-list button[aria-pressed='true'] {
  border-color: var(--color-primary); background: var(--accent-soft);
  color: var(--color-primary); font-weight: 600;
}
.runtime-workspace-target-empty { flex: 1 1 100%; margin: 0; color: var(--text-secondary); }
@media (max-width: 540px) {
  .runtime-workspace-target-toggle, .runtime-workspace-target-list button { min-height: 38px; }
}
</style>
