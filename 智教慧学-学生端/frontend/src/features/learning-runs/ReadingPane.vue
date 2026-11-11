<script setup lang="ts">
import LearningMarkdown from './LearningMarkdown.vue'

defineProps<{ body: string; label: string; disabled: boolean }>()
const emit = defineEmits<{ acknowledge: [] }>()
</script>

<template>
  <div class="reading-pane">
    <LearningMarkdown :content="body" />
    <div class="ws-actions">
      <button class="ws-btn primary" :disabled="disabled" @click="emit('acknowledge')">{{ label }}</button>
    </div>
  </div>
</template>
