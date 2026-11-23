import type { Algorithm } from '@/api/learningTools'

export type ManualAlgorithm = Algorithm | 'linked_list'

export interface ManualEdgeRow {
  source: string
  target: string
  weight: string
}

export interface ManualTreeRow {
  node: string
  left: string
  right: string
}

export interface ManualQueueOperation {
  kind: 'enqueue' | 'dequeue'
  value: string
}

export interface ManualStackOperation {
  kind: 'push' | 'pop'
  value: string
}

export interface ManualFormState {
  edges: ManualEdgeRow[]
  start: string
  target: string
  directed: boolean
  treeRoot: string
  treeRows: ManualTreeRow[]
  weights: string
  capacity: string
  queueOperations: ManualQueueOperation[]
  stackOperations: ManualStackOperation[]
  values: string
  pivotIndex: string
  targetValue: string
  listValues: string
}

export interface ManualExamplePayload {
  algorithm: ManualAlgorithm
  arguments?: Record<string, unknown>
  linkedList?: string[]
}

export const manualAlgorithmOptions: Array<{ value: ManualAlgorithm; label: string }> = [
  { value: 'bfs', label: 'BFS' },
  { value: 'dfs', label: 'DFS' },
  { value: 'prim', label: 'Prim' },
  { value: 'shortest_path', label: '最短路径' },
  { value: 'topological', label: '拓扑排序' },
  { value: 'critical_path', label: '关键路径' },
  { value: 'tree_traversal', label: '二叉树遍历对照' },
  { value: 'tree_inorder', label: '二叉树中序' },
  { value: 'huffman', label: '哈夫曼' },
  { value: 'circular_queue', label: '循环队列' },
  { value: 'stack', label: '栈' },
  { value: 'quick_partition', label: '快排划分' },
  { value: 'binary_search', label: '折半查找' },
  { value: 'linked_list', label: '单链表' },
]

const GRAPH_ALGORITHMS = new Set<ManualAlgorithm>([
  'bfs', 'dfs', 'prim', 'shortest_path', 'topological', 'critical_path',
])
const WEIGHTED_ALGORITHMS = new Set<ManualAlgorithm>(['prim', 'shortest_path', 'critical_path'])
const START_ALGORITHMS = new Set<ManualAlgorithm>(['bfs', 'dfs', 'prim', 'shortest_path'])
const DIRECTED_CHOICE_ALGORITHMS = new Set<ManualAlgorithm>(['dfs', 'shortest_path'])

export function isGraphAlgorithm(algorithm: ManualAlgorithm): boolean {
  return GRAPH_ALGORITHMS.has(algorithm)
}

export function isWeightedAlgorithm(algorithm: ManualAlgorithm): boolean {
  return WEIGHTED_ALGORITHMS.has(algorithm)
}

export function needsStart(algorithm: ManualAlgorithm): boolean {
  return START_ALGORITHMS.has(algorithm)
}

export function allowsDirectedChoice(algorithm: ManualAlgorithm): boolean {
  return DIRECTED_CHOICE_ALGORITHMS.has(algorithm)
}

export function isTreeAlgorithm(algorithm: ManualAlgorithm): boolean {
  return algorithm === 'tree_traversal' || algorithm === 'tree_inorder'
}

export function manualAlgorithmLabel(algorithm: ManualAlgorithm): string {
  return manualAlgorithmOptions.find(item => item.value === algorithm)?.label || algorithm
}

export function manualAlgorithmHint(algorithm: ManualAlgorithm): string {
  if (isGraphAlgorithm(algorithm)) {
    return isWeightedAlgorithm(algorithm)
      ? '逐行填写带权边和起点；权值为 1–99，顶点使用单个大写字母。'
      : '逐行填写边；顶点使用单个大写字母，最多 6 个顶点、12 条边。'
  }
  if (isTreeAlgorithm(algorithm)) return '每个节点一行，左右孩子留空表示没有该孩子。'
  if (algorithm === 'huffman') return '填写 3–6 个正整数权值，用逗号或空格分隔。'
  if (algorithm === 'circular_queue') return '容量 2–9；入队填写整数，出队值留空。'
  if (algorithm === 'stack') return '按顺序添加入栈/出栈；入栈值使用单个大写字母。'
  if (algorithm === 'quick_partition') return '填写 2–12 个整数，并选择基准下标（从 0 开始）。'
  if (algorithm === 'binary_search') return '填写升序整数数组和目标值。'
  return '填写链表节点值，按顺序用逗号或空格分隔。'
}

function edge(source: string, target: string, weight = ''): ManualEdgeRow {
  return { source, target, weight }
}

function treeRow(node: string, left = '', right = ''): ManualTreeRow {
  return { node, left, right }
}

function baseForm(): ManualFormState {
  return {
    edges: [],
    start: '',
    target: '',
    directed: false,
    treeRoot: 'A',
    treeRows: [],
    weights: '',
    capacity: '4',
    queueOperations: [],
    stackOperations: [],
    values: '',
    pivotIndex: '0',
    targetValue: '',
    listValues: '',
  }
}

export function defaultManualForm(algorithm: ManualAlgorithm): ManualFormState {
  const base = baseForm()
  switch (algorithm) {
    case 'bfs':
      return { ...base, edges: [edge('A', 'B'), edge('A', 'C'), edge('B', 'D')], start: 'A' }
    case 'dfs':
      return {
        ...base,
        edges: [edge('A', 'B'), edge('A', 'C'), edge('B', 'D')],
        start: 'A',
      }
    case 'prim':
      return {
        ...base,
        edges: [edge('A', 'B', '2'), edge('A', 'C', '5'), edge('B', 'C', '1')],
        start: 'A',
      }
    case 'shortest_path':
      return {
        ...base,
        edges: [edge('A', 'B', '2'), edge('A', 'C', '5'), edge('B', 'C', '1')],
        start: 'A',
        target: 'C',
      }
    case 'topological':
      return {
        ...base,
        edges: [edge('A', 'B'), edge('A', 'C'), edge('B', 'D'), edge('C', 'D')],
      }
    case 'critical_path':
      return {
        ...base,
        edges: [
          edge('A', 'B', '2'), edge('A', 'C', '3'),
          edge('B', 'D', '4'), edge('C', 'D', '2'),
        ],
      }
    case 'tree_traversal':
    case 'tree_inorder':
      return {
        ...base,
        treeRoot: 'A',
        treeRows: [treeRow('A', 'B', 'C'), treeRow('B', 'D')],
      }
    case 'huffman':
      return { ...base, weights: '2, 3, 7, 9' }
    case 'circular_queue':
      return {
        ...base,
        capacity: '4',
        queueOperations: [
          { kind: 'enqueue', value: '1' },
          { kind: 'enqueue', value: '2' },
          { kind: 'dequeue', value: '' },
          { kind: 'enqueue', value: '3' },
        ],
      }
    case 'stack':
      return {
        ...base,
        stackOperations: [
          { kind: 'push', value: 'A' },
          { kind: 'push', value: 'B' },
          { kind: 'pop', value: '' },
        ],
      }
    case 'quick_partition':
      return { ...base, values: '5, 3, 8, 4, 2', pivotIndex: '0' }
    case 'binary_search':
      return { ...base, values: '1, 3, 5, 7, 9, 11', targetValue: '7' }
    case 'linked_list':
      return { ...base, listValues: 'A, B, C' }
  }
}

const VERTEX = /^[A-Z]$/

function readVertex(value: string, label: string): string {
  const text = value.trim().toUpperCase()
  if (!VERTEX.test(text)) throw new Error(`${label}必须是单个大写字母 A–Z`)
  return text
}

function readInteger(value: string, label: string, min: number, max: number): number {
  const text = value.trim()
  if (!/^-?\d+$/.test(text)) throw new Error(`${label}必须是整数`)
  const number = Number(text)
  if (number < min || number > max) throw new Error(`${label}需在 ${min}–${max} 之间`)
  return number
}

function splitList(value: string): string[] {
  return value.split(/[\s,，、;；]+/).map(item => item.trim()).filter(Boolean)
}

function readIntegerList(
  value: string, label: string,
  count: { min: number; max: number }, range: { min: number; max: number },
): number[] {
  const items = splitList(value)
  if (items.length < count.min || items.length > count.max) {
    throw new Error(`${label}需要 ${count.min}–${count.max} 项`)
  }
  return items.map((item, index) => readInteger(item, `${label}第 ${index + 1} 项`, range.min, range.max))
}

function buildGraphArguments(
  algorithm: ManualAlgorithm, form: ManualFormState,
): Record<string, unknown> {
  const weighted = isWeightedAlgorithm(algorithm)
  const directed = algorithm === 'topological' || algorithm === 'critical_path'
    ? true
    : DIRECTED_CHOICE_ALGORITHMS.has(algorithm)
      ? form.directed
      : false
  const edges: Array<[string, string]> = []
  const weightedEdges: Array<[string, string, number]> = []
  const seen = new Set<string>()

  form.edges.forEach((row, index) => {
    const blank = !row.source.trim() && !row.target.trim() && !row.weight.trim()
    if (blank) return
    if (!row.source.trim() || !row.target.trim()) {
      throw new Error(`第 ${index + 1} 条边缺少起点或终点`)
    }
    const source = readVertex(row.source, `第 ${index + 1} 条边起点`)
    const target = readVertex(row.target, `第 ${index + 1} 条边终点`)
    if (source === target) throw new Error(`第 ${index + 1} 条边不能是自环`)
    const key = directed ? `${source}->${target}` : [source, target].sort().join('-')
    if (seen.has(key)) throw new Error(`第 ${index + 1} 条边与前面的边重复`)
    seen.add(key)
    if (weighted) {
      if (!row.weight.trim()) throw new Error(`第 ${index + 1} 条边缺少权值`)
      weightedEdges.push([source, target, readInteger(row.weight, `第 ${index + 1} 条边权值`, 1, 99)])
    } else {
      edges.push([source, target])
    }
  })

  const count = weighted ? weightedEdges.length : edges.length
  if (!count) throw new Error('至少需要一条边')
  if (count > 12) throw new Error('边最多 12 条')
  const vertices = new Set<string>()
  for (const row of weighted ? weightedEdges : edges) {
    vertices.add(row[0])
    vertices.add(row[1])
  }
  if (vertices.size > 6) throw new Error('顶点最多 6 个')

  const args: Record<string, unknown> = {
    algorithm,
    ...(weighted ? { weighted_edges: weightedEdges } : { edges }),
  }
  if (needsStart(algorithm)) {
    const start = readVertex(form.start, '起点')
    if (!vertices.has(start)) throw new Error('起点必须出现在边表中')
    args.start = start
  }
  if (algorithm === 'shortest_path' && form.target.trim()) {
    const target = readVertex(form.target, '终点')
    if (!vertices.has(target)) throw new Error('终点必须出现在边表中')
    args.target_vertex = target
  }
  if (DIRECTED_CHOICE_ALGORITHMS.has(algorithm)) args.directed = directed
  return args
}

function buildTreeArguments(
  algorithm: ManualAlgorithm, form: ManualFormState,
): Record<string, unknown> {
  const root = readVertex(form.treeRoot, '根节点')
  const children: Record<string, { left: string | null; right: string | null }> = {}
  form.treeRows.forEach((row, index) => {
    const blank = !row.node.trim() && !row.left.trim() && !row.right.trim()
    if (blank) return
    if (!row.node.trim()) throw new Error(`第 ${index + 1} 行缺少节点名`)
    const node = readVertex(row.node, `第 ${index + 1} 行节点`)
    if (children[node]) throw new Error(`节点 ${node} 重复`)
    const left = row.left.trim() ? readVertex(row.left, `节点 ${node} 的左孩子`) : null
    const right = row.right.trim() ? readVertex(row.right, `节点 ${node} 的右孩子`) : null
    if (left === node || right === node) throw new Error(`节点 ${node} 的孩子不能是自身`)
    if (left && left === right) throw new Error(`节点 ${node} 的左右孩子不能相同`)
    children[node] = { left, right }
  })
  if (!Object.keys(children).length) throw new Error('至少需要一个树节点')
  if (!children[root]) throw new Error('根节点必须在节点表中')
  return { algorithm, root, children }
}

function buildQueueArguments(form: ManualFormState): Record<string, unknown> {
  const capacity = readInteger(form.capacity, '容量', 2, 9)
  if (form.queueOperations.length < 2 || form.queueOperations.length > 12) {
    throw new Error('操作序列需要 2–12 项')
  }
  const operations = form.queueOperations.map((item, index) => {
    if (item.kind === 'dequeue') return null
    if (!item.value.trim()) throw new Error(`第 ${index + 1} 项入队缺少数值`)
    return readInteger(item.value, `第 ${index + 1} 项入队值`, -99, 99)
  })
  if (operations.every(value => value === null)) throw new Error('至少需要一次入队')
  return { algorithm: 'circular_queue', capacity, operations }
}

function buildStackArguments(form: ManualFormState): Record<string, unknown> {
  if (form.stackOperations.length < 2 || form.stackOperations.length > 12) {
    throw new Error('栈操作需要 2–12 项')
  }
  const operations = form.stackOperations.map((item, index) => {
    if (item.kind === 'pop') return 'pop'
    return `push:${readVertex(item.value, `第 ${index + 1} 项入栈值`)}`
  })
  if (!operations.some(item => item.startsWith('push:')) || !operations.includes('pop')) {
    throw new Error('至少需要一次入栈和一次出栈')
  }
  return { algorithm: 'stack', stack_operations: operations }
}

function buildQuickPartitionArguments(form: ManualFormState): Record<string, unknown> {
  const values = readIntegerList(form.values, '数组', { min: 2, max: 12 }, { min: -99, max: 99 })
  const pivotIndex = readInteger(form.pivotIndex, '基准下标', 0, values.length - 1)
  return { algorithm: 'quick_partition', values, pivot_index: pivotIndex }
}

function buildBinarySearchArguments(form: ManualFormState): Record<string, unknown> {
  const values = readIntegerList(form.values, '数组', { min: 2, max: 12 }, { min: -99, max: 99 })
  for (let index = 1; index < values.length; index += 1) {
    if (values[index] < values[index - 1]) throw new Error('折半查找的数组必须按升序排列')
  }
  const target = readInteger(form.targetValue, '目标值', -99, 99)
  return { algorithm: 'binary_search', values, target }
}

/**
 * 把手动表单转换成 simulate_example 参数。所有校验都在前端先做一遍，
 * 后端仍会按严格 Schema 再校验；链表只在前端渲染，不调用后端。
 */
export function buildManualPayload(
  algorithm: ManualAlgorithm, form: ManualFormState,
): ManualExamplePayload {
  if (isGraphAlgorithm(algorithm)) {
    return { algorithm, arguments: buildGraphArguments(algorithm, form) }
  }
  if (isTreeAlgorithm(algorithm)) {
    return { algorithm, arguments: buildTreeArguments(algorithm, form) }
  }
  if (algorithm === 'huffman') {
    const weights = readIntegerList(form.weights, '权值', { min: 3, max: 6 }, { min: 1, max: 99 })
    return { algorithm, arguments: { algorithm, weights } }
  }
  if (algorithm === 'circular_queue') {
    return { algorithm, arguments: buildQueueArguments(form) }
  }
  if (algorithm === 'stack') {
    return { algorithm, arguments: buildStackArguments(form) }
  }
  if (algorithm === 'quick_partition') {
    return { algorithm, arguments: buildQuickPartitionArguments(form) }
  }
  if (algorithm === 'binary_search') {
    return { algorithm, arguments: buildBinarySearchArguments(form) }
  }
  const values = splitList(form.listValues)
  if (!values.length || values.length > 12) throw new Error('链表需要 1–12 个节点值')
  if (values.some(value => value.length > 8)) throw new Error('单个链表节点值最多 8 个字符')
  return { algorithm: 'linked_list', linkedList: values }
}
