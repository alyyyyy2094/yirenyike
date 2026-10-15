<script setup lang="ts">
/**
 * 试卷与统计面板 —— M1 的确认流 + 单卷统计。
 * 清单（状态徽标）→ 点开单卷：
 *   pending_confirm：逐题核对挂接（低置信度橙色标，可节点搜索改挂）→ 确认落定；
 *   completed：只读题目表 + 知识点×分值×题数单卷统计（CSS 条形）。
 */
import { computed, onActivated, onDeactivated, onMounted, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  confirmPaper,
  deleteExamPaper,
  fetchPaperDetail,
  fetchPaperSource,
  fetchPaperList,
  ingestPaper,
  previewPaperAnswers,
  relinkQuestion,
  saveQuestionSource,
  type AnswerPreviewResponse,
  type ExamQuestionItem,
  type PaperDetail,
  type PaperListItem,
} from '@/api/exam'
import { fetchGraphList, fetchGraphData, searchNodes, type KgGraphInfo } from '@/api/knowledge'
import { parseHierarchy, collectChapterKpIds, type HierarchyResult } from '@/utils/kgHierarchy'
import { formatUtcDate } from '@/utils/datetime'

const emit = defineEmits<{ (e: 'goUpload'): void; (e: 'goPath'): void }>()

const loading = ref(true)
const errorText = ref('')
const papers = ref<PaperListItem[]>([])
const graphs = ref<KgGraphInfo[]>([])

const STATUS_LABEL: Record<string, string> = {
  pending: '排队中',
  processing: '解析中',
  pending_confirm: '待确认',
  completed: '已落定',
  failed: '失败',
}

async function load() {
  loading.value = true
  errorText.value = ''
  try {
    papers.value = await fetchPaperList()
    try {
      graphs.value = await fetchGraphList()
    } catch {
      graphs.value = []
    }
  } catch (e: any) {
    errorText.value = extractError(e, '试卷清单获取失败')
  } finally {
    loading.value = false
  }
}
onMounted(load)
// KeepAlive 缓存下面板切换不重挂载：每次切到本 tab 强制刷新清单，
// 否则上传完成切过来看到的是上传前的旧列表（新卷"消失"）
onActivated(load)

function extractError(e: any, fallback: string): string {
  const detail = e?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d: any) => d.msg).join('；')
  return e?.message || fallback
}

// ---- 单卷详情 ----
const detail = ref<PaperDetail | null>(null)
const detailLoading = ref(false)
const originalUrl = ref('')
const originalPage = ref(1)
const originalMode = ref<'dialog' | 'inline'>('dialog')
const originalKind = ref<'pdf' | 'text'>('pdf')
const originalText = ref('')
const originalError = ref('')
function sourcePage(content: string): number | undefined {
  const page = /【原卷页：(\d+)/.exec(content)
  return page ? Number(page[1]) : undefined
}
const originalLoading = ref(false)
let originalSeq = 0
function clearOriginal() {
  originalSeq++
  if (originalUrl.value) URL.revokeObjectURL(originalUrl.value)
  originalUrl.value = ''
  originalText.value = ''
  originalError.value = ''
  originalLoading.value = false
}
onBeforeUnmount(clearOriginal)
onDeactivated(() => { editTarget.value = null; clearOriginal() })
async function showOriginal(page = 1, mode: 'dialog' | 'inline' = 'dialog') {
  if (!detail.value || originalLoading.value) return
  const id = detail.value.id
  const token = localStorage.getItem('token')
  const seq = ++originalSeq
  originalMode.value = mode
  originalError.value = ''
  originalLoading.value = true
  try {
    const blob = await fetchPaperSource(id)
    const text = detail.value?.original_filename.toLowerCase().endsWith('.pdf') ? '' : await blob.text()
    if (seq !== originalSeq || detail.value?.id !== id || localStorage.getItem('token') !== token) return
    if (originalUrl.value) URL.revokeObjectURL(originalUrl.value)
    originalUrl.value = URL.createObjectURL(blob)
    originalKind.value = detail.value.original_filename.toLowerCase().endsWith('.pdf') ? 'pdf' : 'text'
    originalText.value = text
    originalPage.value = page
  } catch (e: any) {
    if (seq === originalSeq && detail.value?.id === id && localStorage.getItem('token') === token) {
      originalError.value = extractError(e, '原卷读取失败，请重新上传')
      if (mode === 'dialog') ElMessage.error(originalError.value)
    }
  } finally {
    if (seq === originalSeq) originalLoading.value = false
  }
}

function closeSourceEditor() {
  editTarget.value = null
  if (originalMode.value === 'inline') clearOriginal()
}

async function openPaper(p: PaperListItem) {
  clearOriginal()
  editTarget.value = null
  preview.value = null
  detailLoading.value = true
  detail.value = null
  try {
    detail.value = await fetchPaperDetail(p.id)
    if (p.kg_graph_id) await ensureHierarchy(p.kg_graph_id)
  } catch (e: any) {
    ElMessage.error(extractError(e, '试卷详情获取失败'))
  } finally {
    detailLoading.value = false
  }
}

function closeDetail() {
  clearOriginal()
  editTarget.value = null
  detail.value = null
}

function graphNameOf(kgGraphId: number): string | undefined {
  return graphs.value.find(g => g.id === kgGraphId)?.graph_name
}

// ---- 单卷统计（确认前后都可看；按章分组，2026-10-08 用户反馈"知识点粒度太小"）----

// 当前详情卷绑定图的章节树（拉不到安静降级为不分组平铺）
const hierarchy = ref<HierarchyResult | null>(null)
const hierarchyGraphId = ref<number | null>(null)

async function ensureHierarchy(kgGraphId: number) {
  if (hierarchyGraphId.value === kgGraphId) return
  hierarchy.value = null
  hierarchyGraphId.value = kgGraphId
  const g = graphs.value.find(x => x.id === kgGraphId)
  if (!g) return
  try {
    const data = await fetchGraphData(g.graph_name)
    // 防并发：仅当仍是当前卷的图时生效
    if (hierarchyGraphId.value === kgGraphId) hierarchy.value = parseHierarchy(data)
  } catch {
    hierarchy.value = null
  }
}

function collectChapterKpNames(chapterId: string, into: Set<string>) {
  const h = hierarchy.value
  if (!h) return
  const ids = collectChapterKpIds(h, chapterId)
  for (const points of h.chapterKnowledgePoints.values()) {
    points.forEach(kp => { if (ids.has(kp.id)) into.add(kp.name) })
  }
}

interface StatRow { name: string; questions: number; score: number; pct: number }
interface StatSection { name: string; rows: StatRow[]; totalScore: number }

const paperStats = computed<StatSection[]>(() => {
  if (!detail.value) return []
  const byNode = new Map<string, { questions: number; score: number }>()
  for (const q of detail.value.questions) {
    if (!q.kg_node_name) continue
    let row = byNode.get(q.kg_node_name)
    if (!row) {
      row = { questions: 0, score: 0 }
      byNode.set(q.kg_node_name, row)
    }
    row.questions += 1
    if (q.score != null) row.score += q.score
  }
  const maxScore = Math.max(...[...byNode.values()].map(r => r.score), 1)
  const toRow = ([name, r]: [string, { questions: number; score: number }]): StatRow => ({
    name, questions: r.questions, score: r.score, pct: Math.round((r.score / maxScore) * 100),
  })

  // 无章节树：单组平铺（降级不丢数据）
  const h = hierarchy.value
  if (!h) {
    const rows = [...byNode.entries()].map(toRow).sort((a, b) => b.score - a.score)
    return rows.length ? [{ name: '全部考点', rows, totalScore: rows.reduce((s, r) => s + r.score, 0) }] : []
  }

  // 按章分组（并集语义：共享知识点多章同现）；章按总分降序，章内知识点按分值降序
  const sections: StatSection[] = []
  const buildSection = (node: { id: string; name: string }) => {
    const names = new Set<string>()
    collectChapterKpNames(node.id, names)
    const rows = [...byNode.entries()].filter(([n]) => names.has(n)).map(toRow).sort((a, b) => b.score - a.score)
    if (!rows.length) return
    sections.push({ name: node.name, rows, totalScore: rows.reduce((s, r) => s + r.score, 0) })
  }
  for (const top of h.topLevelChapters) {
    const children = h.chapterChildren.get(top.id) || []
    if (children.length) children.forEach(buildSection)
    else buildSection(top)
  }
  // 未挂接兜底组
  const assigned = new Set<string>()
  sections.forEach(s => s.rows.forEach(r => assigned.add(r.name)))
  const orphanRows = [...byNode.entries()].filter(([n]) => !assigned.has(n)).map(toRow).sort((a, b) => b.score - a.score)
  if (orphanRows.length) {
    sections.push({ name: '未挂接知识点', rows: orphanRows, totalScore: orphanRows.reduce((s, r) => s + r.score, 0) })
  }
  return sections.sort((a, b) => b.totalScore - a.totalScore)
})

// ---- 确认落定 ----
const confirming = ref(false)
const unlinkedCount = computed(() => detail.value?.questions.filter(q => !q.kg_node_name).length ?? 0)

async function onConfirm() {
  if (!detail.value || confirming.value) return
  confirming.value = true
  try {
    const resp = await confirmPaper(detail.value.id)
    const chunkNote = (resp.chunks_ingested ?? 0) > 0
      ? `，${resp.chunks_ingested} 条切片进检索域（deep 可指定该卷作答）`
      : ''
    ElMessage.success(`试卷已确认落定${chunkNote}`)
    const paperId = detail.value.id
    await load()
    detail.value = await fetchPaperDetail(paperId)
    justConfirmed.value = true
  } catch (e: any) {
    ElMessage.error(extractError(e, '确认失败'))
  } finally {
    confirming.value = false
  }
}

// 确认落定后的下一步引导（看完统计手动跳转复习路径）
const justConfirmed = ref(false)

async function onDelete(p: PaperListItem) {
  try {
    await ElMessageBox.confirm(
      `确定删除试卷「${p.original_filename || p.id}」？解析结果与挂接确认将一并清除（已入库的题目不受影响）。`,
      '删除试卷',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await deleteExamPaper(p.id)
    ElMessage.success('试卷已删除')
    if (detail.value?.id === p.id) closeDetail()
    await load()
  } catch (e: any) {
    ElMessage.error(extractError(e, '删除失败'))
  }
}

// ---- 低置信度改挂（节点搜索）----
const searchTarget = ref<ExamQuestionItem | null>(null)
const searchKeyword = ref('')
const searchResults = ref<Array<{ id: string; name: string; type: string }>>([])
const searching = ref(false)
const relinking = ref(false)

function startRelink(q: ExamQuestionItem) {
  searchTarget.value = q
  // 预填搜索词：题干剥掉题号前缀后截前 12 字
  searchKeyword.value = q.content.replace(/^[\d（）()、.\s]+/, '').slice(0, 12)
  searchResults.value = []
}

async function doSearch() {
  if (!searchKeyword.value.trim() || !detail.value) return
  searching.value = true
  try {
    const resp = await searchNodes(searchKeyword.value.trim(), graphNameOf(detail.value.kg_graph_id))
    searchResults.value = resp.results ?? []
  } catch {
    searchResults.value = []
  } finally {
    searching.value = false
  }
}

async function pickNode(name: string) {
  if (!searchTarget.value || relinking.value) return
  relinking.value = true
  try {
    const updated = await relinkQuestion(searchTarget.value.id, name)
    ElMessage.success(`已改挂到「${name}」`)
    // 原地更新详情里的题目
    if (detail.value) {
      const idx = detail.value.questions.findIndex(q => q.id === updated.id)
      if (idx >= 0) detail.value.questions[idx] = { ...detail.value.questions[idx], ...updated }
    }
    searchTarget.value = null
    searchResults.value = []
  } catch (e: any) {
    ElMessage.error(extractError(e, '改挂失败'))
  } finally {
    relinking.value = false
  }
}

// ---- M3 卷题入库可练 ----
const ingesting = ref(false)

async function onIngest() {
  if (!detail.value || ingesting.value) return
  ingesting.value = true
  try {
    const resp = await ingestPaper(detail.value.id)
    const parts = [`入库 ${resp.ingested} 题可练`]
    if (resp.skipped_unlinked) parts.push(`${resp.skipped_unlinked} 题未挂接跳过`)
    if (resp.skipped_no_answer) parts.push(`${resp.skipped_no_answer} 题无答案跳过`)
    if (resp.skipped_source_review) parts.push(`${resp.skipped_source_review} 题需核对原卷，未自动入库`)
    if (resp.skipped_duplicated) parts.push(`${resp.skipped_duplicated} 题重复跳过`)
    if (resp.verify_flagged) parts.push(`答案自检 ${resp.verify_flagged} 题存疑`)
    if (resp.ingested > 0) {
      ElMessage.success(`已入库：${parts.join('，')}`)
    } else {
      ElMessage.info(`没有新入库题：${parts.join('，')}`)
    }
    const paperId = detail.value.id
    detail.value = await fetchPaperDetail(paperId)
  } catch (e: any) {
    ElMessage.error(extractError(e, '入库失败'))
  } finally {
    ingesting.value = false
  }
}

// ---- 答案校验闸（入库前人工复核，2026-10-13）----
// 生成参考答案 + L0/L1/L2 校验，只报告不拦截；答案写回 exam_questions，可人工修正后入库
const preview = ref<AnswerPreviewResponse | null>(null)
const previewing = ref(false)
const previewByQid = computed(() => new Map((preview.value?.items ?? []).map(i => [i.id, i])))

async function onPreviewAnswers() {
  if (!detail.value || previewing.value) return
  previewing.value = true
  try {
    preview.value = await previewPaperAnswers(detail.value.id)
    // 生成的答案已回写 exam_questions：刷新详情拿到 answer
    detail.value = await fetchPaperDetail(detail.value.id)
    const p = preview.value
    ElMessage.success(`已生成 ${p.generated} 题参考答案；校验 ${p.verified} 题，存疑 ${p.flagged} 题`)
  } catch (e: any) {
    ElMessage.error(extractError(e, '答案预览失败'))
  } finally {
    previewing.value = false
  }
}

function verifyClass(severity: string): string {
  if (severity === 'error') return 'aly-badge-red'
  if (severity === 'suspect') return 'aly-badge-orange'
  return 'aly-badge'
}
function verifyLabel(issue: { level: string; severity: string }): string {
  const kind = issue.severity === 'error' ? '错误' : issue.severity === 'suspect' ? '存疑' : '提示'
  return `${issue.level} ${kind}`
}

function confidenceLabel(q: ExamQuestionItem): string {
  if (!q.kg_node_name) return '未挂接'
  const kind: Record<string, string> = { exact: '精确', substring: '子串', semantic: '语义', context: '语境', manual: '人工' }
  const pct = q.confidence != null ? ` ${(q.confidence * 100).toFixed(0)}%` : ''
  return `${kind[q.match_type ?? ''] ?? '挂接'}${pct}`
}

function isLowConfidence(q: ExamQuestionItem): boolean {
  return !q.kg_node_name || (q.confidence != null && q.confidence < 0.7)
}

const TYPE_LABEL: Record<string, string> = {
  single_choice: '单选',
  multiple_choice: '多选',
  true_false: '判断',
  fill_blank: '填空',
  Q_A: '简答',
  unknown: '未知',
}

const router = useRouter()

// 对照原卷编辑；保存后清掉旧答案预览，避免展示已失效的校验结果。
const editTarget = ref<ExamQuestionItem | null>(null)
const editContent = ref('')
const editOptions = ref<string[]>([])
const editType = ref('Q_A')
const editReviewed = ref(false)
const savingSource = ref(false)
// 页码与扫描来源是系统定位信息，学生只编辑题干；保存时仍保留定位信息。
const sourceMetaLine = /^(?:【原卷页：[\d,， ]+】|【扫描原卷自动转录：数字、公式和图关系请对照原卷核验；转录不等于标准答案。】)$/
function editorBody(content: string) {
  return content.split('\n').filter(line => !sourceMetaLine.test(line.trim())).join('\n').trim()
}
function editSource(q: ExamQuestionItem) {
  clearOriginal()
  editTarget.value = q
  editContent.value = editorBody(q.content)
  editOptions.value = [...q.options]
  editType.value = q.question_type === 'unknown' ? 'Q_A' : q.question_type
  editReviewed.value = false
  void showOriginal(sourcePage(q.content), 'inline')
}
async function saveSource() {
  if (!editTarget.value || !detail.value || savingSource.value) return
  const target = editTarget.value
  const paperId = detail.value.id
  const token = localStorage.getItem('token')
  savingSource.value = true
  try {
    const content = editContent.value === editorBody(target.content) ? target.content : [
      editContent.value,
      ...target.content.split('\n').filter(line => sourceMetaLine.test(line.trim())),
    ].join('\n')
    const result = await saveQuestionSource(target.id, {
      content, options: editOptions.value, question_type: editType.value,
      expected_fingerprint: target.source_fingerprint, reviewed: editReviewed.value,
    })
    if (detail.value?.id !== paperId || localStorage.getItem('token') !== token) return
    const fresh = await fetchPaperDetail(paperId)
    if (detail.value?.id !== paperId || localStorage.getItem('token') !== token) return
    detail.value = fresh
    preview.value = null
    closeSourceEditor()
    ElMessage.success(result.changed ? '题面已保存，请重新确认知识点' : '核验状态已保存')
  } catch (e: any) {
    if (detail.value?.id === paperId && localStorage.getItem('token') === token) ElMessage.error(extractError(e, '题面保存失败'))
  } finally { savingSource.value = false }
}
</script>

<template>
  <div class="panel-body">
    <!-- 三态：加载 / 错误 / 清单 -->
    <div v-if="loading" class="aly-empty"><span>正在获取试卷清单…</span></div>
    <div v-else-if="errorText" class="error-box">
      <span>{{ errorText }}</span>
      <button class="aly-btn-ghost" @click="load">重试</button>
    </div>
    <div v-else-if="!papers.length" class="aly-empty empty-with-action">
      <span>还没有试卷——先传一份往年卷开始急救</span>
      <button class="aly-btn" @click="emit('goUpload')">去上传试卷 →</button>
    </div>

    <div v-else class="paper-list">
      <div
        v-for="p in papers"
        :key="p.id"
        class="paper-row"
        :class="{ active: detail?.id === p.id }"
        @click="openPaper(p)"
      >
        <span class="p-file mono">{{ p.original_filename }}</span>
        <span
          class="aly-badge"
          :class="{
            'aly-badge-green': p.status === 'completed',
            'aly-badge-orange': p.status === 'pending_confirm' || p.status === 'processing' || p.status === 'pending',
            'aly-badge-red': p.status === 'failed',
          }"
        >
          {{ STATUS_LABEL[p.status] ?? p.status }}
        </span>
        <span class="p-meta">
          <template v-if="p.status === 'completed'">{{ p.question_count }} 题 · 共 {{ p.total_score ?? '?' }} 分</template>
          <template v-else-if="p.error">{{ p.error }}</template>
          <template v-else>{{ formatUtcDate(p.created_at) }}</template>
        </span>
        <button class="p-del" title="删除试卷" @click.stop="onDelete(p)">✕</button>
      </div>
    </div>

    <!-- 单卷详情：确认流 / 统计 -->
    <section v-if="detailLoading" class="aly-empty"><span>正在打开试卷…</span></section>
    <section v-else-if="detail" class="detail">
      <header class="detail-head">
        <h3 class="d-title mono">{{ detail.original_filename }}</h3>
        <span
          class="aly-badge"
          :class="{ 'aly-badge-orange': detail.status === 'pending_confirm', 'aly-badge-green': detail.status === 'completed' }"
        >
          {{ STATUS_LABEL[detail.status] ?? detail.status }}
        </span>
        <button class="aly-btn-ghost d-close" @click="closeDetail">收起</button>
        <button class="aly-btn-ghost" :disabled="originalLoading" @click="showOriginal()">{{ originalLoading ? '读取中…' : '对照原卷' }}</button>
      </header>

      <el-dialog :model-value="originalMode === 'dialog' && !!originalUrl" title="原卷对照" width="85%" @close="originalMode === 'dialog' && clearOriginal()">
        <iframe v-if="originalUrl && originalKind === 'pdf'" :src="`${originalUrl}#page=${originalPage}`" title="原始试卷" style="width:100%;height:70vh;border:0" />
        <pre v-else class="source-text">{{ originalText }}</pre>
      </el-dialog>

      <p v-if="detail.status === 'pending_confirm'" class="confirm-hint">
        {{ unlinkedCount > 0
          ? `${unlinkedCount} 道题未挂接知识点——低置信度挂接不进复习路径，请逐题搜索改挂或留空（不计入统计）`
          : '全部题目已挂接，核对无误后确认落定' }}
      </p>

      <!-- 单卷统计（有挂接才展示；章 → 知识点两级） -->
      <div v-if="paperStats.length" class="stats-block">
        <div class="aly-section-title">单卷考点分布（章 → 知识点 × 分值 × 题数）</div>
        <div v-for="section in paperStats" :key="section.name" class="stat-section">
          <div class="stat-section-head">
            <span class="ss-name mono">{{ section.name }}</span>
            <span class="ss-total mono">{{ section.totalScore }} 分</span>
          </div>
          <div v-for="row in section.rows" :key="row.name" class="stat-row">
            <span class="s-name mono">{{ row.name }}</span>
            <div class="s-track"><div class="s-fill" :style="{ width: row.pct + '%' }" /></div>
            <span class="s-num">{{ row.score }} 分 / {{ row.questions }} 题</span>
          </div>
        </div>
      </div>

      <!-- 题目表 -->
      <div class="q-table">
        <div v-for="q in detail.questions" :key="q.id" class="q-row" :class="{ low: isLowConfidence(q) }">
          <div class="q-main">
            <span class="q-no mono">{{ q.question_no }}</span>
            <span class="q-type">{{ TYPE_LABEL[q.question_type] ?? q.question_type }}</span>
            <span v-if="q.score != null" class="q-score">{{ q.score }} 分</span>
            <span class="q-content" :title="q.content">{{ q.content }}</span>
          </div>
          <div class="q-link">
            <template v-if="q.kg_node_name">
              <span class="aly-badge" :class="isLowConfidence(q) ? 'aly-badge-orange' : 'aly-badge-green'">
                {{ q.kg_node_name }} · {{ confidenceLabel(q) }}
              </span>
            </template>
            <template v-else>
              <span class="aly-badge aly-badge-red">未挂接</span>
            </template>
            <!-- 选项质量 lint（卷题清理立项 M2）：标黄提醒，人工核对后放行 -->
            <span
              v-for="w in q.lint_warnings ?? []"
              :key="w"
              class="aly-badge aly-badge-orange"
              :title="w"
            >⚠ {{ w }}</span>
            <span v-if="q.source_reviewed" class="aly-badge aly-badge-green">原卷已人工核验</span>
            <button class="aly-btn-ghost" :disabled="detail.ingested_count > 0 || previewing || ingesting" @click="editSource(q)">校对题面</button>
            <button v-if="!detail.ingested_count" class="aly-btn-ghost q-relink" @click="startRelink(q)">改挂</button>
          </div>
          <details class="q-review">
            <summary>展开题干与选项</summary>
            <p>{{ q.content }}</p>
            <button v-if="sourcePage(q.content)" class="aly-btn-ghost" :disabled="originalLoading" @click="showOriginal(sourcePage(q.content))">查看原卷第{{ sourcePage(q.content) }}页</button>
            <p v-for="(option, index) in q.options ?? []" :key="index">{{ option }}</p>
          </details>
        </div>
      </div>

      <div v-if="detail.status === 'pending_confirm'" class="confirm-row">
        <button class="aly-btn" :disabled="confirming" @click="onConfirm">
          {{ confirming ? '落定中…' : `确认落定（${detail.questions.length} 题 · 共 ${detail.questions.reduce((s, q) => s + (q.score ?? 0), 0)} 分）` }}
        </button>
        <span class="confirm-note">确认后进入多卷聚合；未挂接题不计入复习路径</span>
      </div>

      <!-- 确认落定后的下一步引导 -->
      <div v-if="detail.status === 'completed' && justConfirmed" class="next-step-row">
        <span class="next-step-text">✓ 已落定进入多卷聚合——去「复习路径」看它排出的优先级</span>
        <button class="aly-btn" @click="emit('goPath')">去复习路径 →</button>
        <button class="aly-btn-ghost" @click="justConfirmed = false">稍后</button>
      </div>

      <!-- 系统参考答案校验单独折叠展示，学生校对题面时不显示答案编辑。 -->
      <details v-if="detail.status === 'completed'" class="answer-check">
        <summary>系统参考答案校验（入库前）</summary>
        <div class="preview-row">
        <button class="aly-btn-ghost" :disabled="previewing" @click="onPreviewAnswers">
          {{ previewing ? '生成/校验中…（约 1 分钟）' : '生成参考答案并校验' }}
        </button>
        <span v-if="preview" class="ingest-note">
          已生成 {{ preview.generated }} 题答案 · 校验 {{ preview.verified }} 题 · 存疑 {{ preview.flagged }} 题<template v-if="!preview.llm_ok">（大模型不可用，仅结构/复算校验）</template>
        </span>
        <span v-else class="ingest-note">由系统生成并校验参考答案，结果仅供核查</span>
        </div>
        <div v-for="q in detail.questions.filter(item => previewByQid.has(item.id))" :key="q.id" class="answer-check-row">
          <span>{{ q.question_no }} · {{ q.answer || '尚未生成' }}</span>
          <span v-for="iss in previewByQid.get(q.id)?.issues ?? []" :key="iss.message" class="aly-badge" :class="verifyClass(iss.severity)" :title="iss.message">{{ verifyLabel(iss) }} · {{ iss.message }}</span>
        </div>
      </details>

      <!-- M3：卷题入库可练 -->
      <div v-if="detail.status === 'completed'" class="ingest-row">
        <template v-if="detail.ingested_count > 0">
          <span class="aly-badge aly-badge-green">已入库 {{ detail.ingested_count }} 题</span>
          <span class="ingest-note">卷题已在题库可练，判分计入掌握度；删除试卷不影响已入库题目</span>
          <button class="aly-btn-ghost" @click="router.push('/student/practice')">去练习 →</button>
        </template>
        <template v-else>
          <button class="aly-btn" :disabled="ingesting" @click="onIngest">
            {{ ingesting ? '生成参考答案并入库中…（约 1 分钟）' : '入库可练（生成答案 → 进题库）' }}
          </button>
          <span class="ingest-note">已挂接题目写入题库，无答案的题由 LLM 生成参考答案——客观题自动判分、简答 AI 评分、做题计入掌握度</span>
        </template>
      </div>
    </section>

    <el-dialog :model-value="!!editTarget" title="对照原题校对识别结果" width="94%" top="3vh" :close-on-click-modal="false" @close="closeSourceEditor">
      <template v-if="editTarget">
        <div class="source-compare">
        <section class="source-original" aria-label="原卷原题">
          <div class="source-toolbar"><strong>原卷原题</strong><label v-if="originalKind === 'pdf'">第 <input v-model.number="originalPage" type="number" min="1" aria-label="原卷页码" /> 页</label></div>
          <p v-if="originalLoading" class="aly-empty">正在读取原卷…</p>
          <div v-else-if="originalError" class="error-box"><span>原卷读取失败，请重试或重新上传。</span><button class="aly-btn-ghost" @click="showOriginal(originalPage, 'inline')">重试</button></div>
          <iframe v-else-if="originalUrl && originalKind === 'pdf'" :key="originalPage" :src="`${originalUrl}#page=${Math.max(1, originalPage || 1)}`" title="原卷原题" class="source-pdf" />
          <pre v-else-if="originalUrl" class="source-text">{{ originalText }}</pre>
        </section>
        <section class="source-editor" aria-label="识别结果">
        <h3>识别结果 · {{ editTarget.question_no }}</h3>
        <p>请对照左侧原题，只修正题干和选项中的识别错误。</p>
        <div class="source-editor-fields">
        <label>题型 <select v-model="editType"><option v-for="(label, type) in TYPE_LABEL" :key="type" :value="type" :disabled="type === 'unknown'">{{ label }}</option></select></label>
        <textarea v-model="editContent" class="source-input" rows="12" aria-label="完整题干" />
        <div v-for="(_, index) in editOptions" :key="index">
          <textarea v-model="editOptions[index]" class="source-input" rows="2" :aria-label="`选项${index + 1}`" />
          <button class="aly-btn-ghost" @click="editOptions.splice(index, 1)">删除选项</button>
        </div>
        <button class="aly-btn-ghost" @click="editOptions.push('')">增加选项</button>
        </div>
        <div class="source-editor-actions">
        <p><label><input v-model="editReviewed" type="checkbox" :disabled="originalLoading || !originalUrl" />已对照原题，确认题干、代码、公式及选项完整准确。</label></p>
        <p>原图关系或公式仍有待核对内容时，可以先保存，核验完成后再入库。</p>
        <button class="aly-btn" :disabled="savingSource" @click="saveSource">{{ savingSource ? '保存中…' : '保存校对结果' }}</button>
        </div>
        </section>
        </div>
      </template>
    </el-dialog>

    <!-- 改挂弹层 -->
    <div v-if="searchTarget" class="relink-mask" @click.self="searchTarget = null">
      <div class="relink-card">
        <div class="aly-section-title">改挂知识点 —— {{ searchTarget.question_no }}</div>
        <p class="relink-q">{{ searchTarget.content }}</p>
        <div class="search-row">
          <input
            v-model="searchKeyword"
            class="search-input"
            placeholder="输入知识点关键词，从基准图搜索"
            @keyup.enter="doSearch"
          />
          <button class="aly-btn" :disabled="searching || !searchKeyword.trim()" @click="doSearch">
            {{ searching ? '搜索中…' : '搜索' }}
          </button>
        </div>
        <div class="search-results">
          <div v-for="r in searchResults" :key="r.id" class="sr-row" @click="pickNode(r.name)">
            <span class="mono">{{ r.name }}</span>
            <span class="sr-type">{{ r.type }}</span>
          </div>
          <div v-if="!searchResults.length && !searching" class="aly-empty"><span>输入关键词搜索基准图节点</span></div>
        </div>
        <div class="relink-actions">
          <button class="aly-btn-ghost" @click="searchTarget = null">取消</button>
        </div>
      </div>
    </div>

  </div>
</template>

<style scoped lang="scss">
.source-compare { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 20px; }
.source-original, .source-editor { min-width: 0; height: 74vh; overflow: auto; }
.source-original { display: flex; flex-direction: column; border: 1px solid var(--bg-divider); border-radius: var(--radius-md); }
.source-toolbar { display: flex; align-items: center; justify-content: space-between; padding: 10px 12px; gap: 10px; }
.source-toolbar input { width: 60px; }
.source-pdf { width: 100%; flex: 1; min-height: 400px; border: 0; background: white; }
.source-text { white-space: pre-wrap; overflow-wrap: anywhere; padding: 12px; margin: 0; }
.source-editor p { color: var(--text-secondary); font-size: 13px; }
.source-editor { display: flex; flex-direction: column; overflow: hidden; }
.source-editor h3 { margin: 0; font-size: 15px; }
.source-editor-fields { flex: 1; min-height: 0; overflow: auto; }
.source-editor-actions { border-top: 1px solid var(--bg-divider); padding-top: 8px; }
.answer-check-row { display: flex; gap: 10px; flex-wrap: wrap; padding: 8px 0; white-space: pre-wrap; }
@media (max-width: 900px) { .source-compare { grid-template-columns: 1fr; } .source-original { height: 50vh; } .source-editor { height: auto; max-height: 65vh; } }
.panel-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.error-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid var(--orange);
  border-radius: var(--radius-md);
  padding: 14px 18px;
  color: var(--text-secondary);
  font-size: 13px;
}

.paper-list {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  overflow: hidden;
}

.paper-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 18px;
  border-bottom: 1px solid var(--bg-divider);
  cursor: pointer;
  font-size: 13px;
  transition: background 0.15s ease;

  &:hover,
  &.active {
    background: var(--accent-soft);
  }

  .p-file {
    flex: 1;
    color: var(--text-primary);
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .p-meta {
    color: var(--text-tertiary);
    font-size: 12px;
    max-width: 260px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .p-del {
    border: none;
    background: transparent;
    color: var(--text-tertiary);
    cursor: pointer;
    font-size: 13px;
    padding: 2px 6px;

    &:hover {
      color: var(--red);
    }
  }
}

.detail {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.detail-head {
  display: flex;
  align-items: center;
  gap: 10px;

  .d-title {
    font-size: 14px;
    color: var(--text-primary);
  }

  .d-close {
    margin-left: auto;
  }
}

.confirm-hint {
  font-size: 12px;
  color: var(--orange);
}

.stats-block {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.stat-section {
  display: flex;
  flex-direction: column;
  gap: 6px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 10px 14px;
}

.stat-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 4px;
  border-bottom: 1px dashed var(--bg-divider);

  .ss-name {
    font-size: 13px;
    font-weight: 700;
    color: var(--color-primary);
  }

  .ss-total {
    font-size: 11px;
    color: var(--text-tertiary);
  }
}

.stat-row {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 12px;

  .s-name {
    width: 140px;
    color: var(--text-secondary);
    text-align: right;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    flex-shrink: 0;
  }

  .s-track {
    flex: 1;
    height: 10px;
    border-radius: 999px;
    background: var(--bg-secondary);
    overflow: hidden;
  }

  .s-fill {
    height: 100%;
    border-radius: 999px;
    background: var(--color-primary);
    transition: width 0.3s ease;
  }

  .s-num {
    width: 110px;
    color: var(--text-tertiary);
    flex-shrink: 0;
  }
}

.q-table {
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  overflow: hidden;
  max-height: 460px;
  overflow-y: auto;
}

.q-row {
  padding: 10px 16px;
  border-bottom: 1px solid var(--bg-divider);
  display: flex;
  flex-direction: column;
  gap: 6px;

  .q-review {
    color: var(--text-secondary);
    font-size: 12px;
    line-height: 1.7;
    summary { cursor: pointer; }
    p { white-space: pre-wrap; overflow-wrap: anywhere; }
  }

  &.low {
    background: color-mix(in srgb, var(--orange) 6%, transparent);
  }

  .q-main {
    display: flex;
    align-items: baseline;
    gap: 10px;
    font-size: 12px;
  }

  .q-no {
    color: var(--color-primary);
    font-weight: 700;
    flex-shrink: 0;
    min-width: 32px;
  }

  .q-type {
    color: var(--text-tertiary);
    flex-shrink: 0;
  }

  .q-score {
    color: var(--text-secondary);
    flex-shrink: 0;
  }

  .q-content {
    flex: 1;
    color: var(--text-secondary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .q-link {
    display: flex;
    align-items: center;
    gap: 10px;
    padding-left: 42px;

    .q-relink {
      font-size: 11px;
      padding: 2px 10px;
    }
  }
}

.confirm-row {
  display: flex;
  align-items: center;
  gap: 14px;

  .confirm-note {
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

.ingest-row {
  display: flex;
  align-items: center;
  gap: 12px;
  border-top: 1px dashed var(--bg-divider);
  padding-top: 12px;

  .ingest-note {
    flex: 1;
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

/* 系统参考答案校验与题面编辑各自展示。 */
.preview-row {
  display: flex;
  align-items: center;
  gap: 12px;
  border-top: 1px dashed var(--bg-divider);
  padding-top: 12px;

  .ingest-note {
    flex: 1;
    font-size: 12px;
    color: var(--text-tertiary);
  }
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

.empty-with-action {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}

.next-step-row {
  display: flex;
  align-items: center;
  gap: 12px;
  border: 1px solid color-mix(in srgb, var(--green) 40%, transparent);
  background: color-mix(in srgb, var(--green) 8%, transparent);
  border-radius: var(--radius-md);
  padding: 10px 16px;

  .next-step-text {
    flex: 1;
    font-size: 12px;
    color: var(--green);
  }
}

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
