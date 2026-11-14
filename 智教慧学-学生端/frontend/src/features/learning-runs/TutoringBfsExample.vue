<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { simulateExample, type ExampleInput, type ExampleResult } from '@/api/learningTools'
import LearningExampleGraph from './LearningExampleGraph.vue'

const props = defineProps<{ topic: 'queue' | 'discovery'; targeted?: boolean; continueLabel?: string; expanded?: boolean }>()
const emit = defineEmits<{ finish: [] }>()
const view = ref<'normal' | 'late' | 'practice' | null>(null)
const result = ref<ExampleResult>()
const waiting = ref(false)
const error = ref('')
const index = ref(0)
const prediction = ref('')
const trigger = ref<HTMLButtonElement | null>(null)
const panel = ref<HTMLElement | null>(null)
const step = computed(() => result.value?.steps?.[index.value])
const count = computed(() => result.value?.steps?.length ?? 0)

function input(kind: NonNullable<typeof view.value>): ExampleInput {
  if (kind === 'practice') {
    if (props.targeted && props.topic === 'discovery') {
      return { algorithm: 'bfs', start: 'G', edges: [['G', 'H'], ['G', 'J'], ['H', 'L'], ['J', 'L']], challenge: 'discovery' }
    }
    if (props.targeted) {
      return { algorithm: 'bfs', start: 'M', edges: [['M', 'J'], ['M', 'K'], ['J', 'L'], ['L', 'N']], challenge: 'queue_state' }
    }
    return { algorithm: 'bfs', start: 'M', edges: [['M', 'J'], ['M', 'K'], ['J', 'L'], ['J', 'N'], ['K', 'N']], challenge: 'next_vertex' }
  }
  return {
    algorithm: 'bfs', start: 'A', edges: props.topic === 'queue'
      ? [['A', 'B'], ['A', 'C'], ['B', 'D']]
      : [['A', 'B'], ['A', 'C'], ['B', 'D'], ['C', 'D']],
    ...(kind === 'late' ? { comparison: 'late_marking' } : {}),
  }
}

async function show(kind: NonNullable<typeof view.value>, answer?: string, focus = true) {
  if (waiting.value) return
  const focusPanel = !view.value
  view.value = kind
  error.value = ''
  if (!answer) {
    prediction.value = ''
    result.value = undefined
    index.value = 0
  }
  waiting.value = true
  if (focus && focusPanel) {
    await nextTick()
    panel.value?.focus()
  }
  try {
    result.value = await simulateExample(input(kind), kind === 'practice' ? 'practice' : 'demonstrate', answer)
  } catch {
    error.value = '这一步暂时加载失败，请重试。'
  } finally {
    waiting.value = false
  }
}
onMounted(() => { if (props.expanded) void show('normal', undefined, false) })

async function close() {
  view.value = null
  result.value = undefined
  await nextTick()
  trigger.value?.focus()
}
</script>

<template>
  <div class="tutor-bfs">
    <button v-if="!view" ref="trigger" class="ws-btn" type="button" @click="show('normal')">
      {{ targeted ? (topic === 'queue' ? '看队列怎样更新' : '看入队时怎样标记') : '逐步看队列' }}
    </button>
    <section v-else ref="panel" tabindex="-1" aria-label="BFS 队列演算">
      <div class="ws-actions">
        <button type="button" :disabled="waiting" :aria-pressed="view === 'normal'" @click="show('normal')">入队时标记</button>
        <button v-if="topic === 'discovery'" type="button" :disabled="waiting" :aria-pressed="view === 'late'" @click="show('late')">出队时才标记</button>
        <button type="button" :disabled="waiting" :aria-pressed="view === 'practice'" @click="show('practice')">换张图试一题</button>
        <button type="button" :disabled="waiting" @click="close">收起演算</button>
      </div>
      <p v-if="waiting" role="status">正在计算队列…</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <p v-if="view === 'late'">对照做法：出队才标记，不另外记录已入队的点；重复项出队时跳过。</p>
      <p v-if="result">{{ result.description }}</p>
      <LearningExampleGraph v-if="result?.graph" :graph="result.graph" :step="step" />
      <form v-if="view === 'practice' && result?.question && !result.feedback" @submit.prevent="show('practice', prediction.trim())">
        <p v-if="targeted && topic === 'discovery'">{{ result.question }}</p>
        <div v-if="targeted && topic === 'discovery'" class="ws-actions">
          <button class="ws-btn" type="button" :disabled="waiting" @click="show('practice', '是')">再次入队</button>
          <button class="ws-btn" type="button" :disabled="waiting" @click="show('practice', '否')">保留原队列</button>
        </div>
        <label v-else>
          {{ result.question }}（相邻顶点按字母顺序入队）
          <input v-model="prediction" class="ws-input" :aria-label="targeted ? '当前队列' : '下一个出队的顶点'" :maxlength="targeted ? 24 : 1" required autocomplete="off" />
        </label>
        <button v-if="!targeted || topic === 'queue'" class="ws-btn" type="submit" :disabled="waiting || !prediction.trim()">核对</button>
      </form>
      <p v-if="result?.feedback" role="status">
        {{ result.feedback.correct ? '答对了。' : '再对照一下队列。' }}
        {{ !targeted ? '下一个出队的是 ' + result.feedback.expected + '。' :
          topic === 'queue' ? '队列为 ' + result.feedback.expected + '。' : '已经入队并标记的顶点保留原位置。' }}
      </p>
      <button v-if="targeted && result?.feedback" class="ws-btn primary" type="button" @click="emit('finish')">
        {{ continueLabel || '回到原学习路线' }}
      </button>
      <template v-if="step">
        <div class="ws-actions" aria-label="BFS 演算步骤">
          <button type="button" :disabled="index === 0" @click="index--">上一步</button>
          <button type="button" :disabled="index + 1 >= count" @click="index++">下一步</button>
        </div>
        <div aria-live="polite">
          <p>第 {{ index + 1 }} / {{ count }} 步：{{ step.text }}</p>
          <p>队列：{{ step.queue?.join(' → ') || '空' }}；已访问：{{ step.order?.join(' → ') || '还未访问' }}</p>
        </div>
      </template>
    </section>
  </div>
</template>

<style scoped>
.tutor-bfs { margin-top: 8px; }
.tutor-bfs section { padding: 8px; border: 1px solid var(--bg-divider); border-radius: 8px; }
.tutor-bfs p { margin: 6px 0; }
.tutor-bfs form { display: flex; align-items: end; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.tutor-bfs input { display: block; width: 12ch; margin-top: 4px; }
</style>
