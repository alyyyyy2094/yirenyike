<script setup lang="ts">
import { onMounted, ref } from 'vue'
import request from '@/utils/request'

interface EvidenceItem { kind?: string; detail?: string; text?: string; ref?: string }
interface LearningHistory {
  facts?: EvidenceItem[]
  hypotheses?: EvidenceItem[]
  unknowns?: EvidenceItem[]
  counts?: Record<string, number>
}

const props = defineProps<{ courseId: number | null }>()
const snapshot = ref<LearningHistory | null>(null)
const loading = ref(false)
const error = ref('')

function label(item: EvidenceItem): string {
  return item.detail || item.text || item.kind || item.ref || ''
}

async function load() {
  if (!props.courseId || loading.value) return
  loading.value = true
  error.value = ''
  try {
    snapshot.value = await request.get<LearningHistory>('/learning/evidence/snapshot', {
      params: { course_id: props.courseId }, timeout: 30000,
    })
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '加载学习历史失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
defineExpose({ load })
</script>

<template>
  <div class="learning-history-panel">
    <p v-if="loading" class="learning-history-hint">正在读取本人学习历史…</p>
    <p v-else-if="error" class="learning-history-error" role="alert">{{ error }}</p>
    <template v-else-if="snapshot">
      <section v-if="snapshot.facts?.length">
        <h4>事实</h4>
        <ul><li v-for="(item, index) in snapshot.facts.slice(0, 5)" :key="index">{{ label(item) }}</li></ul>
      </section>
      <section v-if="snapshot.hypotheses?.length">
        <h4>暂定假设</h4>
        <ul><li v-for="(item, index) in snapshot.hypotheses.slice(0, 5)" :key="index">{{ label(item) }}</li></ul>
      </section>
      <section v-if="snapshot.unknowns?.length">
        <h4>未知</h4>
        <ul><li v-for="(item, index) in snapshot.unknowns.slice(0, 5)" :key="index">{{ label(item) }}</li></ul>
      </section>
      <p v-if="!snapshot.facts?.length && !snapshot.hypotheses?.length" class="learning-history-hint">
        暂无可展示的本人学习历史；只读，不写掌握度。
      </p>
    </template>
    <button v-else type="button" :disabled="!courseId || loading" @click="load">读取本人学习历史</button>
  </div>
</template>

<style scoped>
.learning-history-panel { display: grid; gap: 6px; font-size: 12px; }
.learning-history-panel h4 { margin: 4px 0 2px; font-size: 12px; }
.learning-history-panel ul { margin: 0; padding-left: 18px; display: grid; gap: 3px; }
.learning-history-hint { margin: 0; color: var(--aly-muted, #a6adc8); }
.learning-history-error { margin: 0; color: #f38ba8; }
.learning-history-panel button { justify-self: start; padding: 6px 10px; border-radius: 7px; border: 1px solid var(--aly-border, #313244); background: transparent; color: inherit; }
</style>
