<script setup lang="ts">
import { Lightbulb, Send } from 'lucide-vue-next'
import type { ActivityContent, LearningActivity } from '@/api/learningRuns'
import { useLearningWorkspaceContext } from './workspaceContext'

defineProps<{ activity: LearningActivity; content: ActivityContent; disabled: boolean; verification?: boolean }>()
const ws = useLearningWorkspaceContext()
const { choice, activityOptions, hint, tasks } = ws
</script>

<template>
  <div class="practice-pane">
    <p class="question">{{ content.question_description }}</p>
    <label v-for="option in activityOptions" :key="option.key" class="option" :class="{ checked: choice === option.key }">
      <input v-model="choice" type="radio" name="learning-answer" :value="option.key" :disabled="disabled" />
      <span>{{ option.text }}</span>
    </label>
    <p v-if="hint" class="ws-note hint"><Lightbulb :size="16" />{{ hint }}</p>
    <div class="ws-actions">
      <button class="ws-btn primary" :disabled="disabled || !choice" @click="tasks.submit(choice)">
        <Send :size="14" />提交答案
      </button>
      <button :disabled="disabled" @click="tasks.help">通用提示</button>
    </div>
    <p v-if="activity.attempt?.assisted" class="ws-muted">已请求过本题帮助，本题记为辅助练习。</p>
    <p v-if="verification" class="ws-muted">使用提示后，本题会作为辅助练习，系统将另选新题验证。</p>
  </div>
</template>
