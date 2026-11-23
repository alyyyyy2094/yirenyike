<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { RuntimeWaitOption } from '@/api/teachingRuntime'

const props = defineProps<{
  prompt: string
  options: RuntimeWaitOption[]
  allowFreeText: boolean
  freeTextLabel: string
  disabled?: boolean
}>()
const emit = defineEmits<{
  resume: [payload: { selectedOption: string | null; answer: string }]
}>()

const freeTextOpen = ref(false)
const answer = ref('')
const options = computed(() => [...props.options].sort((a, b) => Number(b.recommended) - Number(a.recommended)))

watch(() => props.prompt, () => {
  freeTextOpen.value = false
  answer.value = ''
})

function choose(option: RuntimeWaitOption) {
  if (props.disabled) return
  emit('resume', { selectedOption: option.id, answer: '' })
}

function submitFreeText() {
  const value = answer.value.trim()
  if (!value || props.disabled) return
  emit('resume', {
    selectedOption: props.options.length ? '__free_text__' : null,
    answer: value,
  })
  answer.value = ''
  freeTextOpen.value = false
}
</script>

<template>
  <section class="runtime-wait-card" aria-live="polite">
    <p class="runtime-wait-prompt">{{ prompt }}</p>
    <div v-if="options.length" class="runtime-wait-options" role="group" aria-label="可选回答">
      <button
        v-for="option in options"
        :key="option.id"
        type="button"
        class="runtime-wait-option"
        :class="{ recommended: option.recommended }"
        :disabled="disabled"
        @click="choose(option)"
      >
        <span class="runtime-wait-option-label">{{ option.label }}</span>
        <small v-if="option.description">{{ option.description }}</small>
      </button>
    </div>
    <button
      v-if="options.length && allowFreeText && !freeTextOpen"
      type="button"
      class="runtime-wait-free-toggle"
      :disabled="disabled"
      @click="freeTextOpen = true"
    >{{ freeTextLabel }} →</button>
    <div v-if="(!options.length && allowFreeText) || freeTextOpen" class="runtime-wait-free">
      <input
        v-model="answer"
        :disabled="disabled"
        maxlength="4000"
        :placeholder="options.length ? '输入你的想法' : '补充回答后继续'"
        @keyup.enter="submitFreeText"
      >
      <button type="button" :disabled="disabled || !answer.trim()" @click="submitFreeText">继续</button>
    </div>
  </section>
</template>

<style scoped>
.runtime-wait-card { border-left: 3px solid #f9e2af; padding: 8px 0 8px 10px; margin: 8px 0; }
.runtime-wait-prompt { margin: 0 0 8px; line-height: 1.6; white-space: pre-wrap; }
.runtime-wait-options { display: grid; gap: 6px; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); }
.runtime-wait-option {
  display: grid; gap: 2px; text-align: left; padding: 8px 10px; border-radius: 10px;
  border: 1px solid var(--aly-border, #313244); background: rgba(255,255,255,.02);
  color: inherit; cursor: pointer; min-height: 44px;
}
.runtime-wait-option.recommended { border-color: #f5c2e766; background: rgba(245,194,231,.08); }
.runtime-wait-option:disabled { opacity: .5; cursor: default; }
.runtime-wait-option-label { font-size: 13px; font-weight: 600; }
.runtime-wait-option small { color: var(--aly-muted, #a6adc8); font-size: 11.5px; line-height: 1.45; }
.runtime-wait-free-toggle {
  margin-top: 7px; padding: 5px 0; border: 0; background: transparent; color: var(--aly-accent, #f5c2e7);
  font-size: 12px; text-align: left; cursor: pointer; text-decoration: underline;
}
.runtime-wait-free { display: flex; gap: 8px; margin-top: 8px; }
.runtime-wait-free input {
  flex: 1; min-width: 0; padding: 8px 10px; border-radius: 8px;
  border: 1px solid var(--aly-border, #313244); background: #11111b; color: inherit;
}
.runtime-wait-free button {
  padding: 8px 12px; border-radius: 8px; border: 1px solid var(--aly-border, #313244);
  background: transparent; color: inherit;
}
@media (max-width: 640px) {
  .runtime-wait-options { grid-template-columns: 1fr; }
}
</style>
