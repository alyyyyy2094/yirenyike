import type { Detail, Kind, Version } from './api'

export type VersionSummary = Version & {
  head_version?: number
  parent?: number | null
  created?: number
  topic?: string
  verification?: Detail['verification']
}

export type ListMode = 'source' | 'favorites' | 'versions'

export type ListQuery =
  | { mode: 'source'; kind: Kind; id: string }
  | { mode: 'favorites' }
  | { mode: 'versions'; appId: string; title?: string }

export type ListPage = { items: VersionSummary[]; cursor: number | null }

export type ListErrorKind = '' | 'network' | 'forbidden' | 'not_found' | 'invalid'

export type ListSnapshot = {
  query: ListQuery | null
  items: VersionSummary[]
  cursor: number | null
  loaded: boolean
  loading: boolean
  loadingMore: boolean
  error: string
  errorKind: ListErrorKind
}

export type RestoreIntent = {
  appId: string
  targetVersion: number
  expectedHead: number
  requestId: string
}

export type ListRequest = {
  url: string
  params: Record<string, string | number | boolean>
}

export function regressionMessage(status:string, code?:string):string {
  if(status!=='failed')return ''
  switch(code){
    case 'regression_protocol': return '容量、控件或状态格式发生变化，旧操作无法直接复验。请保留原操作方式或单独创建实验。'
    case 'regression_capacity': return '历史用例已达上限，本次修改未发布。请单独创建实验。'
    case 'regression_invalid': return '回归用例不完整，无法验证本次修改。原版本已保留。'
    case 'regression_timeout':
    case 'regression_unavailable': return '历史操作复验超时或暂不可用，请稍后重试。原版本已保留。'
    case 'regression_removal':
    case 'regression_review':
    case 'regression_blocked': return '原有功能的变更需要复核，本次修改未发布。'
    case 'regression_failed': return '历史操作未通过复验，请保留原有功能后重试。原版本已保留。'
    default: return ''
  }
}

export class ListFormatError extends Error {}

export function errorStatus(error: unknown): number | undefined {
  if (!error || typeof error !== 'object') return undefined
  const value = error as { status?: unknown; response?: { status?: unknown } }
  if (typeof value.response?.status === 'number') return value.response.status
  return typeof value.status === 'number' ? value.status : undefined
}

export function isInvalidStatus(status: number | undefined): boolean {
  return status === 403 || status === 404
}

export function errorKindOf(error: unknown): ListErrorKind {
  if (error instanceof ListFormatError) return 'invalid'
  const status = errorStatus(error)
  if (status === 403) return 'forbidden'
  if (status === 404) return 'not_found'
  if (status === 422) return 'invalid'
  return 'network'
}

export function listErrorText(kind: ListErrorKind): string {
  switch (kind) {
    case 'forbidden': return '无权访问该实验或来源已失效，请刷新后重试。'
    case 'not_found': return '实验或来源已失效，相关结果已清理。'
    case 'invalid': return '实验列表响应格式异常，请重试。'
    default: return '加载实验列表失败，请检查网络后重试。'
  }
}

export function detailErrorText(status: number | undefined): string {
  if (status === 403) return '无权访问该实验或来源已失效，相关结果已清理。'
  if (status === 404) return '实验或来源已失效，相关结果已清理。'
  return '无法读取该实验版本，已保留当前画面，请重试。'
}

export function queryKey(query: ListQuery | null): string {
  if (!query) return ''
  if (query.mode === 'source') return `source:${query.kind}:${query.id}`
  if (query.mode === 'favorites') return 'favorites'
  return `versions:${query.appId}`
}

export function listRequest(base: string, query: ListQuery, cursor: number): ListRequest {
  if (query.mode === 'source') {
    return { url: base, params: { kind: query.kind, source_id: query.id, cursor } }
  }
  if (query.mode === 'favorites') {
    return { url: base, params: { favorite: true, cursor } }
  }
  return { url: `${base}/${encodeURIComponent(query.appId)}/versions`, params: { cursor } }
}

export function detailRequest(base: string, appId: string, version: number): string {
  return `${base}/${encodeURIComponent(appId)}/versions/${version}`
}

export function favoriteRequest(base: string, appId: string, version: number, favorite: boolean) {
  return {
    url: `${base}/${encodeURIComponent(appId)}/favorite`,
    body: { version, favorite },
  }
}

export function restoreRequest(base: string, intent: RestoreIntent) {
  return {
    url: `${base}/${encodeURIComponent(intent.appId)}/restore`,
    body: {
      target_version: intent.targetVersion,
      expected_head: intent.expectedHead,
      request_id: intent.requestId,
    },
  }
}

function validItem(value: unknown): value is VersionSummary {
  if (!value || typeof value !== 'object') return false
  const item = value as Record<string, unknown>
  if (typeof item.app_id !== 'string' || !item.app_id) return false
  if (!Number.isSafeInteger(item.version) || (item.version as number) < 1) return false
  if (typeof item.title !== 'string') return false
  if (item.head_version !== undefined
    && (!Number.isSafeInteger(item.head_version) || (item.head_version as number) < 1)) return false
  return true
}

export function parseListPage(raw: unknown): ListPage {
  if (!raw || typeof raw !== 'object') throw new ListFormatError()
  const page = raw as { items?: unknown; cursor?: unknown }
  if (!Array.isArray(page.items) || !page.items.every(validItem)) throw new ListFormatError()
  const cursor = page.cursor === null || page.cursor === undefined ? null : page.cursor
  if (cursor !== null && (!Number.isSafeInteger(cursor) || (cursor as number) < 0)) {
    throw new ListFormatError()
  }
  return {
    items: (page.items as VersionSummary[]).map(item => ({ ...item, favorite: item.favorite === true })),
    cursor: cursor as number | null,
  }
}

export function itemKey(mode: ListMode, item: Pick<Version,'app_id'|'version'>): string {
  return mode === 'versions' ? `${item.app_id}:${item.version}` : item.app_id
}

export function mergeItems(mode: ListMode, existing: VersionSummary[], incoming: VersionSummary[]): VersionSummary[] {
  const result = [...existing]
  const index = new Map<string, number>()
  result.forEach((item, position) => {
    const key = itemKey(mode, item)
    if (!index.has(key)) index.set(key, position)
  })
  for (const item of incoming) {
    const key = itemKey(mode, item)
    const at = index.get(key)
    if (at === undefined) {
      index.set(key, result.length)
      result.push(item)
    } else {
      result[at] = { ...result[at], ...item }
    }
  }
  return result
}

export type ListFetcher = (query: ListQuery, cursor: number) => Promise<unknown>

export type VersionCenterStoreOptions = {
  fetchPage: ListFetcher
  isAlive: () => boolean
  onChange?: (snapshot: ListSnapshot) => void
}

function emptySnapshot(): ListSnapshot {
  return {
    query: null,
    items: [],
    cursor: null,
    loaded: false,
    loading: false,
    loadingMore: false,
    error: '',
    errorKind: '',
  }
}

export class VersionCenterStore {
  private state: ListSnapshot = emptySnapshot()
  private generation = 0

  constructor(private readonly options: VersionCenterStoreOptions) {}

  snapshot(): ListSnapshot {
    return { ...this.state, items: this.state.items }
  }

  get query(): ListQuery | null {
    return this.state.query
  }

  private emit(): void {
    this.options.onChange?.(this.snapshot())
  }

  private set(patch: Partial<ListSnapshot>): void {
    this.state = { ...this.state, ...patch }
    this.emit()
  }

  invalidate(): void {
    this.generation += 1
    this.set({ ...emptySnapshot() })
  }

  async setQuery(query: ListQuery): Promise<void> {
    if (!this.options.isAlive()) return
    const generation = ++this.generation
    this.set({
      query,
      items: [],
      cursor: null,
      loaded: false,
      loading: true,
      loadingMore: false,
      error: '',
      errorKind: '',
    })
    await this.load(generation, query, 0, false)
  }

  reload(): Promise<void> {
    const query = this.state.query
    return query ? this.setQuery(query) : Promise.resolve()
  }

  async loadMore(): Promise<void> {
    const query = this.state.query
    if (!query || !this.options.isAlive() || this.state.loading || this.state.loadingMore || this.state.cursor === null) return
    const generation = this.generation
    this.set({ loadingMore: true, error: '', errorKind: '' })
    await this.load(generation, query, this.state.cursor, true)
  }

  retry(): Promise<void> {
    if (!this.state.query || !this.options.isAlive() || this.state.loading || this.state.loadingMore) {
      return Promise.resolve()
    }
    if (!this.state.loaded || this.state.items.length === 0) return this.reload()
    return this.loadMore()
  }

  updateItems(updater: (items: VersionSummary[]) => VersionSummary[]): void {
    if (!this.options.isAlive()) return
    this.set({ items: updater(this.state.items) })
  }

  private async load(generation: number, query: ListQuery, cursor: number, append: boolean): Promise<void> {
    let page: ListPage
    try {
      const raw = await this.options.fetchPage(query, cursor)
      if (generation !== this.generation || !this.options.isAlive()) return
      page = parseListPage(raw)
    } catch (error) {
      if (generation !== this.generation || !this.options.isAlive()) return
      const kind = errorKindOf(error)
      this.set(append
        ? { loadingMore: false, error: listErrorText(kind), errorKind: kind }
        : { loading: false, loaded: true, error: listErrorText(kind), errorKind: kind })
      return
    }
    if (generation !== this.generation || !this.options.isAlive()) return
    const items = append
      ? mergeItems(query.mode, this.state.items, page.items)
      : mergeItems(query.mode, [], page.items)
    this.set(append
      ? { items, cursor: page.cursor, loadingMore: false, loaded: true, error: '', errorKind: '' }
      : { items, cursor: page.cursor, loading: false, loaded: true, error: '', errorKind: '' })
  }
}

export function sameSource(item: Pick<VersionSummary, 'source'>, source: { kind: Kind; id: string }): boolean {
  return !item.source || (item.source.kind === source.kind && item.source.id === source.id)
}

export function isHead(item: Pick<VersionSummary, 'version' | 'head_version'>): boolean {
  return item.head_version === undefined ? true : item.version === item.head_version
}

export function versionTags(item: VersionSummary, viewing?: number): string[] {
  const tags: string[] = []
  if (viewing === item.version) tags.push('当前查看')
  tags.push(isHead(item) ? '最新' : '历史')
  if (item.favorite) tags.push('已收藏')
  return tags
}

export function applyFavoriteFlags(items: VersionSummary[], appId: string, favoriteVersion: number | null): VersionSummary[] {
  return items.map(item => item.app_id === appId
    ? { ...item, favorite: favoriteVersion !== null && item.version === favoriteVersion }
    : item)
}

export function favoriteVersionIn(items: VersionSummary[], appId: string): number | null {
  const found = items.find(item => item.app_id === appId && item.favorite)
  return found ? found.version : null
}

export function applyHeadToItems(items: VersionSummary[], appId: string, headVersion: number): VersionSummary[] {
  return items.map(item => item.app_id === appId ? { ...item, head_version: headVersion } : item)
}

export function mergeDetailSummary(items: VersionSummary[], detail: Detail): VersionSummary[] {
  const head = detail.head_version ?? detail.version
  return items.map(item => {
    if (item.app_id !== detail.app_id) return item
    const next = { ...item, head_version: head }
    if (detail.favorite) next.favorite = item.version === detail.version
    else if (item.version === detail.version) next.favorite = false
    return next
  })
}

export function toSummary(detail: Detail): VersionSummary {
  const { artifact: _artifact, state: _state, ...summary } = detail
  return { ...summary, favorite: detail.favorite === true }
}

export function mergeRestored(items: VersionSummary[], mode: ListMode, restored: Detail): VersionSummary[] {
  const summary = toSummary(restored)
  const head = restored.head_version ?? restored.version
  const appId = restored.app_id
  if (mode === 'source') {
    let replaced = false
    return items.map(item => {
      if (item.app_id !== appId) return item
      if (!replaced) {
        replaced = true
        return { ...summary, head_version: head }
      }
      return { ...item, head_version: head }
    })
  }
  if (mode === 'favorites') {
    return items.map(item => item.app_id === appId ? { ...item, head_version: head } : item)
  }
  const withoutHead = items.filter(item => !(item.app_id === appId && item.version === summary.version))
  const updated = withoutHead.map(item => item.app_id === appId ? { ...item, head_version: head } : item)
  return [...updated, { ...summary, head_version: head }].sort((a, b) => b.version - a.version)
}
