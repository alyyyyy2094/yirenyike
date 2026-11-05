<script setup lang="ts">
import { computed } from 'vue'
import { renderLearningMarkdown } from './learningMarkdown'

const props = defineProps<{ content: string }>()
const html = computed(() => renderLearningMarkdown(props.content))
</script>

<template>
  <div class="learning-markdown" v-html="html" />
</template>

<style scoped>
.learning-markdown { line-height: 1.85; overflow-wrap: anywhere; }
.learning-markdown :deep(p) { margin: 8px 0; }
.learning-markdown :deep(> :first-child) { margin-top: 0; }
.learning-markdown :deep(> :last-child) { margin-bottom: 0; }
.learning-markdown :deep(strong) { font-weight: 600; }
.learning-markdown :deep(ul), .learning-markdown :deep(ol) { padding-left: 24px; margin: 10px 0; }
.learning-markdown :deep(pre) { white-space: pre; overflow-x: auto; padding: 12px; border-radius: 6px; background: var(--bg-container); }
.learning-markdown :deep(code) { font-family: monospace; }
.learning-markdown :deep(blockquote) { margin: 12px 0; padding-left: 14px; border-left: 3px solid var(--bg-divider); }
.learning-markdown :deep(a) { color: var(--color-primary); text-decoration: underline; }
.learning-markdown :deep(table) { display: block; overflow-x: auto; border-collapse: collapse; }
.learning-markdown :deep(th), .learning-markdown :deep(td) { border: 1px solid var(--bg-divider); padding: 6px 10px; }
</style>
