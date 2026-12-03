import { nextTick, type Ref } from 'vue'
import type { RuntimeCommand } from '@/api/teachingRuntime'
import type { RuntimeTaskContext } from './runtimeChat'

interface RuntimeReferencesOptions {
  task: () => RuntimeTaskContext | null
  materialBusy: Ref<boolean>
  scopeVersion: () => number
  log: Ref<HTMLElement | null>
  referenceQuery: Ref<string>
  closeSearch: () => void
  runCommand: (
    command: RuntimeCommand,
    label: string,
    clearDraft: boolean,
    visualSpec: null,
    forcedCapability: string,
  ) => Promise<boolean>
}

/**
 * 在线找资料与阅读引用入口。
 *
 * 只负责把查询转成受控的 find_reference 命令，并滚动到最新回复；
 * 实际工具权限、引用校验和预算仍由后端运行时负责。
 */
export function useRuntimeReferences(options: RuntimeReferencesOptions) {
  async function findPublicReferences(topic: string, section?: string) {
    const query = topic.trim().slice(0, 120)
    if (!query || options.materialBusy.value) return false
    const expectedScope = options.scopeVersion()
    const found = await options.runCommand({
      kind: 'find_reference',
      arguments: { query, online: 'expand', ...(section ? { section_code: section } : {}) },
    }, `在线查找「${query}」的资料`, false, null, 'tutor')
    if (!found) return false
    await nextTick()
    if (expectedScope !== options.scopeVersion()) return false
    const viewport = options.log.value?.closest<HTMLElement>('.conversation-scroll') ?? options.log.value
    const reply = options.log.value?.querySelector('article:last-of-type')
    if (viewport && reply) {
      viewport.scrollTop += reply.getBoundingClientRect().top - viewport.getBoundingClientRect().top
    }
    return true
  }

  async function submitReferenceSearch() {
    if (await findPublicReferences(options.referenceQuery.value)) {
      options.referenceQuery.value = ''
      options.closeSearch()
    }
  }

  function findReadingReferences(topic: string, section: string) {
    if (options.task()?.activityMode === 'learn') return findPublicReferences(topic, section)
  }

  return { findPublicReferences, submitReferenceSearch, findReadingReferences }
}
