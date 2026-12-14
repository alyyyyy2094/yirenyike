<script setup lang="ts">
import { ref } from 'vue'
import SrlReflectionCard from '@/features/study-plan/SrlReflectionCard.vue'

const props = defineProps<{
  courseId: number | null
  runId: string | null
}>()
const entry = ref<HTMLDetailsElement>()

function close() {
  if (entry.value) entry.value.open = false
}

defineExpose({ close })
</script>

<template>
  <details v-if="props.courseId" ref="entry" class="runtime-tool runtime-reflection">
    <summary>学习反思<span class="optional">（可跳过）</span></summary>
    <div class="runtime-tool-body">
      <div class="runtime-reflection-head">
        <span>写一句有助于调整下一步；暂时不写也不影响对话。</span>
        <button type="button" class="runtime-chat-icon" @click="close">稍后再说（跳过）</button>
      </div>
      <SrlReflectionCard :course-id="props.courseId" :run-id="props.runId" />
    </div>
  </details>
</template>

<style scoped>
.runtime-reflection { min-width: 0; max-width: 100%; }
.runtime-tool-body { max-height: min(46vh, 390px); overflow: auto; padding: 2px 12px 10px; }
.runtime-reflection .runtime-tool-body { overflow-x: hidden; }
.runtime-reflection-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; flex-wrap: wrap; margin: 2px 0 8px; color: var(--text-secondary); font-size: 11.5px; line-height: 1.6; }
.runtime-reflection-head span { min-width: 0; overflow-wrap: anywhere; }
.runtime-chat-icon { font-size: 12px; color: var(--color-primary); background: transparent; border: 0; cursor: pointer; text-decoration: underline; }
@media (max-width: 540px) { .optional { display: none; } }
</style>
