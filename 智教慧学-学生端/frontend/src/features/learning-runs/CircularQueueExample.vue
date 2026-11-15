<script setup lang="ts">
import { computed, ref } from 'vue'
import { simulateExample, type ExampleInput, type ExampleResult } from '@/api/learningTools'

const capacity = ref(3)
const operations = ref('4, 7, 9, 出, 8')
const result = ref<ExampleResult>()
const practice = ref<ExampleInput>()
const prediction = ref('')
const index = ref(0)
const busy = ref(false)
const error = ref('')
const step = computed(() => result.value?.steps?.[index.value])

async function run(mode: 'demonstrate' | 'practice', submit = false) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const tokens = operations.value.normalize('NFKC').trim().split(/[\s,、]+/)
    if (!submit && (tokens.length > 12 || tokens.some(value => !/^(?:[1-9]\d?|出(?:队)?)$/.test(value)) ||
      !Number.isInteger(capacity.value) || capacity.value < 2 || capacity.value > 9)) {
      error.value = '容量填 2 到 9。用逗号隔开最多 12 项操作，正整数表示入队，「出」表示出队。'
      return
    }
    const input: ExampleInput | undefined = submit ? practice.value : {
      algorithm: 'circular_queue', capacity: capacity.value,
      operations: tokens.map(value => value.startsWith('出') ? null : Number(value)),
    }
    if (!input) return
    const response = await simulateExample(input, mode, submit ? prediction.value : undefined)
    result.value = response
    practice.value = mode === 'practice' ? input : undefined
    index.value = 0
    if (!submit) prediction.value = ''
  } catch {
    error.value = '循环队列演算暂时无法运行，请再试一次。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="queue-example">
    <h3>循环队列分步演算</h3>
    <form class="queue-inputs" @submit.prevent="run('demonstrate')">
      <label>容量 <input v-model.number="capacity" type="number" min="2" max="9" /></label>
      <label>操作序列 <input v-model="operations" maxlength="90" /></label>
      <div class="ws-actions">
        <button class="ws-btn primary" :disabled="busy">开始演算</button>
        <button type="button" class="ws-btn" :disabled="busy" @click="run('practice')">先预测再核对</button>
      </div>
    </form>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="result">{{ result.description }}</p>
    <form v-if="result?.question && !result.feedback" @submit.prevent="run('practice', true)">
      <label>{{ result.question }} <input v-model="prediction" maxlength="20" placeholder="例如 1,2,1" /></label>
      <button class="ws-btn primary" :disabled="busy || !prediction.trim()">核对预测</button>
    </form>
    <p v-if="result?.feedback" role="status">
      {{ result.feedback.correct ? '答对了' : '可以对照各步' }}。正确值 {{ result.feedback.expected }}。
    </p>
    <template v-if="step">
      <div class="ws-actions" aria-label="循环队列演算步骤">
        <button class="ws-btn" :disabled="index === 0" @click="index--">上一步</button>
        <button class="ws-btn" :disabled="index + 1 >= (result?.steps?.length || 0)" @click="index++">下一步</button>
      </div>
      <p aria-live="polite">第 {{ index + 1 }} 步 · {{ step.text }}</p>
      <ol class="queue-slots" aria-label="环形队列槽位">
        <li v-for="(value, slot) in step.slots" :key="slot">
          <small>下标 {{ slot }}</small><strong>{{ value ?? '空' }}</strong>
        </li>
      </ol>
      <p>front {{ step.front }} · rear {{ step.rear }} · count {{ step.count }}</p>
    </template>
  </section>
</template>

<style scoped>
.queue-example { min-width: 0; padding: 12px; border: 1px solid var(--bg-divider); border-radius: 10px; }
.queue-inputs { display: grid; gap: 8px; }
label { display: grid; gap: 4px; }
input { min-width: 0; width: 100%; min-height: 38px; color: inherit; background: var(--bg-primary); border: 1px solid var(--bg-divider); border-radius: 6px; padding: 5px 8px; }
.queue-slots { display: flex; gap: 6px; flex-wrap: wrap; padding: 0; list-style: none; }
.queue-slots li { display: grid; gap: 3px; min-width: 3em; text-align: center; border: 1px solid var(--bg-divider); padding: 4px; border-radius: 6px; }
</style>
