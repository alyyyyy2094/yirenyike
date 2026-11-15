<script setup lang="ts">
import { computed, ref } from 'vue'
import { BookOpen, GitBranch } from 'lucide-vue-next'
import { findReference, simulateExample, type Algorithm, type ExampleInput, type ExampleResult, type ReferenceResult } from '@/api/learningTools'
import LearningExampleGraph from './LearningExampleGraph.vue'
import LearningTree from './LearningTree.vue'
import CircularQueueExample from './CircularQueueExample.vue'

const props = defineProps<{ initialAlgorithm?: Algorithm }>()
const algorithm = ref<Algorithm>(props.initialAlgorithm ?? 'huffman')
const mode = ref<'demonstrate' | 'practice'>('demonstrate')
const weights = ref('2, 3, 7, 9')
const edges = ref('A-B, A-C, B-D, C-E, D-E')
const start = ref('A')
const index = ref(0)
const prediction = ref('')
const highlight = ref('')
const query = ref('')
const reference = ref<ReferenceResult | null>(null)
const result = ref<ExampleResult | null>(null)
const practiceInput = ref<ExampleInput | null>(null)
const searching = ref(false)
const running = ref(false)
const referenceError = ref('')
const exampleError = ref('')
const exampleTitle = computed(() => algorithm.value === 'huffman' ? '哈夫曼编码' : '广度优先遍历（BFS）')
const step = computed(() => result.value?.steps?.[index.value])
const last = computed(() => (result.value?.steps?.length ?? 1) - 1)
const errorText = (error: unknown) => error instanceof Error && !('isAxiosError' in error)
  ? error.message : '学习工具暂时连不上，请再试一次。'

function pick(next: Algorithm) {
  algorithm.value = next
  resetExample()
}

function resetExample() {
  result.value = null
  practiceInput.value = null
  mode.value = 'demonstrate'
  exampleError.value = ''
  prediction.value = ''
  highlight.value = ''
  index.value = 0
}

async function search(topic = query.value) {
  if (!topic.trim() || searching.value) return
  query.value = topic
  searching.value = true
  referenceError.value = ''
  reference.value = null
  try {
    reference.value = await findReference(topic.trim())
  } catch (error) { referenceError.value = errorText(error) }
  finally { searching.value = false }
}

function parse(): ExampleInput {
  if (algorithm.value === 'huffman') {
    const values = weights.value.trim().split(/[\s,，、]+/)
    if (values.length < 3 || values.length > 6 || values.some(value => !/^\d{1,2}$/.test(value) || !Number(value))) {
      throw new Error('请输入 3 到 6 个 1–99 的整数，用逗号隔开。')
    }
    return { algorithm: 'huffman', weights: values.map(Number) }
  }
  const links = edges.value.toUpperCase().trim().replace(/\s*-\s*/g, '-').split(/[\s,，、]+/)
  const origin = start.value.trim().toUpperCase()
  if (!/^[A-Z]$/.test(origin) || links.some(link => !/^[A-Z]-[A-Z]$/.test(link)) || links.length > 12) {
    throw new Error('请用 A-B, A-C 的格式写无向边，起点填一个字母。')
  }
  return { algorithm: 'bfs', start: origin, edges: links.map(link => [link[0], link[2]]) }
}

function freshInput(): ExampleInput {
  const shuffled = <T,>(items: T[]) => {
    for (let i = items.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1))
      ;[items[i], items[j]] = [items[j], items[i]]
    }
    return items
  }
  if (algorithm.value === 'huffman') {
    const demoSize = weights.value.trim().split(/[\s,，、]+/).length
    const previousSize = practiceInput.value?.algorithm === 'huffman' ? practiceInput.value.weights.length : 0
    const size = [5, 4, 6, 3].find(count => count !== demoSize && count !== previousSize) ?? 5
    return { algorithm: 'huffman', weights: shuffled(Array.from({ length: 29 }, (_, i) => i + 2)).slice(0, size) }
  }
  const vertices = shuffled(['A', 'B', 'C', 'D', 'E'])
  // 先保证所有顶点可达，再加入一条边；自测能检验是否在入队时就标记。
  const links: [string, string][] = vertices.slice(1).map((vertex, index) => [
    vertex, vertices[Math.floor(Math.random() * (index + 1))],
  ])
  const extra = shuffled(vertices.flatMap((a, i) => vertices.slice(i + 1).map((b): [string, string] => [a, b])))
    .find(([a, b]) => !links.some(([x, y]) => (a === x && b === y) || (a === y && b === x)))
  if (extra) links.push(extra)
  const origin = vertices.find(vertex => vertex !== start.value.trim().toUpperCase() &&
    (practiceInput.value?.algorithm !== 'bfs' || vertex !== practiceInput.value.start)) ?? vertices[0]
  return { algorithm: 'bfs', edges: links, start: origin }
}

async function run(nextMode: 'demonstrate' | 'practice', submit = false) {
  if (running.value) return
  running.value = true
  exampleError.value = ''
  try {
    const input = nextMode === 'demonstrate' ? parse() : submit ? practiceInput.value : freshInput()
    if (!input) return
    const next = await simulateExample(input, nextMode, submit ? prediction.value : undefined)
    mode.value = nextMode
    practiceInput.value = nextMode === 'practice' ? input : null
    result.value = next
    index.value = 0
    highlight.value = ''
    if (!submit) prediction.value = ''
  } catch (error) { exampleError.value = errorText(error) }
  finally { running.value = false }
}
</script>

<template>
  <details class="ws-card learning-tool-panel">
    <summary><GitBranch :size="17" />查教材、看演算</summary>
    <p class="tool-intro">卡在哪一步，就查哪一步。可以换一组数据看演算，再试做一道。</p>
    <div class="tool-grid">
      <section>
        <h3><BookOpen :size="16" /> 查公开教材</h3>
        <form @submit.prevent="search()">
          <label class="tool-field">输入知识点或问题
            <input v-model="query" maxlength="120" placeholder="例如：图里一层一层往外走，应该怎么排队？" />
          </label>
          <div class="tool-actions">
            <button class="ws-btn primary" :disabled="searching || !query.trim()">查教材</button>
            <button class="ws-btn" type="button" :disabled="searching" @click="search(exampleTitle)">查{{ algorithm === 'huffman' ? '哈夫曼' : 'BFS' }}</button>
          </div>
        </form>
        <p v-if="searching" role="status">正在查找章节…</p>
        <p v-if="referenceError" role="alert">{{ referenceError }}</p>
        <p v-if="reference?.sources.length === 0" role="status">
          {{ reference.clarification ?? '暂未找到匹配的公开章节。目前可查哈夫曼编码、图的基本概念和图的遍历。' }}
        </p>
        <ul v-if="reference?.sources.length" class="tool-sources" aria-label="公开教材搜索结果">
          <li v-for="source in reference.sources" :key="source.url">
            <a :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }} ↗</a>
            <small>{{ source.publisher }} · {{ source.language }}原文</small>
            <p>{{ source.guide }}</p>
          </li>
        </ul>
      </section>
      <section>
        <h3><GitBranch :size="16" /> 看分步演算</h3>
        <div class="tool-actions" aria-label="选择演算主题">
          <button class="ws-btn" :aria-pressed="algorithm === 'huffman'" :disabled="running" @click="pick('huffman')">哈夫曼编码</button>
          <button class="ws-btn" :aria-pressed="algorithm === 'bfs'" :disabled="running" @click="pick('bfs')">广度优先遍历（BFS）</button>
        </div>
        <form @submit.prevent="run('demonstrate')">
          <label v-if="algorithm === 'huffman'" class="tool-field">字符权值（按 A、B、C…排列）
            <input v-model="weights" maxlength="30" :disabled="running" @input="resetExample" />
          </label>
          <template v-else>
            <label class="tool-field">无向边（如 A-B, A-C）
              <input v-model="edges" maxlength="100" :disabled="running" @input="resetExample" />
            </label>
            <label class="tool-field">起点
              <input v-model="start" maxlength="1" :disabled="running" @input="resetExample" />
            </label>
          </template>
          <p class="tool-rule">{{ algorithm === 'huffman' ? '同权时先取较早入队的节点；先取的节点接在左边。' : '遇到多个未发现的邻点时，按字母顺序入队。' }}</p>
          <div class="tool-actions">
            <button class="ws-btn primary" :disabled="running">开始演算</button>
            <button class="ws-btn" type="button" :disabled="running" @click="run('practice')">{{ mode === 'practice' ? '再换一道' : '换一道自测' }}</button>
          </div>
        </form>
        <p v-if="running" role="status">正在演算…</p>
        <p v-if="exampleError" role="alert">{{ exampleError }}</p>
        <div v-if="result" class="tool-result">
          <p><strong>{{ mode === 'practice' ? '自测输入' : '本次输入' }}：</strong>{{ result.description }}</p>
          <LearningExampleGraph v-if="result.graph && !step" :graph="result.graph" />
          <form v-if="result.question && !result.feedback" @submit.prevent="run('practice', true)">
            <label class="tool-field">{{ result.question }}
              <input v-model="prediction" maxlength="40" :placeholder="algorithm === 'huffman' ? '例如 010' : '例如 ABCDE'" />
            </label>
            <button class="ws-btn primary" :disabled="running || !prediction.trim()">核对答案</button>
          </form>
          <p v-if="result.feedback" role="status"><strong>{{ result.feedback.correct ? '答对了！' : '这次还没答对。' }}</strong>
            答案：{{ result.feedback.expected }}。可以回看每一步。</p>
          <template v-if="step">
            <div class="tool-actions" aria-label="演算步骤">
              <button class="ws-btn" :disabled="index === 0" @click="index--">上一步</button>
              <button class="ws-btn primary" :disabled="index >= last" @click="index++">下一步</button>
            </div>
            <p class="tool-step" aria-live="polite"><strong>第 {{ index + 1 }} / {{ last + 1 }} 步</strong> {{ step.text }}</p>
            <p v-if="step.queue" class="tool-data"><strong>队列：</strong>{{ step.queue.join(' → ') || '空' }}</p>
            <p v-if="step.order" class="tool-data"><strong>已访问：</strong>{{ step.order.join(' → ') || '还未访问' }}</p>
            <LearningExampleGraph v-if="result.graph" :graph="result.graph" :step="step" />
            <LearningTree v-if="step.diagram" :diagram="step.diagram" :paths="[step.codes?.[highlight] || '']" label="本步哈夫曼树" />
            <div v-if="step.codes" class="tool-actions" aria-label="查看字符路径">
              <button v-for="(code, char) in step.codes" :key="char" class="ws-btn" :aria-pressed="highlight === char" @click="highlight = char">{{ char }}：{{ code }}</button>
            </div>
          </template>
        </div>
      </section>
    </div>
    <CircularQueueExample />
  </details>
</template>

<style scoped>
.learning-tool-panel { min-width: 0; width: 100%; }
summary { display: flex; align-items: center; gap: 8px; cursor: pointer; color: var(--text-primary); font-weight: 650; }
summary::after { content: '+'; margin-inline-start: auto; color: var(--color-primary); }
details[open] > summary::after { content: '−'; }
.tool-intro, .tool-rule, small { color: var(--text-secondary); font-size: 12px; }
.tool-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr)); gap: 12px; }
.tool-grid section { padding: 14px; border: 1px solid var(--bg-divider); border-radius: 10px; min-width: 0; }
h3 { display: flex; align-items: center; gap: 6px; color: var(--text-primary); margin: 0 0 10px; font-size: 15px; }
.tool-field { display: grid; gap: 5px; margin: 9px 0; font-size: 13px; }
input { min-width: 0; width: 100%; min-height: 38px; padding: 8px; color: var(--text-primary); background: var(--bg-primary); border: 1px solid var(--bg-divider); border-radius: 7px; font: inherit; }
input:focus-visible, summary:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
.tool-actions { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0; }
.tool-actions button[aria-pressed='true'] { border-color: var(--color-primary); background: var(--accent-soft); }
.tool-result, .tool-sources { border-top: 1px solid var(--bg-divider); margin: 12px 0 0; padding: 10px 0 0; font-size: 13px; overflow-wrap: anywhere; }
.tool-sources { list-style: none; }
.tool-sources li + li { border-top: 1px solid var(--bg-divider); padding-top: 8px; }
.tool-sources a { display: block; color: var(--color-primary); }
.tool-step { min-height: 3em; color: var(--text-primary); }
.tool-step strong { margin-right: 4px; }
.tool-data { margin: 6px 0; }
</style>
