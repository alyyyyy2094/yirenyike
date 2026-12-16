<script setup lang="ts">
defineProps<{ follow: boolean; previewLabel?: string }>()
defineEmits<{ toggle: []; resume: [] }>()
</script>

<template>
  <div class="lesson-mode" role="group" aria-label="演示模式">
    <button type="button" class="mode-toggle" :aria-pressed="follow" @click="$emit('toggle')">
      {{ follow ? '跟随讲解' : '自由探索' }}
    </button>
    <button v-if="!follow" type="button" class="back" @click="$emit('resume')">回到讲解</button>
    <span v-if="previewLabel" class="preview" aria-live="polite">预览：{{ previewLabel }}</span>
  </div>
</template>

<style scoped>
.lesson-mode { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin: 4px 0; font-size: 12px; color: var(--text-secondary); }
.lesson-mode button { padding: 3px 8px; border: 1px solid var(--border-subtle); border-radius: 7px; background: none; color: var(--text-secondary); font: 600 12px var(--font-sans); cursor: pointer; }
.lesson-mode .mode-toggle[aria-pressed='true'] { border-color: var(--color-primary); color: var(--color-primary); background: var(--accent-soft); }
.lesson-mode .back { border-color: var(--color-primary); color: var(--color-primary); }
.lesson-mode .preview { color: var(--color-primary); }
</style>
