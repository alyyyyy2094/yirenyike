<template>
  <div class="agentarts-page aly-font">
    <header class="demo-header">
      <div class="course-heading">
        <p class="eyebrow">AgentArts 竞赛演示</p>
        <h1>数据结构 · Agent 学习对话</h1>
        <p class="sub">课程 1 · 演示学生：{{ studentLabel }}</p>
      </div>
      <div class="header-actions">
        <span class="provider-badge"><span class="pulse" aria-hidden="true" />AgentArts 提供</span>
        <button v-if="lastAssistant" class="ghost-button" type="button" @click="openDetail(lastAssistant)">
          运行详情
        </button>
        <button class="ghost-button" type="button" :disabled="messages.length === 0 || loading" @click="clearConversation">
          清空对话
        </button>
      </div>
    </header>

    <section class="quick-bar" aria-label="演示快捷问题">
      <span class="quick-label">快捷提问</span>
      <button
        v-for="question in AGENTARTS_QUICK_QUESTIONS"
        :key="question"
        class="quick-chip"
        type="button"
        :disabled="loading"
        @click="askQuick(question)"
      >
        {{ question }}
      </button>
      <span class="quick-divider" aria-hidden="true" />
      <button
        v-for="question in AGENTARTS_TASK_QUESTIONS"
        :key="question"
        class="quick-chip quick-chip-task"
        type="button"
        :disabled="loading"
        @click="askQuick(question)"
      >
        {{ question }}
      </button>
      <span class="quick-divider" aria-hidden="true" />
      <button
        v-for="question in AGENTARTS_VISUAL_QUESTIONS"
        :key="question"
        class="quick-chip quick-chip-visual"
        type="button"
        :disabled="loading"
        @click="askQuick(question)"
      >
        {{ question }}
      </button>
      <details class="more-visuals">
        <summary>更多图示</summary>
        <div class="more-visual-chips">
          <button
            v-for="question in AGENTARTS_MORE_VISUAL_QUESTIONS"
            :key="question"
            class="quick-chip quick-chip-visual"
            type="button"
            :disabled="loading"
            @click="askQuick(question)"
          >
            {{ question }}
          </button>
        </div>
      </details>
      <span class="quick-hint">点击直接提问</span>
    </section>

    <div class="messages-shell">
      <main ref="messagesRef" class="messages" aria-live="polite">
        <div v-if="messages.length === 0" class="empty-state">
          <p class="empty-title">开始一段有依据的学习对话</p>
          <p class="empty-copy">
            证据、演算、教材原文和完整辅导都由 AgentArts 高代码运行时编排；
            回答下方会列出本次调用的工具与来源。
          </p>
          <ul class="empty-points">
            <li>读取你本人 6.3 的学习证据</li>
            <li>按步骤演算 BFS 队列</li>
            <li>先看证据，再讲解考点</li>
          </ul>
        </div>

        <article v-for="turn in messages" :key="turn.id" class="turn" :class="turn.role">
          <div class="turn-meta">
            <span>{{ turn.role === 'user' ? '我' : 'AgentArts' }}</span>
            <time v-if="turn.role === 'assistant' && turn.elapsedMs">{{ turn.elapsedMs }} ms</time>
          </div>
          <div
            class="bubble"
            :class="{
              'bubble-error': turn.status === 'error',
              'bubble-cancelled': turn.status === 'cancelled',
              'bubble-pending': turn.status === 'pending',
            }"
          >
            <p v-if="turn.role === 'user'" class="user-text">{{ turn.content }}</p>
            <template v-else>
              <div v-if="turn.status === 'pending'" class="typing" aria-label="AgentArts 正在回答">
                <span class="dot" /><span class="dot" /><span class="dot" />
              </div>
              <LearningMarkdown v-else-if="turn.content" :content="turn.content" />

              <div v-if="turn.visual" class="visual-card">
                <GraphDiagram
                  v-if="turn.visual.kind === 'graph'"
                  :graph="graphOf(turn.visual)"
                  :active="turn.visual.active"
                  :label="turn.visual.label || '演算图'"
                />
                <LearningTree
                  v-else-if="turn.visual.kind === 'tree' && !turn.visual.multiway"
                  :diagram="treeOf(turn.visual)"
                  :label="turn.visual.label || '树图'"
                />
                <AgentArtsTree
                  v-else-if="turn.visual.kind === 'tree'"
                  :visual="turn.visual"
                />
                <AgentArtsSequence
                  v-else-if="turn.visual.kind === 'sequence'"
                  :visual="turn.visual"
                />
                <AgentArtsTable
                  v-else-if="turn.visual.kind === 'table'"
                  :visual="turn.visual"
                />
                <AgentArtsHash
                  v-else-if="turn.visual.kind === 'hash'"
                  :visual="turn.visual"
                />
                <AgentArtsMatrix
                  v-else-if="turn.visual.kind === 'matrix'"
                  :visual="turn.visual"
                />
                <p v-if="turn.visual.caption" class="visual-caption">{{ turn.visual.caption }}</p>
              </div>

              <div v-if="turn.status !== 'pending'" class="answer-foot">
                <span class="provider-note">
                  {{ turn.status === 'success' ? '本次回答由 AgentArts 提供' : '本次请求未完成' }}
                </span>
                <button class="link-button" type="button" @click="openDetail(turn)">运行详情</button>
              </div>

              <div v-if="turn.actions.length" class="task-actions">
                <button
                  v-for="action in turn.actions"
                  :key="action.run_id + action.label"
                  class="task-action"
                  type="button"
                  @click="emit('open-task', action.run_id)"
                >
                  {{ action.label || `打开教学任务${action.goal ? `：${action.goal}` : ''}` }}
                </button>
              </div>

              <div v-if="turn.toolCalls.length" class="evidence-row">
                <span class="evidence-label">工具</span>
                <span
                  v-for="tool in turn.toolCalls"
                  :key="tool.name + String(tool.error)"
                  class="tool-chip"
                  :class="{ 'tool-chip-error': tool.error }"
                >
                  {{ tool.name }}
                </span>
              </div>
              <div v-if="turn.sources.length" class="evidence-row">
                <span class="evidence-label">来源</span>
                <span v-for="source in turn.sources" :key="source" class="source-chip">{{ source }}</span>
              </div>
              <p v-else-if="turn.status === 'success'" class="empty-source">本轮未返回来源</p>
            </template>
          </div>
        </article>
      </main>
    </div>

    <ChatInput :loading="loading" @send="sendQuestion" @cancel="cancelCurrentRun" />

    <div v-if="detailTurn" class="drawer-backdrop" @click.self="closeDetail">
      <aside class="runtime-drawer" role="dialog" aria-modal="true" aria-labelledby="runtime-title">
        <header class="drawer-head">
          <div>
            <p class="eyebrow">运行详情</p>
            <h2 id="runtime-title">AgentArts 本次回答</h2>
          </div>
          <button class="close-button" type="button" aria-label="关闭运行详情" @click="closeDetail">×</button>
        </header>
        <dl class="runtime-list">
          <div v-for="row in detailRows" :key="row.label" class="runtime-row">
            <dt>{{ row.label }}</dt>
            <dd>{{ row.value }}</dd>
          </div>
        </dl>
        <p class="drawer-note">
          只展示工具名、公开来源和运行状态；不展示模型思维链、系统提示词、令牌或完整后端载荷。
        </p>
      </aside>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import ChatInput from '@/components/ChatInput.vue'
import LearningMarkdown from '@/features/learning-runs/LearningMarkdown.vue'
import GraphDiagram from '@/features/learning-runs/GraphDiagram.vue'
import LearningTree from '@/features/learning-runs/LearningTree.vue'
import AgentArtsSequence from './AgentArtsSequence.vue'
import AgentArtsTable from './AgentArtsTable.vue'
import AgentArtsTree from './AgentArtsTree.vue'
import AgentArtsHash from './AgentArtsHash.vue'
import AgentArtsMatrix from './AgentArtsMatrix.vue'
import { useAuthStore } from '@/stores/auth'
import type { LearningTreeDiagram } from '@/api/learningRuns'
import {
  agentArtsErrorMessage,
  newAgentArtsSessionId,
  sendAgentArtsMessage,
  type AgentArtsGraphVisual,
  type AgentArtsTreeVisual,
} from '@/api/agentarts'
import {
  AGENTARTS_MORE_VISUAL_QUESTIONS,
  AGENTARTS_QUICK_QUESTIONS,
  AGENTARTS_TASK_QUESTIONS,
  AGENTARTS_VISUAL_QUESTIONS,
  agentArtsRuntimeRows,
  assistantTurnFromResponse,
  createAgentArtsTurn,
  type AgentArtsTurn,
} from './agentartsDemo'

const SESSION_KEY = 'agentarts-demo-session-id'
const emit = defineEmits<{ 'open-task': [runId: string] }>()
const auth = useAuthStore()
const messages = ref<AgentArtsTurn[]>([])
const loading = ref(false)
const sessionId = ref(readSessionId())
const messagesRef = ref<HTMLElement | null>(null)
const detailTurn = ref<AgentArtsTurn | null>(null)
let controller: AbortController | null = null
let cancelled = false

const studentLabel = computed(() => auth.user?.name || '当前登录学生')
const lastAssistant = computed(() => [...messages.value]
  .reverse()
  .find(turn => turn.role === 'assistant' && turn.status !== 'pending') ?? null)
const detailRows = computed(() => detailTurn.value ? agentArtsRuntimeRows(detailTurn.value) : [])

function graphOf(visual: AgentArtsGraphVisual) {
  return {
    nodes: visual.nodes,
    directed: visual.directed,
    edges: visual.edges.map(edge => ({
      source: edge.source,
      target: edge.target,
      ...(typeof edge.weight === 'number' ? { weight: edge.weight } : {}),
    })),
  }
}

function treeOf(visual: AgentArtsTreeVisual): LearningTreeDiagram {
  return {
    kind: 'binary_tree',
    root: visual.tree_root,
    nodes: visual.tree_nodes.map(node => ({ id: node.id, label: node.label || '' })),
    edges: visual.tree_edges.map(edge => ({ from: edge.source, to: edge.target, label: edge.label || '' })),
  }
}

function readSessionId(): string {
  try {
    const saved = sessionStorage.getItem(SESSION_KEY)?.trim() || ''
    if (/^[A-Za-z0-9._:-]{1,48}$/.test(saved)) return saved
  } catch {
    // 隐私模式下 sessionStorage 可能不可用，退回内存会话。
  }
  return newAgentArtsSessionId()
}

function writeSessionId(value: string) {
  try {
    sessionStorage.setItem(SESSION_KEY, value)
  } catch {
    // 同上；写失败不影响本次演示。
  }
}

async function scrollToLatest() {
  await nextTick()
  const element = messagesRef.value
  if (element) element.scrollTop = element.scrollHeight
}

async function askQuick(question: string) {
  if (loading.value) return
  await sendQuestion(question)
}

async function sendQuestion(text: string) {
  const question = text.trim()
  if (!question || loading.value) return

  messages.value.push(createAgentArtsTurn('user', question))
  messages.value.push(createAgentArtsTurn('assistant'))
  const assistantIndex = messages.value.length - 1
  loading.value = true
  cancelled = false
  controller = new AbortController()
  const started = performance.now()
  await scrollToLatest()

  try {
    const response = await sendAgentArtsMessage(question, sessionId.value, controller.signal)
    const elapsedMs = Math.round(performance.now() - started)
    const completed = assistantTurnFromResponse(response, elapsedMs)
    completed.id = messages.value[assistantIndex].id
    messages.value[assistantIndex] = completed
    if (response.session_id) {
      sessionId.value = response.session_id
      writeSessionId(sessionId.value)
    }
  } catch (error) {
    const elapsedMs = Math.round(performance.now() - started)
    messages.value[assistantIndex] = {
      ...messages.value[assistantIndex],
      content: cancelled ? '已取消本次请求。' : agentArtsErrorMessage(error),
      status: cancelled ? 'cancelled' : 'error',
      elapsedMs,
    }
  } finally {
    loading.value = false
    controller = null
    await scrollToLatest()
  }
}

function cancelCurrentRun() {
  if (!loading.value) return
  cancelled = true
  controller?.abort()
}

function clearConversation() {
  if (loading.value) return
  messages.value = []
  detailTurn.value = null
  sessionId.value = newAgentArtsSessionId()
  writeSessionId(sessionId.value)
}

function openDetail(turn: AgentArtsTurn) {
  if (turn.role !== 'assistant' || turn.status === 'pending') return
  detailTurn.value = turn
}

function closeDetail() {
  detailTurn.value = null
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') closeDetail()
}

onMounted(() => {
  writeSessionId(sessionId.value)
  window.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  controller?.abort()
})

watch(
  () => [messages.value.length, messages.value[messages.value.length - 1]?.content.length ?? 0],
  () => void scrollToLatest(),
)
</script>

<style scoped lang="scss">
.agentarts-page {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--bg-primary);
  color: var(--text-secondary);
}
.demo-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
  padding: 15px var(--page-gutter) 13px;
  border-bottom: 1px solid var(--bg-divider);
}
.eyebrow {
  margin: 0 0 5px;
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 750;
  letter-spacing: .12em;
  text-transform: uppercase;
}
.course-heading h1 {
  margin: 0;
  color: var(--text-primary);
  font-size: 21px;
  line-height: 1.3;
}
.sub {
  margin: 5px 0 0;
  color: var(--text-tertiary);
  font-size: 12px;
}
.header-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}
.provider-badge {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 31px;
  padding: 0 11px;
  border: 1px solid var(--accent-border);
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--color-primary);
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}
.pulse {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
  box-shadow: 0 0 0 3px color-mix(in srgb, currentColor 18%, transparent);
}
.ghost-button,
.quick-chip,
.link-button,
.close-button {
  border: 1px solid var(--bg-divider);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  font: inherit;
}
.ghost-button {
  min-height: 31px;
  padding: 0 11px;
  border-radius: 8px;
  font-size: 12px;
}
.ghost-button:hover:not(:disabled) { background: var(--accent-soft); color: var(--color-primary); }
.ghost-button:disabled { opacity: .45; cursor: not-allowed; }
.quick-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px var(--page-gutter);
  border-bottom: 1px solid var(--bg-divider);
  flex-wrap: wrap;
}
.quick-label {
  flex: 0 0 auto;
  color: var(--text-tertiary);
  font-size: 11px;
  font-weight: 750;
}
.quick-chip {
  flex: 0 0 auto;
  min-height: 29px;
  padding: 0 10px;
  border-radius: 999px;
  background: var(--bg-secondary);
  color: var(--text-secondary);
  font-size: 12px;
  white-space: nowrap;
}
.quick-chip:hover:not(:disabled) { border-color: var(--accent-border); color: var(--color-primary); }
.quick-chip:disabled { opacity: .5; cursor: not-allowed; }
.quick-divider {
  flex: 0 0 auto;
  width: 1px;
  height: 18px;
  background: var(--bg-divider);
}
.quick-chip-task {
  border-color: var(--accent-border);
  background: var(--accent-soft);
  color: var(--color-primary);
}
.quick-chip-visual {
  border-color: color-mix(in srgb, #6b7cff 45%, var(--bg-divider));
  background: color-mix(in srgb, #6b7cff 10%, transparent);
  color: #5363d8;
}
.more-visuals {
  flex: 0 0 auto;
  position: relative;
}
.more-visuals summary {
  min-height: 29px;
  padding: 5px 10px;
  border: 1px dashed var(--bg-divider);
  border-radius: 999px;
  color: var(--text-secondary);
  cursor: pointer;
  font-size: 12px;
  list-style: none;
}
.more-visuals summary::-webkit-details-marker { display: none; }
.more-visuals[open] summary { border-color: var(--accent-border); color: var(--color-primary); }
.more-visual-chips {
  position: absolute;
  z-index: 20;
  top: calc(100% + 6px);
  left: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: max-content;
  max-width: min(620px, 80vw);
  padding: 8px;
  border: 1px solid var(--bg-divider);
  border-radius: 10px;
  background: var(--bg-primary);
  box-shadow: 0 14px 32px rgba(0, 0, 0, .2);
}
.more-visual-chips .quick-chip { justify-content: flex-start; text-align: left; white-space: normal; }
.quick-hint {
  flex: 0 0 auto;
  color: var(--text-tertiary);
  font-size: 11px;
}
.messages-shell { flex: 1; min-height: 0; display: flex; justify-content: center; }
.messages {
  width: 100%;
  max-width: 1120px;
  min-height: 0;
  overflow-y: auto;
  padding: 24px var(--page-gutter) 34px;
  scrollbar-gutter: stable;
}
.empty-state {
  max-width: 620px;
  margin: 7vh auto 0;
  text-align: center;
}
.empty-title { margin: 0; color: var(--text-primary); font-size: 23px; font-weight: 720; }
.empty-copy { margin: 11px auto 0; color: var(--text-tertiary); font-size: 13px; line-height: 1.8; }
.empty-points {
  display: inline-flex;
  flex-direction: column;
  gap: 6px;
  margin: 18px 0 0;
  padding: 0;
  color: var(--text-secondary);
  font-size: 12px;
  list-style: none;
  text-align: left;
}
.empty-points li::before { content: '·'; margin-right: 8px; color: var(--color-primary); }
.turn { display: flex; flex-direction: column; gap: 6px; margin-bottom: 20px; }
.turn.user { align-items: flex-end; }
.turn-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--text-tertiary);
  font-size: 11px;
  font-weight: 650;
}
.turn.assistant .turn-meta { color: var(--color-primary); }
.bubble {
  width: 100%;
  max-width: 860px;
  padding: 15px 17px;
  border: 1px solid var(--bg-divider);
  border-radius: 13px;
  background: var(--bg-secondary);
}
.turn.user .bubble {
  max-width: min(720px, 88%);
  border-color: var(--accent-border);
  background: var(--accent-soft);
}
.user-text { margin: 0; color: var(--text-primary); font-size: 14px; line-height: 1.75; white-space: pre-wrap; }
.bubble-pending { color: var(--text-tertiary); }
.bubble-error { border-color: color-mix(in srgb, var(--danger, #c0392b) 40%, var(--bg-divider)); }
.bubble-cancelled { opacity: .75; }
.bubble :deep(.learning-markdown) { max-width: none; margin: 0; }
.visual-card {
  margin-top: 12px;
  padding: 10px 10px 8px;
  border: 1px solid var(--bg-divider);
  border-radius: 10px;
  background: var(--bg-container);
  overflow-x: auto;
}
.visual-caption {
  margin: 6px 0 0;
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.6;
}
.typing { display: flex; gap: 5px; padding: 4px 0; }
.typing .dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--text-tertiary);
  animation: blink 1.15s infinite ease-in-out;
}
.typing .dot:nth-child(2) { animation-delay: .16s; }
.typing .dot:nth-child(3) { animation-delay: .32s; }
@keyframes blink { 0%, 80%, 100% { opacity: .25; } 40% { opacity: 1; } }
.answer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 13px;
  padding-top: 10px;
  border-top: 1px dashed var(--bg-divider);
}
.provider-note { color: var(--text-tertiary); font-size: 11px; }
.link-button {
  min-height: 26px;
  padding: 0 8px;
  border: 0;
  color: var(--color-primary);
  font-size: 12px;
  font-weight: 650;
}
.link-button:hover { text-decoration: underline; }
.task-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 11px;
}
.task-action {
  min-height: 31px;
  padding: 0 11px;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  background: var(--accent-soft);
  color: var(--color-primary);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 650;
}
.task-action:hover { text-decoration: underline; }
.evidence-row {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 10px;
}
.evidence-label {
  flex: 0 0 auto;
  padding-top: 3px;
  color: var(--text-tertiary);
  font-size: 11px;
  font-weight: 750;
}
.tool-chip,
.source-chip {
  display: inline-flex;
  min-height: 23px;
  align-items: center;
  padding: 0 8px;
  border-radius: 999px;
  font-size: 11px;
  line-height: 1.5;
}
.tool-chip {
  background: color-mix(in srgb, var(--color-primary) 12%, transparent);
  color: var(--color-primary);
  font-family: var(--font-mono, monospace);
}
.tool-chip-error { background: color-mix(in srgb, #c0392b 14%, transparent); color: #c0392b; }
.source-chip { background: var(--bg-container); color: var(--text-secondary); }
.empty-source { margin: 9px 0 0; color: var(--text-tertiary); font-size: 11px; }
.drawer-backdrop {
  position: fixed;
  z-index: 120;
  inset: 0;
  display: flex;
  justify-content: flex-end;
  background: var(--page-scrim);
}
.runtime-drawer {
  width: min(420px, 92vw);
  height: 100%;
  overflow-y: auto;
  padding: 20px;
  border-left: 1px solid var(--bg-divider);
  background: var(--bg-primary);
  box-shadow: -18px 0 45px rgba(0, 0, 0, .18);
}
.drawer-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; }
.drawer-head h2 { margin: 0; color: var(--text-primary); font-size: 18px; }
.close-button {
  width: 34px;
  height: 34px;
  border: 0;
  border-radius: 8px;
  color: var(--text-secondary);
  font-size: 24px;
  line-height: 1;
}
.close-button:hover { background: var(--accent-soft); color: var(--color-primary); }
.runtime-list { margin: 22px 0 0; }
.runtime-row + .runtime-row { margin-top: 14px; }
.runtime-row dt { color: var(--text-tertiary); font-size: 11px; font-weight: 750; }
.runtime-row dd { margin: 4px 0 0; color: var(--text-primary); font-size: 13px; line-height: 1.65; overflow-wrap: anywhere; }
.drawer-note {
  margin: 26px 0 0;
  padding-top: 14px;
  border-top: 1px solid var(--bg-divider);
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.7;
}
@media (max-width: 850px) {
  .demo-header { flex-direction: column; }
  .header-actions { justify-content: flex-start; }
  .quick-bar { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: thin; }
  .quick-hint { display: none; }
  .messages { padding-top: 18px; }
  .bubble { max-width: 100%; }
  .turn.user .bubble { max-width: 94%; }
}
</style>
