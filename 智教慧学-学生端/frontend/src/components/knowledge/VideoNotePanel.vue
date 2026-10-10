<script setup lang="ts">
/**
 * 视频导入 —— B 站链接 → AI 学习笔记（知识库页 tab）。
 * 字幕优先（人工 > AI），无字幕明牌失败；产出 Markdown 可预览/复制/下载，
 * 下游走既有「笔记合并」（进基准图）或「导入建图」，本面板不做图谱操作。
 */
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { marked } from 'marked'
import katex from 'katex'
import {
  deleteVideoNote,
  fetchVideoNoteStatus,
  fetchVideoNotes,
  submitVideoNote,
  type VideoNoteItem,
} from '@/api/video'

/** 公式渲染：先 markdown 后 math（与 ChatMessage 同纪律）；链接统一新标签页打开原片 */
function renderNoteHtml(markdown: string): string {
  let html = String(marked.parse(markdown || '', { breaks: true, gfm: true }))
  html = html.replace(/\$\$([\s\S]+?)\$\$/g, (_, math) => {
    try {
      return katex.renderToString(math.trim(), { displayMode: true, throwOnError: false })
    } catch {
      return `$$${math}$$`
    }
  })
  html = html.replace(/\$([^\$\n<>]+?)\$/g, (_, math) => {
    try {
      return katex.renderToString(math.trim(), { displayMode: false, throwOnError: false })
    } catch {
      return `$${math}$`
    }
  })
  return html.replace(/<a /g, '<a target="_blank" rel="noopener" ')
}

const urlInput = ref('')
const submitting = ref(false)
const activeTask = ref<{ task_id: string; stageText: string } | null>(null)
const items = ref<VideoNoteItem[]>([])
const loading = ref(false)
const viewing = ref<{ title: string; html: string; markdown: string } | null>(null)

const STAGE_TEXT: Record<string, string> = {
  resolve: '解析视频链接…',
  meta: '获取视频信息…',
  subtitle: '拉取视频字幕…',
  generate: 'AI 整理笔记中…',
}

let pollTimer: number | null = null

async function load() {
  loading.value = true
  try {
    const resp = await fetchVideoNotes()
    items.value = resp.notes
  } catch {
    items.value = []
  } finally {
    loading.value = false
  }
}
onMounted(load)
onBeforeUnmount(stopPoll)

function stopPoll() {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

async function onSubmit() {
  const url = urlInput.value.trim()
  if (!url) {
    ElMessage.warning('请粘贴 B 站视频链接')
    return
  }
  submitting.value = true
  try {
    const resp = await submitVideoNote(url)
    activeTask.value = { task_id: resp.task_id, stageText: '任务已提交…' }
    urlInput.value = ''
    startPoll(resp.task_id)
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '提交失败')
  } finally {
    submitting.value = false
  }
}

function startPoll(taskId: string) {
  stopPoll()
  pollTimer = window.setInterval(async () => {
    try {
      const note = await fetchVideoNoteStatus(taskId)
      if (note.status === 'completed') {
        stopPoll()
        activeTask.value = null
        ElMessage.success('笔记生成完成')
        load()
      } else if (note.status === 'failed') {
        stopPoll()
        activeTask.value = null
        ElMessage.error(note.error || '笔记生成失败')
        load()
      } else {
        // processing 阶段文案由后端进度推导不可得（网关不透传进度），给统一轮询文案
        activeTask.value = { task_id: taskId, stageText: '解析与整理中，约需 1~3 分钟…' }
      }
    } catch {
      /* 单次轮询失败静默，下一轮重试 */
    }
  }, 3000)
}

function statusBadge(s: VideoNoteItem['status']): { text: string; cls: string } {
  switch (s) {
    case 'completed':
      return { text: '已完成', cls: 'aly-badge aly-badge-green' }
    case 'failed':
      return { text: '失败', cls: 'aly-badge aly-badge-red' }
    default:
      return { text: '生成中', cls: 'aly-badge aly-badge-accent' }
  }
}

function fmtDuration(sec: number | null): string {
  if (!sec) return '—'
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

function fmtTime(iso: string | null): string {
  if (!iso) return '—'
  return iso.replace('T', ' ').slice(0, 16)
}

async function onView(item: VideoNoteItem) {
  try {
    const note = await fetchVideoNoteStatus(item.task_id)
    viewing.value = {
      title: note.title || '视频笔记',
      html: renderNoteHtml(note.markdown || ''),
      markdown: note.markdown || '',
    }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '读取笔记失败')
  }
}

async function onCopy(item: VideoNoteItem) {
  const note = await fetchVideoNoteStatus(item.task_id)
  try {
    await navigator.clipboard.writeText(note.markdown || '')
    ElMessage.success('笔记 Markdown 已复制')
  } catch {
    ElMessage.error('复制失败（浏览器剪贴板不可用）')
  }
}

function onDownload(item: VideoNoteItem) {
  fetchVideoNoteStatus(item.task_id).then((note) => {
    const url = URL.createObjectURL(
      new Blob([note.markdown || ''], { type: 'text/markdown;charset=utf-8' }),
    )
    const a = document.createElement('a')
    a.href = url
    a.download = `${(note.title || '视频笔记').replace(/[\\/:*?"<>|]/g, '_')}.md`
    a.click()
    URL.revokeObjectURL(url)
  })
}

async function onDelete(item: VideoNoteItem) {
  try {
    await ElMessageBox.confirm(
      `删除「${item.title || item.bvid}」的视频笔记？已通过笔记合并进图谱的内容不受影响。`,
      '删除笔记',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await deleteVideoNote(item.id)
    ElMessage.success('已删除')
    if (viewing.value?.title === item.title) viewing.value = null
    load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '删除失败')
  }
}
</script>

<template>
  <div class="panel-body">
    <section class="section">
      <div class="aly-section-title">视频导入 —— B 站链接转学习笔记</div>
      <p class="hint-text">
        粘贴 B 站视频链接（BV 号 / b23.tv 短链 / 分 P / 分享文本），AI 基于视频字幕整理成结构化学习笔记。
        视频需有字幕（AI 字幕需在 .env 配置 BILIBILI_COOKIE 登录态）；生成后可下载 .md，
        再走「笔记合并」并入基准图或「导入建图」单独成图。
      </p>
      <div class="submit-row">
        <input
          v-model="urlInput"
          class="aly-input"
          placeholder="https://www.bilibili.com/video/BV…"
          :disabled="submitting"
          @keyup.enter="onSubmit"
        />
        <button class="aly-btn" :disabled="submitting" @click="onSubmit">
          {{ submitting ? '提交中…' : '生成笔记' }}
        </button>
      </div>
      <div v-if="activeTask" class="progress-line">
        <span class="aly-skeleton" /> {{ activeTask.stageText }}
      </div>
    </section>

    <section class="section">
      <div class="aly-section-title">已生成的笔记（{{ items.length }}）</div>
      <div class="preview-card">
        <div v-if="loading" class="preview-row"><span class="p-detail">加载中…</span></div>
        <div v-else-if="!items.length" class="preview-row">
          <span class="p-detail">还没有视频笔记——粘贴一个 B 站网课链接试试</span>
        </div>
        <div v-for="item in items" v-else :key="item.id" class="preview-row">
          <span class="p-name">{{ item.title || item.bvid || '未命名' }}</span>
          <span :class="statusBadge(item.status).cls">{{ statusBadge(item.status).text }}</span>
          <span class="p-detail">
            {{ item.uploader || '—' }} · {{ fmtDuration(item.duration) }} ·
            {{ item.subtitle_track || '—' }} · {{ fmtTime(item.created_at) }}
          </span>
          <span v-if="item.status === 'failed'" class="p-detail fail-text" :title="item.error || ''">
            {{ item.error }}
          </span>
          <span class="row-actions">
            <button v-if="item.status === 'completed'" class="aly-btn-ghost" @click="onView(item)">预览</button>
            <button v-if="item.status === 'completed'" class="aly-btn-ghost" @click="onCopy(item)">复制</button>
            <button v-if="item.status === 'completed'" class="aly-btn-ghost" @click="onDownload(item)">下载 .md</button>
            <button class="aly-btn-ghost danger" @click="onDelete(item)">删除</button>
          </span>
        </div>
      </div>
    </section>

    <section v-if="viewing" class="section">
      <div class="aly-section-title">笔记预览 —— {{ viewing.title }}</div>
      <div class="md-card" v-html="viewing.html" />
      <div class="action-row">
        <button class="aly-btn-ghost" @click="viewing = null">收起预览</button>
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

.hint-text {
  font-size: 12px;
  color: var(--text-tertiary);
  line-height: 1.7;
}

.submit-row {
  display: flex;
  gap: 10px;

  .aly-input {
    flex: 1;
  }
}

.progress-line {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  color: var(--color-primary);
}

.preview-card {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  overflow: hidden;
}

.preview-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 18px;
  border-bottom: 1px solid var(--bg-divider);
  font-size: 12px;

  .p-name {
    width: 220px;
    color: var(--text-primary);
    font-weight: 700;
    flex-shrink: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .p-detail {
    flex: 1;
    color: var(--text-tertiary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;

    &.fail-text {
      color: #f87171;
      flex: 0 1 260px;
    }
  }

  .row-actions {
    display: flex;
    gap: 8px;
    flex-shrink: 0;

    .danger {
      color: #f87171;
    }
  }
}

.action-row {
  display: flex;
  gap: 10px;
}

.md-card {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 20px 24px;
  font-size: 13px;
  line-height: 1.8;
  color: var(--text-secondary);
  max-height: 520px;
  overflow-y: auto;

  :deep(h1),
  :deep(h2),
  :deep(h3) {
    color: var(--text-primary);
    margin: 14px 0 8px;
  }

  :deep(h1) { font-size: 18px; }
  :deep(h2) { font-size: 16px; }
  :deep(h3) { font-size: 14px; }

  :deep(p) { margin: 8px 0; }

  :deep(ul),
  :deep(ol) {
    padding-left: 22px;
    margin: 8px 0;
  }

  :deep(a) {
    color: var(--color-primary);
  }

  :deep(code) {
    background: var(--bg-tertiary, rgba(255, 255, 255, 0.08));
    border-radius: 4px;
    padding: 1px 6px;
    font-size: 12px;
  }

  :deep(pre) {
    background: var(--bg-tertiary, rgba(255, 255, 255, 0.06));
    border-radius: var(--radius-md);
    padding: 12px 16px;
    overflow-x: auto;

    code {
      background: transparent;
      padding: 0;
    }
  }

  :deep(blockquote) {
    border-left: 3px solid var(--accent-border);
    margin: 8px 0;
    padding: 4px 14px;
    color: var(--text-tertiary);
  }

  :deep(table) {
    border-collapse: collapse;
    margin: 10px 0;

    th,
    td {
      border: 1px solid var(--bg-divider);
      padding: 6px 12px;
      font-size: 12px;
    }
  }
}
</style>
