<script setup lang="ts">
/**
 * 试卷上传面板 —— 期末急救入口（M1）。
 * 流程：选择目标基准图 → 上传试卷（PDF 走本地 OCR / MD、TXT 直读）→
 * LLM 拆题 + 知识点挂接（置信度分级）→ 待确认，去「试卷与统计」完成人工裁决。
 * 单文件线性流程，轮询模式同 MergePanel。
 */
import { computed, onUnmounted, ref } from 'vue'
import { useDocumentLimits } from '@/composables/useDocumentLimits'
import { ElMessage } from 'element-plus'
import { fetchPaperStatus, submitExamPaper } from '@/api/exam'
import { fetchGraphList, type KgGraphInfo } from '@/api/knowledge'

const { fileError } = useDocumentLimits()

const emit = defineEmits<{ (e: 'goPapers'): void }>()

const dragging = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
const pickedFile = ref<File | null>(null)

// 目标基准图（试卷题目只挂这张图里的知识点）
const graphs = ref<KgGraphInfo[]>([])
const targetGraphId = ref<number | null>(null)
const targetLoading = ref(false)

async function loadGraphs() {
  targetLoading.value = true
  try {
    graphs.value = await fetchGraphList()
    const completed = graphs.value.filter(g => g.status === 'completed')
    if (completed.length && targetGraphId.value == null) {
      targetGraphId.value = completed[0].id
    }
  } catch {
    graphs.value = []
  } finally {
    targetLoading.value = false
  }
}
loadGraphs()

const completedGraphs = computed(() => graphs.value.filter(g => g.status === 'completed'))

// 上传流程状态机：idle → processing → done（去确认）| failed
type Phase = 'idle' | 'processing' | 'done' | 'failed'
const phase = ref<Phase>('idle')
const taskId = ref('')
const paperId = ref<number | null>(null)
const processingSeconds = ref(0)
const linkedCount = ref(0)
const questionCount = ref(0)
const errorMsg = ref('')
let pollTimer: number | null = null

const canSubmit = computed(() => !!pickedFile.value && !!targetGraphId.value && phase.value === 'idle')

function pick() {
  if (phase.value === 'idle') fileInput.value?.click()
}

function onPick(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (file) selectFile(file)
  input.value = ''
}

function selectFile(file: File) {
  const error = fileError(file, [], false)
  if (error) { ElMessage.warning(error); return }
  pickedFile.value = file
}

function onDragLeave() {
  dragging.value = false
}

function onDropFile(e: DragEvent) {
  dragging.value = false
  if (phase.value !== 'idle') return
  const file = e.dataTransfer?.files?.[0]
  if (file) selectFile(file)
}

async function startUpload() {
  if (!canSubmit.value || !pickedFile.value) return
  errorMsg.value = ''
  phase.value = 'processing'
  processingSeconds.value = 0
  try {
    const resp = await submitExamPaper(pickedFile.value, targetGraphId.value ?? undefined)
    taskId.value = resp.task_id
    paperId.value = resp.paper_id
    pollTimer = window.setInterval(pollStatus, 3000)
    pollStatus()
  } catch (e: any) {
    phase.value = 'idle'
    errorMsg.value = e?.response?.data?.detail || e?.message || '提交失败'
    ElMessage.error(errorMsg.value)
  }
}

async function pollStatus() {
  if (!taskId.value) return
  try {
    const resp = await fetchPaperStatus(taskId.value)
    if (resp.status === 'processing') {
      processingSeconds.value += 3
      return
    }
    stopPoll()
    if (resp.status === 'pending_confirm') {
      questionCount.value = resp.question_count ?? resp.questions?.length ?? 0
      linkedCount.value = resp.questions?.filter(q => q.kg_node_name).length ?? 0
      phase.value = 'done'
    } else if (resp.status === 'failed') {
      phase.value = 'failed'
      errorMsg.value = resp.error || '解析失败'
    }
  } catch {
    // 网络抖动：保留轮询，下个周期重试
  }
}

function stopPoll() {
  if (pollTimer !== null) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

function resetFlow() {
  stopPoll()
  taskId.value = ''
  paperId.value = null
  pickedFile.value = null
  errorMsg.value = ''
  phase.value = 'idle'
}

onUnmounted(stopPoll)
</script>

<template>
  <div class="panel-body">
    <section class="section">
      <div class="target-row">
        <span class="target-label">关联课程图谱</span>
        <select v-model.number="targetGraphId" class="target-select" aria-label="选择关联课程图谱" :disabled="phase !== 'idle'">
          <option v-for="g in completedGraphs" :key="g.id" :value="g.id">
            {{ g.original_filename }}（{{ g.node_count }} 个知识点）
          </option>
        </select>
        <span v-if="!completedGraphs.length && !targetLoading" class="target-empty">还没有已完成的基准图，请先在知识库建图</span>
      </div>

      <div
        class="upload-box"
        :class="{ dragging, disabled: phase !== 'idle' }"
        @dragover.prevent="dragging = true"
        @dragleave.prevent="onDragLeave"
        @drop.prevent="onDropFile"
        @click="pick"
      >
        <input ref="fileInput" type="file" hidden accept=".pdf,.md,.txt" @change="onPick" />
        <svg viewBox="0 0 24 24" class="up-icon"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
        <span class="up-title">
          {{ pickedFile ? pickedFile.name : '拖入或点击选择往年试卷（PDF / MD / TXT）' }}
        </span>
        <span class="up-sub">拆题后按知识点归类挂接（低置信度会请你人工裁决）——试卷不进图谱，只做考核统计</span>
      </div>

      <div class="action-row">
        <button class="aly-btn" :disabled="!canSubmit" @click="startUpload">
          {{ phase === 'processing' ? `解析中…（${processingSeconds}s，PDF 需先 OCR）` : '上传并解析试卷' }}
        </button>
        <button v-if="phase === 'processing'" class="aly-btn-ghost" @click="resetFlow">取消等待</button>
      </div>
      <p v-if="errorMsg" class="err-text">{{ errorMsg }}</p>
    </section>

    <section v-if="phase === 'done'" class="section">
      <div class="aly-section-title">解析完成，待人工确认</div>
      <div class="result-card">
        <div class="result-row">
          <span class="r-name">拆题结果</span>
          <span class="aly-badge aly-badge-accent">{{ questionCount }} 道题</span>
          <span class="r-detail">其中 {{ linkedCount }} 道已自动挂接知识点{{ linkedCount < questionCount ? `，${questionCount - linkedCount} 道待你裁决` : '' }}</span>
        </div>
        <div class="result-row">
          <span class="r-name">下一步</span>
          <span class="aly-badge aly-badge-orange">待确认</span>
          <span class="r-detail">低置信度挂接不进统计——请到「试卷与统计」逐题核对后确认落定</span>
        </div>
        <div class="result-actions">
          <button class="aly-btn" @click="emit('goPapers')">去确认挂接</button>
          <button class="aly-btn-ghost" @click="resetFlow">再传一份</button>
        </div>
      </div>
    </section>

  </div>
</template>

<style scoped lang="scss">
.section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.target-row {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;

  .target-label {
    color: var(--text-tertiary);
    flex-shrink: 0;
  }

  .target-select {
    flex: 1;
    max-width: 420px;
    padding: 6px 10px;
    border-radius: var(--radius-md);
    border: 1px solid var(--bg-divider);
    background: var(--bg-secondary);
    color: var(--text-primary);
    font-size: 12px;
  }

  .target-empty {
    color: var(--text-tertiary);
  }
}

.upload-box {
  border: 1px dashed var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 40px 24px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  transition: all 0.2s ease;

  &:hover:not(.disabled),
  &.dragging {
    border-color: var(--accent-border);
    background: var(--accent-soft);

    .up-icon {
      color: var(--color-primary);
    }
  }

  &.disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .up-icon {
    width: 32px;
    height: 32px;
    color: var(--text-tertiary);
  }

  .up-title {
    font-size: 13px;
    font-weight: 600;
    color: var(--text-secondary);
    word-break: break-all;
  }

  .up-sub {
    font-size: 11px;
    color: var(--text-tertiary);
  }
}

.action-row {
  display: flex;
  gap: 10px;
  align-items: center;
}

.err-text {
  font-size: 12px;
  color: #f87171;
}

.result-card {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  overflow: hidden;
}

.result-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 18px;
  border-bottom: 1px solid var(--bg-divider);
  font-size: 12px;

  .r-name {
    width: 80px;
    color: var(--text-primary);
    font-weight: 700;
    flex-shrink: 0;
  }

  .r-detail {
    flex: 1;
    color: var(--text-tertiary);
  }
}

.result-actions {
  display: flex;
  gap: 10px;
  padding: 12px 18px;
}
</style>
