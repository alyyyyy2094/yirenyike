<script setup lang="ts">
import type { LearningStudyPoint } from '@/api/learningRuns'

defineProps<{ point: LearningStudyPoint }>()
</script>

<template>
  <article class="study-point-card" :class="{ recommended: point.recommended }">
    <header>
      <h4>{{ point.title }}</h4>
      <span v-if="point.recommended">按近期作答优先复习</span>
    </header>
    <dl>
      <dt>重点</dt><dd>{{ point.key_point }}</dd>
      <dt>易错点</dt><dd>{{ point.common_error }}</dd>
      <dt>例子</dt><dd>{{ point.example }}</dd>
      <dt>自查</dt><dd>{{ point.check }}</dd>
    </dl>
    <a v-if="point.url" :href="point.url" target="_blank" rel="noopener noreferrer">{{ point.source_title }} ↗</a>
  </article>
</template>

<style scoped>
.study-point-card {
  min-width: 0;
  padding: 14px;
  border: 1px solid var(--bg-divider);
  border-radius: 10px;
  background: var(--bg-secondary);
}
.study-point-card.recommended { border-color: var(--color-primary); }
header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 4px 10px; }
h4 { margin: 0; font-size: 15px; color: var(--text-primary); }
header span, a { color: var(--color-primary); font-size: 12px; }
dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 8px 12px; margin: 12px 0; font-size: 13px; line-height: 1.55; }
dt { font-weight: 650; color: var(--text-primary); }
dd { margin: 0; color: var(--text-secondary); }
</style>
