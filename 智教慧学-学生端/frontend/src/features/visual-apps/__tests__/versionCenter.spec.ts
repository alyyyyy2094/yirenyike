import { describe, expect, it } from 'vitest'
import type { Detail } from '../api'
import {
  regressionMessage, ListFormatError, VersionCenterStore,
  applyFavoriteFlags, applyHeadToItems, detailRequest, errorKindOf, errorStatus,
  favoriteRequest, favoriteVersionIn, isHead, isInvalidStatus, itemKey, listRequest,
  mergeDetailSummary, mergeItems, mergeRestored, parseListPage, queryKey,
  restoreRequest, sameSource, toSummary, versionTags,
  type ListQuery, type ListSnapshot, type ListPage, type VersionSummary,
} from '../versionCenter'

it('仅在失败时解释已知历史复验原因，未知原因交给通用提示',()=>{
  expect(regressionMessage('failed','regression_protocol')).toContain('控件')
  expect(regressionMessage('failed','regression_timeout')).toContain('稍后重试')
  expect(regressionMessage('failed','regression_failed')).toContain('未通过复验')
  expect(regressionMessage('ready','regression_failed')).toBe('')
  expect(regressionMessage('failed','未知内部信息')).toBe('')
})

type Deferred<T> = {
  promise: Promise<T>
  resolve: (value: T) => void
  reject: (reason?: unknown) => void
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

function summary(appId: string, version: number, extra: Partial<VersionSummary> = {}): VersionSummary {
  return {
    app_id: appId,
    version,
    head_version: extra.head_version ?? version,
    title: extra.title ?? (`实验${appId}`),
    instruction: '',
    favorite: false,
    source: { kind: 'material', id: '1' },
    verification: { tested: [], checks: [] },
    ...extra,
  }
}

function detail(appId: string, version: number, head = version, extra: Partial<Detail> = {}): Detail {
  return {
    app_id: appId,
    version,
    head_version: head,
    title: `实验${appId}`,
    instruction: '',
    favorite: false,
    source: { kind: 'material', id: '1' },
    verification: { tested: ['操作'], checks: [] },
    artifact: { html: '<div></div>', runtime_version: '2', state_schema: 's' },
    state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 1 } },
    ...extra,
  }
}

function page(items: VersionSummary[], cursor: number | null = null): ListPage {
  return { items, cursor }
}

function storeWith(fetcher: (query: ListQuery, cursor: number) => Promise<unknown>, alive = { value: true }) {
  const seen: { query: ListQuery; cursor: number }[] = []
  const snapshots: ListSnapshot[] = []
  const store = new VersionCenterStore({
    fetchPage: (query, cursor) => {
      seen.push({ query, cursor })
      return fetcher(query, cursor)
    },
    isAlive: () => alive.value,
    onChange: snapshot => snapshots.push(snapshot),
  })
  return { store, seen, snapshots, alive }
}

const SOURCE_QUERY: ListQuery = { mode: 'source', kind: 'material', id: '1' }
const FAVORITES_QUERY: ListQuery = { mode: 'favorites' }
const VERSIONS_QUERY: ListQuery = { mode: 'versions', appId: 'a', title: '实验a' }

describe('真实接口载荷', () => {
  it('列表请求区分来源、收藏与单应用版本，并携带整数 cursor', () => {
    expect(listRequest('/visual-apps', SOURCE_QUERY, 0)).toEqual({
      url: '/visual-apps',
      params: { kind: 'material', source_id: '1', cursor: 0 },
    })
    expect(listRequest('/visual-apps', FAVORITES_QUERY, 20)).toEqual({
      url: '/visual-apps',
      params: { favorite: true, cursor: 20 },
    })
    expect(listRequest('/visual-apps', VERSIONS_QUERY, 40)).toEqual({
      url: '/visual-apps/a/versions',
      params: { cursor: 40 },
    })
    expect(listRequest('/visual-apps', { mode: 'versions', appId: 'a b/c' }, 0).url)
      .toBe('/visual-apps/a%20b%2Fc/versions')
  })

  it('详情、收藏与恢复使用后端精确字段', () => {
    expect(detailRequest('/visual-apps', 'a b', 3)).toBe('/visual-apps/a%20b/versions/3')
    expect(favoriteRequest('/visual-apps', 'a', 2, true)).toEqual({
      url: '/visual-apps/a/favorite',
      body: { version: 2, favorite: true },
    })
    expect(restoreRequest('/visual-apps', {
      appId: 'a', targetVersion: 1, expectedHead: 2, requestId: 'req-1',
    })).toEqual({
      url: '/visual-apps/a/restore',
      body: { target_version: 1, expected_head: 2, request_id: 'req-1' },
    })
  })

  it('解析列表分页响应并拒绝畸形结构', () => {
    const parsed = parseListPage({ items: [{ app_id: 'a', version: 2, title: '实验' }], cursor: 20 })
    expect(parsed.items[0]).toMatchObject({ app_id: 'a', version: 2, favorite: false })
    expect(parsed.cursor).toBe(20)
    expect(parseListPage({ items: [], cursor: null }).cursor).toBeNull()
    expect(parseListPage({ items: [], cursor: undefined }).cursor).toBeNull()
    const bad = [
      null, [], { items: 'x' }, { items: [null] },
      { items: [{ app_id: '', version: 1, title: 'x' }] },
      { items: [{ app_id: 'a', version: 0, title: 'x' }] },
      { items: [{ app_id: 'a', version: 1.5, title: 'x' }] },
      { items: [{ app_id: 'a', version: 1 }] },
      { items: [{ app_id: 'a', version: 1, title: 'x', head_version: 0 }] },
      { items: [], cursor: -1 },
      { items: [], cursor: 1.5 },
    ]
    for (const raw of bad) expect(() => parseListPage(raw)).toThrow(ListFormatError)
  })

  it('分类状态码与错误文本', () => {
    expect(errorStatus({ response: { status: 409 } })).toBe(409)
    expect(errorStatus({ status: 404 })).toBe(404)
    expect(errorStatus(new Error('x'))).toBeUndefined()
    expect(isInvalidStatus(403)).toBe(true)
    expect(isInvalidStatus(404)).toBe(true)
    expect(isInvalidStatus(409)).toBe(false)
    expect(errorKindOf({ response: { status: 403 } })).toBe('forbidden')
    expect(errorKindOf({ response: { status: 404 } })).toBe('not_found')
    expect(errorKindOf(new ListFormatError())).toBe('invalid')
    expect(errorKindOf(new Error('offline'))).toBe('network')
  })

  it('列表查询键区分来源、收藏与版本', () => {
    expect(queryKey(null)).toBe('')
    expect(queryKey(SOURCE_QUERY)).toBe('source:material:1')
    expect(queryKey(FAVORITES_QUERY)).toBe('favorites')
    expect(queryKey(VERSIONS_QUERY)).toBe('versions:a')
  })
})

describe('版本列表切换竞态与分页去重', () => {
  it('旧列表请求迟到不覆盖新选择', async () => {
    const sourceGate = deferred<ListPage>()
    const favoriteGate = deferred<ListPage>()
    const { store, seen } = storeWith((query) => query.mode === 'source' ? sourceGate.promise : favoriteGate.promise)
    const first = store.setQuery(SOURCE_QUERY)
    const second = store.setQuery(FAVORITES_QUERY)
    favoriteGate.resolve(page([summary('收藏应用', 1, { favorite: true })]))
    await second
    sourceGate.resolve(page([summary('来源应用', 1)]))
    await first
    expect(seen.map(item => item.query.mode)).toEqual(['source', 'favorites'])
    expect(store.snapshot().query).toEqual(FAVORITES_QUERY)
    expect(store.snapshot().items.map(item => item.app_id)).toEqual(['收藏应用'])
    expect(store.snapshot().loading).toBe(false)
    expect(store.snapshot().error).toBe('')
  })

  it('加载更多的迟到响应同样被新查询丢弃', async () => {
    const moreGate = deferred<ListPage>()
    const favoriteGate = deferred<ListPage>()
    const { store, seen } = storeWith((query, cursor) => {
      if (query.mode === 'favorites') return favoriteGate.promise
      return cursor === 0 ? Promise.resolve(page([summary('a', 2)], 20)) : moreGate.promise
    })
    await store.setQuery(SOURCE_QUERY)
    const more = store.loadMore()
    expect(store.snapshot().loadingMore).toBe(true)
    const switched = store.setQuery(FAVORITES_QUERY)
    favoriteGate.resolve(page([summary('b', 1, { favorite: true })]))
    await switched
    moreGate.resolve(page([summary('a', 1)], null))
    await more
    expect(store.snapshot().query).toEqual(FAVORITES_QUERY)
    expect(store.snapshot().items.map(item => item.app_id)).toEqual(['b'])
    expect(store.snapshot().loadingMore).toBe(false)
    expect(seen.map(item => [item.query.mode, item.cursor])).toEqual([['source', 0], ['source', 20], ['favorites', 0]])
  })

  it('账号或来源失效后清空并忽略迟到响应', async () => {
    const gate = deferred<ListPage>()
    const alive = { value: true }
    const { store } = storeWith(() => gate.promise, alive)
    const pending = store.setQuery(SOURCE_QUERY)
    alive.value = false
    store.invalidate()
    expect(store.snapshot()).toMatchObject({ query: null, items: [], loading: false, error: '' })
    gate.resolve(page([summary('a', 1)]))
    await pending
    expect(store.snapshot().items).toEqual([])
    await store.setQuery(FAVORITES_QUERY)
    expect(store.snapshot().query).toBeNull()
  })

  it('来源与收藏按应用去重，两个应用同版本号互不吞并', async () => {
    const { store, seen } = storeWith((_, cursor) => Promise.resolve(cursor === 0
      ? page([summary('a', 2), summary('b', 2)], 20)
      : page([summary('a', 2, { head_version: 3 }), summary('c', 1)], null)))
    await store.setQuery(SOURCE_QUERY)
    await store.loadMore()
    expect(seen.map(item => item.cursor)).toEqual([0, 20])
    expect(store.snapshot().cursor).toBeNull()
    expect(store.snapshot().items.map(item => `${item.app_id}:${item.version}:${item.head_version}`))
      .toEqual(['a:2:3', 'b:2:2', 'c:1:1'])
  })

  it('单应用版本历史按应用与版本去重并保留完整版本序列', async () => {
    const { store } = storeWith((_, cursor) => Promise.resolve(cursor === 0
      ? page([summary('a', 3), summary('a', 2)], 20)
      : page([summary('a', 2), summary('a', 1)], null)))
    await store.setQuery(VERSIONS_QUERY)
    await store.loadMore()
    expect(store.snapshot().items.map(item => item.version)).toEqual([3, 2, 1])
    expect(itemKey('versions', summary('a', 1))).toBe('a:1')
    expect(itemKey('source', summary('a', 1))).toBe('a')
    expect(mergeItems('favorites', [summary('a', 1, { favorite: true })], [summary('a', 2, { favorite: true })]))
      .toEqual([summary('a', 2, { favorite: true })])
  })

  it('按钮禁用时 snapshot 不被误更新', async () => {
    const alive = { value: true }
    const { store } = storeWith(() => Promise.resolve(page([summary('a', 1)])), alive)
    await store.setQuery(SOURCE_QUERY)
    alive.value = false
    store.updateItems(items => applyFavoriteFlags(items, 'a', 1))
    expect(store.snapshot().items[0].favorite).toBe(false)
  })
})

describe('加载失败、重试与异常响应', () => {
  it('首次失败进入错误态，重试重新请求', async () => {
    let call = 0
    const { store, seen } = storeWith(() => {
      call += 1
      return call === 1 ? Promise.reject(new Error('offline')) : Promise.resolve(page([summary('a', 1)]))
    })
    await store.setQuery(SOURCE_QUERY)
    expect(store.snapshot()).toMatchObject({ loading: false, loaded: true, items: [], errorKind: 'network' })
    expect(store.snapshot().error).toContain('加载实验列表失败')
    await store.retry()
    expect(seen.map(item => item.cursor)).toEqual([0, 0])
    expect(store.snapshot()).toMatchObject({ loaded: true, error: '', errorKind: '' })
    expect(store.snapshot().items).toHaveLength(1)
  })

  it('403/404 区分失效错误且不保留旧条目', async () => {
    const { store } = storeWith((query) => {
      if (query.mode === 'source') return Promise.resolve(page([summary('a', 1)]))
      return Promise.reject({ response: { status: query.mode === 'favorites' ? 403 : 404 } })
    })
    await store.setQuery(SOURCE_QUERY)
    expect(store.snapshot().items).toHaveLength(1)
    await store.setQuery(FAVORITES_QUERY)
    expect(store.snapshot()).toMatchObject({ items: [], errorKind: 'forbidden', loaded: true, loading: false })
    await store.setQuery(VERSIONS_QUERY)
    expect(store.snapshot()).toMatchObject({ items: [], errorKind: 'not_found', loaded: true, loading: false })
  })

  it('加载更多失败保留已有条目与游标，重试同一游标追加', async () => {
    let moreCalls = 0
    const { store, seen } = storeWith((_, cursor) => {
      if (cursor === 0) return Promise.resolve(page([summary('a', 2)], 20))
      moreCalls += 1
      return moreCalls === 1
        ? Promise.reject(new Error('timeout'))
        : Promise.resolve(page([summary('b', 1)], null))
    })
    await store.setQuery(SOURCE_QUERY)
    await store.loadMore()
    expect(store.snapshot()).toMatchObject({
      items: [summary('a', 2)], cursor: 20, loadingMore: false, errorKind: 'network', loaded: true,
    })
    await store.retry()
    expect(seen.map(item => item.cursor)).toEqual([0, 20, 20])
    expect(store.snapshot().items.map(item => `${item.app_id}:${item.version}`)).toEqual(['a:2', 'b:1'])
    expect(store.snapshot().cursor).toBeNull()
    expect(store.snapshot().error).toBe('')
  })

  it('畸形分页响应标记格式错误并允许重试', async () => {
    let first = true
    const { store } = storeWith(() => {
      if (first) { first = false; return Promise.resolve({ items: [{ app_id: 'a', version: '1' }] }) }
      return Promise.resolve(page([summary('a', 1)]))
    })
    await store.setQuery(SOURCE_QUERY)
    expect(store.snapshot().errorKind).toBe('invalid')
    expect(store.snapshot().items).toEqual([])
    await store.retry()
    expect(store.snapshot().errorKind).toBe('')
    expect(store.snapshot().items).toHaveLength(1)
  })
})

describe('版本角色、收藏转移与恢复摘要', () => {
  it('区分当前查看、最新、历史与已收藏', () => {
    const head = summary('a', 3, { title: '实验' })
    const old = summary('a', 2, { head_version: 3, favorite: true })
    expect(isHead(head)).toBe(true)
    expect(isHead(old)).toBe(false)
    expect(versionTags(head, 3)).toEqual(['当前查看', '最新'])
    expect(versionTags(old, 2)).toEqual(['当前查看', '历史', '已收藏'])
    expect(versionTags(old)).toEqual(['历史', '已收藏'])
    expect(isHead(summary('b', 1, { head_version: undefined }))).toBe(true)
  })

  it('跨来源收藏不可视为当前来源，缺失来源保持兼容', () => {
    expect(sameSource(summary('a', 1, { source: { kind: 'material', id: '1' } }), { kind: 'material', id: '1' })).toBe(true)
    expect(sameSource(summary('a', 1, { source: { kind: 'workspace', id: '9' } }), { kind: 'material', id: '1' })).toBe(false)
    expect(sameSource({}, { kind: 'material', id: '1' })).toBe(true)
  })

  it('一个应用只保留一个收藏版本，并支持回滚', () => {
    const items = [
      summary('a', 3),
      summary('a', 2, { favorite: true }),
      summary('a', 1),
      summary('b', 2, { favorite: true }),
    ]
    const moved = applyFavoriteFlags(items, 'a', 3)
    expect(moved.filter(item => item.app_id === 'a' && item.favorite).map(item => item.version)).toEqual([3])
    expect(moved.find(item => item.app_id === 'b')?.favorite).toBe(true)
    expect(favoriteVersionIn(moved, 'a')).toBe(3)
    const rolled = applyFavoriteFlags(moved, 'a', 2)
    expect(rolled.filter(item => item.app_id === 'a' && item.favorite).map(item => item.version)).toEqual([2])
    expect(favoriteVersionIn(applyFavoriteFlags(moved, 'a', null), 'a')).toBeNull()
  })

  it('详情合规更新列表头版本与收藏标记', () => {
    const items = [
      summary('a', 2, { favorite: true }),
      summary('a', 1, { head_version: 2 }),
      summary('b', 1),
    ]
    const oldNonFavorite = mergeDetailSummary(items, detail('a', 1, 3, { favorite: false }))
    expect(oldNonFavorite.map(item => item.head_version)).toEqual([3, 3, 1])
    expect(oldNonFavorite[0].favorite).toBe(true)
    expect(oldNonFavorite[1].favorite).toBe(false)
    const oldFavorite = mergeDetailSummary(items, detail('a', 1, 3, { favorite: true }))
    expect(oldFavorite[0].favorite).toBe(false)
    expect(oldFavorite[1].favorite).toBe(true)
  })

  it('恢复成功后将新头版本合并进各类列表且不携带制品与快照', () => {
    const restored = detail('a', 3, 3, { favorite: false })
    const essence = toSummary(restored)
    expect('artifact' in essence).toBe(false)
    expect('state' in essence).toBe(false)

    const source = mergeRestored([
      summary('a', 2, { title: '旧头' }), summary('b', 1),
    ], 'source', restored)
    expect(source.map(item => `${item.app_id}:v${item.version}`)).toEqual(['a:v3', 'b:v1'])
    expect(source[0].title).toBe('实验a')

    const favorites = mergeRestored([
      summary('a', 1, { head_version: 2, favorite: true }),
    ], 'favorites', restored)
    expect(favorites[0]).toMatchObject({ version: 1, head_version: 3, favorite: true })

    const versions = mergeRestored([
      summary('a', 2, { head_version: 2 }), summary('a', 1, { head_version: 2 }),
    ], 'versions', restored)
    expect(versions.map(item => item.version)).toEqual([3, 2, 1])
    expect(versions.every(item => item.head_version === 3)).toBe(true)

    expect(applyHeadToItems([summary('a', 1, { head_version: 1 })], 'a', 2)[0].head_version).toBe(2)
  })
})
