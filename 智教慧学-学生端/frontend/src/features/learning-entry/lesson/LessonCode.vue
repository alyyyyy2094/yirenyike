<script setup lang="ts">
import { computed } from 'vue'
import type { CodeRef } from './layout'

const props = defineProps<{ code: CodeRef; line?: number | null; compact?: boolean }>()
const active = computed(() => typeof props.line === 'number' ? props.line : -1)
</script>

<template>
  <section class="lesson-code" :class="{ compact }" aria-label="已审核伪代码">
    <div class="head"><b>伪代码</b><span>{{ code.label }} · {{ code.version }}</span></div>
    <ol>
      <li v-for="(text, index) in code.lines" :key="index" :class="{ active: index === active }"
        :aria-current="index === active ? 'step' : undefined">
        <span class="number">{{ index + 1 }}</span><code>{{ text }}</code>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.lesson-code { margin: 10px 0 0; color: var(--text-primary); font-size: 13px; }
.head { display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: baseline; margin-bottom: 6px; }
.head span { color: var(--text-secondary); font-size: 12px; }
ol { list-style: none; margin: 0; padding: 0; border: 1px solid var(--border-subtle); border-radius: 10px; background: var(--bg-content); overflow: auto; }
li { display: flex; gap: 8px; padding: 3px 10px; border-left: 3px solid transparent; }
li.active { background: var(--accent-soft); border-left-color: var(--color-primary); }
.number { flex: 0 0 18px; text-align: right; color: var(--text-tertiary); font-variant-numeric: tabular-nums; }
code { white-space: pre; font: 12.5px/1.6 var(--font-code); color: inherit; }
.compact { max-height: 148px; }
</style>
