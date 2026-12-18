<script setup lang="ts">
import type { GeneratedStep } from '../lesson/layout'

const props = defineProps<{
  step: GeneratedStep
  index: number
  current?: boolean
  done?: boolean
  plain?: boolean
}>()
</script>

<template>
  <article class="gv-step-card" :class="{ 'is-current': props.current && !props.plain, 'is-done': props.done && !props.plain, 'is-plain': props.plain }">
    <header class="gv-step-head">
      <span class="gv-step-index" aria-hidden="true">{{ props.index + 1 }}</span>
      <h4 class="gv-step-title">{{ props.step.title }}</h4>
      <span v-if="props.step.branch" class="gv-step-branch">{{ props.step.branch }}</span>
      <span v-if="props.current && !props.plain" class="gv-step-now">当前</span>
    </header>
    <p v-if="props.step.detail" class="gv-step-detail">{{ props.step.detail }}</p>
    <ul v-if="props.step.state?.length" class="gv-step-state">
      <li v-for="item in props.step.state" :key="item">{{ item }}</li>
    </ul>
    <ol v-if="props.step.substeps?.length" class="gv-step-substeps">
      <li v-for="(sub, subIndex) in props.step.substeps" :key="subIndex">
        <span class="gv-sub-detail">{{ sub.detail }}</span>
        <span v-if="sub.state?.length" class="gv-sub-state">{{ sub.state.join(' · ') }}</span>
      </li>
    </ol>
  </article>
</template>

<style scoped>
.gv-step-card {
  min-width: 0;
  width: 100%;
  padding: 8px 10px;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md, 10px);
  background: var(--bg-secondary);
  color: var(--text-primary);
  overflow-wrap: anywhere;
}
.gv-step-card.is-current {
  border-color: var(--accent-border);
  background: var(--accent-soft);
  box-shadow: inset 3px 0 0 var(--color-primary);
}
.gv-step-card.is-done { border-color: var(--border-subtle); }
.gv-step-card.is-plain { background: var(--bg-secondary); }
.gv-step-head { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; min-width: 0; }
.gv-step-index {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 20px;
  padding: 0 5px;
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--color-primary);
  font: 700 11px/1 var(--font-sans);
}
.gv-step-title { margin: 0; flex: 1 1 auto; min-width: 0; font: 700 13.5px/1.45 var(--font-sans); color: var(--text-primary); }
.gv-step-branch {
  flex: 0 0 auto;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--orange);
  font-size: 11.5px;
  line-height: 1.5;
}
.gv-step-now {
  flex: 0 0 auto;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--color-primary);
  color: var(--color-on-primary, #fff);
  font-size: 10.5px;
  font-weight: 600;
}
.gv-step-detail { margin: 4px 0 0; font-size: 12.5px; line-height: 1.55; color: var(--text-secondary); }
.gv-step-state {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin: 5px 0 0;
  padding: 0;
  list-style: none;
}
.gv-step-state li {
  padding: 1px 6px;
  border-radius: var(--radius-sm, 8px);
  background: var(--bg-content);
  color: var(--text-secondary);
  font: 11.5px/1.5 var(--font-code);
  max-width: 100%;
  overflow-wrap: anywhere;
}
.gv-step-substeps {
  display: grid;
  gap: 3px;
  margin: 5px 0 0;
  padding-inline-start: 18px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-secondary);
}
.gv-step-substeps li { min-width: 0; }
.gv-sub-state { margin-left: 4px; color: var(--text-tertiary); font: 11.5px/1.5 var(--font-code); }
</style>
