<script setup lang="ts">
/** 操作题顶行：题目进度、结构/遍历/难度标签、自由选题与跳过/重做。 */
import type { OperationQuestionItem, OperationStatus } from '@/api/operation'
import {
  statusMark, stepProgress, STRUCT_LABEL, TRAVERSAL_LABEL,
} from './model'

const props = defineProps<{
  question: OperationQuestionItem | null
  questions: OperationQuestionItem[]
  currentIdx: number
  stepIndex: number
  statusMap: OperationStatus['per_question']
  submitting: boolean
  isTree: boolean
}>()

const emit = defineEmits<{
  select: [index: number]
  skip: []
  retry: []
}>()

function onSelect(index: number) {
  emit('select', index)
}

function stepLabel() {
  return stepProgress(props.stepIndex, props.question?.expected_ops.length ?? 0)
}
</script>

<template>
  <div v-if="question" class="top-row">
    <span class="progress mono">题目 {{ currentIdx + 1 }} / {{ questions.length }}</span>
    <span class="badge struct-badge">{{ STRUCT_LABEL[question.structure_type] ?? question.structure_type }}</span>
    <span v-if="isTree" class="badge diff-badge">{{ TRAVERSAL_LABEL[question.initial_state.traversal ?? ''] }}遍历</span>
    <span class="badge diff-badge">难度 {{ question.difficulty }}</span>
    <span class="progress mono">第 {{ stepLabel() }} / {{ question.expected_ops.length }} 步</span>
    <span class="spacer"></span>
    <el-select
      class="q-select"
      :model-value="currentIdx"
      size="small"
      @change="onSelect"
    >
      <el-option v-for="(item, index) in questions" :key="item.id" :value="index"
        :label="`#${item.id} ${item.title} ${statusMark(statusMap, item.id)}`" />
    </el-select>
    <button class="aly-btn-ghost" :disabled="submitting" @click="emit('skip')">跳过</button>
    <button class="aly-btn-ghost" :disabled="submitting" @click="emit('retry')">重做本题</button>
  </div>
</template>

<style scoped lang="scss">
.top-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
  flex-wrap: wrap;

  .progress {
    font-size: 12px;
    color: var(--text-tertiary);
  }

  .spacer { flex: 1; }
}

.badge {
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}

.struct-badge {
  color: var(--color-primary);
  background: var(--accent-soft);
  border: 1px solid var(--accent-border);
}

.diff-badge {
  color: var(--text-tertiary);
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
}

.q-select {
  width: 190px;
}
</style>
