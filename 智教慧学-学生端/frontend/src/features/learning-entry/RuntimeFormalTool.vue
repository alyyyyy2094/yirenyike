<script setup lang="ts">
import type { RuntimeAnswerOption, RuntimeFormalAction, RuntimeTaskContext } from './runtimeChat'

const props = defineProps<{
  task: RuntimeTaskContext
  busy: boolean
  enabled: boolean
  actions: Array<{ action: RuntimeFormalAction; label: string; needsAttempt: boolean }>
  pending: RuntimeFormalAction | ''
  pendingLabel: string
  submitChoice: string
  submitFields: Record<string, string>
  submitTreeOrder: string
  submitText: string
  fieldLabels: string[]
  options: RuntimeAnswerOption[]
  ready: boolean
  attemptAvailable: (action: RuntimeFormalAction) => boolean
}>()
const emit = defineEmits<{
  'update:submitChoice': [value: string]
  'update:submitField': [label: string, value: string]
  'update:submitTreeOrder': [value: string]
  'update:submitText': [value: string]
  request: [action: RuntimeFormalAction]
  execute: []
  cancel: []
}>()

function inputValue(event: Event): string {
  return (event.target as HTMLInputElement).value
}
</script>

<template>
  <details v-if="props.task && props.enabled" class="runtime-tool runtime-formal">
    <summary>更多任务操作</summary>
    <div class="runtime-tool-body">
      <div class="runtime-task-actions">
        <button
          v-for="item in props.actions"
          :key="item.action"
          type="button"
          :disabled="props.busy || (item.needsAttempt && !props.attemptAvailable(item.action))"
          @click="emit('request', item.action)"
        >{{ item.label }}</button>
      </div>
      <div v-if="props.pending === 'submit'" class="runtime-submit">
        <p v-if="props.task.questionDescription">{{ props.task.questionDescription }}</p>
        <template v-if="props.task.answerFormat === 'fields' && props.fieldLabels.length">
          <label v-for="label in props.fieldLabels" :key="label">
            <span>{{ props.task.fieldInput === 'integer' ? label : label + ' 的编码' }}</span>
            <input :value="props.submitFields[label] ?? ''" type="text"
              :inputmode="props.task.fieldInput === 'integer' ? 'numeric' : 'text'"
              :maxlength="props.task.fieldInput === 'integer' ? 2 : 16" autocomplete="off" :disabled="props.busy"
              @input="emit('update:submitField', label, inputValue($event))">
          </label>
        </template>
        <label v-else-if="props.task.answerFormat === 'tree_order'">
          <span>访问顺序（用英文逗号分隔）</span>
          <input :value="props.submitTreeOrder" type="text" autocomplete="off" :disabled="props.busy"
            placeholder="例如 A,B,C" @input="emit('update:submitTreeOrder', inputValue($event))">
        </label>
        <template v-else-if="props.options.length">
          <label v-for="option in props.options" :key="option.key" class="runtime-submit-option">
            <input type="radio" name="runtime-submit-answer" :value="option.key" :checked="props.submitChoice === option.key"
              :disabled="props.busy" @change="emit('update:submitChoice', option.key)">
            <span>{{ option.key }}. {{ option.text }}</span>
          </label>
        </template>
        <label v-else>
          <span>答案</span>
          <input :value="props.submitText" type="text" autocomplete="off" :disabled="props.busy"
            @input="emit('update:submitText', inputValue($event))">
        </label>
      </div>
      <div v-if="props.pending" class="runtime-formal-confirm" role="alert">
        <span v-if="props.pending === 'submit'">确认提交答案？会走原判分和回执账本。</span>
        <span v-else>确认执行“{{ props.pendingLabel }}”？会走原任务/作答账本。</span>
        <button type="button" :disabled="props.busy || (props.pending === 'submit' && !props.ready)" @click="emit('execute')">确认</button>
        <button type="button" :disabled="props.busy" @click="emit('cancel')">取消</button>
      </div>
      <small>正式命令由 P5 效果账本幂等；失败/未知状态会显式提示，不自动重放。</small>
    </div>
  </details>
</template>

<style scoped>
.runtime-task-actions { display: flex; gap: 6px; flex-wrap: wrap; margin: 8px 0; }
.runtime-task-actions button { padding: 5px 9px; border-radius: 7px; border: 1px solid var(--bg-divider); background: transparent; color: inherit; font-size: 12px; }
.runtime-task-actions button:disabled { opacity: .45; }
.runtime-tool-body { max-height: min(46vh, 390px); overflow: auto; padding: 2px 12px 10px; }
.runtime-formal[open] { border-color: var(--orange); background: var(--bg-secondary); }
.runtime-formal > summary { color: var(--orange); }
.runtime-submit { display: grid; gap: 8px; margin: 8px 0; padding: 8px; border-radius: 8px; background: var(--bg-secondary); font-size: 12px; }
.runtime-submit p { margin: 0; color: var(--text-secondary); }
.runtime-submit label { display: grid; gap: 4px; }
.runtime-submit label span { overflow-wrap: anywhere; }
.runtime-submit input[type="text"] { padding: 7px 9px; border-radius: 7px; border: 1px solid var(--bg-divider); background: var(--bg-content); color: inherit; }
.runtime-submit-option { display: flex !important; align-items: flex-start; gap: 6px; }
.runtime-formal-confirm { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin: 8px 0; color: var(--orange); font-size: 12px; }
.runtime-formal-confirm button { padding: 5px 10px; border-radius: 7px; border: 1px solid var(--bg-divider); background: transparent; color: inherit; }
.runtime-formal small { display: block; color: var(--text-secondary); font-size: 11px; margin-top: 4px; }
</style>
