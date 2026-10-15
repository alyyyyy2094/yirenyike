<script setup lang="ts">
/**
 * 视频导入 —— 视频链接/本地视频 → AI 学习笔记（知识库页 tab）。
 * 二期：B 站 / YouTube / 本地视频上传；字幕优先、无字幕自动转写（whisper，首跑下载模型）；
 * 风格三档（默认精简）；原片截图（默认开）；视频理解（需 .env 配多模态模型，未配置禁用）；
 * 笔记自带目录（锚点跳转）与原片时间戳链接。
 * 笔记消费深化（2026-10-11 立项）：一键合并进图谱（backend 转交既有 merge 管线，
 * 确认制在「笔记合并」页预览承载）+ AI 从笔记出题（草稿勾选确认后入库题库）。
 */
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { marked } from 'marked'
import { renderKatex } from '@/utils/mathRender'
import { privateImageHtml } from '@/utils/accountSession'
import {
  archiveVideoNote,
  deleteVideoNote,
  fetchVideoCapabilities,
  fetchVideoNoteStatus,
  fetchVideoNotes,
  generateQuestionsFromNote,
  mergeVideoNote,
  submitVideoNote,
  uploadLocalVideo,
  type NoteStyle,
  type VideoCapabilities,
  type VideoNoteItem,
} from '@/api/video'
import { ingestQuestions, type QuestionDraft } from '@/api/practice'

const emit = defineEmits<{ 'merge-started': [taskId: string] }>()

const urlInput = ref('')
const style = ref<NoteStyle>('minimal')
const withShots = ref(true)
const withVl = ref(false)
const vlReady = ref(false)
const whisperCached = ref(true)
const submitting = ref(false)
const uploading = ref(false)
const activeTask = ref<{ task_id: string; stageText: string } | null>(null)
const items = ref<VideoNoteItem[]>([])
const loading = ref(false)
const viewing = ref<{ title: string; html: string; markdown: string } | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)

// 一键合并（发起后切「笔记合并」tab 由父页处理，确认制不变）
const mergingId = ref<number | null>(null)

// 存入我的资料（不并图的独立动作）
const archivingId = ref<number | null>(null)

// AI 出题（草稿勾选确认制：勾选后才 ingest 入库）
const qgVisible = ref(false)
const qgGenerating = ref(false)
const qgConfirming = ref(false)
const qgItem = ref<VideoNoteItem | null>(null)
const qgDrafts = ref<QuestionDraft[]>([])
const qgChecked = ref<Set<number>>(new Set())

const TYPE_LABELS: Record<string, string> = {
  single_choice: '单选',
  multiple_choice: '多选',
  true_false: '判断',
  fill_blank: '填空',
  Q_A: '简答',
}

const STYLES: { value: NoteStyle; label: string; hint: string }[] = [
  { value: 'minimal', label: '精简', hint: '只记录最重要内容，简洁明了' },
  { value: 'detailed', label: '详细', hint: '尽可能完整记录讲解与推导' },
  { value: 'tutorial', label: '教程', hint: '突出关键点与解题步骤' },
]

const STAGE_TEXT: Record<string, string> = {
  resolve: '解析视频链接…',
  meta: '获取视频信息…',
  subtitle: '获取视频字幕…',
  transcribe: '字幕不可得，正在音频转写（CPU 较慢，请耐心等待）…',
  download: '下载视频文件（截图/画面理解用）…',
  frames: '截取画面帧…',
  generate: 'AI 整理笔记中…',
  shots: '截取原片截图…',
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

onMounted(async () => {
  load()
  try {
    const caps = await fetchVideoCapabilities()
    vlReady.value = caps.vl_ready
    whisperCached.value = caps.whisper_cached
  } catch {
    /* capabilities 失败不阻断主功能，视频理解开关保守禁用 */
  }
})
onBeforeUnmount(stopPoll)

function stopPoll() {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

function opts() {
  return { style: style.value, screenshot: withShots.value, video_understanding: withVl.value }
}

async function onSubmit() {
  const url = urlInput.value.trim()
  if (!url) {
    ElMessage.warning('请粘贴视频链接（B 站 / YouTube）')
    return
  }
  submitting.value = true
  try {
    const resp = await submitVideoNote(url, opts())
    activeTask.value = { task_id: resp.task_id, stageText: '任务已提交…' }
    urlInput.value = ''
    startPoll(resp.task_id)
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '提交失败')
  } finally {
    submitting.value = false
  }
}

function onPickFile() {
  fileInput.value?.click()
}

async function onFileChange(ev: Event) {
  const input = ev.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  uploading.value = true
  try {
    const resp = await uploadLocalVideo(file, opts())
    activeTask.value = { task_id: resp.task_id, stageText: '任务已提交，正在提取音频…' }
    startPoll(resp.task_id)
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '上传失败')
  } finally {
    uploading.value = false
    input.value = ''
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
        activeTask.value = { task_id: taskId, stageText: STAGE_TEXT[activeTask.value?.stageText === '任务已提交…' ? 'meta' : ''] || activeTask.value?.stageText || '处理中…' }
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

/** 与 ai 侧 slugify 同规则（小写/空白转-/保留字母数字中文连字符），目录锚点可跳转 */
function slugify(text: string): string {
  const t = text
    .trim()
    .toLowerCase()
    .replace(/[（(]?\s*\d{1,2}:\d{2}(:\d{2})?\s*[))]?\s*$/, '') // 剥尾部时间戳（含裸链接文本形态）
    .replace(/\s+/g, '-')
    .replace(/[^\w\u4e00-\u9fff-]+/g, '')
    .replace(/-+$/, '') // 尾部连字符剥除（与 ai 侧对齐）
  return t || 'section'
}

/** 公式渲染 + heading 锚点 + 链接新标签页（与 ChatMessage 同纪律：先 markdown 后 math） */
function renderNoteHtml(markdown: string): string {
  let html = String(marked.parse(markdown || '', { breaks: true, gfm: true }))
  html = html.replace(/\$\$([\s\S]+?)\$\$/g, (_, math) => renderKatex(math, true))
  html = html.replace(/\$([^\$\n<>]+?)\$/g, (_, math) => renderKatex(math, false))
  // heading id：剥离内联标签与尾部时间戳链接文本后按同规则 slug（与 ai build_toc 一致）
  html = html.replace(/<h([23])>([\s\S]*?)<\/h\1>/g, (_, level: string, inner: string) => {
    const text = inner.replace(/<[^>]+>/g, '').trim()
    return `<h${level} id="${slugify(text)}">${inner}</h${level}>`
  })
  return html.replace(/<a /g, '<a target="_blank" rel="noopener" ')
}

async function onView(item: VideoNoteItem) {
  try {
    const note = await fetchVideoNoteStatus(item.task_id)
    viewing.value = {
      title: note.title || '视频笔记',
      html: await privateImageHtml(renderNoteHtml(note.markdown || '')),
      markdown: note.markdown || '',
    }
    // 目录锚点平滑滚动（SPA 里原生 hash 导航不可靠， preventDefault 后手动滚）
    requestAnimationFrame(() => {
      document.querySelectorAll('.md-card a[href^="#"]').forEach((a) => {
        a.addEventListener('click', (ev) => {
          ev.preventDefault()
          const id = decodeURIComponent((a.getAttribute('href') || '').slice(1))
          document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
        })
      })
      // 历史笔记的截图文件可能已不存在（旧版去重缺陷误删）：破图换成明牌占位
      document.querySelectorAll('.md-card img').forEach((img) => {
        img.addEventListener('error', () => {
          const alt = img.getAttribute('alt') || '原片截图'
          const tip = document.createElement('span')
          tip.className = 'shot-missing'
          tip.textContent = `［${alt}：截图文件缺失，重新生成笔记可恢复］`
          img.replaceWith(tip)
        })
      })
    })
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

/** 一键合并进图谱：backend 转交既有 merge 管线，抽完切「笔记合并」tab 走确认预览（确认制不变） */
async function onMerge(item: VideoNoteItem) {
  try {
    await ElMessageBox.confirm(
      `将「${item.title || item.bvid}」合并进基准图？会先抽取差集进入合并预览，你确认后才落库（与「笔记合并」同一流程）。`,
      '合并进图谱',
      { confirmButtonText: '开始合并', cancelButtonText: '取消', type: 'info' },
    )
  } catch {
    return
  }
  mergingId.value = item.id
  try {
    const resp = await mergeVideoNote(item.id)
    ElMessage.success(`抽取已发起——切到「笔记合并」页稍候即可看到预览（目标图：${resp.target_graph_name}）`)
    emit('merge-started', resp.task_id)
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '合并发起失败')
  } finally {
    mergingId.value = null
  }
}

/** 存入我的资料：只进资料域不并图（切片进检索域，deep 指定该资料可问答）；与合并互补 */
async function onArchive(item: VideoNoteItem) {
  archivingId.value = item.id
  try {
    const resp = await archiveVideoNote(item.id)
    if (resp.chunk_note) {
      ElMessage.warning(`已存入我的资料（${resp.filename}）。${resp.chunk_note}`)
    } else {
      ElMessage.success(`已存入我的资料（${resp.filename}，切片 ${resp.chunks_ingested} 条）——deep 指定该资料可问答`)
    }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '存入失败')
  } finally {
    archivingId.value = null
  }
}

/** AI 从笔记出题：草稿不入库，勾选确认后才 ingest（服务端二次净化） */
async function onGenQuestions(item: VideoNoteItem) {
  qgItem.value = item
  qgDrafts.value = []
  qgChecked.value = new Set()
  qgVisible.value = true
  qgGenerating.value = true
  try {
    const resp = await generateQuestionsFromNote(item.id, 5)
    qgDrafts.value = resp.questions
    qgChecked.value = new Set(resp.questions.map((_, i) => i))
    if (!resp.questions.length) {
      ElMessage.warning('没能生成题目草稿——笔记内容可能太短，稍后可重试')
    }
  } catch (e: any) {
    qgVisible.value = false
    ElMessage.error(e?.response?.data?.detail || e?.message || '出题失败')
  } finally {
    qgGenerating.value = false
  }
}

function toggleDraft(index: number) {
  const next = new Set(qgChecked.value)
  if (next.has(index)) next.delete(index)
  else next.add(index)
  qgChecked.value = next
}

async function onConfirmIngest() {
  const items = qgDrafts.value.filter((_, i) => qgChecked.value.has(i))
  if (!items.length) {
    ElMessage.warning('请至少勾选一道题')
    return
  }
  qgConfirming.value = true
  try {
    const resp = await ingestQuestions(items)
    const skipped = resp.skipped.length
    ElMessage.success(`已入库 ${resp.ingested} 道题${skipped ? `（${skipped} 道未通过校验被跳过）` : ''}——题库与刷题流即可见`)
    const warnCount = resp.warnings?.length ?? 0
    if (warnCount) {
      ElMessage.warning(`${warnCount} 处选项规范提醒（如答案选项带推导解释），可在题库中复核修改`)
    }
    qgVisible.value = false
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '入库失败')
  } finally {
    qgConfirming.value = false
  }
}
</script>

<template>
  <div class="panel-body">
    <section class="section">
      <div class="aly-section-title">视频导入 —— 视频链接 / 本地视频转学习笔记</div>
      <p class="hint-text">
        支持 B 站、YouTube 链接（BV 号 / 短链 / 分 P / 分享文本），或直接上传本地视频文件。
        笔记基于视频字幕（无字幕自动音频转写，首次转写需下载约 140MB 模型），含目录与原片时间戳链接；
        生成后可「合并图谱」（一键走笔记合并确认流）或「AI 出题」（草稿勾选入库题库），也可下载 .md 自行使用。
      </p>
      <div class="submit-row">
        <input
          v-model="urlInput"
          class="aly-input"
          placeholder="https://www.bilibili.com/video/BV… 或 YouTube 链接"
          :disabled="submitting"
          @keyup.enter="onSubmit"
        />
        <button class="aly-btn" :disabled="submitting" @click="onSubmit">
          {{ submitting ? '提交中…' : '生成笔记' }}
        </button>
        <button class="aly-btn-ghost" :disabled="uploading" @click="onPickFile">
          {{ uploading ? '上传中…' : '上传本地视频' }}
        </button>
        <input ref="fileInput" type="file" accept="video/*,.mp4,.mkv,.mov,.avi,.webm,.flv,.ts,.m4v" style="display: none" @change="onFileChange" />
      </div>
      <div class="options-row">
        <span class="opt-label">笔记风格</span>
        <button
          v-for="s in STYLES"
          :key="s.value"
          class="opt-pill"
          :class="{ active: style === s.value }"
          :title="s.hint"
          @click="style = s.value"
        >
          {{ s.label }}
        </button>
        <span class="opt-divider" />
        <label class="opt-check" title="在演示/图表画面处插入原片截图（需要下载视频文件，较慢）">
          <input v-model="withShots" type="checkbox" /> 原片截图
        </label>
        <label
          class="opt-check"
          :class="{ disabled: !vlReady }"
          :title="vlReady ? '结合视频画面理解内容（帧拼图 + 多模态模型）' : '需要在 .env 配置 VIDEO_VL_* 多模态模型后可用'"
        >
          <input v-model="withVl" type="checkbox" :disabled="!vlReady" /> 视频理解{{ vlReady ? '' : '（未配置）' }}
        </label>
      </div>
      <div v-if="activeTask" class="progress-line">
        <span class="aly-skeleton" /> {{ activeTask.stageText }}
      </div>
      <div v-else-if="!whisperCached" class="hint-text whisper-hint">
        提示：whisper 转写模型尚未下载，首次遇到无字幕视频时会先自动下载（约 140MB），期间任务处于等待状态。
      </div>
    </section>

    <section class="section">
      <div class="aly-section-title">已生成的笔记（{{ items.length }}）</div>
      <div class="preview-card">
        <div v-if="loading" class="preview-row"><span class="p-detail">加载中…</span></div>
        <div v-else-if="!items.length" class="preview-row">
          <span class="p-detail">还没有视频笔记——粘贴一个网课链接或上传本地视频试试</span>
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
            <button
              v-if="item.status === 'completed'"
              class="aly-btn-ghost"
              :disabled="mergingId === item.id"
              title="转交既有笔记合并管线，抽完差集进「笔记合并」页确认"
              @click="onMerge(item)"
            >{{ mergingId === item.id ? '发起中…' : '合并图谱' }}</button>
            <button
              v-if="item.status === 'completed'"
              class="aly-btn-ghost"
              :disabled="archivingId === item.id"
              title="原文存入「我的资料」（不并图）：deep 指定该资料可问答"
              @click="onArchive(item)"
            >{{ archivingId === item.id ? '存入中…' : '存入资料' }}</button>
            <button v-if="item.status === 'completed'" class="aly-btn-ghost" @click="onGenQuestions(item)">AI 出题</button>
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

    <!-- AI 出题确认（pending_confirm）：草稿勾选后才入库，服务端二次净化 -->
    <el-dialog v-model="qgVisible" :title="`AI 出题 —— ${qgItem?.title || '视频笔记'}`" width="640px" append-to-body>
      <div v-if="qgGenerating" class="qg-state">AI 正在根据笔记内容出题（约 10~30 秒）…</div>
      <template v-else>
        <div v-if="!qgDrafts.length" class="qg-state">没有生成题目草稿——稍后可重试</div>
        <template v-else>
          <p class="qg-tip">勾选确认后入库题库（入库即可练，判分/掌握度/复习自动生效）。AI 生成内容请过目核对。</p>
          <div class="qg-list">
            <div
              v-for="(d, i) in qgDrafts"
              :key="i"
              class="qg-item"
              :class="{ checked: qgChecked.has(i) }"
              @click="toggleDraft(i)"
            >
              <input type="checkbox" :checked="qgChecked.has(i)" @click.stop="toggleDraft(i)" />
              <div class="qg-body">
                <div class="qg-head">
                  <span class="aly-badge aly-badge-accent">{{ TYPE_LABELS[d.question_type] || d.question_type }}</span>
                  <span v-if="d.kg_node_name" class="qg-node">{{ d.kg_node_name }}</span>
                  <span class="qg-diff">难度 {{ d.question_difficulty }}</span>
                </div>
                <div class="qg-desc">{{ d.question_description }}</div>
                <div v-if="d.question_options?.length" class="qg-opts">{{ d.question_options.join('　') }}</div>
                <div class="qg-answer">
                  答案：{{ d.question_answer }}<template v-if="d.question_explanation"> · {{ d.question_explanation }}</template>
                </div>
              </div>
            </div>
          </div>
        </template>
      </template>
      <template #footer>
        <el-button @click="qgVisible = false">关闭</el-button>
        <el-button v-if="qgDrafts.length && !qgGenerating" type="primary" :loading="qgConfirming" @click="onConfirmIngest">
          入库已勾选（{{ qgChecked.size }}）
        </el-button>
      </template>
    </el-dialog>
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

  &.whisper-hint {
    color: var(--el-color-warning, #d8664d);
  }
}

.submit-row {
  display: flex;
  gap: 10px;

  .aly-input {
    flex: 1;
  }
}

.options-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;

  .opt-label {
    font-size: 12px;
    color: var(--text-tertiary);
  }

  .opt-pill {
    padding: 4px 12px;
    border-radius: 999px;
    font-size: 12px;
    color: var(--text-tertiary);
    background: var(--bg-secondary);
    border: 1px solid var(--bg-divider);
    cursor: pointer;

    &.active {
      color: var(--color-primary);
      background: var(--accent-soft);
      border-color: var(--accent-border);
    }
  }

  .opt-divider {
    width: 1px;
    height: 16px;
    background: var(--bg-divider);
  }

  .opt-check {
    display: flex;
    align-items: center;
    gap: 4px;
    font-size: 12px;
    color: var(--text-secondary);
    cursor: pointer;

    &.disabled {
      color: var(--text-tertiary);
      cursor: not-allowed;
      opacity: 0.6;
    }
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

/* AI 出题确认弹层 */
.qg-state {
  text-align: center;
  color: var(--text-secondary);
  padding: 24px 0;
  font-size: 13px;
}

.qg-tip {
  margin: 0 0 12px;
  font-size: 12px;
  color: var(--text-tertiary);
  line-height: 1.6;
}

.qg-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 380px;
  overflow-y: auto;
}

.qg-item {
  display: flex;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  cursor: pointer;
  transition: border-color 0.2s ease, background 0.2s ease;

  &.checked {
    border-color: var(--accent-border);
    background: var(--accent-soft);
  }

  input {
    margin-top: 3px;
    flex-shrink: 0;
  }
}

.qg-body {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  line-height: 1.7;
}

.qg-head {
  display: flex;
  align-items: center;
  gap: 8px;

  .qg-node {
    color: var(--text-tertiary);
  }

  .qg-diff {
    margin-left: auto;
    color: var(--text-tertiary);
    font-size: 11px;
  }
}

.qg-desc {
  color: var(--text-primary);
  margin-top: 4px;
}

.qg-opts {
  color: var(--text-secondary);
}

.qg-answer {
  color: var(--text-tertiary);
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

  :deep(.shot-missing) {
    display: inline-block;
    padding: 2px 8px;
    border: 1px dashed var(--bg-divider);
    border-radius: var(--radius-sm);
    color: var(--text-tertiary, var(--text-secondary));
    font-size: 12px;
  }

  :deep(h1),
  :deep(h2),
  :deep(h3) {
    color: var(--text-primary);
    margin: 14px 0 8px;
    scroll-margin-top: 12px;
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

  :deep(img) {
    max-width: 100%;
    border-radius: var(--radius-md);
    margin: 8px 0;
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
