<script setup lang="ts">
import type { RuntimeTraceEntry, RuntimeUsage } from '@/api/teachingRuntime'

defineProps<{
  trace: RuntimeTraceEntry[]
  usage: RuntimeUsage | null
}>()
</script>

<template>
  <details v-if="trace.length" class="runtime-trace">
    <summary>执行轨迹 · {{ trace.length }} 步</summary>
    <ol>
      <li v-for="(item, index) in trace" :key="`${item.stage}-${index}`">
        <span class="runtime-trace-stage">{{ item.stage }}</span>
        <span>{{ item.summary || item.label }}</span>
        <em v-if="item.duration_ms != null">{{ item.duration_ms }} ms</em>
      </li>
    </ol>
    <p v-if="usage" class="runtime-trace-usage">
      模型 {{ usage.model_calls }} 次 · 工具 {{ usage.tool_calls }} 次 · 专家 {{ usage.expert_calls }} 次
      <span v-if="usage.route_calls"> · 路由 {{ usage.route_calls }} 次</span>
      <span v-if="usage.tokens"> · {{ usage.tokens }} tokens</span>
    </p>
  </details>
</template>

<style scoped>
.runtime-trace { margin-top: 8px; border-top: 1px dashed var(--bg-divider, #313244); padding-top: 6px; color: var(--text-secondary, #a6adc8); font-size: 11.5px; }
.runtime-trace summary { cursor: pointer; }
.runtime-trace ol { margin: 6px 0; padding-left: 18px; display: grid; gap: 3px; }
.runtime-trace li { line-height: 1.5; }
.runtime-trace-stage { display: inline-block; min-width: 44px; color: var(--color-primary, #f5c2e7); }
.runtime-trace em { margin-left: 6px; font-style: normal; opacity: .7; }
.runtime-trace-usage { margin: 4px 0 0; }
</style>
