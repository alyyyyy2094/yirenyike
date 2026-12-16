<script setup lang="ts">
import type { Topic } from './models'
import ActionLab from './ActionLab.vue'
import ScaleLab from './ScaleLab.vue'
import TraceLab from './TraceLab.vue'
defineProps<{ topic: Topic; start?: string }>()
</script>

<template>
  <section :key="topic" class="study-lab" :data-lab="topic">
    <TraceLab v-if="topic==='compare'||topic==='recursion'||topic==='code'" :topic="topic"/>
    <ScaleLab v-else-if="topic==='hash'||topic==='memory'||topic==='growth'" :topic="topic"/>
    <ActionLab v-else :topic="topic" :start="start"/>
  </section>
</template>

<style>
.study-lab {
  --accent:var(--color-primary); --lab-bg:var(--bg-secondary);
  display:grid; grid-template-columns:minmax(0,1fr); gap:14px; padding:clamp(12px,3%,22px);
  background:var(--bg-container); color:var(--text-primary); border-radius:14px;
  font: 14px/1.65 var(--font-sans); font-variant-numeric:tabular-nums; text-align:left;
}
.study-lab small { color:var(--text-secondary); font-size:12px; display:block; }
.study-lab label,.study-lab .tiles { display:flex; align-items:center; gap:6px; }
.study-lab label { flex-wrap:wrap; }
.study-lab input { accent-color:var(--accent); }
.study-lab input[type=range] { flex:1; min-width:75px; height:28px; }
.study-lab :is(button,select) { background:var(--lab-bg); border:1px solid var(--border-strong); color:inherit; min-height:36px; border-radius:9px; padding:5px 12px; font:inherit; cursor:pointer; justify-self:start; }
.study-lab button:is(:hover,[aria-pressed=true]):not(:disabled) { background:var(--accent-soft); color:var(--accent); border-color:var(--accent); }
.study-lab svg:not(.lucide) { display:block; width:100%; max-width:490px; margin:auto; }
.study-lab .split { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; text-align:center; }
.study-lab .split>div { background:var(--lab-bg); border-radius:10px; padding:10px 4px; }
.study-lab .split svg { max-width:240px; font:600 16px var(--font-code); }
.study-lab .tiles { gap:4px; }
.study-lab .tiles span,.study-lab .cell { text-align:center; border-radius:7px; background:var(--lab-bg); flex:1; padding:5px 0; font-weight:600; }
.study-lab .metrics { text-align:center; font:600 14px/1.6 var(--font-code); }
.study-lab > output { display:block; color:var(--text-secondary); border-left:3px solid var(--accent); padding-left:10px; }
.study-lab .lit,.study-lab .tiles span.lit { background:var(--accent-soft); color:var(--accent); font-weight:700; }
.study-lab .faded { opacity:.48; }
.study-lab :is(circle,.cell,.tiles span,code) { transition:fill var(--motion-base),opacity var(--motion-base),background var(--motion-base); }
</style>
