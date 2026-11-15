<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { DrawingResult } from '@/api/learningDrawing'
import LearningExampleGraph from './LearningExampleGraph.vue'

const props = defineProps<{ drawing: DrawingResult; expanded?: boolean }>()
const open = ref(false)
const index = ref(0)
const steps = computed(() => props.drawing.steps ?? [])
const step = computed(() => steps.value[index.value])
const targetIndex = computed(() => props.drawing.target_index ?? null)
const atTarget = computed(() => targetIndex.value !== null && index.value === targetIndex.value)
const targetLabel = computed(() => {
  const target = props.drawing.target
  if (!target) return ''
  return `${target.vertex} 第 ${target.occurrence} 次${target.event === 'enqueue' ? '入队' : '出队'}`
})

function reset() {
  index.value = targetIndex.value ?? 0
}
watch(() => props.expanded, value => {
  if (value) {
    open.value = true
    reset()
  }
}, { immediate: true })
watch(() => props.drawing, reset)
</script>

<template>
  <div class="conversation-drawing">
    <button v-if="!open" class="ws-btn" type="button" @click="open = true">查看这张 BFS 图</button>
    <section v-else class="conversation-example" aria-label="BFS 绘图结果">
    <header class="conversation-example-head">
      <div>
        <h3>BFS 队列演算</h3>
        <p>{{ drawing.description }}</p>
      </div>
      <button class="ws-btn" type="button" @click="open = false">收起演算</button>
    </header>
    <p v-if="targetLabel" class="ws-muted">已按你的要求画到：{{ targetLabel }}。<span v-if="atTarget">当前就是目标步骤。</span></p>
    <div v-if="drawing.graph" class="conversation-example-body">
      <div class="conversation-example-figure">
        <LearningExampleGraph :graph="drawing.graph" :step="step" />
      </div>
      <div v-if="step" class="conversation-example-state" aria-live="polite">
        <p class="conversation-step-count">第 {{ index + 1 }} / {{ steps.length }} 步</p>
        <p>{{ step.text }}</p>
        <dl>
          <div><dt>队列</dt><dd>{{ step.queue?.join(' → ') || '空' }}</dd></div>
          <div><dt>已访问</dt><dd>{{ step.order?.join(' → ') || '还未访问' }}</dd></div>
        </dl>
      </div>
    </div>
    <div v-if="step" class="conversation-example-navigation" aria-label="BFS 演算步骤">
      <button type="button" :disabled="index === 0" @click="index = 0">从头看</button>
      <button type="button" :disabled="index === 0" @click="index--">上一步</button>
      <button class="primary" type="button" :disabled="index + 1 >= steps.length" @click="index++">下一步</button>
    </div>
    </section>
  </div>
</template>
