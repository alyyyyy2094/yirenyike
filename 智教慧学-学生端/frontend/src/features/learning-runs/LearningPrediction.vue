<script setup lang="ts">
import { ref } from 'vue'
import type { LearningPrediction } from '@/api/learningRuns'
import ExampleVisual from './ExampleVisual.vue'

const props = defineProps<{ check: LearningPrediction; label: string; retryable?: boolean }>()
const emit = defineEmits<{ retry: [answer: string] }>()
const choice = ref('')
const checked = ref(false)
</script>

<template>
  <fieldset class="learning-prediction">
    <legend>{{ label }} · 不计分</legend>
    <p>{{ check.question }}</p>
    <label v-for="option in check.options" :key="option">
      <input v-model="choice" type="radio" :value="option" @change="checked = false">
      {{ option }}
    </label>
    <button class="ws-btn" type="button" :disabled="!choice" @click="checked = true">核对</button>
    <p v-if="checked" aria-live="polite">
      {{ choice === check.correct ? '判断正确。' : '再看一下依据。' }}{{ check.explanation }}
    </p>
    <button v-if="checked && choice !== check.correct && props.retryable" class="ws-btn" type="button"
      @click="emit('retry', choice)">再做一道同类题</button>
    <ExampleVisual v-if="checked && choice !== check.correct && check.example"
      :algorithm="check.example.algorithm" :data="check.example.data" title="复看预测题的比较过程" compact />
  </fieldset>
</template>

<style scoped>
.learning-prediction { margin: 12px 0; border: 1px solid var(--bg-divider); border-radius: 8px; }
.learning-prediction label { display: inline-block; margin: 0 14px 8px 0; }
</style>
