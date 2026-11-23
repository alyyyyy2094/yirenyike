<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  capability?: string
  strategy?: string
  completed?: string[]
}>()

const stages = [
  { id: 'diagnostic', label: '诊断' },
  { id: 'explain', label: '讲解' },
  { id: 'practice', label: '练习' },
  { id: 'review', label: '复习' },
  { id: 'completed', label: '完成' },
]
const current = computed(() => {
  const done = new Set(props.completed || [])
  if (props.strategy === 'practice' || props.capability === 'practice') return 'practice'
  if (props.strategy === 'verify' || props.capability === 'review') return 'review'
  return [...stages].reverse().find(stage => done.has(stage.id))?.id || 'explain'
})
</script>

<template>
  <div class="mastery-stage" aria-label="学习阶段">
    <span
      v-for="stage in stages"
      :key="stage.id"
      class="mastery-stage-item"
      :class="{ active: stage.id === current, done: (completed || []).includes(stage.id) }"
    >{{ stage.label }}</span>
    <small>阶段只做展示；是否掌握仍由任务、回执和确定性门禁决定，模型不能直接宣布通过。</small>
  </div>
</template>

<style scoped>
.mastery-stage { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; font-size: 11.5px; }
.mastery-stage-item { padding: 2px 8px; border-radius: 999px; border: 1px solid var(--aly-border, #313244); color: var(--aly-muted, #a6adc8); }
.mastery-stage-item.active { border-color: var(--accent-border, #f5c2e766); background: var(--accent-soft, #f5c2e71a); color: var(--color-primary, #f5c2e7); }
.mastery-stage-item.done { border-color: #a6e3a155; color: #a6e3a1; }
.mastery-stage small { flex-basis: 100%; color: var(--aly-muted, #a6adc8); }
</style>
