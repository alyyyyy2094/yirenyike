<script setup lang="ts">
import { STUDENT_PLAN } from '@/router/paths'
const props = defineProps<{
  conversation: string
  title: string
  legacy: string
  busy: boolean
  historyBusy: boolean
  hasLiveReply: boolean
  hasTask: boolean
  taskMode: boolean
  switchingTaskMode: boolean
  activeExecution: string | null
  returnSkill: string
  courseId: number | null
  diagnosticPrompt: boolean
  creatingTarget: boolean
}>()
const emit = defineEmits<{
  toggleTaskMode: []
  cancelActive: []
  confirmSkillPractice: []
}>()
</script>

<template>
  <header class="runtime-chat-head">
    <div class="runtime-chat-head-main">
      <span v-if="!props.conversation" class="runtime-chat-eyebrow">学习助手</span>
      <span v-if="props.conversation" class="runtime-current-title" :title="props.title">
        {{ props.title || (props.conversation === props.legacy ? '旧版对话' : '学习对话') }}
      </span>
    </div>
    <div class="runtime-chat-actions">
      <span v-if="props.busy && !props.hasLiveReply && !props.historyBusy" class="runtime-chat-status" role="status">正在提交</span>
      <span v-if="props.hasTask && !props.taskMode" class="runtime-chat-status runtime-task-mode-hint">有进行中任务，可切回任务模式</span>
      <button
        v-if="props.hasTask"
        type="button"
        class="runtime-chat-icon"
        :aria-pressed="props.taskMode"
        :disabled="props.busy || props.historyBusy || props.switchingTaskMode"
        :title="props.taskMode ? '切到普通对话，暂停任务并保留已保存的进度' : '切回任务模式，查看当前任务'"
        @click="emit('toggleTaskMode')"
      >{{ props.taskMode ? '任务模式' : '普通模式' }}</button>
      <button v-if="props.activeExecution" type="button" class="runtime-chat-icon" @click="emit('cancelActive')">停止</button>
    </div>
  </header>
  <div v-if="props.returnSkill && props.courseId" class="runtime-chat-actions">
    <RouterLink class="aly-btn-ghost" :to="{ path: STUDENT_PLAN,
      query: { skill_id: props.returnSkill, course_id: props.courseId } }">返回对应检查点</RouterLink>
  </div>
  <div v-if="props.diagnosticPrompt" class="runtime-chat-actions">
    <button type="button" class="aly-btn-ghost" :disabled="props.busy || props.creatingTarget || props.historyBusy"
      @click="emit('confirmSkillPractice')">开始检查点练习</button>
  </div>
</template>

<style scoped>
.runtime-chat-head { display: flex; justify-content: space-between; gap: 8px; align-items: center; flex-wrap: wrap; }
.runtime-chat-head-main { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.runtime-current-title { max-width: min(40ch, 75vw); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-primary); font-size: 12px; }
.runtime-chat-eyebrow { margin: 0; font-size: 12px; color: var(--text-secondary); }
.runtime-chat-actions { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.runtime-chat-status { font-size: 12px; color: var(--text-secondary); }
.runtime-task-mode-hint { overflow-wrap: anywhere; }
.runtime-chat-icon { font-size: 12px; color: var(--color-primary); background: transparent; border: 0; cursor: pointer; text-decoration: underline; min-height: 30px; padding: 4px 2px; }
@media (max-width: 640px) {
  .runtime-chat-head { flex-direction: column; }
}
</style>
