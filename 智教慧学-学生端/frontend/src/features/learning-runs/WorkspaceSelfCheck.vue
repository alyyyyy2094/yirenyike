<script setup lang="ts">
import type { TraversalPreview } from '@/api/learningCoaching'

defineProps<{ preview: TraversalPreview, disabled: boolean }>()
defineEmits<{ select: [option: string] }>()
</script>

<template>
  <section class="ws-card" aria-label="变式自测">
    <strong>变式自测 · 不计成绩</strong>
    <p>{{ preview.question }}</p>
    <div class="ws-actions">
      <button v-for="option in preview.options" :key="option.value" type="button" class="ws-btn"
        :disabled="disabled" @click="$emit('select', option.value)">{{ option.value }}. {{ option.text }}</button>
    </div>
  </section>
</template>
