<script setup lang="ts">
import { computed, reactive } from 'vue'
import { Lightbulb, Send } from 'lucide-vue-next'
import type { ActivityContent, LearningActivity } from '@/api/learningRuns'
import { useLearningWorkspaceContext } from './workspaceContext'
import LearningTree from './LearningTree.vue'

const props = defineProps<{ activity: LearningActivity; content: ActivityContent; disabled: boolean; verification?: boolean; conversation?: boolean }>()
const ws = useLearningWorkspaceContext()
const { choice, activityOptions, hint, tasks } = ws
const codes = reactive<Record<string, string>>({})
const validCodes = computed(() => props.content.answer_fields?.every(label => /^[01]{1,16}$/.test(codes[label]?.trim() || '')))
function submit() {
  const fields = props.content.answer_fields
  if (fields?.length && validCodes.value) return tasks.submit(fields.map(label => codes[label].trim()).join(','))
  if (!fields?.length) return tasks.submit(choice.value)
}
</script>

<template>
  <div class="practice-pane">
    <p class="question">{{ content.question_description }}</p>
    <LearningTree v-if="content.diagram" :diagram="content.diagram" label="本题给出的哈夫曼树" />
    <div v-if="content.answer_fields?.length" class="ws-actions">
      <label v-for="label in content.answer_fields" :key="label" class="field-label">
        {{ label }} 的编码
        <input v-model="codes[label]" type="text" size="9" inputmode="numeric" maxlength="16" autocomplete="off" :disabled="disabled" />
      </label>
    </div>
    <label v-for="option in activityOptions" :key="option.key" class="option" :class="{ checked: choice === option.key }">
      <input v-model="choice" type="radio" name="learning-answer" :value="option.key" :disabled="disabled" />
      <span>{{ option.text }}</span>
    </label>
    <p v-if="hint && !conversation" class="ws-note hint"><Lightbulb :size="16" />{{ hint }}</p>
    <div class="ws-actions">
      <button class="ws-btn primary" :disabled="disabled || !(content.answer_fields?.length ? validCodes : choice)" @click="submit">
        <Send :size="14" />提交答案
      </button>
      <button v-if="!conversation" :disabled="disabled" @click="tasks.help">通用提示</button>
    </div>
    <p v-if="activity.attempt?.assisted" class="ws-muted">已请求过本题帮助，本题记为辅助练习。</p>
    <p v-if="verification" class="ws-muted">使用提示后，本题会作为辅助练习，系统将另选新题验证。</p>
  </div>
</template>
