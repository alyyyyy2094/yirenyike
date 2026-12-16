import type {
  PathEdge, PathFrame, PathScene, PathTie, QuickSort, QuickSortFrame,
} from './layout'

export interface PreviewFail {
  ok: false
  code: 'empty' | 'invalid'
  message: string
}

export interface PreviewOk<T> {
  ok: true
  scene: T
}

const VERTEX = /^[A-Z\u3400-\u9fff]$/
const PATH_FIELDS = new Set(['weighted_edges', 'start', 'target_vertex', 'path_method', 'directed'])
const MAX_FRAMES = 120

function compareText(a: string, b: string) {
  return a < b ? -1 : a > b ? 1 : 0
}

function fail(message: string, code: PreviewFail['code'] = 'invalid'): PreviewFail {
  return { ok: false, code, message }
}

function finite(value: number) {
  return Number.isFinite(value)
}

function display(value: number) {
  return finite(value) ? String(Math.trunc(value)) : '∞'
}

function integers(value: unknown, length: [number, number]): value is number[] {
  return Array.isArray(value) && value.length >= length[0] && value.length <= length[1]
    && value.every(item => Number.isInteger(item) && item >= -99 && item <= 99)
}

function edgesOf(value: unknown): PathEdge[] | null {
  if (!Array.isArray(value) || value.length < 1 || value.length > 12) return null
  const result: PathEdge[] = []
  for (const row of value) {
    if (!Array.isArray(row) || row.length !== 3) return null
    const [source, target, weight] = row
    if (typeof source !== 'string' || typeof target !== 'string'
      || !VERTEX.test(source) || !VERTEX.test(target)
      || !Number.isInteger(weight) || weight < 1 || weight > 99) return null
    result.push({ source, target, weight })
  }
  return result
}

export function previewPath(scene: PathScene, patch: Record<string, unknown>): PreviewOk<PathScene> | PreviewFail {
  const keys = Object.keys(patch || {})
  if (!keys.length) return fail('输入还没有变化。', 'empty')
  if (scene.method !== 'dijkstra') return fail('当前只支持 Dijkstra 本地预演。')
  if (keys.length > 2 || keys.some(key => !PATH_FIELDS.has(key))) {
    return fail('一次只能修改一个或两个已支持的条件。')
  }
  const beforeEdges = scene.edges.map(edge => [edge.source, edge.target, edge.weight] as [string, string, number])
  const edges = edgesOf('weighted_edges' in patch ? patch.weighted_edges : beforeEdges)
  if (!edges) return fail('带权边需要 1～12 条，每条为 [起点, 终点, 1～99 的整数权值]。')
  const start = 'start' in patch ? patch.start : scene.start
  if (typeof start !== 'string' || !VERTEX.test(start)) return fail('起点需要是单个字母或汉字。')
  const targetValue = 'target_vertex' in patch ? patch.target_vertex : (scene.target ?? '')
  if (targetValue !== '' && (typeof targetValue !== 'string' || !VERTEX.test(targetValue))) {
    return fail('终点需要是单个字母或汉字，也可以留空。')
  }
  const target = targetValue === '' ? null : targetValue as string
  if ('path_method' in patch && patch.path_method !== 'dijkstra') {
    return fail('当前只支持 Dijkstra 本地预演。')
  }
  const directed = 'directed' in patch ? patch.directed : scene.directed
  if (typeof directed !== 'boolean') return fail('有向标记需要是真或假。')
  const sameEdges = edges.length === beforeEdges.length && edges.every((edge, index) => {
    const [source, targetValue, weight] = beforeEdges[index]
    return edge.source === source && edge.target === targetValue && edge.weight === weight
  })
  if (sameEdges && start === scene.start && (target ?? null) === (scene.target ?? null)
    && directed === scene.directed) return fail('条件与原算例相同。')
  if ('weighted_edges' in patch) {
    if (edges.length !== beforeEdges.length) return fail('边的条数需要保持不变。')
    const changed = edges.filter((edge, index) => {
      const [source, targetValue, weight] = beforeEdges[index]
      return edge.source !== source || edge.target !== targetValue || edge.weight !== weight
    })
    if (changed.length !== 1) return fail('一次只能修改一条边；请说明具体改哪条边。')
  }
  const nodes = [...new Set([...edges.flatMap(edge => [edge.source, edge.target]), start])].sort(compareText)
  if (nodes.length < 2 || nodes.length > 12) return fail('图需要 2～12 个顶点。')
  if (!nodes.includes(start)) return fail('起点不在边表中。')
  if (target !== null && !nodes.includes(target)) return fail('终点不在边表中。')
  if (edges.some(edge => edge.weight < 0)) return fail('Dijkstra 要求非负边权。')
  const solved = dijkstra(nodes, edges, start, directed, target)
  return {
    ok: true,
    scene: {
      kind: 'path', artifact_id: scene.artifact_id, method: 'dijkstra', directed,
      nodes, edges, start, target: solved.selected,
      routes: solved.routes, distance: solved.distance, distances: solved.distances,
      ties: solved.ties, frames: solved.frames, ...(scene.code ? { code: scene.code } : {}),
    },
  }
}

export function previewQuickSort(scene: QuickSort, patch: Record<string, unknown>): PreviewOk<QuickSort> | PreviewFail {
  const keys = Object.keys(patch || {})
  if (!keys.length) return fail('输入还没有变化。', 'empty')
  if (keys.length > 1 || keys[0] !== 'values') return fail('完整快排目前只支持修改数组。')
  if (!integers(patch.values, [2, 12])) return fail('数组需要 2～12 个 -99 到 99 的整数。')
  if (patch.values.length === scene.values.length
    && patch.values.every((value, index) => value === scene.values[index])) {
    return fail('条件与原算例相同。')
  }
  const frames = quickSortFrames(patch.values)
  if (!frames.length || frames.length > MAX_FRAMES) {
    return fail('步骤超过 120 帧，暂不能本地预演。')
  }
  return {
    ok: true,
    scene: {
      kind: 'quicksort', artifact_id: scene.artifact_id, values: [...patch.values], frames,
      ...(scene.code ? { code: scene.code } : {}),
    },
  }
}

function dijkstra(nodes: string[], edges: PathEdge[], start: string, directed: boolean, target: string | null) {
  const adjacency: Record<string, Record<string, number>> = Object.fromEntries(nodes.map(node => [node, {}]))
  for (const edge of edges) {
    adjacency[edge.source][edge.target] = Math.min(adjacency[edge.source][edge.target] ?? Infinity, edge.weight)
    if (!directed) {
      adjacency[edge.target][edge.source] = Math.min(adjacency[edge.target][edge.source] ?? Infinity, edge.weight)
    }
  }
  const distance: Record<string, number> = Object.fromEntries(nodes.map(node => [node, node === start ? 0 : Infinity]))
  const previous: Record<string, string | null> = Object.fromEntries(nodes.map(node => [node, null]))
  const steps: { selected: string | null; changed: string[]; distances: Record<string, number | null>; predecessors: Record<string, string | null> }[] = []
  const snapshot = (selected: string | null, changed: string[]) => ({
    selected, changed,
    distances: Object.fromEntries(nodes.map(node => [node, finite(distance[node]) ? distance[node] : null])),
    predecessors: { ...previous },
  })
  steps.push(snapshot(null, []))
  const visited = new Set<string>()
  while (true) {
    const available = nodes.filter(node => !visited.has(node) && finite(distance[node]))
    if (!available.length) break
    available.sort((a, b) => (distance[a] - distance[b]) || compareText(a, b))
    const selected = available[0]
    visited.add(selected)
    const changed: string[] = []
    const neighbors = Object.entries(adjacency[selected] ?? {}).sort(([a], [b]) => compareText(a, b))
    for (const [neighbor, weight] of neighbors) {
      if (!visited.has(neighbor) && distance[selected] + weight < distance[neighbor]) {
        const before = distance[neighbor]
        distance[neighbor] = distance[selected] + weight
        previous[neighbor] = selected
        changed.push(`${neighbor}: min(${display(before)}, ${distance[selected]}+${weight})=${distance[neighbor]}，前驱改为 ${selected}`)
      }
    }
    steps.push(snapshot(selected, changed))
  }
  const routes: Record<string, string[]> = {}
  for (const node of nodes) {
    if (!finite(distance[node])) {
      routes[node] = []
      continue
    }
    const path: string[] = []
    let cursor: string | null = node
    while (cursor !== null) {
      path.push(cursor)
      cursor = previous[cursor]
    }
    routes[node] = path.reverse()
  }
  const alternatives: Record<string, Set<string>> = {}
  for (const node of nodes) {
    if (!finite(distance[node])) continue
    for (const [source, row] of Object.entries(adjacency)) {
      if (source === previous[node] || !finite(distance[source])) continue
      const weight = row[node]
      if (weight !== undefined && distance[source] + weight === distance[node]) {
        (alternatives[node] ??= new Set()).add(source)
      }
    }
  }
  const ties: Record<string, PathTie[]> = {}
  for (const [node, sources] of Object.entries(alternatives)) {
    if (!finite(distance[node])) continue
    const primary = routes[node] ?? []
    if (primary.length) {
      (ties[node] ??= []).push({
        via: previous[node] ?? null, route: primary, distance: distance[node], primary: true,
      })
    }
    for (const source of [...sources].sort(compareText)) {
      const route = [...(routes[source] ?? []), node]
      if (route.length < 2 || route[route.length - 2] !== source) continue
      (ties[node] ??= []).push({ via: source, route, distance: distance[node] })
    }
  }
  const reachable = [...nodes].filter(node => routes[node]?.length)
    .sort((a, b) => (distance[a] - distance[b]) || compareText(a, b))
  const selected = target ?? (reachable.length ? reachable[reachable.length - 1] : null)
  const frames: PathFrame[] = steps.map((step, index) => ({
    id: `p${index}`, selected: step.selected,
    distances: step.distances, predecessors: step.predecessors, changed: step.changed,
    label: step.selected ? (step.changed.length ? '松弛' : '确定顶点') : '初始化',
    line: step.selected ? (step.changed.length ? 5 : 2) : 0,
  }))
  return {
    selected, routes, ties, frames,
    distance: selected === null || !finite(distance[selected]) ? null : distance[selected],
    distances: Object.fromEntries(nodes.map(node => [node, finite(distance[node]) ? distance[node] : null])),
  }
}

const QUICK_LINES: Record<string, number> = {
  开始: 0, 保存枢轴: 2, 写回左侧: 3, 写回右侧: 3, 枢轴归位: 3,
  进入左区间: 4, 进入右区间: 5, 单元素区间: 1, 空区间: 1, 区间完成: 5,
}

function quickSortFrames(values: number[]): QuickSortFrame[] {
  const array = [...values]
  const ids: (number | null)[] = values.map((_, index) => index)
  const done = new Set<number>()
  const sorting: [number, number][] = [[0, array.length - 1]]
  const frames: QuickSortFrame[] = []
  const frame = (label: string, note: string, lo: number, hi: number,
    extra: { pivot?: number; pivot_position?: number } = {}) => {
    frames.push({
      id: `q${frames.length}`, slots: [...ids], array: [...array], lo, hi, label, note,
      sorting: sorting.map(([a, b]) => [a, b] as [number, number]), done: [...done].sort((a, b) => a - b),
      phase: 'partition', line: QUICK_LINES[label] ?? null, ...extra,
    })
  }
  const sort = (lo: number, hi: number) => {
    if (lo > hi) {
      if (!frames.length) frame('空区间', '范围内没有元素。', lo, hi)
      return
    }
    if (lo === hi) {
      done.add(lo)
      frame('单元素区间', `下标 ${lo} 只有一个元素，已就位。`, lo, hi)
      sorting.pop()
      return
    }
    const pivot = array[lo]
    const pivotId = ids[lo]
    ids[lo] = null
    frame('保存枢轴', `在区间 [${lo},${hi}] 取首元素 ${pivot} 为枢轴，左端成为空位。`, lo, hi, { pivot })
    let low = lo
    let high = hi
    while (low < high) {
      while (low < high && array[high] >= pivot) high -= 1
      if (low < high) {
        array[low] = array[high]
        ;[ids[low], ids[high]] = [ids[high], null]
        frame('写回左侧', `把 ${array[low]} 填入下标 ${low}，原来的下标 ${high} 成为空位。`, lo, hi, { pivot })
        low += 1
      }
      while (low < high && array[low] <= pivot) low += 1
      if (low < high) {
        array[high] = array[low]
        ;[ids[high], ids[low]] = [ids[low], null]
        frame('写回右侧', `把 ${array[high]} 填入下标 ${high}，原来的下标 ${low} 成为空位。`, lo, hi, { pivot })
        high -= 1
      }
    }
    array[low] = pivot
    ids[low] = pivotId
    done.add(low)
    frame('枢轴归位', `枢轴 ${pivot} 落在下标 ${low}，左小右大。接下来分别处理两侧区间。`, lo, hi,
      { pivot, pivot_position: low })
    if (low - 1 >= lo) {
      sorting.push([lo, low - 1])
      frame('进入左区间', `递归处理 [${lo},${low - 1}]。`, lo, low - 1)
      sort(lo, low - 1)
    }
    if (low + 1 <= hi) {
      sorting.push([low + 1, hi])
      frame('进入右区间', `递归处理 [${low + 1},${hi}]。`, low + 1, hi)
      sort(low + 1, hi)
    }
    sorting.pop()
    frame('区间完成', `[${lo},${hi}] 已全部就位。`, lo, hi)
  }
  frame('开始', '对整个数组做快速排序，首元素为枢轴。', 0, array.length - 1)
  sort(0, array.length - 1)
  return frames
}
