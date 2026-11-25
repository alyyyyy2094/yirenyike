<script setup lang="ts">
import { ref } from 'vue'
import type { TraversalPreview } from '@/api/learningCoaching'
import { askWorkspace } from '@/api/workspaceConversation'

const props = defineProps<{ courseId: number; runId: string; attemptId: string; disabled: boolean }>()
const preview = ref<TraversalPreview>()
const previewId = ref<string>()
const choice = ref('')
const feedback = ref('')
const busy = ref(false)
const error = ref('')

async function send(answer?: string) {
  if (props.disabled || busy.value || (answer && !previewId.value)) return
  busy.value = true
  error.value = ''
  const requestId = crypto.randomUUID()
  try {
    const result = await askWorkspace({
      course_id: props.courseId, run_id: props.runId, attempt_id: props.attemptId, request_id: requestId,
      message: answer ? `变式选 ${answer}` : '给我一道检查点变式。',
      ...(answer ? { coaching_preview_id: previewId.value } : {}),
    })
    if (result.kind !== 'coaching') throw new Error('检查点自测未返回')
    if (answer) {
      feedback.value = result.turn.reply
    } else if (result.turn.preview) {
      preview.value = result.turn.preview
      previewId.value = requestId
      choice.value = ''
      feedback.value = ''
    } else {
      error.value = '暂时没有可用的检查点自测。'
    }
  } catch (failure) {
    const detail = (failure as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
    error.value = typeof detail === 'string' ? detail : '自测暂时无法提交，请重试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="checkpoint-practice" aria-label="检查点自测">
    <form v-if="preview" @submit.prevent="choice && send(choice)">
      <fieldset :disabled="disabled || busy">
        <legend>{{ preview.question }}</legend>
        <p class="selection-help">先选一个答案，再点「核对自测」。</p>
        <label v-for="option in preview.options" :key="option.value" class="option" :class="{ checked: choice === option.value }">
          <input
            v-model="choice" type="radio" :name="`checkpoint-${attemptId}`" :value="option.value"
            @change="feedback = ''; error = ''"
          />
          {{ option.text }}
        </label>
      </fieldset>
      <button type="submit" class="ws-btn primary" :disabled="disabled || busy || !choice">核对自测</button>
    </form>
    <p v-if="feedback" role="status">{{ feedback }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button type="button" class="ws-btn" :disabled="disabled || busy" @click="send()">
      {{ preview ? '换一道自测' : '练这个检查点' }}
    </button>
  </section>
</template>

<style scoped>
.checkpoint-practice form { margin-bottom: 8px; }
.checkpoint-practice fieldset { border: 0; margin: 0 0 8px; padding: 0; min-width: 0; }
.checkpoint-practice legend { margin-bottom: 6px; }
.checkpoint-practice .selection-help { margin: 0 0 8px; font-size: 13px; color: var(--text-secondary); }
.checkpoint-practice .option input {
  position: static;
  flex: none;
  width: 16px;
  height: 16px;
  opacity: 1;
  pointer-events: auto;
  accent-color: var(--color-primary);
}
</style>
