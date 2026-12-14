<script setup lang="ts">
import StepPlayer from './StepPlayer.vue'
import { computed, ref, watch } from 'vue'
import type { AlgorithmProcess } from '@/features/learning-entry/runtimeChat'

const props = defineProps<{ initialStep?: number; process: AlgorithmProcess }>()
const index = ref(props.initialStep ?? 0)
const step = computed(() => props.process.steps[index.value])
watch(() => props.process, () => { index.value = props.initialStep ?? 0 })
</script>

<template>
  <section v-if="step" class="process-visual" :aria-label="process.title">
    <header><h3>{{ process.title }}</h3><p v-if="process.example">{{ process.example }}</p></header>
    <div class="lanes">
      <div v-for="(lane, row) in step.state" :key="row" class="lane">
        <b>{{ lane.label }}</b>
        <ol v-if="lane.items.length" :aria-label="lane.label">
          <li v-for="(item, column) in lane.items" :key="column" :class="{ active: lane.highlight.includes(column) }">
            <span :key="item">{{ item }}</span>
          </li>
        </ol>
        <span v-else>空</span>
      </div>
    </div>
    <div aria-live="polite">
      <div :key="index" class="explain">
        <span class="ordinal">{{ index + 1 }}</span>
        <div><h4>{{ step.title }}</h4><p>{{ step.detail }}</p></div>
      </div>
    </div>
    <StepPlayer v-model="index" :count="process.steps.length" />
    <small>生成示意 · 算法状态未经程序复算</small>
  </section>
</template>

<style scoped>
.process-visual {
  display: grid; grid-template-columns: minmax(0,1fr); gap: 18px; padding: clamp(14px, 2vw, 24px);
  color: var(--text-primary); background: var(--bg-secondary); border: 1px solid var(--bg-divider);
  border-radius: 16px; overflow-wrap: anywhere; container-type: inline-size;
}
h3, h4, p { margin: 0; }
h3 { font-size: 18px; }
h4 { font-size: 16px; }
p { margin-top: 5px; font-size: 14px; line-height: 1.75; color: var(--text-secondary); }
small { font-size: 12px; color: var(--text-tertiary); }
.lanes { background: var(--bg-primary); border-radius: 12px; padding: 10px 18px; }
.lane { display: grid; align-items: center; grid-template-columns: minmax(72px, 18%) 1fr; gap: 12px; padding: 14px 0; }
.lane + .lane { border-top: 1px solid var(--bg-divider); }
.lane b { font-weight: 600; font-size: 13px; color: var(--text-secondary); }
.lane ol { list-style: none; display: flex; flex-wrap: wrap; gap: 6px; margin: 0; padding: 0; }
.lane li {
  min-width: 42px; min-height: 42px; display: grid; place-items: center; padding: 6px 10px;
  font-size: 16px; font-weight: 600; border-radius: 9px; border: 1px solid var(--border-strong);
  background: var(--bg-secondary); transition: background 220ms, color 220ms;
}
.lane li.active, .ordinal { color: var(--color-on-primary); background: var(--color-primary); border-color: transparent; }
.lane li span, .explain { animation: rise 230ms var(--out); }
.explain { display: flex; align-items: flex-start; gap: 12px; }
.ordinal { display: grid; place-items: center; flex: none; width: 25px; height: 25px; font-size: 13px; border-radius: 50%; }
@container (max-width: 460px) { .lane { grid-template-columns: minmax(0,1fr); gap: 7px; } }
</style>
