<template>
  <div class="tool-details">
    <p v-if="tool.purpose" class="purpose">{{ tool.purpose }}</p>
    <dl v-if="tool.inputSummary?.length" class="detail-list">
      <template v-for="field in tool.inputSummary" :key="field.label">
        <dt>{{ field.label }}</dt>
        <dd>{{ field.value }}</dd>
      </template>
    </dl>
    <div v-if="tool.resultSummary" class="result-summary">
      <span class="result-label">结果</span>
      <span>{{ tool.resultSummary }}</span>
    </div>
    <div v-if="tool.documentExcerpt" class="document-excerpt">
      <span class="excerpt-label">教材原文</span>
      <pre>{{ tool.documentExcerpt }}</pre>
    </div>
  </div>
</template>

<script setup lang="ts">
import type { AgentToolPresentation } from '@/types/agent'

defineProps<{ tool: AgentToolPresentation }>()
</script>

<style scoped>
.tool-details {
  margin-top: 8px;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--bg-primary);
  border: 1px solid var(--bg-divider);
  color: var(--text-secondary);
  font-size: 12px;
}
.purpose { margin: 0 0 8px; line-height: 1.5; }
.detail-list {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 4px 10px;
  margin: 0;
}
.detail-list dt { color: var(--text-tertiary); }
.detail-list dd { margin: 0; color: var(--text-primary); word-break: break-word; }
.result-summary {
  display: flex;
  gap: 10px;
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--bg-divider);
}
.result-label { color: var(--text-tertiary); flex-shrink: 0; }
.document-excerpt {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--bg-divider);
}
.excerpt-label { display: block; margin-bottom: 6px; color: var(--text-tertiary); }
.document-excerpt pre {
  max-height: 320px;
  margin: 0;
  padding: 8px 10px;
  overflow: auto;
  border-radius: 6px;
  background: var(--bg-secondary);
  color: var(--text-primary);
  font: inherit;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-word;
}
</style>
