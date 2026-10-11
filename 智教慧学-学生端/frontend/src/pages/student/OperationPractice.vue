<script setup lang="ts">
/**
 * 结构操作 —— 过程性知识载体做题页（M1 栈/队列）。
 * 交互全收敛为点选：值池选值 + 操作按钮；前端本地状态机做逐步即时反馈
 * （operationMachine.ts，与后端同逻辑），走完自动提交由后端全量复算出权威判定。
 * 错步练习式：当场指出但不推进状态、允许重试；首次错误记录在 step.error。
 * 数据接口：/operation/questions、/operation/status、/operation/questions/{id}/submit。
 */
import { computed, onMounted, ref } from 'vue'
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
import { applyStep, describeAction, stepCheck } from '@/utils/operationMachine'
import OperationCanvas from '@/components/practice/OperationCanvas.vue'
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
const selectedValue = ref('')
const showHint = ref(false)
const allDone = ref(false)

const STRUCT_LABEL: Record<string, string> = { stack: '栈', queue: '队列' }
const INSERT_OPS = ['push', 'enqueue']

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
  showHint.value = false
  allDone.value = false
  selectedValue.value = question.values_pool[0] ?? ''
}

function doAction(op: string) {
  const question = q.value
  if (!question || !state.value || finished.value || submitting.value) return
  const isInsert = INSERT_OPS.includes(op)
  const action: OpAction = isInsert ? { op, value: selectedValue.value } : { op }
  const check = stepCheck(state.value, question.expected_ops[ei.value], action)
  log.value.push({ action, ok: check.matches, error: check.error })
  const step = steps.value[ei.value]
  step.attempts += 1
  if (check.matches) {
    state.value = applyStep(state.value, action).state
    step.ok = true
    ei.value += 1
    if (ei.value >= question.expected_ops.length) {
      finished.value = true
      void submit()
    }
  } else {
    if (!step.error) step.error = check.error
    ElMessage.error(check.error ?? '这一步不对')
  }
}

async function submit() {
  const question = q.value
  if (!question) return
  submitting.value = true
  submitFailed.value = false
  try {
    result.value = await submitOperation(question.id, log.value.map((l) => l.action))
  } catch {
    submitFailed.value = true
    ElMessage.error('提交判分失败，请重试')
  } finally {
    submitting.value = false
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

function nextQuestion() {
  if (currentIdx.value + 1 < questions.value.length) {
    startQuestion(currentIdx.value + 1)
  } else {
    allDone.value = true
  }
}

onMounted(async () => {
  try {
    const [list, status] = await Promise.all([
      fetchOperationQuestions(),
      fetchOperationStatus().catch(() => null),
    ])
    questions.value = list.questions ?? []
    statusMap.value = status?.per_question ?? {}
    // 未做优先 → 错过 → 做对（组内保持 id 序）
    const rank = (id: number) => {
      const s = statusMap.value[String(id)]
      return s === undefined ? 0 : s === 'wrong' ? 1 : 2
    }
    questions.value.sort((a, b) => rank(a.id) - rank(b.id))
    if (questions.value.length) startQuestion(0)
  } catch {
    ElMessage.error('获取结构操作题失败')
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <header class="page-head">
        <h1 class="page-title">结构操作</h1>
        <span class="page-sub">动手执行每一步——栈 / 队列出入（过程性练习）</span>
      </header>

      <div v-if="loading" class="aly-empty"><span>正在加载…</span></div>

      <div v-else-if="!questions.length" class="aly-empty">
        <span>题库暂无结构操作题</span>
      </div>

      <template v-else-if="q && !allDone">
        <!-- 顶行：进度与题目切换 -->
        <div class="top-row">
          <span class="progress mono">题目 {{ currentIdx + 1 }} / {{ questions.length }}</span>
          <span class="badge struct-badge">{{ STRUCT_LABEL[q.structure_type] ?? q.structure_type }}</span>
          <span class="badge diff-badge">难度 {{ q.difficulty }}</span>
          <span class="progress mono">第 {{ Math.min(ei + 1, q.expected_ops.length) }} / {{ q.expected_ops.length }} 步</span>
          <span class="spacer"></span>
          <button class="aly-btn-ghost" :disabled="submitting" @click="retryQuestion">重做本题</button>
        </div>

        <div class="layout">
          <!-- 主区：题面 + 画布 + 操作 -->
          <section class="main-card aly-card">
            <h2 class="q-title">{{ q.title }}</h2>
            <OperationCanvas v-if="state" :state="state" />

            <p v-if="q.hint" class="hint-line">
              <button class="hint-toggle" @click="showHint = !showHint">{{ showHint ? '收起提示' : '看提示' }}</button>
              <span v-if="showHint" class="hint-text">{{ q.hint }}</span>
            </p>

            <!-- 操作条 -->
            <div v-if="!finished" class="op-bar">
              <div v-if="q.values_pool.length > 1" class="value-chips">
                <span class="bar-label">选值</span>
                <button
                  v-for="v in q.values_pool"
                  :key="v"
                  class="chip"
                  :class="{ active: selectedValue === v }"
                  @click="selectedValue = v"
                >{{ v }}</button>
              </div>
              <div class="action-row">
                <span class="bar-label">执行</span>
                <button
                  v-for="op in (q.structure_type === 'stack' ? ['push', 'pop'] : ['enqueue', 'dequeue'])"
                  :key="op"
                  class="aly-btn op-btn"
                  :disabled="submitting"
                  @click="doAction(op)"
                >{{ op }}</button>
                <span class="bar-tip">错步可重试，不会推进结构</span>
              </div>
            </div>

            <!-- 结算面板（后端复算口径） -->
            <div v-else class="settle">
              <template v-if="result">
                <p v-if="result.perfect" class="settle-title pass">一次通过 🎉</p>
                <p v-else-if="result.is_correct" class="settle-title pass-with-wrong">
                  完成——第 {{ (result.first_wrong_idx ?? 0) + 1 }} 步曾出错
                </p>
                <p v-else class="settle-title mismatch">与服务器判定不一致，以服务器为准</p>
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
              </template>
              <template v-else-if="submitFailed">
                <p class="settle-title mismatch">提交失败</p>
                <button class="aly-btn" :disabled="submitting" @click="submit">重试提交</button>
              </template>
              <p v-else class="settle-title">正在提交判分…</p>
              <div v-if="result || submitFailed" class="settle-actions">
                <button class="aly-btn-ghost" @click="retryQuestion">重做本题</button>
                <button class="aly-btn" @click="nextQuestion">下一题 →</button>
              </div>
            </div>
          </section>

          <!-- 侧区：操作日志 -->
          <aside class="log-card aly-card">
            <h3 class="log-title">操作日志</h3>
            <p v-if="!log.length" class="log-empty">还没有操作——从下方按钮开始</p>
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
    </div>
  </div>
</template>

<style scoped lang="scss">
.page-head {
  margin-bottom: 18px;

  .page-title {
    font-size: 20px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .page-sub {
    margin-left: 10px;
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

.top-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;

  .progress {
    font-size: 12px;
    color: var(--text-tertiary);
  }

  .spacer {
    flex: 1;
  }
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
  margin: 0 0 14px;
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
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
  font-family: var(--font-mono, monospace);
}

.settle {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px dashed var(--bg-divider);

  .settle-title {
    margin: 0 0 10px;
    font-size: 14px;
    font-weight: 700;

    &.pass {
      color: var(--green);
    }

    &.pass-with-wrong {
      color: var(--color-primary);
    }

    &.mismatch {
      color: var(--red);
    }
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

    &.ok {
      color: var(--green);
      background: rgba(82, 196, 26, 0.12);
    }

    &.bad {
      color: var(--red);
      background: rgba(245, 108, 108, 0.12);
    }
  }

  .error-list {
    margin: 0 0 10px;
    padding-left: 18px;
    font-size: 12px;
    color: var(--text-tertiary);

    li {
      margin-bottom: 4px;
    }
  }

  .settle-actions {
    display: flex;
    gap: 10px;
    margin-top: 12px;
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

  &.bad .log-flag {
    color: var(--red);
  }

  .log-err {
    width: 100%;
    color: var(--red);
    font-size: 11px;
  }
}

@media (max-width: 900px) {
  .layout {
    grid-template-columns: 1fr;
  }
}
</style>
