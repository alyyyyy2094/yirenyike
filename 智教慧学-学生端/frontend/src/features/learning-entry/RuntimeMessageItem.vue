<script setup lang="ts">
import { computed } from 'vue'
import { answerBlocks } from './answerBlocks'
import type { RuntimeTurnSnapshot } from '@/api/teachingRuntime'
import type { VisualSpec } from '@/api/learningExamples'
import type { MethodDetail } from '@/api/learningMethods'
import type { RuntimeChatMessage } from './runtimeChat'
import { formatUtcDateTime } from '@/utils/datetime'
import RuntimeMarkdown from './RuntimeMarkdown.vue'
import ExecutionTracePanel from './ExecutionTracePanel.vue'
import RuntimeTracePanel from './RuntimeTracePanel.vue'
import ScenarioPractice from './ScenarioPractice.vue'
import ShortestPathDrawing from '@/features/learning-runs/ShortestPathDrawing.vue'
import ExampleVisual from '@/features/learning-runs/ExampleVisual.vue'
import MethodVisual from '@/features/learning-runs/MethodVisual.vue'
import ProcessVisual from '@/features/learning-runs/ProcessVisual.vue'

const props = defineProps<{
  item: RuntimeChatMessage
  waitId: string
  busy: boolean
  historyBusy: boolean
  archived: boolean
  taskMode: boolean
  canStartGoal: boolean
  canActivateWait: (snapshot: RuntimeTurnSnapshot) => boolean
}>()
const emit = defineEmits<{
  verifyBfs: []
  activateWait: [snapshot: RuntimeTurnSnapshot]
  editScenario: [turnId: string, changes: Record<string, unknown>]
  practiceScenario: [turnId: string, form: string]
  openCanvas: [turnId: string, spec: VisualSpec]
  restoreScenario: [turnId: string]
}>()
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
const blocks = computed(() => answerBlocks(props.item.role === 'assistant' ? props.item.text : '', props.item.tools))
</script>

<template>
  <article class="runtime-chat-message" :class="props.item.role">
    <div class="runtime-chat-bubble">
      <time v-if="props.item.role === 'user' && props.item.at" class="runtime-message-time" :datetime="props.item.at">{{ formatUtcDateTime(props.item.at) }}</time>
      <p v-if="props.item.role === 'user'">{{ props.item.text }}</p>
      <template v-for="block in blocks" :key="block.key">
        <RuntimeMarkdown v-if="block.text" :text="block.text" />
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
          <div v-if="tool.type === 'simulate_example' && tool.raw" class="runtime-chat-drawing">
            <ShortestPathDrawing :initial-step="block.step" v-if="tool.graph && tool.trace?.length" :graph="tool.graph" :trace="tool.trace" compact />
            <ExampleVisual :initial-step="block.step" v-else :algorithm="tool.algorithm || 'example'" :data="tool.raw" compact />
          </div>
          <ScenarioPractice v-if="tool.raw && props.item.scenarioTurn && (tool.type === 'example_comparison' || tool.raw.parameters)"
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
.runtime-chat-tool.visual-result { display: block; margin-block: 20px; border: 0; padding: 0; background: transparent; font-size: 14px; }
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
.runtime-chat-method { margin-top: 8px; min-width: 0; }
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
</style>
