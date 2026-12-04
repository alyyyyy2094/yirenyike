<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { learningRunsApi } from '@/api/learningRuns'
import { fetchCourseCatalog, type CourseCatalogItem } from '@/api/catalog'
import {
  RuntimeApiError,
  runtimeRequestId,
  streamRuntimeEvents,
  teachingRuntimeApi,
  type RuntimeCommand,
  type RuntimeEvent,
  type RuntimeTeachingState,
  type RuntimeTurnSnapshot,
  type RuntimeTurnSummary,
} from '@/api/teachingRuntime'
import { applyRuntimeEvent, createTimeline, timelineIsTerminal } from './eventMerge'

const courses = ref<CourseCatalogItem[]>([])
const courseId = ref<number | null>(null)
const turns = ref<RuntimeTurnSummary[]>([])
const snapshot = ref<RuntimeTurnSnapshot | null>(null)
const teachingState = ref<RuntimeTeachingState | null>(null)
const timeline = ref(createTimeline())
const loading = ref(false)
const sending = ref(false)
const error = ref('')
const connected = ref(false)
const message = ref('')
const selectedKind = ref<RuntimeCommand['kind']>('auto')
const argsText = ref('{}')
const formalFields = ref({
  action: 'end', run_id: '', attempt_id: '', goal_session_id: '',
  expected_version: '', expected_turn: '', decision_id: '', answer: '',
  action_option_id: '', method: '',
})
const waitAnswer = ref('')
const answerKind = ref<'text' | 'prediction' | 'condition_correction' | 'choice'>('text')
let abortController: AbortController | null = null

const goalText = computed(() => String(teachingState.value?.goal?.text || '尚未确认目标'))
const goalScope = computed(() => String(teachingState.value?.goal?.scope || '未限定范围'))
const taskBinding = computed(() => {
  const run = teachingState.value?.run_id
  const section = teachingState.value?.section_uid
  if (!run && !section) return '未绑定任务'
  return `${run || '无任务'} · ${section || '无小节'}`
})
const strategyIntent = computed(() => String(teachingState.value?.strategy?.intent || '—'))
const strategyRationale = computed(() => String(teachingState.value?.strategy?.rationale || ''))
const activeConstraints = computed(() => (teachingState.value?.constraints || []).filter((item) => item.active !== false))

const activeTurnId = computed(() => snapshot.value?.turn_id || null)
const statusLabel = computed(() => {
  const status = timeline.value.status
  return {
    accepted: '已接收', running: '执行中', waiting: '等待补充', finished: '已完成',
    failed: '失败', cancelled: '已取消',
  }[status] || status
})
const commandOptions: Array<{ value: RuntimeCommand['kind']; label: string; hint: string }> = [
  { value: 'auto', label: '自由文本（P4 协调者）', hint: '交给协调者按教学状态选择下一步；不直接写正式账本。' },
  { value: 'note', label: '记录一条只读备注', hint: '用消息文本生成一条只读结果。' },
  { value: 'read_learning_evidence', label: '读本人小节证据', hint: '{"section_uid":"..."}' },
  { value: 'read_visible_source', label: '读可见教材', hint: '{"section_uid":"..."}' },
  { value: 'find_reference', label: '查公开资料', hint: '{"query":"BFS"}' },
  { value: 'find_exercise', label: '查外部练习', hint: '{"section_code":"6.3"}' },
  { value: 'simulate_example', label: '确定性演算', hint: '{"algorithm":"bfs","edges":[["A","B"]],"start":"A"}' },
  { value: 'compare_trace', label: '核对已记录步骤', hint: '{"algorithm":"bfs","edges":[["A","B"]],"start":"A","checkpoints":[{"step":3,"queue":["D"]}]}' },
  { value: 'formal', label: '正式命令（P5）', hint: '{"action":"end","run_id":"run-...","expected_version":1}；start 用 {"action":"start","goal_session_id":"...","expected_turn":1}' },
  { value: 'list_resumable_runs', label: '查可续接任务', hint: '{}' },
]
const currentHint = computed(() => commandOptions.find((item) => item.value === selectedKind.value)?.hint || '')
const formalEffect = computed(() => {
  const fromSnapshot = (snapshot.value?.result as Record<string, unknown> | null)?.formal_effect
  return (fromSnapshot as Record<string, unknown> | undefined) || timeline.value.formalEffect
})

function formatTime(value: string | null | undefined) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function commandPayload(): RuntimeCommand | undefined {
  if (selectedKind.value === 'auto') return undefined
  if (selectedKind.value === 'note') {
    return { kind: 'note', arguments: { text: message.value || '只读记录' } }
  }
  if (selectedKind.value === 'formal') {
    const fields = formalFields.value
    const arguments_: Record<string, unknown> = { action: fields.action }
    for (const key of ['run_id', 'attempt_id', 'goal_session_id', 'decision_id', 'answer',
      'action_option_id', 'method'] as const) {
      const value = fields[key].trim()
      if (value) arguments_[key] = value
    }
    for (const key of ['expected_version', 'expected_turn'] as const) {
      const value = fields[key].trim()
      if (value) arguments_[key] = Number(value)
    }
    return { kind: 'formal', arguments: arguments_ }
  }
  let parsed: unknown
  try {
    parsed = JSON.parse(argsText.value || '{}')
  } catch {
    throw new Error('参数必须是合法 JSON。')
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error('参数必须是 JSON 对象。')
  return { kind: selectedKind.value, arguments: parsed as Record<string, unknown> }
}

function applyEvents(events: RuntimeEvent[]) {
  for (const event of events) applyRuntimeEvent(timeline.value, event)
}

async function refreshSnapshot() {
  if (!activeTurnId.value) return
  try {
    snapshot.value = await teachingRuntimeApi.snapshot(activeTurnId.value)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '读取快照失败。'
  }
}

async function connect(turnId: string, afterSeq: number) {
  abortController?.abort()
  abortController = new AbortController()
  connected.value = true
  try {
    await streamRuntimeEvents(turnId, afterSeq, (event) => {
      applyRuntimeEvent(timeline.value, event)
      if (event.type === 'error') {
        error.value = String(event.data.message || '运行时返回错误。')
      }
    }, abortController.signal)
  } catch (cause) {
    if ((cause as Error)?.name === 'AbortError') return
    if (cause instanceof RuntimeApiError && cause.code === 'CURSOR_EXPIRED') {
      await resync(turnId)
      return
    }
    error.value = cause instanceof Error ? cause.message : '事件流中断。'
  } finally {
    connected.value = false
    await refreshSnapshot()
  }
}

async function resync(turnId: string) {
  error.value = ''
  try {
    snapshot.value = await teachingRuntimeApi.snapshot(turnId)
    timeline.value = createTimeline()
    const page = await teachingRuntimeApi.events(turnId, pageFloor(snapshot.value))
    applyEvents(page.events)
    if (!page.terminal && ['accepted', 'running'].includes(snapshot.value.status)) {
      void connect(turnId, timeline.value.lastSeq)
    }
  } catch (cause) {
    error.value = cause instanceof RuntimeApiError
      ? `${cause.message}（${cause.code}）` : (cause instanceof Error ? cause.message : '重同步失败。')
  }
}

function pageFloor(snapshot: RuntimeTurnSnapshot | null) {
  return Math.max(0, Number(snapshot?.event_floor || 0))
}

async function selectTurn(turnId: string) {
  abortController?.abort()
  loading.value = true
  error.value = ''
  waitAnswer.value = ''
  try {
    snapshot.value = await teachingRuntimeApi.snapshot(turnId)
    timeline.value = createTimeline()
    const page = await teachingRuntimeApi.events(turnId, 0)
    applyEvents(page.events)
    if (!timelineIsTerminal(timeline.value) && ['accepted', 'running'].includes(snapshot.value.status)) {
      void connect(turnId, timeline.value.lastSeq)
    }
  } catch (cause) {
    if (cause instanceof RuntimeApiError && cause.code === 'CURSOR_EXPIRED') {
      await resync(turnId)
    } else {
      error.value = cause instanceof Error ? cause.message : '读取回合失败。'
    }
  } finally {
    loading.value = false
  }
}

async function loadTurns() {
  if (!courseId.value) return
  try {
    turns.value = await teachingRuntimeApi.list(courseId.value, 20)
    if (!activeTurnId.value && turns.value.length) await selectTurn(turns.value[0].turn_id)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '读取回合列表失败。'
  }
}

async function loadState() {
  if (!courseId.value) return
  try {
    teachingState.value = await teachingRuntimeApi.state(courseId.value)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '读取教学状态失败。'
  }
}

async function loadCourses() {
  try {
    courses.value = await fetchCourseCatalog()
    const saved = Number(localStorage.getItem('teaching-runtime.course') || 0)
    courseId.value = courses.value.some((item) => item.course_id === saved)
      ? saved : (courses.value[0]?.course_id ?? null)
    if (courseId.value) {
      localStorage.setItem('teaching-runtime.course', String(courseId.value))
      await loadTurns()
      await loadState()
    }
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '读取课程目录失败。'
  }
}

async function changeCourse() {
  abortController?.abort()
  snapshot.value = null
  timeline.value = createTimeline()
  turns.value = []
  if (courseId.value) localStorage.setItem('teaching-runtime.course', String(courseId.value))
  await loadTurns()
  await loadState()
}

async function send() {
  if (!courseId.value) return
  sending.value = true
  error.value = ''
  try {
    const command = commandPayload()
    const accepted = await teachingRuntimeApi.accept({
      course_id: courseId.value,
      request_id: runtimeRequestId('runtime-turn'),
      message: message.value,
      ...(teachingState.value ? { expected_teaching_version: teachingState.value.version } : {}),
      ...(command ? { command } : {}),
    })
    message.value = ''
    await loadState()
    await loadTurns()
    await selectTurn(accepted.turn_id)
  } catch (cause) {
    if (cause instanceof RuntimeApiError) error.value = `${cause.message}（${cause.code}）`
    else error.value = cause instanceof Error ? cause.message : '发送失败。'
  } finally {
    sending.value = false
  }
}

async function resumeWait() {
  const wait = snapshot.value?.wait ?? timeline.value.wait
  if (!wait?.wait_id || !waitAnswer.value.trim()) return
  sending.value = true
  error.value = ''
  try {
    let structuredAnswer: Record<string, unknown> | undefined
    if (answerKind.value === 'prediction' || answerKind.value === 'choice') {
      try {
        const parsed = JSON.parse(waitAnswer.value)
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
          structuredAnswer = parsed as Record<string, unknown>
        }
      } catch {
        // 仍按自然语言发送，由协调者追问或解析。
      }
    }
    const resumed = await teachingRuntimeApi.resume(wait.wait_id, {
      request_id: runtimeRequestId('runtime-resume'),
      answer: waitAnswer.value.trim(),
      answer_kind: answerKind.value,
      ...(structuredAnswer ? { structured_answer: structuredAnswer } : {}),
      ...(snapshot.value ? { expected_revision: snapshot.value.revision } : {}),
    })
    waitAnswer.value = ''
    await loadState()
    await loadTurns()
    await selectTurn(resumed.turn_id)
  } catch (cause) {
    if (cause instanceof RuntimeApiError) error.value = `${cause.message}（${cause.code}）`
    else error.value = cause instanceof Error ? cause.message : '恢复等待失败。'
  } finally {
    sending.value = false
  }
}

async function cancelTurn() {
  const current = snapshot.value
  if (!current?.execution_id) {
    ElMessage.warning('当前回合还没有执行尝试，稍后再取消。')
    return
  }
  try {
    await teachingRuntimeApi.cancel(current.execution_id, {
      request_id: runtimeRequestId('runtime-cancel'),
      expected_generation: current.generation,
    })
    await refreshSnapshot()
    await loadTurns()
    if (activeTurnId.value) await connect(activeTurnId.value, timeline.value.lastSeq)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '取消失败。'
  }
}

async function removeTurn() {
  if (!activeTurnId.value) return
  try {
    await teachingRuntimeApi.remove(activeTurnId.value)
    snapshot.value = null
    timeline.value = createTimeline()
    await loadTurns()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '删除失败。'
  }
}

function reconnect() {
  if (!activeTurnId.value) return
  void connect(activeTurnId.value, timeline.value.lastSeq)
}

onMounted(loadCourses)
onBeforeUnmount(() => abortController?.abort())
</script>

<template>
  <div class="aly-page">
    <div class="aly-container runtime-page">
      <header class="page-head course-heading">
        <div>
          <h1 class="page-title">教学运行时 <span class="p3-badge">P4</span></h1>
          <p class="page-sub">
            持久只读教学骨架：协调者按目标、证据和假设选择下一步，可按需委托诊断/辅导/规划。
            这里不创建任务、不判分、不写掌握度；正式写入留给 P5。
          </p>
        </div>
        <div class="page-actions">
          <label class="course-select">
            <span>课程</span>
            <select v-model.number="courseId" @change="changeCourse">
              <option v-for="course in courses" :key="course.course_id" :value="course.course_id">
                {{ course.course_name }}
              </option>
            </select>
          </label>
          <button class="aly-btn-ghost" :disabled="loading" @click="loadTurns">刷新回合</button>
          <button class="aly-btn-ghost" :disabled="!activeTurnId" @click="reconnect">重连事件</button>
        </div>
      </header>

      <p v-if="error" class="runtime-error" role="alert">{{ error }}</p>

      <div class="runtime-grid">
        <aside class="runtime-side aly-panel">
          <div class="side-head">
            <h2>本课程回合</h2>
            <span>{{ turns.length }}</span>
          </div>
          <button
            v-for="turn in turns" :key="turn.turn_id" class="turn-row"
            :class="{ active: turn.turn_id === activeTurnId }"
            @click="selectTurn(turn.turn_id)"
          >
            <span class="turn-status" :data-status="turn.status">{{ turn.status }}</span>
            <span class="turn-message">{{ turn.message || turn.kind }}</span>
            <span class="turn-time">{{ formatTime(turn.created_at) }}</span>
          </button>
          <p v-if="!turns.length" class="side-empty">还没有回合。右侧发送一个只读动作开始验证。</p>
        </aside>

        <main class="runtime-main">
          <section class="aly-panel composer">
            <div class="composer-head">
              <div>
                <h2>发送只读动作</h2>
                <p>显式动作不靠消息关键词猜工具；自由文本交给 P4 协调者，仍不写正式账本。</p>
              </div>
              <span class="mono">{{ connected ? '事件流已连接' : '事件流未连接' }}</span>
            </div>
            <div class="composer-row">
              <select v-model="selectedKind" aria-label="只读动作">
                <option v-for="option in commandOptions" :key="option.value" :value="option.value">
                  {{ option.label }}
                </option>
              </select>
              <input v-model="message" maxlength="4000" placeholder="给本轮的消息或备注（可选）" @keyup.enter="send" />
              <button class="aly-btn" :disabled="sending" @click="send">
                {{ sending ? '发送中…' : '发送' }}
              </button>
            </div>
            <div v-if="selectedKind === 'formal'" class="args-row formal-form">
              <label>正式命令</label>
              <div class="formal-grid">
                <select v-model="formalFields.action" aria-label="正式命令动作">
                  <option value="start">start 开始任务</option>
                  <option value="confirm_goal">confirm_goal 确认目标</option>
                  <option value="confirm">confirm 确认安排</option>
                  <option value="resume">resume 继续</option>
                  <option value="pause">pause 暂停</option>
                  <option value="end">end 结束</option>
                  <option value="submit">submit 提交作答</option>
                  <option value="help">help 求助</option>
                  <option value="replace">replace 换题</option>
                  <option value="retry_practice">retry_practice 补练</option>
                </select>
                <input v-model="formalFields.run_id" placeholder="run_id（run 动作）" />
                <input v-model="formalFields.attempt_id" placeholder="attempt_id（submit/help/replace）" />
                <input v-model="formalFields.goal_session_id" placeholder="goal_session_id（confirm_goal/start）" />
                <input v-model="formalFields.expected_version" inputmode="numeric" placeholder="expected_version" />
                <input v-model="formalFields.expected_turn" inputmode="numeric" placeholder="expected_turn（目标）" />
                <input v-model="formalFields.decision_id" placeholder="decision_id（confirm）" />
                <input v-model="formalFields.answer" placeholder="answer（submit）" />
                <input v-model="formalFields.action_option_id" placeholder="action_option_id（可选）" />
                <input v-model="formalFields.method" placeholder="method（可选）" />
              </div>
              <span class="hint">{{ currentHint }}</span>
            </div>
            <div v-else-if="selectedKind !== 'auto' && selectedKind !== 'note'" class="args-row">
              <label>动作参数（JSON）</label>
              <textarea v-model="argsText" rows="3" spellcheck="false" />
              <span class="hint">{{ currentHint }}</span>
            </div>
          </section>

          <section v-if="teachingState" class="aly-panel teaching-state">
            <div class="state-head">
              <div>
                <h2>教学状态 <span class="mono">v{{ teachingState.version }}</span></h2>
                <p>{{ goalText }} · {{ goalScope }}</p>
                <p class="hint">任务绑定：{{ taskBinding }}</p>
              </div>
              <span class="strategy-pill">{{ strategyIntent }}</span>
            </div>
            <p v-if="strategyRationale" class="strategy-reason">{{ strategyRationale }}</p>
            <div class="teaching-grid">
              <div>
                <h3>有效约束</h3>
                <ul v-if="activeConstraints.length">
                  <li v-for="item in activeConstraints" :key="item.id">{{ item.text }}</li>
                </ul>
                <p v-else class="hint">暂无约束。</p>
              </div>
              <div>
                <h3>假设</h3>
                <ul v-if="teachingState.hypotheses.length">
                  <li v-for="item in teachingState.hypotheses" :key="item.id">
                    <span class="hypo-status" :data-status="item.status">{{ item.status }}</span>
                    {{ item.claim }}
                  </li>
                </ul>
                <p v-else class="hint">还没有提出假设。</p>
              </div>
              <div>
                <h3>证据与预算</h3>
                <p class="hint">证据 {{ teachingState.evidence.length }} 条 · 模型 {{ teachingState.budget.model_calls ?? 0 }} · 专家 {{ teachingState.budget.expert_calls ?? 0 }} · 工具 {{ teachingState.budget.tool_calls ?? 0 }}</p>
                <p class="hint">token {{ teachingState.budget.tokens ?? 0 }} · 费用 {{ teachingState.budget.cost_usd == null ? '未知' : teachingState.budget.cost_usd }}</p>
              </div>
            </div>
            <div v-if="snapshot?.expert_calls?.length" class="expert-list">
              <h3>专家步骤</h3>
              <p v-for="call in snapshot.expert_calls" :key="String(call.id)" class="hint">
                {{ call.role }} · {{ call.purpose }} · {{ call.status }}
                <span v-if="call.error_code">（{{ call.error_code }}）</span>
              </p>
            </div>
          </section>

          <section v-if="snapshot" class="aly-panel runtime-state">
            <div class="state-head">
              <div>
                <h2>当前回合 <span class="mono">{{ snapshot.turn_id.slice(0, 18) }}…</span></h2>
                <p class="mono">{{ snapshot.conversation_id }} · revision {{ snapshot.revision }} · generation {{ snapshot.generation }}</p>
              </div>
              <div class="state-actions">
                <span class="status-pill" :data-status="timeline.status">{{ statusLabel }}</span>
                <button v-if="snapshot.execution_id && !['finished', 'failed', 'cancelled'].includes(timeline.status)"
                        class="aly-btn-ghost danger" @click="cancelTurn">取消执行</button>
                <button v-if="['finished', 'failed', 'cancelled'].includes(timeline.status)"
                        class="aly-btn-ghost" @click="removeTurn">删除回合</button>
              </div>
            </div>

            <div v-if="timeline.text" class="answer-box">
              <h3>运行时输出</h3>
              <p>{{ timeline.text }}</p>
            </div>

            <div v-if="timeline.wait && timeline.wait.status === 'open' && !['finished', 'failed', 'cancelled'].includes(timeline.status)" class="wait-box">
              <h3>等待学生补充</h3>
              <p>{{ timeline.wait.prompt || '请补充继续所需的信息。' }}</p>
              <div class="wait-row">
                <select v-model="answerKind" aria-label="回答类型">
                  <option value="text">文字补充</option>
                  <option value="prediction">预测（可填 JSON）</option>
                  <option value="condition_correction">条件更正</option>
                  <option value="choice">选择</option>
                </select>
                <input v-model="waitAnswer" maxlength="4000" placeholder="输入补充内容后继续" @keyup.enter="resumeWait" />
                <button class="aly-btn" :disabled="sending || !waitAnswer.trim()" @click="resumeWait">继续</button>
              </div>
              <span class="hint mono">wait {{ timeline.wait.wait_id }} · revision {{ snapshot.revision }}</span>
            </div>

            <div v-if="timeline.error" class="error-box">
              <h3>错误事件</h3>
              <pre>{{ JSON.stringify(timeline.error, null, 2) }}</pre>
            </div>

            <div v-if="formalEffect" class="answer-box formal-effect" :data-status="String(formalEffect.status || '')">
              <h3>正式命令结果</h3>
              <p class="mono">
                {{ formalEffect.action || '—' }} · {{ formalEffect.status || '—' }}
                <span v-if="formalEffect.target_ref"> · {{ formalEffect.target_ref }}</span>
              </p>
              <p v-if="formalEffect.error_code" class="error-text">
                {{ formalEffect.error_code }}：{{ formalEffect.error_message || '正式命令未执行' }}
              </p>
              <pre v-if="formalEffect.result">{{ JSON.stringify(formalEffect.result, null, 2) }}</pre>
            </div>

            <div v-if="timeline.artifacts.length" class="artifact-list">
              <h3>只读产物</h3>
              <article v-for="artifact in timeline.artifacts" :key="artifact.artifact_id" class="artifact">
                <header>
                  <strong>{{ artifact.type }}</strong>
                  <span class="mono">{{ artifact.status }}</span>
                </header>
                <pre>{{ JSON.stringify(artifact.data, null, 2) }}</pre>
              </article>
            </div>

            <div class="event-log">
              <h3>事件（按 seq 去重归并）</h3>
              <ol>
                <li v-for="event in timeline.events" :key="event.id || event.seq">
                  <span class="mono">#{{ event.seq }}</span>
                  <strong>{{ event.type }}</strong>
                  <span v-if="event.execution_id" class="mono">exec {{ event.execution_id.slice(0, 12) }}…</span>
                </li>
              </ol>
            </div>
          </section>

          <section v-else class="aly-panel empty-state">
            <p>从左侧选择一个回合，或发送一个只读动作。</p>
            <p class="hint">验收建议：先发 <code>find_reference</code> 且不填 query，观察等待；补充 BFS 后恢复；再发一条 note 并取消/重连。</p>
          </section>
        </main>
      </div>
    </div>
  </div>
</template>

<style scoped>
.runtime-page { display: flex; flex-direction: column; gap: 16px; }
.page-head { display: flex; justify-content: space-between; gap: 18px; align-items: flex-start; }
.page-title { margin: 0; font-size: 28px; }
.page-sub { margin: 8px 0 0; color: var(--text-secondary); max-width: 760px; line-height: 1.65; }
.page-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.p3-badge { font-size: 12px; padding: 2px 8px; border: 1px solid var(--accent-border); border-radius: 999px; color: var(--accent); vertical-align: middle; }
.course-select { display: flex; align-items: center; gap: 8px; color: var(--text-secondary); font-size: 13px; }
.course-select select, .composer select, .composer input, .args-row textarea, .wait-row input {
  background: var(--bg-content); color: var(--text-primary); border: 1px solid var(--border-strong);
  border-radius: 8px; padding: 9px 11px; font: inherit;
}
.runtime-error { margin: 0; padding: 10px 12px; border: 1px solid var(--danger, #e05252); border-radius: 8px; color: var(--danger, #e05252); background: rgba(224, 82, 82, .08); }
.runtime-grid { display: grid; grid-template-columns: 280px minmax(0, 1fr); gap: 16px; align-items: start; }
.runtime-side { padding: 12px; display: flex; flex-direction: column; gap: 8px; max-height: 70vh; overflow: auto; }
.side-head { display: flex; justify-content: space-between; align-items: center; padding: 2px 4px 8px; }
.side-head h2 { margin: 0; font-size: 15px; }
.side-head span { color: var(--text-tertiary); font-size: 12px; }
.turn-row { text-align: left; background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 9px; color: var(--text-secondary); cursor: pointer; display: grid; gap: 4px; }
.turn-row:hover, .turn-row.active { background: var(--bg-content); border-color: var(--border-strong); }
.turn-row.active { border-color: var(--accent-border); }
.turn-status { font-size: 11px; text-transform: uppercase; letter-spacing: .05em; color: var(--text-tertiary); }
.turn-status[data-status="finished"] { color: #56c08d; }
.turn-status[data-status="waiting"] { color: #e0b34c; }
.turn-status[data-status="failed"], .turn-status[data-status="cancelled"] { color: #e07a7a; }
.turn-message { color: var(--text-primary); font-size: 13px; line-height: 1.45; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.turn-time { color: var(--text-tertiary); font-size: 11px; }
.side-empty { color: var(--text-tertiary); font-size: 12px; line-height: 1.6; padding: 8px; }
.runtime-main { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.composer { padding: 16px; display: flex; flex-direction: column; gap: 12px; }
.composer-head, .state-head { display: flex; justify-content: space-between; gap: 14px; align-items: flex-start; }
.composer-head h2, .state-head h2 { margin: 0; font-size: 17px; }
.composer-head p, .state-head p { margin: 5px 0 0; color: var(--text-tertiary); font-size: 12px; line-height: 1.55; }
.composer-row { display: grid; grid-template-columns: 220px minmax(0, 1fr) auto; gap: 10px; }
.args-row { display: grid; gap: 6px; }
.args-row label { color: var(--text-secondary); font-size: 12px; }
.args-row textarea { width: 100%; resize: vertical; font-family: ui-monospace, monospace; font-size: 12px; }
.formal-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
.formal-grid select, .formal-grid input { min-width: 0; }
.formal-effect[data-status="failed"] { border-left: 2px solid #e07a7a; padding-left: 10px; }
.error-text { color: #e07a7a !important; }
.hint { color: var(--text-tertiary); font-size: 12px; line-height: 1.55; }
.runtime-state { padding: 16px; display: flex; flex-direction: column; gap: 16px; }
.teaching-state { padding: 14px 16px; display: flex; flex-direction: column; gap: 10px; }
.teaching-state h2, .teaching-state h3 { margin: 0; }
.teaching-state h3 { font-size: 13px; color: var(--text-secondary); margin-bottom: 6px; }
.teaching-state ul { margin: 0; padding-left: 18px; display: grid; gap: 5px; color: var(--text-secondary); font-size: 12px; line-height: 1.55; }
.teaching-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.strategy-pill { padding: 4px 10px; border-radius: 999px; border: 1px solid var(--accent-border); color: var(--accent); font-size: 12px; }
.strategy-reason { margin: 0; color: var(--text-secondary); font-size: 12px; line-height: 1.6; }
.hypo-status { font-size: 10px; text-transform: uppercase; letter-spacing: .04em; color: var(--text-tertiary); margin-right: 6px; }
.hypo-status[data-status="supported"] { color: #56c08d; }
.hypo-status[data-status="refuted"], .hypo-status[data-status="stale"] { color: #e07a7a; }
.expert-list { border-top: 1px solid var(--border-subtle); padding-top: 10px; }
.state-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.status-pill { padding: 4px 10px; border-radius: 999px; border: 1px solid var(--border-strong); color: var(--text-secondary); font-size: 12px; }
.status-pill[data-status="finished"] { color: #56c08d; border-color: rgba(86, 192, 141, .35); }
.status-pill[data-status="waiting"] { color: #e0b34c; border-color: rgba(224, 179, 76, .35); }
.status-pill[data-status="failed"], .status-pill[data-status="cancelled"] { color: #e07a7a; border-color: rgba(224, 122, 122, .35); }
.answer-box, .wait-box, .error-box, .artifact-list, .event-log { border-top: 1px solid var(--border-subtle); padding-top: 12px; }
.answer-box h3, .wait-box h3, .error-box h3, .artifact-list h3, .event-log h3 { margin: 0 0 8px; font-size: 14px; }
.answer-box p, .wait-box p { margin: 0; white-space: pre-wrap; line-height: 1.7; color: var(--text-primary); }
.wait-box { border: 1px solid rgba(224, 179, 76, .35); background: rgba(224, 179, 76, .06); border-radius: 10px; padding: 12px; }
.wait-row { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 8px; margin-top: 10px; }
.error-box { color: #e07a7a; }
pre { margin: 0; white-space: pre-wrap; word-break: break-word; font-size: 12px; line-height: 1.55; color: var(--text-secondary); }
.artifact-list { display: flex; flex-direction: column; gap: 8px; }
.artifact { background: var(--bg-content); border: 1px solid var(--border-subtle); border-radius: 8px; padding: 10px; }
.artifact header { display: flex; justify-content: space-between; gap: 10px; margin-bottom: 6px; }
.event-log ol { margin: 0; padding-left: 20px; display: grid; gap: 5px; }
.event-log li { color: var(--text-secondary); font-size: 12px; display: flex; gap: 8px; align-items: baseline; }
.event-log strong { color: var(--text-primary); font-weight: 600; }
.mono { font-family: ui-monospace, monospace; color: var(--text-tertiary); font-size: 11px; }
.empty-state { padding: 24px; color: var(--text-secondary); line-height: 1.7; }
.danger { color: #e07a7a; border-color: rgba(224, 122, 122, .35); }
@media (max-width: 900px) {
  .runtime-grid { grid-template-columns: 1fr; }
  .runtime-side { max-height: none; }
  .composer-row { grid-template-columns: 1fr; }
  .teaching-grid { grid-template-columns: 1fr; }
  .wait-row { grid-template-columns: 1fr; }
  .page-head { flex-direction: column; }
}
</style>
