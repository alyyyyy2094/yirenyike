<script setup lang="ts">
/** 对照原卷校对识别结果：只改题干与选项，保存原卷定位行与核验状态。 */
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { saveQuestionSource, type ExamQuestionItem } from '@/api/exam'
import { QUESTION_TYPE_OPTIONS, questionTypeLabel } from '@/constants/questionTypes'
import { editorBody, extractError, sourcePage, SOURCE_META_LINE } from './paperModel'
import PaperOriginalViewer from './PaperOriginalViewer.vue'

const props = defineProps<{
  open: boolean
  paperId: number | null
  filename: string
  question: ExamQuestionItem | null
}>()

const emit = defineEmits<{ close: []; saved: [] }>()

const editContent = ref('')
const editOptions = ref<string[]>([])
const editType = ref('Q_A')
const editReviewed = ref(false)
const savingSource = ref(false)
const originalReady = ref(false)

watch(
  () => [props.open, props.question?.id] as const,
  ([open]) => {
    if (!open || !props.question) return
    editContent.value = editorBody(props.question.content)
    editOptions.value = [...props.question.options]
    editType.value = props.question.question_type === 'unknown' ? 'Q_A' : props.question.question_type
    editReviewed.value = false
    originalReady.value = false
  },
  { immediate: true },
)

function close() {
  if (savingSource.value) return
  emit('close')
}

async function saveSource() {
  const target = props.question
  if (!target || savingSource.value) return
  const token = localStorage.getItem('token')
  savingSource.value = true
  try {
    const content = editContent.value === editorBody(target.content) ? target.content : [
      editContent.value,
      ...target.content.split('\n').filter(line => SOURCE_META_LINE.test(line.trim())),
    ].join('\n')
    const result = await saveQuestionSource(target.id, {
      content,
      options: editOptions.value,
      question_type: editType.value,
      expected_fingerprint: target.source_fingerprint,
      reviewed: editReviewed.value,
    })
    if (localStorage.getItem('token') !== token) return
    ElMessage.success(result.changed ? '题面已保存，请重新确认知识点' : '核验状态已保存')
    emit('saved')
  } catch (error: any) {
    if (localStorage.getItem('token') === token) {
      ElMessage.error(extractError(error, '题面保存失败'))
    }
  } finally {
    savingSource.value = false
  }
}
</script>

<template>
  <el-dialog
    :model-value="open"
    title="对照原题校对识别结果"
    width="94%"
    top="3vh"
    :close-on-click-modal="false"
    @close="close"
  >
    <div v-if="question" class="source-compare">
      <PaperOriginalViewer
        :paper-id="paperId"
        :filename="filename"
        :open="open"
        mode="inline"
        :initial-page="sourcePage(question.content) ?? 1"
        @loaded="originalReady = $event"
      />
      <section class="source-editor" aria-label="识别结果">
        <h3>识别结果 · {{ question.question_no }}</h3>
        <p>请对照左侧原题，只修正题干和选项中的识别错误。</p>
        <div class="source-editor-fields">
          <label>题型 <select v-model="editType"><option v-for="type in QUESTION_TYPE_OPTIONS" :key="type" :value="type">{{ questionTypeLabel(type) }}</option></select></label>
          <textarea v-model="editContent" class="source-input" rows="12" aria-label="完整题干" />
          <div v-for="(_, index) in editOptions" :key="index">
            <textarea v-model="editOptions[index]" class="source-input" rows="2" :aria-label="`选项${index + 1}`" />
            <button class="aly-btn-ghost" @click="editOptions.splice(index, 1)">删除选项</button>
          </div>
          <button class="aly-btn-ghost" @click="editOptions.push('')">增加选项</button>
        </div>
        <div class="source-editor-actions">
          <p><label><input v-model="editReviewed" type="checkbox" :disabled="!originalReady" />已对照原题，确认题干、代码、公式及选项完整准确。</label></p>
          <p>原图关系或公式仍有待核对内容时，可以先保存，核验完成后再入库。</p>
          <button class="aly-btn" :disabled="savingSource" @click="saveSource">{{ savingSource ? '保存中…' : '保存校对结果' }}</button>
        </div>
      </section>
    </div>
  </el-dialog>
</template>

<style scoped lang="scss">
.source-compare {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 20px;
}

.source-editor {
  min-width: 0;
  height: 74vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;

  h3 {
    margin: 0;
    font-size: 15px;
  }

  p {
    color: var(--text-secondary);
    font-size: 13px;
  }
}

.source-editor-fields {
  flex: 1;
  min-height: 0;
  overflow: auto;
}

.source-editor-actions {
  border-top: 1px solid var(--bg-divider);
  padding-top: 8px;
}

.source-input {
  width: 100%;
  box-sizing: border-box;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--bg-divider);
  background: var(--bg-secondary);
  color: var(--text-primary);
  font-size: 13px;
  line-height: 1.6;
  resize: vertical;
}

@media (max-width: 900px) {
  .source-compare {
    grid-template-columns: 1fr;
  }

  .source-editor {
    height: auto;
    max-height: 65vh;
  }
}
</style>
