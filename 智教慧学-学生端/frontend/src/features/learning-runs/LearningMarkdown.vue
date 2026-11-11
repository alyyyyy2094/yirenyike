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
.learning-markdown {
  max-width: 72ch;
  margin: 0 auto;
  color: var(--text-secondary);
  font-size: 14px;
  line-height: 1.95;
  overflow-wrap: anywhere;
}
.learning-markdown :deep(p) { margin: 0 0 1em; }
.learning-markdown :deep(> :first-child) { margin-top: 0; }
.learning-markdown :deep(> :last-child) { margin-bottom: 0; }
.learning-markdown :deep(h1),
.learning-markdown :deep(h2),
.learning-markdown :deep(h3),
.learning-markdown :deep(h4) { margin: 1.5em 0 .65em; color: var(--text-primary); line-height: 1.5; }
.learning-markdown :deep(h2) { font-size: 18px; }
.learning-markdown :deep(h3) { font-size: 16px; }
.learning-markdown :deep(strong) { color: var(--text-primary); font-weight: 600; }
.learning-markdown :deep(ul), .learning-markdown :deep(ol) { padding-left: 1.5em; margin: 0 0 1em; }
.learning-markdown :deep(li) { margin: .35em 0; }
.learning-markdown :deep(pre) { white-space: pre; overflow-x: auto; padding: 14px; border-radius: 8px; background: var(--bg-container); line-height: 1.7; }
.learning-markdown :deep(code) { font-family: monospace; font-size: .92em; }
.learning-markdown :deep(blockquote) { margin: 1.2em 0; padding: .1em 0 .1em 1em; border-left: 3px solid var(--accent-border); color: var(--text-tertiary); }
.learning-markdown :deep(a) { color: var(--color-primary); text-decoration: underline; }
.learning-markdown :deep(table) { display: block; overflow-x: auto; border-collapse: collapse; margin: 1em 0; }
.learning-markdown :deep(th), .learning-markdown :deep(td) { border: 1px solid var(--bg-divider); padding: 7px 11px; }
.learning-markdown :deep(hr) { border: 0; border-top: 1px solid var(--bg-divider); margin: 1.5em 0; }
</style>
