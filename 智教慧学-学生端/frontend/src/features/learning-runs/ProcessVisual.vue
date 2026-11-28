<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AlgorithmProcess } from '@/features/learning-entry/runtimeChat'

const props = defineProps<{ process: AlgorithmProcess }>()
const index = ref(0)
const step = computed(() => props.process.steps[index.value])
</script>

<template>
  <section v-if="step" class="process-visual" :aria-label="process.title">
    <h3>{{ process.title }}</h3>
    <p class="process-note">生成示意 · 算法状态未经程序复算</p>
    <p>{{ process.example }}</p>
    <div class="process-step" aria-live="polite">
      <h4>{{ step.title }}</h4>
      <p>{{ step.detail }}</p>
      <div v-for="(lane, row) in step.state" :key="row" class="process-lane">
        <b>{{ lane.label }}</b>
        <ul v-if="lane.items.length" :aria-label="lane.label">
          <li v-for="(item, column) in lane.items" :key="column" :class="{ active: lane.highlight.includes(column) }">{{ item }}</li>
        </ul>
        <span v-else>空</span>
      </div>
    </div>
    <div class="ws-actions" aria-label="演示步骤">
      <button type="button" :disabled="index === 0" @click="index--">上一步</button>
      <span>{{ index + 1 }} / {{ process.steps.length }}</span>
      <button type="button" :disabled="index + 1 >= process.steps.length" @click="index++">下一步</button>
    </div>
  </section>
</template>

<style scoped>
.process-visual { display: grid; gap: 8px; min-width: 0; padding: 12px; overflow-wrap: anywhere; }
.process-visual h3, .process-visual h4, .process-visual p { margin: 0; }
.process-note { color: var(--text-secondary); font-size: 12px; }
.process-step { display: grid; gap: 8px; padding: 10px; border-radius: 8px; background: var(--bg-content); }
.process-lane, .process-lane ul { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.process-lane ul { padding: 0; margin: 0; list-style: none; }
.process-lane li { padding: 3px 8px; border: 1px solid var(--bg-divider); border-radius: 5px; }
.process-lane li.active { border-color: var(--color-primary); font-weight: 700; }
</style>
