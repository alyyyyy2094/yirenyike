<script setup lang="ts">
import { STUDENT_PRACTICE } from '@/router/paths'
/** 单卷详情：挂接确认、单卷统计、题面校对、答案校验与入库。 */
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  confirmPaper,
  fetchPaperDetail,
  ingestPaper,
  previewPaperAnswers,
  type AnswerPreviewResponse,
  type ExamQuestionItem,
  type PaperDetail,
} from '@/api/exam'
import { fetchGraphData, type KgGraphInfo } from '@/api/knowledge'
import { parseHierarchy, type HierarchyResult } from '@/utils/kgHierarchy'
import { questionTypeLabel } from '@/constants/questionTypes'
import {
  buildPaperStats, confidenceLabel, extractError, isLowConfidence, sourcePage,
  STATUS_LABEL, verifyClass, verifyLabel,
} from './paperModel'
import PaperOriginalViewer from './PaperOriginalViewer.vue'
import PaperRelinkDialog from './PaperRelinkDialog.vue'
import PaperSourceEditor from './PaperSourceEditor.vue'

const props = defineProps<{
  paperId: number | null
  refreshKey: number
  graphs: KgGraphInfo[]
}>()

const emit = defineEmits<{
  close: []
  changed: []
  'go-path': []
}>()

const router = useRouter()
const loading = ref(false)
const detail = ref<PaperDetail | null>(null)
const hierarchy = ref<HierarchyResult | null>(null)
const hierarchyGraphId = ref<number | null>(null)
let detailVersion = 0

const confirming = ref(false)
const ingesting = ref(false)
const previewing = ref(false)
const preview = ref<AnswerPreviewResponse | null>(null)
const justConfirmed = ref(false)

const originalOpen = ref(false)
const originalPage = ref(1)
const editorOpen = ref(false)
const editorQuestion = ref<ExamQuestionItem | null>(null)
const relinkOpen = ref(false)
const relinkTarget = ref<ExamQuestionItem | null>(null)

const paperStats = computed(() =>
  detail.value ? buildPaperStats(detail.value.questions, hierarchy.value) : [])
const unlinkedCount = computed(() =>
  detail.value?.questions.filter(question => !question.kg_node_name).length ?? 0)
const confirmScore = computed(() =>
  detail.value?.questions.reduce((sum, question) => sum + (question.score ?? 0), 0) ?? 0)
const previewByQid = computed(() =>
  new Map((preview.value?.items ?? []).map(item => [item.id, item])))

function graphNameOf(kgGraphId: number): string | undefined {
  return props.graphs.find(graph => graph.id === kgGraphId)?.graph_name
}

async function ensureHierarchy(kgGraphId: number) {
  if (hierarchyGraphId.value === kgGraphId) return
  hierarchy.value = null
  hierarchyGraphId.value = kgGraphId
  const graph = props.graphs.find(item => item.id === kgGraphId)
  if (!graph) return
  try {
    const data = await fetchGraphData(graph.graph_name)
    if (hierarchyGraphId.value === kgGraphId) hierarchy.value = parseHierarchy(data)
  } catch {
    hierarchy.value = null
  }
}

async function loadDetail() {
  if (!props.paperId) {
    detail.value = null
    return
  }
  const version = ++detailVersion
  const paperId = props.paperId
  loading.value = true
  detail.value = null
  hierarchy.value = null
  hierarchyGraphId.value = null
  preview.value = null
  justConfirmed.value = false
  editorOpen.value = false
  relinkOpen.value = false
  try {
    const loaded = await fetchPaperDetail(paperId)
    if (version !== detailVersion || props.paperId !== paperId) return
    detail.value = loaded
    if (loaded.kg_graph_id) await ensureHierarchy(loaded.kg_graph_id)
  } catch (error: any) {
    if (version === detailVersion) ElMessage.error(extractError(error, '试卷详情获取失败'))
  } finally {
    if (version === detailVersion) loading.value = false
  }
}

watch(
  () => [props.paperId, props.refreshKey] as const,
  () => { void loadDetail() },
  { immediate: true },
)

function close() {
  emit('close')
}

function openOriginal(page = 1) {
  originalPage.value = page || 1
  originalOpen.value = true
}

function startRelink(question: ExamQuestionItem) {
  relinkTarget.value = question
  relinkOpen.value = true
}

function onPicked(updated: ExamQuestionItem) {
  if (detail.value) {
    const index = detail.value.questions.findIndex(question => question.id === updated.id)
    if (index >= 0) detail.value.questions[index] = { ...detail.value.questions[index], ...updated }
  }
  relinkOpen.value = false
  relinkTarget.value = null
}

function editSource(question: ExamQuestionItem) {
  editorQuestion.value = question
  editorOpen.value = true
}

async function onSourceSaved() {
  editorOpen.value = false
  preview.value = null
  await loadDetail()
}

async function onConfirm() {
  if (!detail.value || confirming.value) return
  confirming.value = true
  try {
    const response = await confirmPaper(detail.value.id)
    const chunkNote = (response.chunks_ingested ?? 0) > 0
      ? `，${response.chunks_ingested} 条切片进检索域（deep 可指定该卷作答）`
      : ''
    ElMessage.success(`试卷已确认落定${chunkNote}`)
    emit('changed')
    const paperId = detail.value.id
    detail.value = await fetchPaperDetail(paperId)
    justConfirmed.value = true
  } catch (error: any) {
    ElMessage.error(extractError(error, '确认失败'))
  } finally {
    confirming.value = false
  }
}

async function onIngest() {
  if (!detail.value || ingesting.value) return
  ingesting.value = true
  try {
    const response = await ingestPaper(detail.value.id)
    const parts = [`入库 ${response.ingested} 题可练`]
    if (response.skipped_unlinked) parts.push(`${response.skipped_unlinked} 题未挂接跳过`)
    if (response.skipped_no_answer) parts.push(`${response.skipped_no_answer} 题无答案跳过`)
    if (response.skipped_source_review) parts.push(`${response.skipped_source_review} 题需核对原卷，未自动入库`)
    if (response.skipped_duplicated) parts.push(`${response.skipped_duplicated} 题重复跳过`)
    if (response.verify_flagged) parts.push(`答案自检 ${response.verify_flagged} 题存疑`)
    if (response.ingested > 0) ElMessage.success(`已入库：${parts.join('，')}`)
    else ElMessage.info(`没有新入库题：${parts.join('，')}`)
    const paperId = detail.value.id
    detail.value = await fetchPaperDetail(paperId)
  } catch (error: any) {
    ElMessage.error(extractError(error, '入库失败'))
  } finally {
    ingesting.value = false
  }
}

async function onPreviewAnswers() {
  if (!detail.value || previewing.value) return
  previewing.value = true
  try {
    preview.value = await previewPaperAnswers(detail.value.id)
    detail.value = await fetchPaperDetail(detail.value.id)
    const response = preview.value
    ElMessage.success(`已生成 ${response.generated} 题参考答案；校验 ${response.verified} 题，存疑 ${response.flagged} 题`)
  } catch (error: any) {
    ElMessage.error(extractError(error, '答案预览失败'))
  } finally {
    previewing.value = false
  }
}
</script>

<template>
  <section class="detail">
    <div v-if="loading" class="aly-empty"><span>正在打开试卷…</span></div>
    <template v-else-if="detail">
      <header class="detail-head">
        <h3 class="d-title mono">{{ detail.original_filename }}</h3>
        <span
          class="aly-badge"
          :class="{ 'aly-badge-orange': detail.status === 'pending_confirm', 'aly-badge-green': detail.status === 'completed' }"
        >
          {{ STATUS_LABEL[detail.status] ?? detail.status }}
        </span>
        <button class="aly-btn-ghost d-close" @click="close">收起</button>
        <button class="aly-btn-ghost" @click="openOriginal()">对照原卷</button>
      </header>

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
        <div v-for="question in detail.questions" :key="question.id" class="q-row" :class="{ low: isLowConfidence(question) }">
          <div class="q-main">
            <span class="q-no mono">{{ question.question_no }}</span>
            <span class="q-type">{{ questionTypeLabel(question.question_type) }}</span>
            <span v-if="question.score != null" class="q-score">{{ question.score }} 分</span>
            <span class="q-content" :title="question.content">{{ question.content }}</span>
          </div>
          <div class="q-link">
            <template v-if="question.kg_node_name">
              <span class="aly-badge" :class="isLowConfidence(question) ? 'aly-badge-orange' : 'aly-badge-green'">
                {{ question.kg_node_name }} · {{ confidenceLabel(question) }}
              </span>
            </template>
            <template v-else>
              <span class="aly-badge aly-badge-red">未挂接</span>
            </template>
            <!-- 选项质量 lint（卷题清理立项 M2）：标黄提醒，人工核对后放行 -->
            <span
              v-for="warning in question.lint_warnings ?? []"
              :key="warning"
              class="aly-badge aly-badge-orange"
              :title="warning"
            >⚠ {{ warning }}</span>
            <span v-if="question.source_reviewed" class="aly-badge aly-badge-green">原卷已人工核验</span>
            <button class="aly-btn-ghost" :disabled="detail.ingested_count > 0 || previewing || ingesting" @click="editSource(question)">校对题面</button>
            <button v-if="!detail.ingested_count" class="aly-btn-ghost q-relink" @click="startRelink(question)">改挂</button>
          </div>
          <details class="q-review">
            <summary>展开题干与选项</summary>
            <p>{{ question.content }}</p>
            <button v-if="sourcePage(question.content)" class="aly-btn-ghost" @click="openOriginal(sourcePage(question.content))">查看原卷第{{ sourcePage(question.content) }}页</button>
            <p v-for="(option, index) in question.options ?? []" :key="index">{{ option }}</p>
          </details>
        </div>
      </div>

      <div v-if="detail.status === 'pending_confirm'" class="confirm-row">
        <button class="aly-btn" :disabled="confirming" @click="onConfirm">
          {{ confirming ? '落定中…' : `确认落定（${detail.questions.length} 题 · 共 ${confirmScore} 分）` }}
        </button>
        <span class="confirm-note">确认后进入多卷聚合；未挂接题不计入复习路径</span>
      </div>

      <!-- 确认落定后的下一步引导 -->
      <div v-if="detail.status === 'completed' && justConfirmed" class="next-step-row">
        <span class="next-step-text">✓ 已落定进入多卷聚合——去「复习路径」看它排出的优先级</span>
        <button class="aly-btn" @click="emit('go-path')">去复习路径 →</button>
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
        <div v-for="question in detail.questions.filter(item => previewByQid.has(item.id))" :key="question.id" class="answer-check-row">
          <span>{{ question.question_no }} · {{ question.answer || '尚未生成' }}</span>
          <span v-for="issue in previewByQid.get(question.id)?.issues ?? []" :key="issue.message" class="aly-badge" :class="verifyClass(issue.severity)" :title="issue.message">{{ verifyLabel(issue) }} · {{ issue.message }}</span>
        </div>
      </details>

      <!-- M3：卷题入库可练 -->
      <div v-if="detail.status === 'completed'" class="ingest-row">
        <template v-if="detail.ingested_count > 0">
          <span class="aly-badge aly-badge-green">已入库 {{ detail.ingested_count }} 题</span>
          <span class="ingest-note">卷题已在题库可练，判分计入掌握度；删除试卷不影响已入库题目</span>
          <button class="aly-btn-ghost" @click="router.push(STUDENT_PRACTICE)">去练习 →</button>
        </template>
        <template v-else>
          <button class="aly-btn" :disabled="ingesting" @click="onIngest">
            {{ ingesting ? '生成参考答案并入库中…（约 1 分钟）' : '入库可练（生成答案 → 进题库）' }}
          </button>
          <span class="ingest-note">已挂接题目写入题库，无答案的题由 LLM 生成参考答案——客观题自动判分、简答 AI 评分、做题计入掌握度</span>
        </template>
      </div>
    </template>

    <PaperOriginalViewer
      :paper-id="detail?.id ?? null"
      :filename="detail?.original_filename ?? ''"
      :open="originalOpen"
      :initial-page="originalPage"
      @close="originalOpen = false"
    />
    <PaperSourceEditor
      :open="editorOpen"
      :paper-id="detail?.id ?? null"
      :filename="detail?.original_filename ?? ''"
      :question="editorQuestion"
      @close="editorOpen = false"
      @saved="onSourceSaved"
    />
    <PaperRelinkDialog
      :open="relinkOpen"
      :question="relinkTarget"
      :graph-name="detail ? graphNameOf(detail.kg_graph_id) : undefined"
      @close="relinkOpen = false"
      @picked="onPicked"
    />
  </section>
</template>

<style scoped lang="scss">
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

.answer-check-row {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 0;
  white-space: pre-wrap;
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
</style>
