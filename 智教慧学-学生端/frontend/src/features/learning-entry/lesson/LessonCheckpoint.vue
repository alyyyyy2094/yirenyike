<script setup lang="ts">
import { computed, ref } from 'vue'

const props = defineProps<{
  prompt: string
  options: { id: string; label: string }[]
  answer: string
  disabled?: boolean
}>()
const chosen = ref('')
const revealed = computed(() => !!chosen.value)
const correct = computed(() => chosen.value === props.answer)
</script>

<template>
  <section v-if="prompt && options.length" class="checkpoint" aria-label="局部自测">
    <header><b>先想一想</b><small>自测 · 不计分</small></header>
    <p>{{ prompt }}</p>
    <div class="options">
      <button v-for="option in options" :key="option.id" type="button"
        :disabled="disabled || revealed" :aria-pressed="chosen === option.id"
        :class="{ chosen: chosen === option.id, answer: revealed && option.id === answer }"
        @click="chosen = option.id">{{ option.label }}</button>
    </div>
    <p v-if="revealed" role="status" :class="{ ok: correct }">
      {{ correct ? '判断正确。' : '再看一眼当前帧：正确选择是「' + (options.find(o => o.id === answer)?.label || answer) + '」。' }}
    </p>
    <button v-if="revealed" type="button" class="again" @click="chosen = ''">再试一次</button>
  </section>
</template>

<style scoped>
.checkpoint { margin: 12px 0 0; padding: 10px 12px; border: 1px dashed var(--border-strong); border-radius: 10px; background: var(--bg-secondary); font-size: 13px; }
header { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
small { color: var(--text-secondary); }
p { margin: 6px 0; }
.options { display: flex; flex-wrap: wrap; gap: 6px; }
.options button { padding: 5px 9px; border: 1px solid var(--border-subtle); border-radius: 8px; background: var(--bg-card); color: inherit; font: inherit; cursor: pointer; }
.options button.chosen { border-color: var(--color-primary); background: var(--accent-soft); }
.options button.answer { border-color: var(--color-primary); font-weight: 700; }
.options button:disabled { cursor: default; opacity: .9; }
.ok { color: var(--color-primary); }
.again { margin-top: 4px; padding: 4px 8px; border: 0; border-radius: 7px; background: var(--accent-soft); color: var(--color-primary); font: 600 12px var(--font-sans); cursor: pointer; }
</style>
