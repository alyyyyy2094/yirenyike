<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ data: Record<string, unknown> }>()

function record(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : undefined
}

const marker = computed(() => record(props.data.frame_checkpoint))
const correct = computed(() => typeof marker.value?.correct === 'boolean' ? marker.value.correct : undefined)
const expected = computed(() => {
  const value = marker.value?.expected
  return Array.isArray(value) ? value.map(String) : []
})
const parsed = computed(() => {
  const value = marker.value?.parsed
  return Array.isArray(value) ? value.map(String) : []
})
const description = computed(() => typeof props.data.description === 'string' ? props.data.description : '')
const steps = computed(() => {
  const rows = props.data.steps
  if (!Array.isArray(rows)) return []
  return rows.slice(0, 40).map(row => {
    const item = record(row)
    const text = item?.text
    if (typeof text === 'string' && text.trim()) return text.trim()
    const label = item?.label
    if (typeof label === 'string' && label.trim()) return label.trim()
    const note = item?.note
    return typeof note === 'string' ? note.trim() : ''
  }).filter(Boolean)
})
</script>

<template>
  <section class="checkpoint-result" aria-label="检查点结果">
    <header>
      <b>检查点结果</b>
      <small>自测 · 不计分</small>
    </header>
    <p v-if="correct !== undefined" :class="correct ? 'ok' : 'warn'">
      {{ correct ? '回答正确。' : '回答不正确。' }}
      <template v-if="expected.length">复算结果为 {{ expected.join('、') }}。</template>
    </p>
    <p v-if="parsed.length" class="answer">你的作答：{{ parsed.join('、') }}</p>
    <p v-if="description">{{ description }}</p>
    <ol v-if="steps.length" class="steps">
      <li v-for="(step, index) in steps" :key="index">{{ step }}</li>
    </ol>
  </section>
</template>

<style scoped>
.checkpoint-result { margin: 12px 0 0; padding: 10px 12px; border: 1px dashed var(--border-strong); border-radius: 10px; background: var(--bg-secondary); font-size: 13px; }
header { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
small { color: var(--text-secondary); }
p { margin: 6px 0; }
.ok { color: var(--color-primary); }
.warn { color: var(--orange, #f9e2af); }
.answer { color: var(--text-secondary); }
.steps { margin: 6px 0 0; padding-inline-start: 20px; display: grid; gap: 4px; }
</style>
