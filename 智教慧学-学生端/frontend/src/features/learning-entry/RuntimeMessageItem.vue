<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import { layout } from './lesson/layout'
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

const PartitionLesson = defineAsyncComponent(() => import('./lesson/PartitionLesson.vue'))
const TraversalLesson = defineAsyncComponent(() => import('./lesson/TraversalLesson.vue'))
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
}>()
const emit = defineEmits<{
  ask: [question:string]
  verifyBfs: []
  activateWait: [snapshot: RuntimeTurnSnapshot]
  editScenario: [turnId: string, changes: Record<string, unknown>]
  practiceScenario: [turnId: string, form: string]
  openCanvas: [turnId: string, spec: VisualSpec]
  restoreScenario: [turnId: string]
}>()
const suppressExamples = computed(() => {
  const hints = props.item.renderHints
  return !!hints && typeof hints === 'object' && ('lesson' in hints || 'text_only' in hints)
})
const blocks = computed(() => layout(props.item.role === 'assistant' ? props.item.text : '', props.item.tools, props.item.renderHints))
const single = computed(() => {
  const scenes = blocks.value.filter(b=>b.diagram)
  return scenes.length === 1 ? scenes[0].diagram : undefined
})
const views = ref<{seek:(index:number)=>void}[]>([])
function replay(index:number) {
  if (single.value) views.value[0]?.seek(index)
}
</script>

<template>
  <article class="runtime-chat-message" :class="props.item.role">
    <div class="runtime-chat-bubble">
      <time v-if="props.item.role === 'user' && props.item.at" class="runtime-message-time" :datetime="props.item.at">{{ formatUtcDateTime(props.item.at) }}</time>
      <p v-if="props.item.role === 'user'">{{ props.item.text }}</p>
      <template v-for="block in blocks" :key="block.key">
        <RuntimeMarkdown v-if="block.text" :text="block.text" :course-id="courseId" :scene="single" @seek="replay" :preview="suppressExamples" :can-ask="!archived && !waitId && !busy" @ask="emit('ask',$event)" />
        <CourseNeighborhood v-if="block.query !== undefined && courseId" :course-id="courseId"
          :query="block.query" :can-ask="!archived && !waitId && !busy" @ask="emit('ask',$event)" />
        <div v-for="tool in block.tools" :key="tool.id" class="runtime-chat-tool" :class="{ 'visual-result': tool.raw || tool.process }">
          <template v-if="!tool.raw && !tool.process">
            <span class="runtime-chat-tool-kind">{{ tool.label }}</span>
            <span v-if="tool.title || tool.sectionName">{{ tool.title || tool.sectionName }}</span>
            <span v-if="tool.runCount != null">{{ tool.runCount }} 条可续接</span>
          </template>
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
          <div v-if="!block.controlsOnly && tool.type === 'simulate_example' && tool.raw" class="runtime-chat-drawing">
            <div v-if="tool.initial" class="pit-question" aria-label="快排待答初态">
              <span v-for="(value,i) in tool.initial.values" :key="i" :class="{pivot:i===tool.initial.pivot}">
                {{ value }}<small>{{ i===tool.initial.pivot?'枢轴':i }}</small>
              </span>
            </div>
            <PartitionLesson ref="views" v-else-if="block.diagram?.kind === 'partition'" :scene="block.diagram"/>
            <TraversalLesson ref="views" v-else-if="block.diagram?.kind === 'traversal'" :scene="block.diagram"/>
            <ShortestPathDrawing :initial-step="block.step" v-else-if="tool.graph && tool.trace?.length" :graph="tool.graph" :trace="tool.trace" compact />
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
.pit-question { display:flex; gap:4px; overflow-x:auto; padding:4px 0; }
.pit-question span { flex:1; padding:6px; min-width:34px; max-width:70px; font-weight:600; text-align:center; background:var(--bg-content); border-radius:8px; }
.pit-question .pivot { color:var(--color-primary); background:var(--accent-soft); }
</style>
