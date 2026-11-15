<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { simulateExample, type ExampleResult } from '@/api/learningTools'
import LearningTree from './LearningTree.vue'

const result = ref<ExampleResult>()
const index = ref(1)
const loading = ref(true)
const failed = ref(false)
const steps = computed(() => result.value?.steps ?? [])
const step = computed(() => steps.value[index.value])

async function load() {
  loading.value = true
  failed.value = false
  try {
    result.value = await simulateExample({ algorithm: 'huffman', weights: [2, 3, 7, 9] }, 'demonstrate')
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}
onMounted(load)
</script>

<template>
  <section class="conversation-example" aria-label="哈夫曼树演算">
    <header class="conversation-example-head">
      <div>
        <h3>哈夫曼树</h3>
        <p v-if="result">{{ result.description }}</p>
      </div>
    </header>
    <p v-if="loading" role="status">正在演算哈夫曼树…</p>
    <p v-else-if="failed" role="alert">演算暂时打不开。 <button class="ws-btn" type="button" @click="load">重试</button></p>
    <div v-else-if="step" class="conversation-example-body">
      <div class="conversation-example-figure">
        <LearningTree v-if="step.diagram" :diagram="step.diagram" label="哈夫曼树当前步骤" />
        <p v-else>下一步开始合并。</p>
      </div>
      <div class="conversation-example-state" aria-live="polite">
        <p class="conversation-step-count">第 {{ index + 1 }} / {{ steps.length }} 步</p>
        <p>{{ step.text }}</p>
        <dl v-if="step.queue || step.codes">
          <div v-if="step.queue"><dt>队列</dt><dd>{{ step.queue.join(' → ') }}</dd></div>
          <div v-for="(code, letter) in step.codes" :key="letter"><dt>{{ letter }}</dt><dd>{{ code }}</dd></div>
        </dl>
      </div>
    </div>
    <div v-if="step" class="conversation-example-navigation" aria-label="哈夫曼演算步骤">
      <button :disabled="index === 0" type="button" @click="index--">上一步</button>
      <button class="primary" :disabled="index + 1 >= steps.length" type="button" @click="index++">下一步</button>
    </div>
  </section>
</template>
