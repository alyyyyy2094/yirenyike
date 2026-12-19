<script setup lang="ts">
import { STUDENT_PRACTICE } from '@/router/paths'
/**
 * 结构操作 —— 过程性知识载体做题页（栈/队列 + 链表 + 树遍历 + AI 出题）。
 * 交互全收敛为点选：值池/位号选值 + 操作按钮；树遍历按序点选节点。
 * 前端本地状态机做逐步即时反馈（operationMachine.ts，与后端同逻辑），
 * 走完自动提交由后端全量复算出权威判定 + 账本闭环（做对入掌握度、
 * 错步出卡点候选——确认制，学生点「记入」才落 stuck_points）。
 * AI 出题：草稿勾选确认入库（LLM 草稿 → 校验器把关 → ingest 二次校验）。
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  fetchOperationQuestions,
  fetchOperationStatus,
  submitOperation,
  type OpAction,
  type OperationQuestionItem,
  type OperationState,
  type OperationStatus,
  type OperationSubmitResult,
} from '@/api/operation'
import { createStuckPoint } from '@/api/consolidation'
import {
  forgetPendingReceipt, newReceiptRequestId, pendingReceiptId, rememberPendingReceipt,
} from '@/features/learning-runs/learningReceipt'
import { useWriteReceipt } from '@/composables/useWriteReceipt'
import { applyStep, stepCheck } from '@/utils/operationMachine'
import { operationTaskRoute } from '@/utils/learningSourceRoutes'
import OperationCanvas from '@/components/practice/OperationCanvas.vue'
import { useStudyTimer } from '@/composables/useStudyTimer'
import {
  isListQuestion, isTreeQuestion, operationChoices, operationLabel, pickedValues,
  posPool, selectableValues, TRAVERSAL_LABEL, type OperationLogEntry,
} from '@/features/operation/model'
import OperationTopBar from '@/features/operation/OperationTopBar.vue'
import OperationSettlePanel from '@/features/operation/OperationSettlePanel.vue'
import OperationLogPanel from '@/features/operation/OperationLogPanel.vue'
import OperationAiDialog from '@/features/operation/OperationAiDialog.vue'
import { emitProcessEvent, type ProcessEventType } from '@/api/learningProcess'

const router = useRouter()

const loading = ref(true)
const questions = ref<OperationQuestionItem[]>([])
const statusMap = ref<OperationStatus['per_question']>({})
const currentIdx = ref(0)

const q = computed(() => questions.value[currentIdx.value] ?? null)

// 学习时长埋点：归属 practice 场景（与练习页同口径），挂题目级有效计时
const studyTimer = useStudyTimer('practice', { questionId: () => q.value?.id ?? null })
let answerChangeCount = 0

function emitOperationEvent(
  eventType: ProcessEventType,
  payload: Record<string, unknown>,
  question: OperationQuestionItem | null = q.value,
) {
  if (!question) return
  emitProcessEvent({
    event_type: eventType,
    source_type: 'operation',
    source_id: String(question.id),
    course_id: question.course_id ?? null,
    kg_node_name: question.kg_node_name ?? null,
    payload,
  })
}

// ---------- 单题作答状态 ----------
const state = ref<OperationState | null>(null)
const ei = ref(0) // 当前期望步骤
const steps = ref<{ attempts: number; ok: boolean; error: string | null }[]>([])
const log = ref<OperationLogEntry[]>([])
const finished = ref(false)
const submitting = ref(false)
const submitFailed = ref(false)
const result = ref<OperationSubmitResult | null>(null)
const receiptState = useWriteReceipt<OperationSubmitResult>({
  kind: 'operation',
  successMessage: '未同步的学习记录已恢复',
  errorMessage: '恢复失败，请稍后重试',
})
const receiptNotice = receiptState.receipt
const receiptBusy = receiptState.busy
// 一次通过星芒（shader 高光时刻；onUnmounted 前清理由页面卸载自然结束，timer 挂 window）
const perfectFlash = ref(false)
let perfectTimer: number | null = null
const selectedValue = ref('')
const selectedPos = ref(1)
const showHint = ref(false)
const allDone = ref(false)
const pickedRecorded = ref(false) // 卡点候选「记入」去重

const isTree = computed(() => isTreeQuestion(q.value))
const isList = computed(() => isListQuestion(q.value))
const listLen = computed(() => (state.value?.slots ?? []).length)
const selectable = computed(() => selectableValues(q.value, state.value))
const positions = computed(() => posPool(listLen.value))
const picked = computed(() => pickedValues(log.value))
const choices = computed(() => operationChoices(q.value?.structure_type))

const aiDialogVisible = ref(false)

function startQuestion(idx: number) {
  const question = questions.value[idx]
  currentIdx.value = idx
  state.value = JSON.parse(JSON.stringify(question.initial_state))
  ei.value = 0
  steps.value = question.expected_ops.map(() => ({ attempts: 0, ok: false, error: null }))
  log.value = []
  finished.value = false
  submitting.value = false
  submitFailed.value = false
  result.value = null
  receiptState.track(null)
  showHint.value = false
  allDone.value = false
  pickedRecorded.value = false
  selectedValue.value = question.values_pool[0] ?? ''
  selectedPos.value = 1
  studyTimer.setQuestion(question.id, { reset: true })
  answerChangeCount = 0
  emitOperationEvent('question_opened', { question_id: question.id, view: 'operation' }, question)
}

function advance(action: OpAction, matches: boolean) {
  const question = q.value!
  log.value.push({ action, ok: matches, error: null })
  const step = steps.value[ei.value]
  step.attempts += 1
  if (matches) {
    state.value = applyStep(state.value!, action).state
    step.ok = true
    log.value[log.value.length - 1].error = null
    ei.value += 1
    if (ei.value >= question.expected_ops.length) {
      finished.value = true
      void submit()
    }
  }
}

function doAction(op: string) {
  const question = q.value
  if (!question || !state.value || finished.value || submitting.value) return
  answerChangeCount += 1
  emitOperationEvent('answer_changed', { change_count: answerChangeCount }, question)
  const isInsert = op === 'push' || op === 'enqueue' || op === 'insert_at'
  const action: OpAction = isInsert
    ? { op, value: selectedValue.value, pos: isList.value ? selectedPos.value : undefined }
    : op === 'delete_at'
      ? { op, pos: selectedPos.value }
      : { op, value: selectedValue.value }
  const check = stepCheck(state.value, question.expected_ops[ei.value], action)
  if (check.matches) {
    advance(action, true)
  } else {
    // 错步：不推进状态，记录 attempts 与首错并当场指出
    log.value.push({ action, ok: false, error: check.error })
    const step = steps.value[ei.value]
    step.attempts += 1
    if (!step.error) step.error = check.error
    ElMessage.error(check.error ?? '这一步不对')
  }
}

// 树遍历：点选节点即动作
function onPick(value: string) {
  const question = q.value
  if (!question || !state.value || finished.value || submitting.value) return
  answerChangeCount += 1
  emitOperationEvent('answer_changed', { change_count: answerChangeCount }, question)
  const action: OpAction = { op: 'pick', value }
  const check = stepCheck(state.value, question.expected_ops[ei.value], action)
  if (check.matches) {
    advance(action, true)
  } else {
    log.value.push({ action, ok: false, error: check.error })
    const step = steps.value[ei.value]
    step.attempts += 1
    if (!step.error) step.error = check.error
    ElMessage.error(check.error ?? '这一步不对')
  }
}

/** 操作题回执：同一请求号重试不重复写操作记录；刷新后按请求号恢复结算快照。 */
function restoreOperationReceipt() {
  const question = q.value
  if (!question) return
  const requestId = pendingReceiptId('operation', question.id)
  if (!requestId) return
  void receiptState.restore(requestId, (saved) => {
    result.value = saved
    finished.value = true
  }, question.id)
}

async function recoverOperationReceipt() {
  await receiptState.recover((saved) => {
    result.value = saved
    finished.value = true
  })
}

watch(() => q.value?.id, () => {
  receiptState.track(null)
  void restoreOperationReceipt()
})

async function submit() {
  const question = q.value
  if (!question) return
  submitting.value = true
  submitFailed.value = false
  const requestId = pendingReceiptId('operation', question.id) ?? newReceiptRequestId()
  // 先落本机再提交：响应丢失后重试复用同一请求号。
  rememberPendingReceipt('operation', question.id, requestId)
  try {
    result.value = await submitOperation(question.id, log.value.map(entry => entry.action), requestId)
    studyTimer.pauseQuestion()
    receiptState.track(result.value?.receipt, question.id)
    emitOperationEvent('explanation_viewed', { kind: 'operation_settlement' }, question)
    // 高光时刻：一次通过 → 结算面板星芒微闪一次（低频成就场景，1.8s 即熄）
    if (result.value?.perfect) {
      perfectFlash.value = true
      if (perfectTimer !== null) window.clearTimeout(perfectTimer)
      perfectTimer = window.setTimeout(() => {
        perfectFlash.value = false
        perfectTimer = null
      }, 1800)
    }
  } catch (error: any) {
    submitFailed.value = true
    if ([400, 401, 403, 404, 422].includes(error?.response?.status)) {
      // 服务端明确拒绝，未生成可恢复回执；修正后换号重试。
      forgetPendingReceipt('operation', question.id)
    }
    ElMessage.error(error?.response?.data?.detail || '提交判分失败，请重试')
  } finally {
    submitting.value = false
  }
}

/** 已判分的操作记录可作为持续学习任务来源；课程、专题和版本由服务端核对。 */
function startLearningTask() {
  const recordId = result.value?.record_id
  if (!recordId) return
  void router.push(operationTaskRoute(recordId))
}

async function recordStuck() {
  const candidates = result.value?.stuck_candidates ?? []
  if (!candidates.length || pickedRecorded.value) return
  try {
    await ElMessageBox.confirm('把该错步记入卡点本？（可在卡点本重练该知识点）', '记入卡点', { type: 'info' })
  } catch {
    return
  }
  try {
    const candidate = candidates[0]
    await createStuckPoint({
      kg_id: candidate.kg_id,
      kg_node_name: candidate.kg_node_name ?? undefined,
      description: candidate.description,
      evidence: candidate.evidence ?? undefined,
      source: 'operation',
    })
    pickedRecorded.value = true
    ElMessage.success('已记入卡点本')
  } catch {
    ElMessage.error('记入失败，请重试')
  }
}

async function retryQuestion() {
  try {
    await ElMessageBox.confirm('重做会清空当前作答过程，确定？', '重做本题', { type: 'warning' })
  } catch {
    return
  }
  startQuestion(currentIdx.value)
}

function toggleHint() {
  showHint.value = !showHint.value
  if (showHint.value) emitOperationEvent('hint_viewed', { level: 1 })
}

function skipQuestion() {
  // 跳过：不提交不判分，直接换题（选题自由）
  if (currentIdx.value + 1 < questions.value.length) {
    startQuestion(currentIdx.value + 1)
  } else {
    allDone.value = true
  }
}

function nextQuestion() {
  if (currentIdx.value + 1 < questions.value.length) {
    startQuestion(currentIdx.value + 1)
  } else {
    allDone.value = true
  }
}

async function refreshQuestions() {
  const [list, status] = await Promise.all([
    fetchOperationQuestions(),
    fetchOperationStatus().catch(() => null),
  ])
  questions.value = list.questions ?? []
  statusMap.value = status?.per_question ?? {}
  const rank = (id: number) => {
    const value = statusMap.value[String(id)]
    return value === undefined ? 0 : value === 'wrong' ? 1 : 2
  }
  questions.value.sort((a, b) => rank(a.id) - rank(b.id))
}

async function refreshAfterIngest() {
  try {
    await refreshQuestions()
  } catch {
    ElMessage.error('刷新结构操作题失败')
  }
}

onMounted(async () => {
  try {
    await refreshQuestions()
    if (questions.value.length) startQuestion(0)
  } catch {
    ElMessage.error('获取结构操作题失败')
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="aly-page">
    <div class="aly-container">
      <header class="page-head course-heading">
        <h1 class="page-title">结构操作</h1>
        <span class="page-sub">动手执行每一步——栈 / 队列 / 链表 / 树遍历（过程性练习）</span>
        <span class="spacer"></span>
        <button class="aly-btn-ghost" @click="aiDialogVisible = true">AI 出题</button>
      </header>

      <div v-if="loading" class="aly-empty"><span>正在加载…</span></div>

      <div v-else-if="!questions.length" class="aly-empty">
        <span>题库暂无结构操作题——可点右上角「AI 出题」生成草稿</span>
      </div>

      <template v-else-if="q && !allDone">
        <OperationTopBar
          :question="q"
          :questions="questions"
          :current-idx="currentIdx"
          :step-index="ei"
          :status-map="statusMap"
          :submitting="submitting"
          :is-tree="isTree"
          @select="startQuestion"
          @skip="skipQuestion"
          @retry="retryQuestion"
        />

        <div class="layout">
          <!-- 主区：题面 + 画布 + 操作 -->
          <section class="main-card aly-card">
            <h2 class="q-title">{{ q.title }}</h2>
            <!-- 题面陈述（模拟执行型：明示完整操作序列，照题面执行零猜测） -->
            <p v-if="q.description" class="q-desc">{{ q.description }}</p>
            <OperationCanvas
              v-if="state"
              :state="state"
              :interactive="isTree && !finished"
              :picked-values="picked"
              @pick="onPick"
            />

            <p v-if="q.hint" class="hint-line">
              <button class="hint-toggle" @click="toggleHint">{{ showHint ? '收起提示' : '看提示' }}</button>
              <span v-if="showHint" class="hint-text">{{ q.hint }}</span>
            </p>

            <!-- 操作条：栈/队列/链表点按钮；树按序点节点（画布即交互） -->
            <div v-if="!finished && !isTree" class="op-bar">
              <div v-if="selectable.length > 1 || isList" class="value-chips">
                <span class="bar-label">选值</span>
                <button
                  v-for="value in selectable"
                  :key="value"
                  class="chip"
                  :class="{ active: selectedValue === value }"
                  @click="selectedValue = value"
                >{{ value }}</button>
              </div>
              <div v-if="isList" class="value-chips">
                <span class="bar-label">选位</span>
                <button
                  v-for="position in positions"
                  :key="position"
                  class="chip"
                  :class="{ active: selectedPos === position }"
                  @click="selectedPos = position"
                >{{ position }}</button>
                <span class="bar-tip">位号 1 基：插入可用 1~{{ listLen + 1 }}，删除可用 1~{{ listLen }}</span>
              </div>
              <div class="action-row">
                <span class="bar-label">执行</span>
                <button
                  v-for="op in choices"
                  :key="op"
                  class="aly-btn op-btn"
                  :disabled="submitting"
                  @click="doAction(op)"
                >{{ operationLabel(op) }}</button>
                <span class="bar-tip">错步可重试，不会推进结构</span>
              </div>
            </div>
            <p v-else-if="!finished && isTree" class="bar-tip tree-tip">
              按「{{ TRAVERSAL_LABEL[q.initial_state.traversal ?? ''] }}」顺序点击节点——错点可重选，不会计入结果
            </p>

            <!-- 结算面板（后端复算口径 + 账本闭环） -->
            <OperationSettlePanel
              v-else
              :result="result"
              :submit-failed="submitFailed"
              :submitting="submitting"
              :receipt-notice="receiptNotice"
              :receipt-busy="receiptBusy"
              :picked-recorded="pickedRecorded"
              :node-name="q.kg_node_name"
              :perfect-flash="perfectFlash"
              @retry-submit="submit"
              @recover="recoverOperationReceipt"
              @record-stuck="recordStuck"
              @start-task="startLearningTask"
              @retry="retryQuestion"
              @next="nextQuestion"
            />
          </section>

          <OperationLogPanel :log="log" :is-tree="isTree" />
        </div>
      </template>

      <div v-else class="aly-empty">
        <span>本组操作题全部完成 🎉</span>
        <button class="aly-btn" @click="router.push(STUDENT_PRACTICE)">返回练习中枢</button>
      </div>

      <OperationAiDialog
        :open="aiDialogVisible"
        @close="aiDialogVisible = false"
        @ingested="refreshAfterIngest"
      />
    </div>
  </div>
</template>

<style scoped lang="scss">
.page-head {
  margin-bottom: 18px;
  display: flex;
  align-items: baseline;
  gap: 10px;

  .page-title {
    font-size: 20px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .page-sub {
    font-size: 12px;
    color: var(--text-tertiary);
  }

  .spacer { flex: 1; }
}

.layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 280px;
  gap: 14px;
  align-items: start;
}

.aly-card {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 18px;
}

.q-title {
  margin: 0 0 8px;
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
}

.q-desc {
  margin: 0 0 14px;
  padding: 10px 12px;
  font-size: 13px;
  line-height: 1.7;
  color: var(--text-primary);
  background: var(--accent-soft);
  border: 1px dashed var(--accent-border);
  border-radius: var(--radius-sm);
}

.hint-line {
  margin: 12px 0 0;
  display: flex;
  align-items: center;
  gap: 10px;

  .hint-toggle {
    border: none;
    background: none;
    color: var(--color-primary);
    font-size: 12px;
    cursor: pointer;
    padding: 0;
  }

  .hint-text {
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

.op-bar {
  margin-top: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;

  .bar-label {
    font-size: 12px;
    color: var(--text-tertiary);
    margin-right: 8px;
  }

  .bar-tip {
    font-size: 11px;
    color: var(--text-tertiary);
    margin-left: 10px;
  }
}

.bar-tip.tree-tip {
  margin-top: 14px;
  font-size: 12px;
  color: var(--text-tertiary);
}

.value-chips,
.action-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
}

.chip {
  min-width: 34px;
  padding: 5px 10px;
  margin-right: 8px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--bg-divider);
  background: var(--bg-content);
  color: var(--text-primary);
  font-family: var(--font-mono, monospace);
  font-weight: 700;
  cursor: pointer;
  transition: all 0.15s ease;

  &:hover {
    border-color: var(--accent-border);
  }

  &.active {
    color: var(--color-primary);
    background: var(--accent-soft);
    border-color: var(--accent-border);
  }
}

.op-btn {
  margin-right: 8px;
}

@media (max-width: 900px) {
  .layout {
    grid-template-columns: 1fr;
  }
}
.main-card.aly-card:hover { transform: none; background: var(--bg-secondary); }
.main-card.aly-card { cursor: default; }
.hint-text { animation: aly-fade-in var(--motion-base); }
.chip.active { animation: settle 240ms var(--spring); }
.q-desc { line-height: 1.8; max-width: 44em; }
</style>
