<script setup lang="ts">
/**
 * OCR 解析面板 —— PDF/图片转 Markdown 的导入前置工具。
 * 上传 PDF/JPG/PNG（读取服务端大小策略）、解析参数（语言/公式/表格/页码）、
 * 任务列表（进度/耗时/下载 ZIP）。原「OCR 文档解析」页的主体。
 * 数据接口：/ocr/tasks、/ocr/tasks/{task_id}、结果下载（经 useOcr）。
 */
import { ref } from 'vue'
import { useDocumentLimits } from '@/composables/useDocumentLimits'
import { getOcrTaskResultDownloadUrl } from '@/api/ocr'
import { ElMessage } from 'element-plus'
import { useOcr, type OcrTask } from '@/composables/useOcr'
import type { OcrParams } from '@/api/ocr'

const { tasks, isSubmitting, submitTask, removeTask } = useOcr()

const { limits, limitsError, limitsTip, loadLimits, fileError } = useDocumentLimits()

const selectedFiles = ref<File[]>([])
const dragging = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

const params = ref<OcrParams>({
  lang: 'ch',
  formula_enable: true,
  table_enable: true,
  start_page_id: 0,
  end_page_id: -1,
})

// 文件校验（与旧版 beforeUpload 相同规则）
function validateFile(file: File): boolean {
  const allowedTypes = ['application/pdf', 'image/jpeg', 'image/png']
  const allowedExts = ['.pdf', '.jpg', '.jpeg', '.png']

  const isValidType = allowedTypes.includes(file.type) ||
    allowedExts.some(ext => file.name.toLowerCase().endsWith(ext))

  if (!isValidType) {
    ElMessage.error('仅支持 PDF、JPG、PNG 格式')
    return false
  }

  const error = fileError(file, selectedFiles.value)
  if (error) {
    ElMessage.error(error)
    return false
  }

  return true
}

function addFiles(list: FileList | null) {
  if (!list) return
  for (const file of Array.from(list)) {
    if (!validateFile(file)) continue
    selectedFiles.value.push(file)
  }
}

function onDrop(e: DragEvent) {
  dragging.value = false
  addFiles(e.dataTransfer?.files ?? null)
}

function onPick(e: Event) {
  addFiles((e.target as HTMLInputElement).files)
  ;(e.target as HTMLInputElement).value = ''
}

function removeFile(idx: number) {
  selectedFiles.value.splice(idx, 1)
}

async function handleSubmit(): Promise<void> {
  if (selectedFiles.value.length === 0) {
    ElMessage.warning('请先选择文件')
    return
  }

  if (params.value.start_page_id < 0 || params.value.end_page_id < -1 || (params.value.end_page_id >= 0 && params.value.end_page_id < params.value.start_page_id)) {
    ElMessage.error('页码范围无效：起始页从 0 开始，结束页不能小于起始页')
    return
  }
  const files = selectedFiles.value

  try {
    await submitTask(files, params.value)
    ElMessage.success('任务已提交')
    selectedFiles.value = [] // 清空文件列表
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || error?.message || '提交失败')
  }
}

function handleRetry(task: OcrTask): void {
  // 重新上传：清除失败任务记录，并直接唤起文件选择框（原 File 引用未保留，无法静默重传）
  removeTask(task.taskId)
  fileInput.value?.click()
}

function downloadResult(task: OcrTask): void {
  const url = getOcrTaskResultDownloadUrl(task.taskId)
  const link = document.createElement('a')
  link.href = url
  link.download = `${task.fileNames[0] || task.taskId}.zip`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
}

function statusBadgeClass(status: string): string {
  const map: Record<string, string> = {
    pending: 'aly-badge-orange',
    processing: 'aly-badge-accent',
    completed: 'aly-badge-green',
    failed: 'aly-badge-red',
  }
  return map[status] || 'aly-badge-orange'
}

function getStatusLabel(status: string): string {
  const map: Record<string, string> = {
    pending: '等待中',
    processing: '处理中',
    completed: '已完成',
    failed: '失败',
  }
  return map[status] || status
}

function getProgress(task: OcrTask): number {
  if (task.totalBatches) return Math.round((task.completedBatches ?? 0) / task.totalBatches * 100)
  // 尚未读出批次总数时显示等待状态
  if (task.status === 'pending') return 10
  if (task.status === 'processing') return 0
  return 0
}

function getElapsedTime(task: OcrTask): string {
  const start = new Date(task.createdAt).getTime()
  const now = Date.now()
  const diff = Math.floor((now - start) / 1000)

  if (diff < 60) return `${diff}秒`
  if (diff < 3600) return `${Math.floor(diff / 60)}分${diff % 60}秒`
  return `${Math.floor(diff / 3600)}时${Math.floor((diff % 3600) / 60)}分`
}

function getProcessingTime(task: OcrTask): string {
  if (!task.startedAt || !task.completedAt) return '未知'

  const start = new Date(task.startedAt).getTime()
  const end = new Date(task.completedAt).getTime()
  const diff = Math.floor((end - start) / 1000)

  if (diff < 60) return `${diff}秒`
  if (diff < 3600) return `${Math.floor(diff / 60)}分${diff % 60}秒`
  return `${Math.floor(diff / 3600)}时${Math.floor((diff % 3600) / 60)}分`
}
</script>

<template>
  <div class="panel-body">
    <!-- 上传 -->
    <section class="aly-panel">
      <div class="aly-section-title">上传文件</div>
      <div
        class="dropzone"
        :class="{ dragging }"
        @dragover.prevent="dragging = true"
        @dragleave="dragging = false"
        @drop.prevent="onDrop"
        @click="fileInput?.click()"
      >
        <input ref="fileInput" type="file" multiple hidden accept=".pdf,.jpg,.jpeg,.png" @change="onPick" />
        <svg viewBox="0 0 24 24" class="up-icon"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
        <span class="up-text">拖拽文件到此处，或点击上传</span>
        <span class="up-tip">支持 PDF、JPG、PNG；{{ limitsTip }}</span>
      </div>
      <div v-if="selectedFiles.length" class="file-list">
        <span v-for="(f, idx) in selectedFiles" :key="f.name + idx" class="file-chip mono">
          {{ f.name }}
          <button class="file-x" @click.stop="removeFile(idx)">×</button>
        </span>
      </div>
    </section>

    <!-- 解析参数 -->
    <section class="aly-panel">
      <div class="aly-section-title">解析参数</div>

      <div class="param-row">
        <span class="param-label">文档语言</span>
        <select v-model="params.lang" class="field-input">
          <option value="ch">中文</option>
          <option value="en">英文</option>
          <option value="japan">日文</option>
          <option value="korean">韩文</option>
        </select>
      </div>

      <div class="param-row">
        <span class="param-label">公式识别</span>
        <button class="switch" :class="{ on: params.formula_enable }" @click="params.formula_enable = !params.formula_enable">
          <span class="switch-knob" />
        </button>
      </div>

      <div class="param-row">
        <span class="param-label">表格识别</span>
        <button class="switch" :class="{ on: params.table_enable }" @click="params.table_enable = !params.table_enable">
          <span class="switch-knob" />
        </button>
      </div>

      <div class="param-row">
        <span class="param-label">页码范围</span>
        <div class="page-range">
          <input v-model.number="params.start_page_id" type="number" :min="0" class="field-input num" placeholder="起始页" />
          <span class="range-sep">至</span>
          <input v-model.number="params.end_page_id" type="number" :min="-1" class="field-input num" placeholder="-1 表示全部" />
        </div>
      </div>
    </section>

    <button v-if="limitsError" class="aly-btn-ghost" @click="loadLimits">重试读取上传配置</button>
    <!-- 提交 -->
    <div class="submit-row">
      <button class="aly-btn" :disabled="!limits || isSubmitting || selectedFiles.length === 0" @click="handleSubmit">
        {{ isSubmitting ? '提交中…' : '开始解析' }}
      </button>
    </div>

    <!-- 任务列表 -->
    <section v-if="tasks.length > 0" class="aly-panel">
      <div class="aly-section-title">任务列表</div>
      <div class="task-list">
        <div v-for="task in tasks" :key="task.taskId" class="task-item">
          <div class="task-head">
            <span class="task-files">{{ task.fileNames.join(', ') }}</span>
            <span class="aly-badge" :class="statusBadgeClass(task.status)">{{ getStatusLabel(task.status) }}</span>
          </div>

          <!-- 处理中 -->
          <div v-if="task.status === 'pending' || task.status === 'processing'" class="task-progress">
            <div class="track"><div class="track-fill" :style="{ width: getProgress(task) + '%' }" /></div>
            <div class="progress-meta">
              <span v-if="task.totalBatches">已完成 {{ task.completedBatches ?? 0 }}/{{ task.totalBatches }} 批</span>
              <span class="task-time mono">已耗时 {{ getElapsedTime(task) }}</span>
            </div>
          </div>

          <!-- 完成 -->
          <div v-else-if="task.status === 'completed'" class="task-done">
            <div class="stats-grid">
              <div class="stat-item">
                <span class="stat-label">文件数</span>
                <span class="stat-value mono">{{ task.fileNames.length }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">处理耗时</span>
                <span class="stat-value mono">{{ getProcessingTime(task) }}</span>
              </div>
            </div>
            <div class="done-row">
              <span class="done-text">处理完成</span>
              <button class="aly-btn" @click="downloadResult(task)">下载解析结果</button>
            </div>
          </div>

          <!-- 失败 -->
          <div v-else-if="task.status === 'failed'" class="task-error">
            {{ task.error || '处理失败' }}
          </div>

          <div class="task-foot">
            <button v-if="task.status === 'failed'" class="aly-btn-ghost" @click="handleRetry(task)">重新上传</button>
            <button class="aly-btn-ghost danger" @click="removeTask(task.taskId)">移除</button>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped lang="scss">
section.aly-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.dropzone {
  border: 1px dashed var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 34px 20px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  transition: all 0.2s ease;

  &:hover,
  &.dragging {
    border-color: var(--accent-border);
    background: var(--accent-soft);

    .up-icon {
      color: var(--color-primary);
    }
  }

  .up-icon {
    width: 30px;
    height: 30px;
    color: var(--text-tertiary);
  }

  .up-text {
    font-size: 13px;
    font-weight: 600;
    color: var(--text-secondary);
  }

  .up-tip {
    font-size: 11px;
    color: var(--text-tertiary);
  }
}

.file-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.file-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--text-secondary);
  background: var(--bg-content);
  border-radius: 999px;
  padding: 4px 12px;

  .file-x {
    color: var(--text-tertiary);
    font-size: 14px;
    line-height: 1;

    &:hover {
      color: var(--red);
    }
  }
}

.param-row {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 4px 0;

  .param-label {
    width: 80px;
    flex-shrink: 0;
    font-size: 12px;
    font-weight: 600;
    color: var(--text-secondary);
  }
}

.field-input {
  background: var(--bg-primary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  padding: 8px 12px;
  font-size: 13px;
  color: var(--text-primary);
  font-family: var(--font-sans);
  outline: none;

  &:focus {
    border-color: var(--accent-border);
  }

  &.num {
    width: 130px;
  }
}

.page-range {
  display: flex;
  align-items: center;
  gap: 10px;

  .range-sep {
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

.switch {
  width: 40px;
  height: 22px;
  border-radius: 999px;
  background: var(--bg-content);
  border: 1px solid var(--bg-divider);
  position: relative;
  transition: all 0.2s ease;

  &.on {
    background: var(--color-primary);
    border-color: var(--color-primary);

    .switch-knob {
      transform: translateX(18px);
      background: #fff;
    }
  }

  .switch-knob {
    position: absolute;
    top: 2px;
    left: 2px;
    width: 16px;
    height: 16px;
    border-radius: 50%;
    background: var(--text-tertiary);
    transition: all 0.2s ease;
  }
}

.submit-row {
  display: flex;
  justify-content: center;
}

.task-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.task-item {
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.task-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;

  .task-files {
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
    word-break: break-all;
  }
}

.track {
  height: 6px;
  border-radius: 999px;
  background: var(--bg-content);
  overflow: hidden;

  .track-fill {
    height: 100%;
    border-radius: 999px;
    background: var(--color-primary);
    transition: width 0.5s ease;
  }
}

.progress-meta {
  margin-top: 6px;

  .task-time {
    font-size: 11px;
    color: var(--text-tertiary);
  }
}

.task-done {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  gap: 10px;
}

.stat-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 8px;
  background: var(--bg-content);
  border-radius: var(--radius-sm);

  .stat-label {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .stat-value {
    font-size: 16px;
    font-weight: 700;
    color: var(--text-primary);
  }
}

.done-row {
  display: flex;
  align-items: center;
  gap: 12px;

  .done-text {
    font-size: 12px;
    color: var(--green);
    font-weight: 600;
  }
}

.task-error {
  font-size: 12px;
  color: var(--red);
  background: rgba(255, 65, 85, 0.08);
  border-radius: var(--radius-sm);
  padding: 8px 12px;
}

.task-foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;

  .danger:hover {
    color: var(--red);
    border-color: var(--red);
  }
}
</style>
