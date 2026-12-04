<script setup lang="ts">
/** AI 出结构操作题：草稿生成 → 勾选确认 → 入库，确认制不自动落库。 */
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  generateOperationQuestions, ingestOperationQuestions, type OperationDraft,
} from '@/api/operation'
import { describeAction } from '@/utils/operationMachine'
import { draftSummary, STRUCT_LABEL } from './model'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ close: []; ingested: [] }>()

const structure = ref<'linked_list' | 'tree_traversal'>('linked_list')
const count = ref(3)
const generating = ref(false)
const drafts = ref<OperationDraft[]>([])
const checked = ref<boolean[]>([])
const skipped = ref(0)
const reasons = ref<string[]>([])
const ingesting = ref(false)

watch(() => props.open, open => {
  if (open) return
  drafts.value = []
  checked.value = []
  skipped.value = 0
  reasons.value = []
})

async function runGenerate() {
  generating.value = true
  drafts.value = []
  skipped.value = 0
  reasons.value = []
  try {
    const response = await generateOperationQuestions(structure.value, count.value)
    drafts.value = response.drafts
    checked.value = response.drafts.map(() => true)
    skipped.value = response.skipped
    reasons.value = response.invalid_reasons
    if (!response.drafts.length) {
      ElMessage.warning(response.skipped ? `生成 ${response.skipped} 道草稿全部未过校验，可重试` : '生成失败，请重试')
    }
  } catch {
    ElMessage.error('生成失败（AI 服务不可用或超时），请重试')
  } finally {
    generating.value = false
  }
}

async function confirmIngest() {
  const chosen = drafts.value.filter((_, index) => checked.value[index])
  if (!chosen.length) {
    ElMessage.warning('先勾选要入库的草稿')
    return
  }
  ingesting.value = true
  try {
    const response = await ingestOperationQuestions(chosen)
    ElMessage.success(`已入库 ${response.inserted} 道${response.skipped ? `（${response.skipped} 道未过校验被跳过）` : ''}`)
    emit('ingested')
    emit('close')
  } catch {
    ElMessage.error('入库失败，请重试')
  } finally {
    ingesting.value = false
  }
}
</script>

<template>
  <el-dialog :model-value="open" title="AI 出结构操作题" width="640px" append-to-body @close="emit('close')">
    <div class="ai-form">
      <div class="ai-row">
        <span class="ai-label">题型</span>
        <button
          v-for="type in (['linked_list', 'tree_traversal'] as const)"
          :key="type"
          class="chip"
          :class="{ active: structure === type }"
          @click="structure = type"
        >{{ type === 'linked_list' ? '单链表插入/删除' : '二叉树遍历' }}</button>
        <span class="ai-label">数量</span>
        <el-input-number v-model="count" :min="1" :max="5" size="small" />
      </div>
      <p class="ai-note">LLM 只产草稿：每道题都会过状态机校验器（可走通/遍历序一致），不合格明牌淘汰；生成约需 1~2 分钟。</p>
      <button class="aly-btn" :disabled="generating" @click="runGenerate">
        {{ generating ? '生成中…（LLM 出题较慢）' : '生成草稿' }}
      </button>
    </div>

    <template v-if="drafts.length">
      <div class="ai-drafts">
        <label v-for="(draft, index) in drafts" :key="index" class="ai-draft">
          <input v-model="checked[index]" type="checkbox" />
          <span class="ai-draft-title">{{ draft.title }}</span>
          <span class="ai-draft-meta">{{ STRUCT_LABEL[draft.structure_type] }} · {{ draftSummary(draft) }} · 挂接「{{ draft.kg_node_name ?? '无' }}」</span>
          <span v-if="draft.description" class="ai-draft-desc">{{ draft.description }}</span>
          <span class="ai-draft-ops mono">{{ draft.expected_ops.map(describeAction).join(' → ') }}</span>
        </label>
      </div>
      <p v-if="skipped" class="ai-skipped">{{ skipped }} 道草稿未过校验被淘汰<span v-if="reasons.length">：{{ reasons.join('；') }}</span></p>
      <div class="settle-actions">
        <button class="aly-btn" :disabled="ingesting" @click="confirmIngest">
          {{ ingesting ? '入库中…' : `确认入库（${checked.filter(Boolean).length} 道）` }}
        </button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped lang="scss">
.chip {
  min-width: 34px;
  padding: 5px 10px;
  margin-right: 8px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--bg-divider);
  background: var(--bg-content);
  color: var(--text-primary);
  font-family: var(--font-mono, monospace);
  font-weight: 700;
  cursor: pointer;
  transition: all 0.15s ease;

  &:hover {
    border-color: var(--accent-border);
  }

  &.active {
    color: var(--color-primary);
    background: var(--accent-soft);
    border-color: var(--accent-border);
  }
}

.ai-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 12px;
}

.ai-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;

  .ai-label {
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

.ai-note {
  margin: 0;
  font-size: 12px;
  color: var(--text-tertiary);
}

.ai-drafts {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 320px;
  overflow-y: auto;
  margin-bottom: 10px;
}

.ai-draft {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 2px 8px;
  padding: 10px 12px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  cursor: pointer;

  input { grid-row: span 3; align-self: center; }

  .ai-draft-title {
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .ai-draft-meta {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .ai-draft-desc {
    font-size: 12px;
    color: var(--text-primary);
    line-height: 1.6;
  }

  .ai-draft-ops {
    font-size: 11px;
    color: var(--text-tertiary);
    word-break: break-all;
  }
}

.ai-skipped {
  margin: 0 0 10px;
  font-size: 12px;
  color: var(--text-tertiary);
}

.settle-actions {
  display: flex;
  gap: 10px;
  margin-top: 12px;
}
</style>
