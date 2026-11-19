/** 快捷入口随当前问题变化；仅展示确实可执行的演算。 */
export type ToolExample = { label: string; question: string }
export const shortestExample = '最短路径 Dijkstra\n有向图\n边：A-B:4,A-C:1,C-B:2,B-D:1,C-D:5\n起点：A\n终点：D'

const examples: Record<string, ToolExample> = {
  shortest: { label: '最短路径', question: shortestExample },
  queue: { label: '循环队列', question: '循环队列容量 3，从空队列开始，依次入队 1、入队 2、出队、入队 4。第 4 步后 rear 是多少？' },
  kmp: { label: 'KMP', question: 'KMP 的模式串 P=ABABA，求 next[5]。只给提示。' },
  hash: { label: '哈希表', question: '表长 7，线性探测，依次插入 26、12、62。为什么 62 落在 0？' },
}
const checkpoints: Record<string, ToolExample> = {
  shortest: { label: '最短路径逐轮核对', question: shortestExample + '\n核对第2轮：dist[B]=4' },
  bfs: { label: 'BFS 步骤核对', question: '核对步骤 BFS\n边：A-B,A-C,B-D,C-D\n起点：A\n邻点 A：C,B\n第3步：C' },
  queue: { label: '循环队列步骤核对', question: '核对步骤 循环队列\n容量：3\n操作：1,2,出队,4\n第4步：front=1,rear=0,count=2' },
  tree: { label: '中序遍历步骤核对', question: '核对步骤 中序遍历\n根：A\n孩子 A：B,C\n孩子 B：空,D\n第2步：节点=B；栈=[A,B]；已访问=空' },
}

export function workspaceToolSuggestions(context: string) {
  const kind = /最短|Dijkstra|Floyd|6\.5\b/i.test(context) ? 'shortest'
    : /BFS|广度优先|入队标记|6\.3\b/i.test(context) ? 'bfs'
      : /循环队列|front|rear|3\.3\b/i.test(context) ? 'queue'
        : /KMP|next\[|4\.1\b/i.test(context) ? 'kmp'
          : /哈希|散列|线性探测|7\.4\b/.test(context) ? 'hash'
            : /中序|5\.3\b/.test(context) ? 'tree' : ''
  const diagram = kind === 'shortest' ? { label: '最短路径图与逐轮演算', question: shortestExample }
    : kind === 'bfs' ? { label: '看 BFS 图', question: '画一张 BFS 图' } : undefined
  return { kind, diagram, examples: kind && examples[kind] ? [examples[kind]] : context.trim() ? [] : Object.values(examples),
    checkpoints: checkpoints[kind] ? [checkpoints[kind]] : [],
    reference: kind === 'shortest' ? '查最短路径 Dijkstra Floyd 教材' : context ? `查 ${context.slice(0, 80)} 教材` : '' }
}
