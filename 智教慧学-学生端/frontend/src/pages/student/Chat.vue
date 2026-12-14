<template>
  <div class="chat-page aly-font">
    <div class="chat-header course-heading">
      <div>
        <h1>AI 答疑</h1>
        <span class="mode-description">{{ currentModeDesc }}</span>
      </div>
      <div class="header-actions">
        <div class="mode-switch" role="tablist" aria-label="对话模式">
          <button
            v-for="m in MODES"
            :key="m.value"
            type="button"
            role="tab"
            class="mode-btn"
            :class="{ active: chatMode === m.value }"
            :aria-selected="chatMode === m.value"
            :title="m.desc"
            @click="chatMode = m.value"
          >
            {{ m.label }}
          </button>
        </div>
        <select
          v-if="chatMode === 'deep' && materials.length"
          v-model.number="selectedSourceId"
          class="source-select"
          title="深度解答的资料范围：指定后仅基于该资料回答并标注出处"
        >
          <option :value="0">全部资料（默认）</option>
          <option v-for="mt in materials" :key="mt.id" :value="mt.id">仅看：{{ mt.filename }}</option>
        </select>
        <button class="aly-btn-ghost" :disabled="messages.length === 0" @click="clearMessages">清空对话</button>
      </div>
    </div>

    <div class="chat-body">
      <div class="messages-shell">
        <div class="chat-messages " ref="messagesRef" @scroll="handleMessagesScroll">
          <div v-if="messages.length === 0" class="empty-state">
            <svg viewBox="0 0 24 24" class="empty-ico"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" /></svg>
            <p>有问题？先问 AI 答疑。</p>
            <p class="hint">适合快速问概念、查资料；需要带练或规划时，请去学习工作台。</p>
            <div class="suggest-row">
              <button v-for="q in suggestions" :key="q" class="suggest-chip" @click="fillQuestion(q)">{{ q }}</button>
            </div>
          </div>
          <ChatMessage
            v-for="msg in messages"
            :key="msg.id"
            :message="msg"
            :loading="loading && msg.id === lastMessageId"
            :suggesting="suggesting && msg.id === lastMessageId && msg.mode === 'agent'"
            @select-question="handleSelectQuestion"
          />
        </div>
        <transition name="jump">
          <button v-if="showJumpToLatest" class="jump-latest" type="button" @click="scrollToLatest(true)">
            返回最新
            <span aria-hidden="true">↓</span>
          </button>
        </transition>
      </div>

      <ChatSubgraphPanel
        :visible="subgraphPanelVisible"
        :hit-nodes="kgHitNodes"
        :active-index="activeKgHitIndex"
        :subgraphs="activeSubgraph"
        :loading="activeSubgraphLoading"
        :error="activeSubgraphError"
        @close="closeSubgraphPanel"
        @open="openSubgraphPanel"
        @select-page="selectKgHitPage"
        @retry="handleRetrySubgraph"
      />
    </div>

    <ChatInput ref="chatInputRef" :loading="loading" @send="handleSend" @cancel="cancelCurrentRun" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useChat, type ChatMode } from '@/composables/useChat'
import ChatMessage from '@/components/ChatMessage.vue'
import ChatInput from '@/components/ChatInput.vue'
import ChatSubgraphPanel from '@/components/ChatSubgraphPanel.vue'
import type { SuggestedQuestion } from '@/api/ai'
import { fetchMaterials, type MaterialItem } from '@/api/materials'

/** 三种对话模式：quick=简短直答，deep=结构化讲义，agent=工具循环（过程面板） */
const MODES: { value: ChatMode; label: string; desc: string }[] = [
  { value: 'quick', label: '快速回答', desc: '先给结论，简短不铺垫' },
  { value: 'deep', label: '深度解答', desc: '从定义到例子完整讲解，系统梳理不留死角' },
  { value: 'agent', label: 'Agent 智能体', desc: '自动查图谱/教材后作答，展示检索过程' },
]

/** 空态快捷提问（点击填入输入框） */
const suggestions = [
  '用通俗的语言解释二叉树的中序遍历',
  '帮我制定数据结构第一章的复习计划',
  '哈希冲突有哪些解决方法？各适用什么场景？',
  '栈和队列的区别，分别举一个应用场景',
]
const chatInputRef = ref<InstanceType<typeof ChatInput> | null>(null)

function fillQuestion(q: string) {
  chatInputRef.value?.setText(q)
}

const {
  messages,
  loading,
  sendMessage,
  cancelCurrentRun,
  clearMessages,
  chatMode,
  deepSourceIds,
  kgHitNodes,
  activeKgHitIndex,
  subgraphPanelVisible,
  closeSubgraphPanel,
  openSubgraphPanel,
  selectKgHitPage,
  subgraphs,
  subgraphLoading,
  subgraphErrors,
  extractSubgraphs,
  suggesting,
  selectSuggestedQuestion,
} = useChat()

// deep 指定资料问答：资料清单 + 选中范围（0 = 全部，默认）
const materials = ref<MaterialItem[]>([])
const selectedSourceId = ref(0)
const route = useRoute()
onMounted(async () => {
  try {
    const resp = await fetchMaterials()
    materials.value = resp.items
  } catch {
    materials.value = []
  }
  const initialQuestion = typeof route.query.q === 'string' ? route.query.q.trim() : ''
  if (initialQuestion) {
    await nextTick()
    chatInputRef.value?.setText(initialQuestion.slice(0, 500))
  }
})
watch(selectedSourceId, id => {
  deepSourceIds.value = id ? [id] : []
})

const currentModeDesc = computed(
  () => MODES.find(m => m.value === chatMode.value)?.desc ?? '',
)

const messagesRef = ref<HTMLElement>()
const nearBottom = ref(true)
const showJumpToLatest = ref(false)
const lastMessageId = computed(() => messages.value[messages.value.length - 1]?.id)
const activeSubgraph = computed(() => subgraphs.value[activeKgHitIndex.value] ?? null)
const activeSubgraphLoading = computed(() => subgraphLoading.value[activeKgHitIndex.value] ?? false)
const activeSubgraphError = computed(() => subgraphErrors.value[activeKgHitIndex.value] ?? null)

function handleSelectQuestion(question: SuggestedQuestion) {
  nearBottom.value = true
  showJumpToLatest.value = false
  selectSuggestedQuestion(question)
}

function handleSend(content: string) {
  nearBottom.value = true
  showJumpToLatest.value = false
  sendMessage(content)
  scrollToLatest(true)
}

function handleRetrySubgraph() {
  const hitNode = kgHitNodes.value[activeKgHitIndex.value]
  if (hitNode) extractSubgraphs(hitNode, activeKgHitIndex.value)
}

function handleMessagesScroll() {
  const element = messagesRef.value
  if (!element) return
  const distanceToBottom = element.scrollHeight - element.scrollTop - element.clientHeight
  nearBottom.value = distanceToBottom < 96
  if (nearBottom.value) showJumpToLatest.value = false
}

async function scrollToLatest(force = false) {
  await nextTick()
  const element = messagesRef.value
  if (!element) return
  if (!force && !nearBottom.value) {
    showJumpToLatest.value = true
    return
  }
  element.scrollTo({ top: element.scrollHeight, behavior: force ? 'smooth' : 'auto' })
  nearBottom.value = true
  showJumpToLatest.value = false
}

watch(
  () => messages.value.length,
  () => scrollToLatest(),
)

watch(
  () => {
    const last = messages.value[messages.value.length - 1]
    return [
      last?.content.length || 0,
      last?.agentRun?.steps.length || 0,
      last?.agentRun?.steps.map(step => step.status).join(',') || '',
      last?.suggestedQuestions?.length || 0,
    ]
  },
  () => scrollToLatest(),
)
</script>

<style scoped lang="scss">
.chat-page {
  height: 100%;
  display: flex;
  flex-direction: column;
  background: var(--bg-primary);
  color: var(--text-secondary);
}

.chat-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 13px var(--page-gutter);
  border-bottom: 1px solid var(--bg-divider);
  background: var(--bg-secondary);

  h1 {
    margin: 0;
    font-size: 15px;
    font-weight: 700;
    color: var(--text-primary);
  }
}

.mode-description {
  display: block;
  margin-top: 2px;
  color: var(--text-tertiary);
  font-size: 11px;
}

.source-select {
  max-width: 240px;
  padding: 6px 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--bg-divider);
  background: var(--bg-secondary);
  color: var(--text-primary);
  font-size: 12px;
}

.mode-switch {
  display: flex;
  gap: 2px;
  padding: 3px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: var(--bg-primary);

  .mode-btn {
    padding: 5px 14px;
    border: none;
    border-radius: 999px;
    background: transparent;
    font-size: 12px;
    font-weight: 600;
    font-family: var(--font-sans);
    color: var(--text-tertiary);
    cursor: pointer;
    transition: all 0.18s ease;

    &:hover {
      color: var(--text-primary);
    }

    &.active {
      background: var(--accent-soft);
      color: var(--color-primary);
    }
  }
}

.header-actions {
  display: flex;
  gap: 16px;
  align-items: center;
}

.chat-body {
  display: flex;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.messages-shell {
  position: relative;
  flex: 1;
  min-width: 0;
}

.chat-messages {
  height: 100%;
  overflow-y: auto;
  padding: 20px;
  box-sizing: border-box;
  scroll-behavior: smooth;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: var(--text-tertiary);

  .empty-ico {
    width: 48px;
    height: 48px;
    color: var(--bg-divider);
  }

  p {
    margin: 10px 0 0;
    font-size: 14px;
    color: var(--text-secondary);
  }

  .hint {
    font-size: 12px !important;
    color: var(--text-tertiary) !important;
  }

  .suggest-row {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 10px;
    max-width: 640px;
    margin-top: 18px;
  }

  .suggest-chip {
    padding: 8px 16px;
    border-radius: 999px;
    border: 1px solid var(--bg-divider);
    background: var(--bg-secondary);
    font-size: 12px;
    font-weight: 600;
    color: var(--text-secondary);
    transition: all 0.2s ease;

    &:hover {
      color: var(--color-primary);
      border-color: var(--accent-border);
      background: var(--accent-soft);
    }
  }
}

.jump-latest {
  position: absolute;
  left: 50%;
  bottom: 18px;
  transform: translateX(-50%);
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: var(--bg-secondary);
  color: var(--text-secondary);
  box-shadow: var(--content-shadow);
  cursor: pointer;
  font-size: 12px;
  font-family: var(--font-sans);
  transition: all 0.2s ease;

  &:hover {
    color: var(--color-primary);
    border-color: var(--accent-border);
  }
}

.jump-enter-active,
.jump-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}

.jump-enter-from,
.jump-leave-to {
  opacity: 0;
  transform: translate(-50%, 8px);
}

@media (max-width: 800px) {
  .chat-header {
    align-items: flex-start;
    gap: 8px;
  }

  .header-actions {
    gap: 8px;
    flex-wrap: wrap;
  }

  .mode-switch {
    width: 100%;
    justify-content: center;

    .mode-btn {
      flex: 1;
      padding: 5px 8px;
    }
  }

  .mode-description {
    display: none;
  }

  .chat-messages {
    padding: 14px 10px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .chat-messages {
    scroll-behavior: auto;
  }

  .jump-enter-active,
  .jump-leave-active {
    transition: none;
  }
}

.suggest-chip, .mode-btn { transition: background-color var(--motion-base), color var(--motion-fast); }
.suggest-chip:active { scale: .97; }
@media (min-width: 850px) {
  .chat-messages { padding: 32px var(--page-gutter) 20px; }
  .chat-header { padding-block: 20px; }
}
</style>
