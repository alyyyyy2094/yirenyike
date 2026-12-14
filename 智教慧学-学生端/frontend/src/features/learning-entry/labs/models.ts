export const topics = {
  predict: ['猜下一步', '用队列判断下一个出队的元素。', /出队|入队|先进先出|队列/],
  growth: ['复杂度曲线', '改变输入规模，比较四种时间复杂度的增长。', /复杂度|O\([n1]|增长速度/i],
  compare: ['遍历对照', '在同一棵树上比较广度优先和深度优先遍历。', /BFS|DFS|广度优先|深度优先|图的遍历/i],
  memory: ['内存布局', '在顺序表和链表中间插入元素，观察地址与指针。', /顺序表|链表|顺序存储|链式存储/],
  recursion: ['递归栈', '用阶乘观察递归调用和逐层返回。', /递归|阶乘|调用栈/],
  code: ['代码跟踪', '二分查找每轮如何缩小查找范围？', /二分查找|折半查找|二分搜索/],
  hash: ['哈希实验', '改变哈希表长度，观察冲突如何变化。', /哈希|散列|冲突处理/],
  heap: ['拖拽建堆', '交换节点，使每个父节点都满足大根堆的条件。', /大根堆|最大堆|堆排序|堆调整/],
  map: ['知识关联', '从数据结构出发，了解常用算法之间的联系。', /数据结构|知识关联|知识图谱|前置知识/],
} as const
export type Topic = keyof typeof topics
export const ids = Object.keys(topics) as Topic[]
export const terms: Record<string, string> = {
  队列: '先进先出的线性结构。从队尾加入，从队首取出。',
  时间复杂度: '输入规模增大时，基本操作次数的增长量级。',
  广度优先: '按距离从近到远逐层访问，通常用队列保存待访问节点。',
  深度优先: '沿一条路径尽量深入，无法继续时回溯。可用栈或递归实现。',
  顺序表: '元素存放在连续地址中，可通过下标直接定位。',
  链表: '用指针连接节点，节点在内存中可以不相邻。',
  递归: '把问题化为规模更小的同类问题，直到触发终止条件。',
  阶乘: '正整数 n 的阶乘为从 1 到 n 的乘积，0! 定义为 1。',
  二分查找: '在有序序列中比较中间元素，每次排除约一半的候选区间。',
  哈希表: '通过哈希函数把关键字映射到存储位置，不同关键字可能落入同一位置。',
  大根堆: '每个父节点的值都不小于子节点的完全二叉树。',
  数据结构: '数据元素的组织方式，涉及逻辑关系、存储表示和操作。',
  二叉树: '每个节点最多有两个有区别的子树，分为左子树和右子树。',
  栈: '后进先出的线性结构，插入与删除都在栈顶进行。',
}
export const connections: Record<string, string[]> = {
  数据结构: ['顺序表', '链表', '队列', '二叉树', '哈希表', '栈'],
  顺序表: ['二分查找', '链表', '数据结构'], 链表: ['顺序表', '队列', '栈'],
  队列: ['广度优先', '栈', '链表'], 栈: ['递归', '深度优先', '队列'],
  二叉树: ['大根堆', '广度优先', '深度优先'], 大根堆: ['二叉树', '顺序表'],
  广度优先: ['队列', '深度优先', '二叉树'], 深度优先: ['栈', '递归', '广度优先'],
  递归: ['栈', '阶乘', '深度优先'], 阶乘: ['递归', '栈'],
  哈希表: ['链表', '时间复杂度'], 时间复杂度: ['二分查找', '哈希表', '递归'],
  二分查找: ['顺序表', '时间复杂度'],
}
export function searchFrames(values: number[], target: number) {
  let lo = 0, hi = values.length - 1, mid = -1
  const frames: {line:number; lo:number; hi:number; mid:number; note:string}[] = []
  const save = (line: number, note: string) => frames.push({ line, lo, hi, mid, note })
  while (lo <= hi) {
    mid = -1
    save(0, '区间非空，继续查找')
    mid = Math.floor((lo + hi) / 2)
    save(1, '中点下标向下取整')
    const value = values[mid]
    if (value === target) {
      save(2, '找到目标，下标为 ' + mid)
      return frames
    }
    save(2, value + ' ≠ ' + target + '，继续比较')
    if (value < target) {
      lo = mid + 1
      save(3, value + ' < ' + target + '，排除中点及左侧')
    } else {
      hi = mid - 1
      save(4, value + ' > ' + target + '，排除中点及右侧')
    }
  }
  mid = -1
  save(5, '区间为空，没有找到目标')
  return frames
}
export function factorialFrames(n: number) {
  const stack: number[] = [], frames = []
  for (let k = n; k >= 1; k--) {
    stack.push(k)
    frames.push({ stack: [...stack], note: k === 1 ? '到达终止条件，1! = 1' : k + '! 等待 ' + (k - 1) + '! 返回' })
  }
  let value = 1
  while (stack.length) {
    const k = stack.pop()!
    const expr = k === 1 ? '1! = 1' : k + '! = ' + k + ' × ' + value
    value *= k
    frames.push({ stack: [...stack], note: expr + (k > 1 ? ' = ' + value : '') + (stack.length ? '，返回上一层' : '，计算完成') })
  }
  return frames
}
export function buckets(size: number) {
  const rows = Array.from({ length: size }, (): number[] => [])
  for (const key of [10, 17, 24, 31, 38]) rows[key % size].push(key)
  return rows
}
export function violations(heap: number[]) {
  return heap.flatMap((value, i) => i && value > heap[Math.floor((i - 1) / 2)] ? [i] : [])
}
export const growth = [
  { name: 'log₂ n', color: 'var(--accent)', fn: Math.log2 },
  { name: 'n', color: '#198979', fn: (n: number) => n },
  { name: 'n log₂ n', color: '#ba741e', fn: (n: number) => n * Math.log2(n) },
  { name: 'n²', color: '#9072d6', fn: (n: number) => n * n },
]
