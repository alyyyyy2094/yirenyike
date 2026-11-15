<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { BookOpen, GitBranch } from 'lucide-vue-next'
import { findReference, simulateExample, type ExampleInput, type ExampleResult, type ReferenceResult } from '@/api/learningTools'
import LearningExampleGraph from './LearningExampleGraph.vue'

const props = defineProps<{ review?: boolean }>()
const open = ref<'example' | 'reference' | null>(null)
const example = ref<ExampleResult | null>(null)
const reference = ref<ReferenceResult | null>(null)
const pending = ref(false)
const error = ref('')
const index = ref(0)
const step = computed(() => example.value?.steps?.[index.value])
const last = computed(() => (example.value?.steps?.length ?? 1) - 1)
const exampleButton = ref<HTMLButtonElement | null>(null)
const referenceButton = ref<HTMLButtonElement | null>(null)
const panel = ref<HTMLElement | null>(null)

// 字母示例独立于正式题库。阅读看分层，错后用另一张有公共邻点的图复盘入队。
const readingExample: ExampleInput = {
  algorithm: 'bfs', edges: [['A', 'B'], ['A', 'C'], ['B', 'D'], ['C', 'E']], start: 'A',
}
const reviewExample: ExampleInput = {
  algorithm: 'bfs', edges: [['A', 'B'], ['A', 'C'], ['B', 'D'], ['C', 'D'], ['D', 'E']], start: 'A',
}

async function show(kind: 'example' | 'reference') {
  if (pending.value) return
  open.value = kind
  error.value = ''
  pending.value = !(kind === 'example' ? example.value : reference.value)
  await nextTick()
  panel.value?.focus()
  if (!pending.value) return
  try {
    if (kind === 'example') example.value = await simulateExample(props.review ? reviewExample : readingExample, 'demonstrate')
    else reference.value = await findReference('6.3 广度优先搜索 BFS 的队列和顶点标记')
  } catch {
    error.value = kind === 'example' ? '演示暂时打不开，可以重试或继续当前学习。' : '教材暂时查不到，可以重试或继续阅读。'
  } finally {
    pending.value = false
  }
}

async function close() {
  const trigger = open.value === 'example' ? exampleButton : referenceButton
  open.value = null
  await nextTick()
  trigger.value?.focus()
}
</script>

<template>
  <div class="bfs-support">
    <div class="ws-actions">
      <button ref="exampleButton" type="button" :disabled="pending" :aria-expanded="open === 'example'" @click="show('example')">
        <GitBranch :size="14" />{{ review ? '用另一张图看一遍' : '看队列怎样逐步变化' }}
      </button>
      <button v-if="!review" ref="referenceButton" type="button" :disabled="pending" :aria-expanded="open === 'reference'" @click="show('reference')">
        <BookOpen :size="14" />查本节教材
      </button>
    </div>

    <section v-if="open" ref="panel" tabindex="-1" class="bfs-panel"
      :aria-label="open === 'example' ? '广度优先遍历演示' : '本节公开教材'">
      <h3>{{ open === 'example' ? '跟着队列走一遍 BFS' : '广度优先遍历 · 公开教材' }}</h3>
      <p v-if="pending" role="status">{{ open === 'example' ? '正在准备示例…' : '正在查找本节教材…' }}</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <template v-if="open === 'example' && example?.graph && step">
        <p v-if="review" class="ws-muted">留意 B 和 C 都连着 D：D 第一次入队就标记，之后遇到 D 不再入队。</p>
        <p v-else class="ws-muted">从 A 开始，先把起点入队并标记。每步取出队首，再把未发现的邻点按字母顺序入队。</p>
        <LearningExampleGraph :graph="example.graph" :step="step" />
        <p class="graph-legend">粗边：当前访问 · 虚边：等待出队 · 填色：已访问</p>
        <div class="ws-actions" aria-label="BFS 演示步骤">
          <button type="button" :disabled="index === 0" @click="index--">上一步</button>
          <button type="button" :disabled="index >= last" @click="index++">下一步</button>
        </div>
        <div aria-live="polite">
          <p>第 {{ index + 1 }} / {{ last + 1 }} 步：{{ step.text }}</p>
          <p>队列：{{ step.queue?.join(' → ') || '空' }}；已访问：{{ step.order?.join(' → ') || '还未访问' }}</p>
        </div>
      </template>
      <template v-if="open === 'reference' && reference">
        <p v-if="!reference.sources.length">{{ reference.clarification || '暂未找到本节的公开章节。' }}</p>
        <ul v-else class="source-list">
          <li v-for="source in reference.sources" :key="source.url">
            <a :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }} ↗</a>
            <small>{{ source.publisher }} · {{ source.language }}原文</small>
            <p>{{ source.guide }}</p>
          </li>
        </ul>
      </template>
      <div class="ws-actions">
        <button v-if="error" type="button" @click="show(open)">重试</button>
        <button type="button" :disabled="pending" @click="close">{{ review ? '返回作答结果' : '返回当前阅读' }}</button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.bfs-support { margin-block: 12px; min-width: 0; }
.bfs-panel { margin-top: 8px; padding: 12px; border: 1px solid var(--bg-divider); border-radius: 10px; overflow-wrap: anywhere; }
.bfs-panel h3 { margin: 0 0 8px; }
.graph-legend, .source-list small { color: var(--text-secondary); font-size: 12px; }
.graph-legend { text-align: center; }
.source-list { list-style: none; padding: 0; }
.source-list a, .source-list small { display: block; }
</style>
