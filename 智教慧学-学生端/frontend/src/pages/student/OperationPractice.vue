<script setup lang="ts">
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
  generateOperationQuestions,
  ingestOperationQuestions,
  submitOperation,
  type OpAction,
  type OperationDraft,
  type OperationQuestionItem,
  type OperationState,
  type OperationStatus,
  type OperationSubmitResult,
} from '@/api/operation'
import { createStuckPoint } from '@/api/consolidation'
import { readLearningReceipt, recoverLearningReceipt, type LearningWriteReceipt } from '@/api/learningReliability'
import LearningReceiptNotice from '@/features/learning-runs/LearningReceiptNotice.vue'
import {
  forgetPendingReceipt, newReceiptRequestId, pendingReceiptId, receiptNeedsAttention,
  rememberPendingReceipt,
} from '@/features/learning-runs/learningReceipt'
import { applyStep, describeAction, stepCheck } from '@/utils/operationMachine'
import { operationTaskRoute } from '@/utils/learningSourceRoutes'
import OperationCanvas from '@/components/practice/OperationCanvas.vue'
import ShaderAmbient from '@/components/ShaderAmbient.vue'
import { useStudyTimer } from '@/composables/useStudyTimer'

// 学习时长埋点：归属 practice 场景（与练习页同口径）
useStudyTimer('practice')

const router = useRouter()

const loading = ref(true)
const questions = ref<OperationQuestionItem[]>([])
const statusMap = ref<OperationStatus['per_question']>({})
const currentIdx = ref(0)

const q = computed(() => questions.value[currentIdx.value] ?? null)

// ---------- 单题作答状态 ----------
const state = ref<OperationState | null>(null)
const ei = ref(0) // 当前期望步骤
const steps = ref<{ attempts: number; ok: boolean; error: string | null }[]>([])
const log = ref<{ action: OpAction; ok: boolean; error: string | null }[]>([])
const finished = ref(false)
const submitting = ref(false)
const submitFailed = ref(false)
const result = ref<OperationSubmitResult | null>(null)
const receiptNotice = ref<LearningWriteReceipt | null>(null)
const receiptBusy = ref(false)
// 一次通过星芒（shader 高光时刻；onUnmounted 前清理由页面卸载自然结束，timer 挂 window）
const perfectFlash = ref(false)
let perfectTimer: number | null = null
const selectedValue = ref('')
const selectedPos = ref(1)
const showHint = ref(false)
const allDone = ref(false)
const pickedRecorded = ref(false) // 卡点候选「记入」去重

const STRUCT_LABEL: Record<string, string> = {
  stack: '栈', queue: '队列', linked_list: '链表', tree_traversal: '树遍历',
}
const TRAVERSAL_LABEL: Record<string, string> = {
  preorder: '前序', inorder: '中序', postorder: '后序',
}
const INSERT_OPS = ['push', 'enqueue', 'insert_at']

const isTree = computed(() => q.value?.structure_type === 'tree_traversal')
const isList = computed(() => q.value?.structure_type === 'linked_list')
const listLen = computed(() => (state.value?.slots ?? []).length)
// 链表可选值 = 值池 ∪ 画布现有节点值（按值删除的目标可能不在插入值池里）
const selectableValues = computed(() => {
  const pool = [...(q.value?.values_pool ?? [])]
  for (const v of state.value?.slots ?? []) {
    if (v && !pool.includes(v)) pool.push(v)
  }
  return pool
})
// 链表位号池：插入 1~长度+1，删除 1~长度——取并集，越界由状态机明牌报错
const posPool = computed(() => Array.from({ length: listLen.value + 1 }, (_, i) => i + 1))
// 树已成功访问的节点值（画布序号徽标 + 防重）
const pickedValues = computed(() => log.value.filter((l) => l.ok && l.action.op === 'pick').map((l) => l.action.value ?? ''))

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
  receiptNotice.value = null
  showHint.value = false
  allDone.value = false
  pickedRecorded.value = false
  selectedValue.value = question.values_pool[0] ?? ''
  selectedPos.value = 1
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
  const isInsert = INSERT_OPS.includes(op)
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
  readLearningReceipt<OperationSubmitResult>(requestId).then((saved) => {
    if (saved.receipt.kind !== 'operation') {
      forgetPendingReceipt('operation', question.id)
      return
    }
    result.value = saved.result
    finished.value = true
    if (receiptNeedsAttention(saved.receipt)) receiptNotice.value = saved.receipt
    else {
      receiptNotice.value = null
      forgetPendingReceipt('operation', question.id)
    }
  }).catch(() => {
    forgetPendingReceipt('operation', question.id)
  })
}

async function recoverOperationReceipt() {
  const requestId = receiptNotice.value?.request_id
  const question = q.value
  if (!requestId || !question || receiptBusy.value) return
  receiptBusy.value = true
  try {
    const saved = await recoverLearningReceipt<OperationSubmitResult>(requestId)
    result.value = saved.result
    finished.value = true
    if (receiptNeedsAttention(saved.receipt)) {
      receiptNotice.value = saved.receipt
      ElMessage.warning('仍有记录未同步，可稍后再试')
      return
    }
    receiptNotice.value = null
    forgetPendingReceipt('operation', question.id)
    ElMessage.success('未同步的学习记录已恢复')
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '恢复失败，请稍后重试')
  } finally {
    receiptBusy.value = false
  }
}

watch(() => q.value?.id, () => {
  receiptNotice.value = null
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
    result.value = await submitOperation(question.id, log.value.map((l) => l.action), requestId)
    if (result.value?.receipt && receiptNeedsAttention(result.value.receipt)) {
      receiptNotice.value = result.value.receipt
    } else {
      receiptNotice.value = null
      forgetPendingReceipt('operation', question.id)
    }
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
    const c = candidates[0]
    await createStuckPoint({
      kg_id: c.kg_id,
      kg_node_name: c.kg_node_name ?? undefined,
      description: c.description,
      evidence: c.evidence ?? undefined,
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

/** 题目选择器里的三态标记（与模块卡同口径：每题最新判分） */
function statusMark(id: number): string {
  const s = statusMap.value[String(id)]
  return s === 'right' ? '✓' : s === 'wrong' ? '✗' : '未做'
}

// ---------- AI 出题（草稿 → 勾选确认 → 入库） ----------
const aiDialogVisible = ref(false)
const aiStructure = ref<'linked_list' | 'tree_traversal'>('linked_list')
const aiCount = ref(3)
const aiGenerating = ref(false)
const aiDrafts = ref<OperationDraft[]>([])
const aiChecked = ref<boolean[]>([])
const aiSkipped = ref(0)
const aiReasons = ref<string[]>([])

async function runGenerate() {
  aiGenerating.value = true
  aiDrafts.value = []
  aiSkipped.value = 0
  aiReasons.value = []
  try {
    const resp = await generateOperationQuestions(aiStructure.value, aiCount.value)
    aiDrafts.value = resp.drafts
    aiChecked.value = resp.drafts.map(() => true)
    aiSkipped.value = resp.skipped
    aiReasons.value = resp.invalid_reasons
    if (!resp.drafts.length) {
      ElMessage.warning(resp.skipped ? `生成 ${resp.skipped} 道草稿全部未过校验，可重试` : '生成失败，请重试')
    }
  } catch {
    ElMessage.error('生成失败（AI 服务不可用或超时），请重试')
  } finally {
    aiGenerating.value = false
  }
}

const aiIngesting = ref(false)

async function confirmIngest() {
  const chosen = aiDrafts.value.filter((_, i) => aiChecked.value[i])
  if (!chosen.length) {
    ElMessage.warning('先勾选要入库的草稿')
    return
  }
  aiIngesting.value = true
  try {
    const resp = await ingestOperationQuestions(chosen)
    ElMessage.success(`已入库 ${resp.inserted} 道${resp.skipped ? `（${resp.skipped} 道未过校验被跳过）` : ''}`)
    aiDialogVisible.value = false
    await refreshQuestions()
  } catch {
    ElMessage.error('入库失败，请重试')
  } finally {
    aiIngesting.value = false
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
    const s = statusMap.value[String(id)]
    return s === undefined ? 0 : s === 'wrong' ? 1 : 2
  }
  questions.value.sort((a, b) => rank(a.id) - rank(b.id))
}

function draftSummary(d: OperationDraft): string {
  if (d.structure_type === 'tree_traversal') {
    const st = d.initial_state
    return `${TRAVERSAL_LABEL[st.traversal ?? ''] ?? st.traversal} · ${d.expected_ops.length} 步`
  }
  const len = (d.initial_state.slots ?? []).length
  return `${len} 节点 · ${d.expected_ops.length} 步`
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
        <!-- 顶行：进度与题目切换（自由选题 + 跳过） -->
        <div class="top-row">
          <span class="progress mono">题目 {{ currentIdx + 1 }} / {{ questions.length }}</span>
          <span class="badge struct-badge">{{ STRUCT_LABEL[q.structure_type] ?? q.structure_type }}</span>
          <span v-if="isTree" class="badge diff-badge">{{ TRAVERSAL_LABEL[q.initial_state.traversal ?? ''] }}遍历</span>
          <span class="badge diff-badge">难度 {{ q.difficulty }}</span>
          <span class="progress mono">第 {{ Math.min(ei + 1, q.expected_ops.length) }} / {{ q.expected_ops.length }} 步</span>
          <span class="spacer"></span>
          <el-select
            class="q-select"
            :model-value="currentIdx"
            size="small"
            @change="(idx: number) => startQuestion(idx)"
          >
            <el-option v-for="(item, i) in questions" :key="item.id" :value="i"
              :label="`#${item.id} ${item.title} ${statusMark(item.id)}`" />
          </el-select>
          <button class="aly-btn-ghost" :disabled="submitting" @click="skipQuestion">跳过</button>
          <button class="aly-btn-ghost" :disabled="submitting" @click="retryQuestion">重做本题</button>
        </div>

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
              :picked-values="pickedValues"
              @pick="onPick"
            />

            <p v-if="q.hint" class="hint-line">
              <button class="hint-toggle" @click="showHint = !showHint">{{ showHint ? '收起提示' : '看提示' }}</button>
              <span v-if="showHint" class="hint-text">{{ q.hint }}</span>
            </p>

            <!-- 操作条：栈/队列/链表点按钮；树按序点节点（画布即交互） -->
            <div v-if="!finished && !isTree" class="op-bar">
              <div v-if="selectableValues.length > 1 || isList" class="value-chips">
                <span class="bar-label">选值</span>
                <button
                  v-for="v in selectableValues"
                  :key="v"
                  class="chip"
                  :class="{ active: selectedValue === v }"
                  @click="selectedValue = v"
                >{{ v }}</button>
              </div>
              <div v-if="isList" class="value-chips">
                <span class="bar-label">选位</span>
                <button
                  v-for="p in posPool"
                  :key="p"
                  class="chip"
                  :class="{ active: selectedPos === p }"
                  @click="selectedPos = p"
                >{{ p }}</button>
                <span class="bar-tip">位号 1 基：插入可用 1~{{ listLen + 1 }}，删除可用 1~{{ listLen }}</span>
              </div>
              <div class="action-row">
                <span class="bar-label">执行</span>
                <button
                  v-for="op in (q.structure_type === 'stack' ? ['push', 'pop']
                    : q.structure_type === 'queue' ? ['enqueue', 'dequeue']
                      : ['insert_at', 'delete_at', 'delete_value'])"
                  :key="op"
                  class="aly-btn op-btn"
                  :disabled="submitting"
                  @click="doAction(op)"
                >{{ op === 'insert_at' ? '插入' : op === 'delete_at' ? '按位删除' : op === 'delete_value' ? '按值删除' : op }}</button>
                <span class="bar-tip">错步可重试，不会推进结构</span>
              </div>
            </div>
            <p v-else-if="!finished && isTree" class="bar-tip tree-tip">
              按「{{ TRAVERSAL_LABEL[q.initial_state.traversal ?? ''] }}」顺序点击节点——错点可重选，不会计入结果
            </p>

            <!-- 结算面板（后端复算口径 + 账本闭环） -->
            <div v-else class="settle">
              <!-- 一次通过星芒（WebGPU；不支持时安静降级为纯文字） -->
              <ShaderAmbient v-if="perfectFlash" variant="sparkle" />
              <template v-if="result">
                <p v-if="result.perfect" class="settle-title pass">一次通过 🎉</p>
                <p v-else-if="result.is_correct" class="settle-title pass-with-wrong">
                  完成——第 {{ (result.first_wrong_idx ?? 0) + 1 }} 步曾出错
                </p>
                <p v-else class="settle-title mismatch">与服务器判定不一致，以服务器为准</p>
                <p v-if="result.mastery_recorded" class="mastery-line">✓ 已计入「{{ q.kg_node_name }}」掌握度</p>
                <LearningReceiptNotice :receipt="receiptNotice" :busy="receiptBusy" @recover="recoverOperationReceipt" />
                <div class="step-chips">
                  <span
                    v-for="s in result.steps"
                    :key="s.step_idx"
                    class="step-chip"
                    :class="{ ok: s.ok, bad: !s.ok }"
                    :title="s.error ?? `${s.expected.op} · 尝试 ${s.attempts} 次`"
                  >第 {{ s.step_idx + 1 }} 步{{ s.attempts > 1 ? ` ·${s.attempts}次` : '' }}</span>
                </div>
                <ul v-if="result.steps.some((s) => s.error)" class="error-list">
                  <li v-for="s in result.steps.filter((x) => x.error)" :key="s.step_idx">
                    第 {{ s.step_idx + 1 }} 步：{{ s.error }}
                  </li>
                </ul>
                <!-- 错步卡点候选（确认制）：点「记入」才落 stuck_points -->
                <div v-for="(c, i) in result.stuck_candidates" :key="i" class="stuck-card">
                  <div class="stuck-body">
                    <span class="stuck-node">{{ c.kg_node_name }}</span>
                    <span class="stuck-desc">{{ c.description }}</span>
                  </div>
                  <button v-if="!pickedRecorded" class="aly-btn" @click="recordStuck">记入卡点</button>
                  <span v-else class="stuck-done">已记入</span>
                </div>
              </template>
              <template v-else-if="submitFailed">
                <p class="settle-title mismatch">提交失败</p>
                <button class="aly-btn" :disabled="submitting" @click="submit">重试提交</button>
              </template>
              <p v-else class="settle-title">正在提交判分…</p>
              <div v-if="result || submitFailed" class="settle-actions">
                <button v-if="result?.record_id" class="aly-btn-ghost" @click="startLearningTask">用本题发起学习任务</button>
                <button class="aly-btn-ghost" @click="retryQuestion">重做本题</button>
                <button class="aly-btn" @click="nextQuestion">下一题 →</button>
              </div>
            </div>
          </section>

          <!-- 侧区：操作日志 -->
          <aside class="log-card aly-card">
            <h3 class="log-title">操作日志</h3>
            <p v-if="!log.length" class="log-empty">还没有操作——{{ isTree ? '按遍历序点击节点' : '从下方按钮开始' }}</p>
            <ol v-else class="log-list">
              <li v-for="(entry, i) in log" :key="log.length - i" class="log-item" :class="{ bad: !entry.ok }">
                <span class="log-flag">{{ entry.ok ? '✓' : '✗' }}</span>
                <span class="mono">{{ describeAction(entry.action) }}</span>
                <span v-if="entry.error" class="log-err">{{ entry.error }}</span>
              </li>
            </ol>
          </aside>
        </div>
      </template>

      <div v-else class="aly-empty">
        <span>本组操作题全部完成 🎉</span>
        <button class="aly-btn" @click="router.push('/student/practice')">返回练习中枢</button>
      </div>

      <!-- AI 出题：草稿生成 → 勾选确认 → 入库（确认制） -->
      <el-dialog v-model="aiDialogVisible" title="AI 出结构操作题" width="640px" append-to-body>
        <div class="ai-form">
          <div class="ai-row">
            <span class="ai-label">题型</span>
            <button
              v-for="t in (['linked_list', 'tree_traversal'] as const)"
              :key="t"
              class="chip"
              :class="{ active: aiStructure === t }"
              @click="aiStructure = t"
            >{{ t === 'linked_list' ? '单链表插入/删除' : '二叉树遍历' }}</button>
            <span class="ai-label">数量</span>
            <el-input-number v-model="aiCount" :min="1" :max="5" size="small" />
          </div>
          <p class="ai-note">LLM 只产草稿：每道题都会过状态机校验器（可走通/遍历序一致），不合格明牌淘汰；生成约需 1~2 分钟。</p>
          <button class="aly-btn" :disabled="aiGenerating" @click="runGenerate">
            {{ aiGenerating ? '生成中…（LLM 出题较慢）' : '生成草稿' }}
          </button>
        </div>

        <template v-if="aiDrafts.length">
          <div class="ai-drafts">
            <label v-for="(d, i) in aiDrafts" :key="i" class="ai-draft">
              <input v-model="aiChecked[i]" type="checkbox" />
              <span class="ai-draft-title">{{ d.title }}</span>
              <span class="ai-draft-meta">{{ STRUCT_LABEL[d.structure_type] }} · {{ draftSummary(d) }} · 挂接「{{ d.kg_node_name ?? '无' }}」</span>
              <span v-if="d.description" class="ai-draft-desc">{{ d.description }}</span>
              <span class="ai-draft-ops mono">{{ d.expected_ops.map(describeAction).join(' → ') }}</span>
            </label>
          </div>
          <p v-if="aiSkipped" class="ai-skipped">{{ aiSkipped }} 道草稿未过校验被淘汰<span v-if="aiReasons.length">：{{ aiReasons.join('；') }}</span></p>
          <div class="settle-actions">
            <button class="aly-btn" :disabled="aiIngesting" @click="confirmIngest">
              {{ aiIngesting ? '入库中…' : `确认入库（${aiChecked.filter(Boolean).length} 道）` }}
            </button>
          </div>
        </template>
      </el-dialog>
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

.top-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
  flex-wrap: wrap;

  .progress {
    font-size: 12px;
    color: var(--text-tertiary);
  }

  .spacer { flex: 1; }
}

.badge {
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}

.struct-badge {
  color: var(--color-primary);
  background: var(--accent-soft);
  border: 1px solid var(--accent-border);
}

.diff-badge {
  color: var(--text-tertiary);
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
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

.q-select {
  width: 190px;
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

.settle {
  position: relative; /* shader 星芒层的定位基准 */
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px dashed var(--bg-divider);

  .settle-title {
    position: relative; /* 星芒层之上（shader 层 z-index:0） */
    margin: 0 0 10px;
    font-size: 14px;
    font-weight: 700;

    &.pass { color: var(--green); }
    &.pass-with-wrong { color: var(--color-primary); }
    &.mismatch { color: var(--red); }
  }

  .mastery-line {
    margin: 0 0 10px;
    font-size: 12px;
    color: var(--green);
  }

  .step-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 10px;
  }

  .step-chip {
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 11px;

    &.ok { color: var(--green); background: rgba(82, 196, 26, 0.12); }
    &.bad { color: var(--red); background: rgba(245, 108, 108, 0.12); }
  }

  .error-list {
    margin: 0 0 10px;
    padding-left: 18px;
    font-size: 12px;
    color: var(--text-tertiary);

    li { margin-bottom: 4px; }
  }

  .settle-actions {
    display: flex;
    gap: 10px;
    margin-top: 12px;
  }
}

.stuck-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  margin-bottom: 10px;
  border: 1px dashed var(--accent-border);
  border-radius: var(--radius-sm);
  background: var(--accent-soft);

  .stuck-body {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .stuck-node {
    font-size: 11px;
    font-weight: 700;
    color: var(--color-primary);
  }

  .stuck-desc {
    font-size: 12px;
    color: var(--text-primary);
  }

  .stuck-done {
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

.log-card {
  .log-title {
    margin: 0 0 10px;
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .log-empty {
    margin: 0;
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

.log-list {
  margin: 0;
  padding: 0;
  list-style: none;
  max-height: 420px;
  overflow-y: auto;
}

.log-item {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--bg-divider);
  font-size: 12px;
  color: var(--text-primary);
  flex-wrap: wrap;

  .log-flag {
    color: var(--green);
    font-weight: 700;
  }

  &.bad .log-flag { color: var(--red); }

  .log-err {
    width: 100%;
    color: var(--red);
    font-size: 11px;
  }
}

// AI 出题 dialog
.ai-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 12px;
}

.ai-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;

  .ai-label {
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

.ai-note {
  margin: 0;
  font-size: 12px;
  color: var(--text-tertiary);
}

.ai-drafts {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 320px;
  overflow-y: auto;
  margin-bottom: 10px;
}

.ai-draft {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 2px 8px;
  padding: 10px 12px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  cursor: pointer;

  input { grid-row: span 3; align-self: center; }

  .ai-draft-title {
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .ai-draft-meta {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .ai-draft-desc {
    font-size: 12px;
    color: var(--text-primary);
    line-height: 1.6;
  }

  .ai-draft-ops {
    font-size: 11px;
    color: var(--text-tertiary);
    word-break: break-all;
  }
}

.ai-skipped {
  margin: 0 0 10px;
  font-size: 12px;
  color: var(--text-tertiary);
}

@media (max-width: 900px) {
  .layout {
    grid-template-columns: 1fr;
  }
}
</style>
