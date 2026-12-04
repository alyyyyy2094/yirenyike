<script setup lang="ts">
import { ref } from 'vue'

const props = defineProps<{
  query: string
  busy: boolean
  materialBusy: boolean
  historyBusy: boolean
  switchingTaskMode: boolean
  archived: boolean
}>()
const emit = defineEmits<{
  'update:query': [value: string]
  submit: []
}>()
const entry = ref<HTMLDetailsElement>()

function close() {
  if (entry.value) entry.value.open = false
}

defineExpose({ close })
</script>

<template>
  <details ref="entry" class="runtime-tool">
    <summary>在线找资料</summary>
    <form class="runtime-tool-body runtime-reference-search" @submit.prevent="emit('submit')">
      <input :value="props.query" type="search" maxlength="120" placeholder="例如：快排双指针交换法"
        aria-label="要查的算法或知识点"
        :disabled="props.busy || props.materialBusy || props.historyBusy || props.archived"
        @input="emit('update:query', ($event.target as HTMLInputElement).value)">
      <button type="submit" :disabled="!props.query.trim() || props.busy || props.materialBusy || props.historyBusy || props.switchingTaskMode || props.archived">
        搜索
      </button>
    </form>
  </details>
</template>

<style scoped>
.runtime-tool-body { max-height: min(46vh, 390px); overflow: auto; padding: 2px 12px 10px; }
.runtime-reference-search { display: flex; gap: 8px; }
.runtime-reference-search input { flex: 1; min-width: 0; padding: 6px 8px; border: 1px solid var(--bg-divider); border-radius: 8px; background: var(--bg-content); color: inherit; font: inherit; }
.runtime-reference-search button { flex: none; padding: 6px 10px; border: 1px solid var(--bg-divider); border-radius: 8px; background: transparent; color: var(--color-primary); font: inherit; }
.runtime-reference-search button:disabled { opacity: .5; }
</style>
