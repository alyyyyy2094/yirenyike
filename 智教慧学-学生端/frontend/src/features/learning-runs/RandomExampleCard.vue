<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { learningExamplesApi, type RandomExample } from '@/api/learningExamples'

const props = defineProps<{
  sectionCode?: string
  method?: string
  capability?: 'practice' | 'demo'
  disabled?: boolean
}>()
const emit = defineEmits<{
  practice: [example: RandomExample]
  demo: [example: RandomExample]
}>()

const example = ref<RandomExample | null>(null)
const recent = ref<string[]>([])
const loading = ref(false)
const error = ref('')

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    example.value = await learningExamplesApi.random({
      section_code: props.sectionCode,
      method: props.method,
      capability: props.capability || 'practice',
      exclude: recent.value.slice(-3).join(','),
    })
    if (example.value) recent.value.push(example.value.example_id)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '加载随机示例失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
defineExpose({ load, example })
</script>

<template>
  <div class="random-example">
    <p v-if="loading" class="random-example-hint">正在抽取随机示例…</p>
    <p v-else-if="error" class="random-example-error" role="alert">{{ error }}</p>
    <template v-else-if="example">
      <div class="random-example-head">
        <strong>{{ example.title }}</strong>
        <span>{{ example.difficulty }} · {{ example.example_id }}</span>
      </div>
      <p class="random-example-tags">{{ example.tags.join(' · ') }}</p>
      <div class="random-example-actions">
        <button type="button" :disabled="disabled || !example.supports_practice" @click="emit('practice', example)">用这道题练习</button>
        <button type="button" :disabled="disabled || !example.supports_demo" @click="emit('demo', example)">看这道题演示</button>
        <button type="button" :disabled="disabled || loading" @click="load">换一个</button>
      </div>
    </template>
    <button v-else type="button" :disabled="disabled || loading" @click="load">抽一个随机示例</button>
  </div>
</template>

<style scoped>
.random-example { display: grid; gap: 6px; font-size: 12px; }
.random-example-hint, .random-example-tags { margin: 0; color: var(--aly-muted, #a6adc8); }
.random-example-error { margin: 0; color: #f38ba8; }
.random-example-head { display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: baseline; }
.random-example-head span { color: var(--aly-muted, #a6adc8); font-size: 11px; }
.random-example-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.random-example-actions button { padding: 6px 10px; border-radius: 7px; border: 1px solid var(--aly-border, #313244); background: transparent; color: inherit; }
.random-example-actions button:disabled { opacity: .5; }
</style>
