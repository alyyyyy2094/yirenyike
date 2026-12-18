<script setup lang="ts">
import { computed } from 'vue'
import type { RuntimeVisualFallback } from '@/api/teachingRuntime'
import type { GeneratedStep } from '../lesson/layout'
import StepPager from './StepPager.vue'

const props = defineProps<{ fallback: RuntimeVisualFallback }>()
const emit = defineEmits<{ retry: [] }>()
const steps = computed<GeneratedStep[]>(() => (props.fallback.steps || []).map(step => ({
  title: step.title,
  detail: step.detail,
  ...(step.state?.length ? { state: step.state } : {}),
  ...(step.branch ? { branch: step.branch } : {}),
  ...(step.substeps?.length ? { substeps: step.substeps } : {}),
})))
</script>

<template>
  <section class="generated-visual generated-fallback" aria-label="互动图示生成失败">
    <header class="generated-fallback-head">
      <strong class="generated-fallback-title">{{ props.fallback.title || '互动图示' }}</strong>
      <span class="generated-fallback-note">{{ props.fallback.message || '互动图示生成失败，已改用文字步骤。' }}</span>
    </header>
    <div v-if="steps.length" class="generated-fallback-body">
      <StepPager :steps="steps" plain aria-label="文字步骤" />
    </div>
    <div class="generated-fallback-actions">
      <button type="button" @click="emit('retry')">重试生成</button>
    </div>
  </section>
</template>

<style scoped>
.generated-fallback { margin: 8px 0 10px; padding: 8px 10px; border: 1px solid var(--border-subtle); border-radius: 12px; background: var(--bg-secondary); overflow: hidden; }
.generated-fallback-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; margin-bottom: 6px; }
.generated-fallback-title { color: var(--text-primary); font: 600 14px/1.4 var(--font-sans); overflow-wrap: anywhere; }
.generated-fallback-note { color: var(--text-secondary); font-size: 12px; line-height: 1.5; }
.generated-fallback-body { border-top: 1px solid var(--border-subtle); padding-top: 8px; }
.generated-fallback-actions { display: flex; justify-content: flex-end; margin-top: 8px; }
.generated-fallback-actions button { min-height: 30px; padding: 3px 10px; border: 1px solid var(--border-subtle); border-radius: 8px; background: var(--bg-secondary); color: var(--color-primary); font: 600 12px/1.4 var(--font-sans); cursor: pointer; }
.generated-fallback-actions button:hover { background: var(--accent-soft); border-color: var(--accent-border); }
</style>
