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
  updateQuestionAnswer,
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
  originalLoading.value = false
}
onBeforeUnmount(clearOriginal)
onDeactivated(clearOriginal)
async function showOriginal(page = 1) {
  if (!detail.value || originalLoading.value) return
  const id = detail.value.id
  const token = localStorage.getItem('token')
  const seq = ++originalSeq
  originalLoading.value = true
  try {
    const blob = await fetchPaperSource(id)
    if (seq !== originalSeq || detail.value?.id !== id || localStorage.getItem('token') !== token) return
    if (originalUrl.value) URL.revokeObjectURL(originalUrl.value)
    originalUrl.value = URL.createObjectURL(blob)
    originalPage.value = page
  } catch (e: any) {
    if (seq === originalSeq && detail.value?.id === id && localStorage.getItem('token') === token) {
      ElMessage.error(extractError(e, '原卷读取失败，请重新上传'))
    }
  } finally {
    if (seq === originalSeq) originalLoading.value = false
  }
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

// 人工改参考答案
const answerTarget = ref<ExamQuestionItem | null>(null)
const answerDraft = ref('')
const savingAnswer = ref(false)

function startEditAnswer(q: ExamQuestionItem) {
  answerTarget.value = q
  answerDraft.value = q.answer ?? ''
}

async function saveAnswer() {
  if (!answerTarget.value || savingAnswer.value) return
  savingAnswer.value = true
  try {
    const updated = await updateQuestionAnswer(answerTarget.value.id, answerDraft.value)
    if (detail.value) {
      const idx = detail.value.questions.findIndex(q => q.id === updated.id)
      if (idx >= 0) detail.value.questions[idx] = { ...detail.value.questions[idx], answer: updated.answer }
    }
    ElMessage.success('参考答案已更新')
    answerTarget.value = null
  } catch (e: any) {
    ElMessage.error(extractError(e, '保存失败'))
  } finally {
    savingAnswer.value = false
  }
}

function confidenceLabel(q: ExamQuestionItem): string {
  if (!q.kg_node_name) return '未挂接'
  const kind: Record<string, string> = { exact: '精确', substring: '子串', semantic: '语义', manual: '人工' }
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
function editSource(q: ExamQuestionItem) {
  editTarget.value = q
  editContent.value = q.content
  editOptions.value = [...q.options]
  editType.value = q.question_type === 'unknown' ? 'Q_A' : q.question_type
  editReviewed.value = false
}
async function saveSource() {
  if (!editTarget.value || !detail.value || savingSource.value) return
  const target = editTarget.value
  const paperId = detail.value.id
  const token = localStorage.getItem('token')
  savingSource.value = true
  try {
    const result = await saveQuestionSource(target.id, {
      content: editContent.value, options: editOptions.value, question_type: editType.value,
      expected_fingerprint: target.source_fingerprint, reviewed: editReviewed.value,
    })
    if (detail.value?.id !== paperId || localStorage.getItem('token') !== token) return
    const fresh = await fetchPaperDetail(paperId)
    if (detail.value?.id !== paperId || localStorage.getItem('token') !== token) return
    detail.value = fresh
    preview.value = null
    editTarget.value = null
    ElMessage.success(result.changed ? '题面已保存，请重新挂接知识点并校验答案' : '核验状态已保存')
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

      <el-dialog :model-value="!!originalUrl" title="原卷对照" width="85%" @close="clearOriginal">
        <iframe v-if="originalUrl" :src="`${originalUrl}#page=${originalPage}`" title="原始试卷" style="width:100%;height:70vh;border:0" />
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
            <!-- 答案校验闸（入库前复核）：参考答案 + 校验问题（L0/L1/L2），可人工改答案 -->
            <span class="q-answer" :title="q.answer ?? '（待生成）'">
              答案：{{ q.answer || '（待生成）' }}
            </span>
            <span v-if="q.source_reviewed" class="aly-badge aly-badge-green">原卷已人工核验</span>
            <button class="aly-btn-ghost" :disabled="detail.ingested_count > 0" @click="editSource(q)">校对题面</button>
            <span
              v-for="iss in previewByQid.get(q.id)?.issues ?? []"
              :key="iss.message"
              class="aly-badge"
              :class="verifyClass(iss.severity)"
              :title="iss.message"
            >{{ verifyLabel(iss) }}</span>
            <button class="aly-btn-ghost q-relink" @click="startEditAnswer(q)">改答案</button>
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

      <!-- 答案校验闸：入库前生成参考答案并校验（只报告不拦截，可人工改答案） -->
      <div v-if="detail.status === 'completed'" class="preview-row">
        <button class="aly-btn-ghost" :disabled="previewing" @click="onPreviewAnswers">
          {{ previewing ? '生成/校验中…（约 1 分钟）' : '生成参考答案并校验' }}
        </button>
        <span v-if="preview" class="ingest-note">
          已生成 {{ preview.generated }} 题答案 · 校验 {{ preview.verified }} 题 · 存疑 {{ preview.flagged }} 题<template v-if="!preview.llm_ok">（大模型不可用，仅结构/复算校验）</template>
        </span>
        <span v-else class="ingest-note">先预览参考答案与校验结果、按需修正，再入库；不预览直接入库会即时生成、看不到答案</span>
      </div>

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

    <el-dialog :model-value="!!editTarget" title="对照原卷校对题面" width="75%" :close-on-click-modal="false" @close="editTarget = null">
      <template v-if="editTarget">
        <button class="aly-btn-ghost" @click="showOriginal(sourcePage(editTarget.content))">打开原卷对照</button>
        <p>更改题面会清除本题旧答案和挂接，请保存后重新选择知识点。已入库的卷不能在此改题。</p>
        <label>题型 <select v-model="editType"><option v-for="(label, type) in TYPE_LABEL" :key="type" :value="type" :disabled="type === 'unknown'">{{ label }}</option></select></label>
        <textarea v-model="editContent" class="answer-input" rows="12" aria-label="完整题干" />
        <div v-for="(_, index) in editOptions" :key="index">
          <textarea v-model="editOptions[index]" class="answer-input" rows="2" :aria-label="`选项${index + 1}`" />
          <button class="aly-btn-ghost" @click="editOptions.splice(index, 1)">删除选项</button>
        </div>
        <button class="aly-btn-ghost" @click="editOptions.push('')">增加选项</button>
        <p><label><input v-model="editReviewed" type="checkbox" />我已逐项对照原卷，核对题干、代码、公式及全部选项；图题已补全解题条件。</label></p>
        <p>标记待核对或缺失图关系的题，须先补齐内容并移除占位说明，才能确认核验完成。</p>
        <button class="aly-btn" :disabled="savingSource" @click="saveSource">{{ savingSource ? '保存中…' : '保存题面与核验状态' }}</button>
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

    <!-- 改答案弹层（答案校验闸：入库前人工复核参考答案） -->
    <div v-if="answerTarget" class="relink-mask" @click.self="answerTarget = null">
      <div class="relink-card">
        <div class="aly-section-title">修改参考答案 —— {{ answerTarget.question_no }}</div>
        <p class="relink-q">{{ answerTarget.content }}</p>
        <textarea
          v-model="answerDraft"
          class="answer-input"
          rows="4"
          placeholder="判断题填 true/false；填空英文逗号分空；选择只写字母；简答写要点"
        />
        <div class="relink-actions">
          <button class="aly-btn" :disabled="savingAnswer" @click="saveAnswer">{{ savingAnswer ? '保存中…' : '保存' }}</button>
          <button class="aly-btn-ghost" @click="answerTarget = null">取消</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped lang="scss">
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

/* 答案校验闸：入库前生成/校验行 + 题目行内参考答案 + 改答案输入框 */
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

.q-answer {
  font-size: 12px;
  color: var(--text-secondary);
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.answer-input {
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
