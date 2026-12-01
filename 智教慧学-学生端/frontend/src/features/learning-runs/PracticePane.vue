<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { Lightbulb, Send } from 'lucide-vue-next'
import type { ActivityContent, LearningActivity } from '@/api/learningRuns'
import { useLearningWorkspaceContext } from './workspaceContext'
import LearningTree from './LearningTree.vue'
import LearningExampleGraph from './LearningExampleGraph.vue'
import LearningPrediction from './LearningPrediction.vue'

const props = defineProps<{ activity: LearningActivity; content: ActivityContent; disabled: boolean; verification?: boolean; conversation?: boolean }>()
const ws = useLearningWorkspaceContext()
const { choice, activityOptions, hint, tasks } = ws
const fields = reactive<Record<string, string>>({})
const visited = ref<string[]>([])
const slotField = ref('')
const exercise = computed(() => props.content.external_exercise)
const bfs = computed(() => exercise.value && 'graph' in exercise.value ? exercise.value : undefined)
const trace = computed(() => exercise.value?.form === 'circular_trace' ? exercise.value : undefined)
const treeOrder = computed(() => exercise.value?.form === 'tree_order')
const integerFields = computed(() => props.content.field_input === 'integer')
const verification = computed(() => props.content.quick_partition_verification)
const evidence = computed(() => props.content.verification_evidence)
const partitionArray = computed(() => props.content.quick_partition_practice ?? verification.value)
const reasonField = computed(() => {
  const labels = props.content.answer_fields
  return verification.value?.reasons && labels?.length ? labels[labels.length - 1] : undefined
})
const validFields = computed(() => {
  if (treeOrder.value) return visited.value.length === props.content.answer_fields?.length
  const pattern = trace.value ? /^[0-9]$/ : integerFields.value ? /^[0-9]{1,2}$/ : /^[01]{1,16}$/
  return props.content.answer_fields?.every(label => pattern.test(fields[label]?.trim() || ''))
})
const graphChoices = computed(() => props.content.external_exercise?.form === 'next_vertex' && !props.disabled
  ? activityOptions.value.map(option => option.text) : undefined)
const selectedVertex = computed(() => activityOptions.value.find(option => option.key === choice.value)?.text)
function selectVertex(vertex: string) {
  const option = activityOptions.value.find(option => option.text === vertex)
  if (option) choice.value = option.key
}
function visitNode(node: string) {
  if (!props.disabled && !visited.value.includes(node)) visited.value = [...visited.value, node]
}
function submit() {
  const labels = props.content.answer_fields
  if (labels?.length && validFields.value) {
    return tasks.submit((treeOrder.value ? visited.value : labels.map(label => fields[label].trim())).join(','))
  }
  if (!labels?.length) return tasks.submit(choice.value)
}
</script>

<template>
  <div class="practice-pane">
    <details v-if="content.practice_warmup && activity.mode === 'practice'" :key="activity.id">
      <summary>先用另一道小题热身</summary>
      <LearningPrediction :check="content.practice_warmup" label="热身自测" retryable
        @retry="answer => tasks.warmupCheck(activity.id, answer)" />
    </details>
    <p class="question">{{ partitionArray?.instructions ?? content.question_description }}</p>
    <p v-if="props.verification && evidence" class="ws-note">本次证据：{{ evidence.label }}</p>
    <div v-if="partitionArray" class="partition-array">
      <table aria-label="一趟划分的初始数组">
        <tbody>
          <tr>
            <th scope="row">下标</th>
            <td v-for="(_, index) in partitionArray.values" :key="index">{{ index }}</td>
          </tr>
          <tr>
            <th scope="row">值</th>
            <td v-for="(value, index) in partitionArray.values" :key="index">
              <strong v-if="index === 0">{{ value }}<span class="partition-pivot">（枢轴）</span></strong>
              <template v-else>{{ value }}</template>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <figure v-if="exercise" class="exercise-graph">
      <LearningExampleGraph v-if="bfs" :graph="bfs.graph"
        :step="{ text: '', order: bfs.visited }"
        :choices="graphChoices" :selected="graphChoices && selectedVertex" @select="selectVertex" />
      <figcaption>
        <span v-if="bfs?.visited.length">已访问 {{ bfs.visited.join(' → ') }} · </span>
        题型参考 {{ exercise.source.publisher }}
        <a v-if="activity.mode === 'practice' && exercise.source.url" :href="exercise.source.url"
          target="_blank" rel="noopener noreferrer">查看原练习 ↗</a>
      </figcaption>
    </figure>
    <LearningTree v-if="content.diagram" :diagram="content.diagram" :label="treeOrder ? '点选二叉树节点' : '本题给出的哈夫曼树'"
      :visit-order="treeOrder ? visited : undefined" :disabled="disabled" @visit="visitNode" />
    <div v-if="treeOrder" class="ws-actions">
      <p aria-live="polite">已选择 {{ visited.join(' → ') || '暂无' }}</p>
      <button type="button" class="ws-btn" :disabled="disabled || !visited.length" @click="visited = visited.slice(0, -1)">撤销上一步</button>
    </div>
    <template v-else-if="trace">
      <fieldset v-for="(step, index) in trace.checkpoints" :key="step" class="trace-checkpoint">
        <legend>第 {{ step }} 步后</legend>
        <label v-for="(label, offset) in content.answer_fields?.slice(index * 3, index * 3 + 3)" :key="label">
          {{ ['front', 'rear', 'count'][offset] }}
          <input v-model="fields[label]" :aria-label="label" type="text" inputmode="numeric" maxlength="1"
            autocomplete="off" :disabled="disabled" @focus="slotField = offset < 2 ? label : ''" />
        </label>
      </fieldset>
      <div v-if="slotField" class="ws-actions" :aria-label="`点选槽位填写 ${slotField}`">
        <span>{{ slotField }}</span>
        <button v-for="slot in trace.capacity" :key="slot" type="button" class="ws-btn" :disabled="disabled"
          :aria-label="`下标 ${slot - 1}`" @click="fields[slotField] = String(slot - 1)">{{ slot - 1 }}</button>
      </div>
    </template>
    <div v-else-if="content.answer_fields?.length" class="ws-actions"
      :class="{ 'partition-checkpoints': content.quick_partition_practice, 'partition-verification': verification }">
      <label v-for="label in content.answer_fields.filter(item => item !== reasonField)" :key="label" class="field-label">
        {{ integerFields ? label : label + ' 的编码' }}
        <input v-model="fields[label]" type="text" :size="integerFields ? 4 : 9" inputmode="numeric"
          :maxlength="integerFields ? 2 : 16" autocomplete="off" :disabled="disabled" />
      </label>
    </div>
    <fieldset v-if="reasonField && verification?.reasons" class="partition-reasons">
      <legend>{{ reasonField }}</legend>
      <label v-for="(text, key) in verification.reasons" :key="key" class="option" :class="{ checked: fields[reasonField] === key }">
        <input v-model="fields[reasonField]" type="radio" :name="`quick-reason-${activity.id}`" :value="key" :disabled="disabled" />
        {{ text }}
      </label>
    </fieldset>
    <label v-for="option in activityOptions" :key="option.key" class="option" :class="{ checked: choice === option.key }">
      <input v-model="choice" type="radio" name="learning-answer" :value="option.key" :disabled="disabled" />
      <span class="option-key" aria-hidden="true">{{ option.key }}</span>
      <span>{{ option.text }}</span>
    </label>
    <p v-if="hint && (activity.mode === 'practice' || !conversation)" class="ws-note hint"><Lightbulb :size="16" />{{ hint }}</p>
    <div class="ws-actions">
      <button class="ws-btn primary" :disabled="disabled || !(content.answer_fields?.length ? validFields : choice)" @click="submit">
        <Send :size="14" />{{ content.quick_partition_practice ? '提交检查值' : '提交答案' }}
      </button>
      <button v-if="activity.mode === 'practice' || !conversation" :disabled="disabled" @click="tasks.help">
        {{ activity.mode === 'practice' ? '看一步提示' : '通用提示' }}
      </button>
    </div>
    <p v-if="activity.attempt?.assisted" class="ws-muted">已请求过本题帮助，本题记为辅助练习。</p>
    <p v-if="props.verification" class="ws-muted">使用提示后，本题会作为辅助练习，系统将另选新题验证。</p>
  </div>
</template>

<style scoped>
.exercise-graph { margin: 12px 0; text-align: center; border: 1px solid var(--bg-divider); border-radius: 12px; padding: 4px 12px 12px; }
figcaption { color: var(--text-secondary); font-size: 12px; line-height: 1.6; }
figcaption a { margin-left: 8px; color: var(--color-primary); }
.trace-checkpoint { display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; border: 1px solid var(--bg-divider); }
.trace-checkpoint label { display: grid; gap: 4px; }
.trace-checkpoint input { width: 3.5em; min-height: 38px; text-align: center; color: inherit; background: var(--bg-primary); border: 1px solid var(--bg-divider); border-radius: 6px; }
.partition-array { overflow-x: auto; margin: 12px 0; }
.partition-array table { border-collapse: collapse; }
.partition-array th, .partition-array td { padding: 6px 8px; border: 1px solid var(--bg-divider); text-align: center; white-space: nowrap; }
.partition-pivot { color: var(--text-secondary); font-size: 0.85em; }
.partition-checkpoints { display: grid; gap: 8px; justify-items: start; }
.partition-verification { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(120px, 100%), 1fr)); gap: 8px; }
.partition-reasons { min-width: 0; margin: 12px 0; border: 1px solid var(--bg-divider); border-radius: 8px; }
</style>
