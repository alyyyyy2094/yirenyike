import { useRuntimeTransport } from './runtimeTransport'
import { computed, ref, type Ref } from 'vue'
import {
  runtimeHttpError,
  type RuntimeConversation,
} from '@/api/teachingRuntime'

interface RuntimeConversationOptions {
  courseId: () => number | null
  conversation: Ref<string>
  conversationRevision: Ref<number | undefined>
  conversationInfo: Ref<RuntimeConversation | null>
  scopeVersion: () => number
  selectedConversation: () => RuntimeConversation | null
  isHistoryOpen: () => boolean
  error: Ref<string>
  onSelect: (id: string, restoreLast?: boolean) => void
}

/**
 * 对话列表、筛选和归档状态。
 *
 * 只负责列表接口与列表级 CRUD；消息恢复、任务模式和流式回合仍由面板持有，
 * 避免把运行时状态和列表状态耦合成一个更大的对象。
 */
export function useRuntimeConversations(options: RuntimeConversationOptions) {
  const { api: teachingRuntimeApi } = useRuntimeTransport()
  const conversations = ref<RuntimeConversation[]>([])
  const historyQuery = ref('')
  const archivedVisible = ref(false)
  const conversationsLoading = ref(false)
  const conversationsError = ref('')
  const listOffset = ref(0)
  const moreConversations = ref(false)
  const renameDraft = ref('')
  const editingTitle = ref(false)
  const savingConversation = ref(false)
  const conversationNotice = ref('')
  let listRequest = 0

  const selected = computed(() => options.selectedConversation())

  async function loadConversations(append = false) {
    if (!options.courseId() || (append && conversationsLoading.value)) return
    const request = ++listRequest
    const offset = append ? listOffset.value : 0
    conversationsLoading.value = true
    conversationsError.value = ''
    if (!append) {
      conversations.value = []
      moreConversations.value = false
    }
    try {
      const rows = await teachingRuntimeApi.conversations(
        options.courseId()!,
        historyQuery.value,
        archivedVisible.value,
        offset,
      )
      if (request !== listRequest) return
      const merged = new Map(conversations.value.map(item => [item.id, item]))
      rows.forEach(item => merged.set(item.id, item))
      conversations.value = [...merged.values()]
      const current = rows.find(item => item.id === options.conversation.value)
      if (current && current.revision >= (options.conversationRevision.value ?? 0)) {
        options.conversationInfo.value = current
      }
      listOffset.value = offset + rows.length
      moreConversations.value = rows.length === 30
    } catch (exc) {
      if (request === listRequest) {
        conversationsError.value = runtimeHttpError(exc)?.message ?? '对话列表暂时无法读取。'
      }
    } finally {
      if (request === listRequest) conversationsLoading.value = false
    }
  }

  function filterConversations(query: string, includeArchived: boolean) {
    historyQuery.value = query.trim()
    archivedVisible.value = includeArchived
    void loadConversations()
  }

  function openStoredConversation(id: string) {
    if (id !== options.conversation.value) options.onSelect(id)
  }

  async function updateConversation(change: { title?: string; archived?: boolean }) {
    if (!selected.value || savingConversation.value) return
    const expectedScope = options.scopeVersion()
    savingConversation.value = true
    conversationsError.value = ''
    try {
      const row = await teachingRuntimeApi.updateConversation(options.conversation.value, change)
      if (expectedScope !== options.scopeVersion()) return
      options.conversationInfo.value = row
      conversations.value = conversations.value.map(item => item.id === row.id ? row : item)
      options.error.value = ''
      editingTitle.value = false
      void loadConversations()
    } catch (exc) {
      if (expectedScope === options.scopeVersion()) {
        const message = runtimeHttpError(exc)?.message ?? '对话操作未保存，请重试。'
        if (options.isHistoryOpen()) conversationsError.value = message
        else options.error.value = message
      }
    } finally {
      if (expectedScope === options.scopeVersion()) savingConversation.value = false
    }
  }

  async function archiveConversation(id: string, archived: boolean) {
    if (savingConversation.value) return
    const expectedScope = options.scopeVersion()
    savingConversation.value = true
    conversationsError.value = ''
    try {
      const row = await teachingRuntimeApi.updateConversation(id, { archived })
      if (expectedScope !== options.scopeVersion()) return
      conversations.value = conversations.value.map(item => item.id === row.id ? row : item)
      if (id === options.conversation.value) {
        options.conversationInfo.value = row
        conversationNotice.value = archived
          ? '当前对话已归档；可在对话历史中恢复或查看。'
          : ''
      }
      void loadConversations()
    } catch (exc) {
      if (expectedScope === options.scopeVersion()) {
        const message = runtimeHttpError(exc)?.message ?? '对话归档操作未保存，请重试。'
        if (options.isHistoryOpen()) conversationsError.value = message
        else options.error.value = message
      }
    } finally {
      if (expectedScope === options.scopeVersion()) savingConversation.value = false
    }
  }

  function resetConversations() {
    listRequest += 1
    conversations.value = []
    conversationsError.value = ''
    conversationsLoading.value = false
    listOffset.value = 0
    moreConversations.value = false
    historyQuery.value = ''
    archivedVisible.value = false
    editingTitle.value = false
    savingConversation.value = false
    conversationNotice.value = ''
  }

  function invalidateListRequest() {
    listRequest += 1
  }

  return {
    conversations,
    historyQuery,
    archivedVisible,
    conversationsLoading,
    conversationsError,
    listOffset,
    moreConversations,
    renameDraft,
    editingTitle,
    savingConversation,
    conversationNotice,
    loadConversations,
    filterConversations,
    openStoredConversation,
    updateConversation,
    archiveConversation,
    resetConversations,
    invalidateListRequest,
  }
}
