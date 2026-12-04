<script setup lang="ts">
/** 低置信度题改挂：按题干关键词搜索基准图节点并回写。 */
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { relinkQuestion, type ExamQuestionItem } from '@/api/exam'
import { searchNodes } from '@/api/knowledge'
import { extractError } from './paperModel'

const props = defineProps<{
  open: boolean
  question: ExamQuestionItem | null
  graphName?: string
}>()

const emit = defineEmits<{
  close: []
  picked: [question: ExamQuestionItem]
}>()

const keyword = ref('')
const results = ref<Array<{ id: string; name: string; type: string }>>([])
const searching = ref(false)
const relinking = ref(false)

function reset() {
  keyword.value = ''
  results.value = []
  searching.value = false
  relinking.value = false
}

watch(
  () => [props.open, props.question?.id] as const,
  ([open]) => {
    if (!open) {
      reset()
      return
    }
    // 预填搜索词：题干剥掉题号前缀后截前 12 字
    keyword.value = props.question?.content.replace(/^[\d（）()、.\s]+/, '').slice(0, 12) ?? ''
    results.value = []
  },
  { immediate: true },
)

async function doSearch() {
  if (!keyword.value.trim() || searching.value) return
  searching.value = true
  try {
    const response = await searchNodes(keyword.value.trim(), props.graphName)
    results.value = response.results ?? []
  } catch {
    results.value = []
  } finally {
    searching.value = false
  }
}

async function pick(name: string) {
  if (!props.question || relinking.value) return
  relinking.value = true
  try {
    const updated = await relinkQuestion(props.question.id, name)
    ElMessage.success(`已改挂到「${name}」`)
    emit('picked', updated)
  } catch (error: any) {
    ElMessage.error(extractError(error, '改挂失败'))
  } finally {
    relinking.value = false
  }
}
</script>

<template>
  <div v-if="open" class="relink-mask" @click.self="emit('close')">
    <div class="relink-card">
      <div class="aly-section-title">改挂知识点 —— {{ question?.question_no }}</div>
      <p class="relink-q">{{ question?.content }}</p>
      <div class="search-row">
        <input
          v-model="keyword"
          class="search-input"
          placeholder="输入知识点关键词，从基准图搜索"
          @keyup.enter="doSearch"
        />
        <button class="aly-btn" :disabled="searching || !keyword.trim()" @click="doSearch">
          {{ searching ? '搜索中…' : '搜索' }}
        </button>
      </div>
      <div class="search-results">
        <div v-for="result in results" :key="result.id" class="sr-row" @click="pick(result.name)">
          <span class="mono">{{ result.name }}</span>
          <span class="sr-type">{{ result.type }}</span>
        </div>
        <div v-if="!results.length && !searching" class="aly-empty"><span>输入关键词搜索基准图节点</span></div>
      </div>
      <div class="relink-actions">
        <button class="aly-btn-ghost" @click="emit('close')">取消</button>
      </div>
    </div>
  </div>
</template>

<style scoped lang="scss">
.relink-mask {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.55);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 60;
}

.relink-card {
  width: min(560px, 92vw);
  max-height: 70vh;
  overflow-y: auto;
  background: var(--bg-primary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.relink-q {
  font-size: 12px;
  color: var(--text-secondary);
  max-height: 72px;
  overflow-y: auto;
}

.search-row {
  display: flex;
  gap: 8px;

  .search-input {
    flex: 1;
    padding: 8px 12px;
    border-radius: var(--radius-md);
    border: 1px solid var(--bg-divider);
    background: var(--bg-secondary);
    color: var(--text-primary);
    font-size: 12px;
  }
}

.search-results {
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  overflow: hidden;
  min-height: 120px;
}

.sr-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 9px 14px;
  border-bottom: 1px solid var(--bg-divider);
  font-size: 12px;
  color: var(--text-secondary);
  cursor: pointer;

  &:hover {
    background: var(--accent-soft);
    color: var(--color-primary);
  }

  .sr-type {
    color: var(--text-tertiary);
    font-size: 11px;
  }
}

.relink-actions {
  display: flex;
  justify-content: flex-end;
}
</style>
