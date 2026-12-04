<script setup lang="ts">
import { STUDENT_KNOWLEDGE } from '@/router/paths'
/**
 * 导入建图面板 —— 资料导入即建图：上传 PDF/MD/TXT（服务端配置限制）、提交构建任务、
 * 任务列表轮询（进度/结果统计/失败原因）。原「图谱构建」页的主体。
 * 数据接口：/kg/build、/kg/build/status/{task_id}（经 useKgPipeline）。
 */
import { ref, onMounted } from 'vue'
import { useDocumentLimits } from '@/composables/useDocumentLimits'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useKgPipeline, type KgTask } from '@/composables/useKgPipeline'
import { fetchCourses, type Course } from '@/api/practice'

const { limitsTip, limitsError, loadLimits, fileError } = useDocumentLimits()
const router = useRouter()
const { tasks, isSubmitting, submitTask, removeTask } = useKgPipeline()
const selectedFiles = ref<File[]>([])
const courses = ref<Course[]>([])
const selectedCourseId = ref<number | null>(null)
// 分级标记（改善项 3）：勾选则本次上传的图设为基准图（合并目标、误删保护），默认资料图
const markAsBase = ref(false)
const dragging = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

const ALLOWED_EXTS = ['.pdf', '.md', '.txt', '.markdown']

onMounted(async () => {
  try {
    courses.value = await fetchCourses()
  } catch {
    courses.value = []
  }
})

/** 与旧版 beforeUpload 相同的校验规则 */
function validateFile(file: File): boolean {
  const ext = file.name.toLowerCase().split('.').pop()
  if (!ext || !ALLOWED_EXTS.some(e => e.endsWith(ext!))) {
    ElMessage.error('仅支持 PDF、Markdown、TXT 格式')
    return false
  }
  const error = fileError(file, selectedFiles.value)
  if (error) { ElMessage.error(error); return false }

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
  const files = selectedFiles.value
  if (!files.length) {
    ElMessage.warning('请先选择文件')
    return
  }
  for (const file of files) {
    try {
      await submitTask(file, selectedCourseId.value ?? undefined, markAsBase.value ? 'base' : 'material')
    } catch (e: any) {
      ElMessage.error(e?.message || '提交失败')
    }
  }
  selectedFiles.value = []
  ElMessage.success('任务已提交')
}

function goToGraph(): void {
  router.push(STUDENT_KNOWLEDGE)
}

function statusBadgeClass(s: string): string {
  return { pending: 'aly-badge-orange', processing: 'aly-badge-accent', completed: 'aly-badge-green', failed: 'aly-badge-red' }[s] || 'aly-badge-orange'
}

function statusLabel(s: string): string {
  return { pending: '等待中', processing: '处理中', completed: '已完成', failed: '失败' }[s] || s
}

function phaseLabel(s: string): string {
  if (s === 'pending') return '任务已提交，等待处理...'
  if (s === 'processing') return '正在解析文档并提取知识图谱...'
  return ''
}

const STAGE_LABEL: Record<string, string> = {
  gate: '内容预检',
  chunk: '文档切片',
  chapter: '章节骨架',
  extract: '知识点抽取',
  merge: '合并去重',
}

function taskProgress(task: KgTask): number {
  // 真进度（改善项 5）：后端 chunk 级进度透出；无进度数据时按阶段给保守估计
  if (task.status === 'completed') return 100
  if (task.status === 'failed') return 0
  const p = task.progress
  if (!p || p.total <= 0) return task.status === 'pending' ? 3 : 8
  if (p.stage === 'extract') {
    // 抽取是主体耗时阶段，映射到 15%~92% 区间
    return Math.min(92, 15 + Math.round((p.done / p.total) * 77))
  }
  return p.stage === 'gate' ? 5 : p.stage === 'chunk' ? 8 : p.stage === 'chapter' ? 12 : 95
}

function elapsed(task: KgTask): string {
  const d = (Date.now() - new Date(task.createdAt).getTime()) / 1000
  if (d < 60) return `${Math.floor(d)}秒`
  if (d < 3600) return `${Math.floor(d / 60)}分${Math.floor(d % 60)}秒`
  return `${Math.floor(d / 3600)}时${Math.floor((d % 3600) / 60)}分`
}
</script>

<template>
  <div class="panel-body">
    <!-- 上传 -->
    <section class="aly-panel">
      <div class="aly-section-title">上传文档</div>
      <div class="course-row">
        <span class="course-label">关联课程</span>
        <select v-model="selectedCourseId" class="field-input">
          <option :value="null">不关联</option>
          <option v-for="c in courses" :key="c.course_id" :value="c.course_id">{{ c.course_name }}</option>
        </select>
      </div>
      <div class="course-row">
        <span class="course-label">图谱分级</span>
        <label class="scope-check">
          <input type="checkbox" v-model="markAsBase" />
          <span>设为基准图</span>
          <em class="scope-note">{{ markAsBase ? '笔记合并的目标，删除受保护' : '默认资料图：可自由删除重建，可合并进基准图' }}</em>
        </label>
      </div>

      <div
        class="dropzone"
        :class="{ dragging }"
        @dragover.prevent="dragging = true"
        @dragleave="dragging = false"
        @drop.prevent="onDrop"
        @click="fileInput?.click()"
      >
        <input ref="fileInput" type="file" multiple hidden accept=".pdf,.md,.txt,.markdown" @change="onPick" />
        <svg viewBox="0 0 24 24" class="up-icon"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
        <span class="up-text">拖拽文件到此处，或点击上传</span>
        <span class="up-tip">支持 PDF、Markdown、TXT；{{ limitsTip }}</span>
      </div>

      <button v-if="limitsError" class="aly-btn-ghost" @click="loadLimits">重试读取上传配置</button>
      <div v-if="selectedFiles.length" class="file-list">
        <span v-for="(f, idx) in selectedFiles" :key="f.name + idx" class="file-chip mono">
          {{ f.name }}
          <button class="file-x" @click.stop="removeFile(idx)">×</button>
        </span>
      </div>
    </section>

    <!-- 提交 -->
    <div class="submit-row">
      <button class="aly-btn" :disabled="isSubmitting || selectedFiles.length === 0" @click="handleSubmit">
        {{ isSubmitting ? '提交中…' : '开始构建知识图谱' }}
      </button>
    </div>

    <!-- 任务列表 -->
    <section v-if="tasks.length > 0" class="aly-panel">
      <div class="aly-section-title">任务列表</div>
      <div class="task-list">
        <div v-for="task in tasks" :key="task.taskId" class="task-item">
          <div class="task-head">
            <span class="task-file">{{ task.fileName }}</span>
            <span class="aly-badge" :class="statusBadgeClass(task.status)">{{ statusLabel(task.status) }}</span>
          </div>

          <div v-if="task.status === 'pending' || task.status === 'processing'" class="task-progress">
            <div class="track"><div class="track-fill" :style="{ width: taskProgress(task) + '%' }" /></div>
            <div class="progress-meta">
              <span class="task-phase">
                {{ task.progress
                  ? `${STAGE_LABEL[task.progress.stage] ?? task.progress.stage} ${task.progress.done}/${task.progress.total}`
                  : phaseLabel(task.status) }}
              </span>
              <span class="task-time mono">已耗时 {{ elapsed(task) }}</span>
            </div>
          </div>

          <div v-else-if="task.status === 'completed'" class="task-result">
            <div class="result-stats">
              <div class="result-item"><span class="label">节点</span><span class="value mono">{{ task.nodes ?? '-' }}</span></div>
              <div class="result-item"><span class="label">边</span><span class="value mono">{{ task.edges ?? '-' }}</span></div>
              <div class="result-item"><span class="label">切片</span><span class="value mono">{{ task.chunks ?? '-' }}</span></div>
            </div>
            <button class="aly-btn" @click="goToGraph">查看知识图谱</button>
          </div>

          <div v-else-if="task.status === 'failed'" class="task-error">
            {{ task.error || '构建失败' }}
          </div>

          <div class="task-foot">
            <button class="aly-btn-ghost danger" @click="removeTask(task.taskId)">移除</button>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped lang="scss">
.scope-check {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--text-primary);
  cursor: pointer;

  input {
    accent-color: var(--orange);
  }

  .scope-note {
    font-style: normal;
    font-size: 11px;
    color: var(--text-tertiary);
  }
}
section.aly-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.course-row {
  display: flex;
  align-items: center;
  gap: 12px;

  .course-label {
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

.field-input {
  width: 260px;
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

  .task-file {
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
  display: flex;
  justify-content: space-between;
  margin-top: 6px;

  .task-phase {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .task-time {
    font-size: 11px;
    color: var(--text-tertiary);
  }
}

.task-result {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}

.result-stats {
  display: flex;
  gap: 10px;
  flex: 1;
}

.result-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 8px 18px;
  background: var(--bg-content);
  border-radius: var(--radius-sm);

  .label {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .value {
    font-size: 18px;
    font-weight: 700;
    color: var(--text-primary);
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

  .danger:hover {
    color: var(--red);
    border-color: var(--red);
  }
}
</style>
