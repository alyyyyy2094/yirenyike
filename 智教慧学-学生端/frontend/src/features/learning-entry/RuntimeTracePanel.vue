<script setup lang="ts">
import { computed } from 'vue'
import { Check, ChevronDown, CircleAlert } from 'lucide-vue-next'
import type { RuntimeActivity } from './runtimeActivity'

const props = defineProps<{ steps: RuntimeActivity[]; active?: boolean; tokens?: number }>()
const current = computed(() => props.steps[props.steps.length - 1])
const summary = computed(() => props.active
  ? current.value?.state === 'running' ? `正在${current.value.label}` : current.value?.label || '正在连接工作台'
  : '处理过程')
const tokenLabel = computed(() => !props.active && props.tokens && props.tokens > 0
  ? `${props.tokens.toLocaleString('zh-CN')} Tokens`
  : '')
</script>

<template>
  <details v-if="steps.length" class="runtime-trace" :class="{ active }">
    <summary>
      <span v-if="active" class="activity-pulse" aria-hidden="true"></span>
      <span>{{ summary }}</span>
      <span v-if="tokenLabel" class="activity-tokens">{{ tokenLabel }}</span>
      <ChevronDown :size="14" class="activity-caret" aria-hidden="true" />
    </summary>
    <ol aria-label="已执行的学习步骤" role="list">
      <li v-for="(item, index) in steps" :key="`${item.key}-${index}`" :class="item.state">
        <span class="activity-mark" aria-hidden="true">
          <Check v-if="item.state === 'done'" :size="12" />
          <CircleAlert v-else-if="item.state === 'failed'" :size="13" />
          <i v-else />
        </span>
        <span>{{ item.label }}</span>
        <small v-if="item.state === 'failed' && item.key !== 'error'">暂不可用</small>
      </li>
    </ol>
  </details>
  <p v-else-if="active" class="runtime-trace-connecting" role="status">正在连接工作台</p>
  <div v-else-if="tokenLabel" class="runtime-trace activity-tokens">{{ tokenLabel }}</div>
</template>

<style scoped>
.runtime-trace { margin-top: 9px; color: var(--text-secondary); font-size: 12px; }
.runtime-trace.active { margin-top: 0; }
.runtime-trace summary { display: inline-flex; width: fit-content; max-width: 100%; align-items: center; gap: 7px; padding: 5px 0; cursor: pointer; list-style: none; }
.runtime-trace summary::-webkit-details-marker { display: none; }
.runtime-trace summary:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 3px; border-radius: 4px; }
.activity-tokens { font-variant-numeric: tabular-nums; white-space: nowrap; }
.activity-caret { opacity: .65; transition: transform .18s ease; }
.runtime-trace[open] .activity-caret { transform: rotate(180deg); }
.runtime-trace ol { display: grid; position: relative; width: fit-content; max-width: 100%; gap: 8px; list-style: none; margin: 6px 0 4px; padding: 0; }
.runtime-trace ol::before { content: ''; position: absolute; left: 8px; inset-block: 8px; border-left: 1px solid var(--bg-divider); }
.runtime-trace li { display: flex; align-items: center; gap: 8px; min-width: 0; line-height: 1.45; overflow-wrap: anywhere; }
.activity-mark { position: relative; display: grid; place-items: center; width: 17px; height: 17px; flex: 0 0 17px; border-radius: 50%; background: var(--bg-primary); border: 1px solid var(--bg-divider); }
.activity-mark i, .activity-pulse { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.activity-pulse, .running .activity-mark, .waiting .activity-mark { color: var(--color-primary); }
.activity-pulse { animation: activity-pulse .95s ease-in-out infinite alternate; }
.failed .activity-mark, .runtime-trace small { color: var(--color-warn, #a86713); }
.runtime-trace-connecting { margin: 0; color: var(--text-secondary); font-size: 12px; }
@keyframes activity-pulse { from { opacity: .4; } to { opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .activity-pulse, .activity-caret { animation: none; transition: none; } }
</style>
