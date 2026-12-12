import type {
  AgentArtsAction,
  AgentArtsChatResponse,
  AgentArtsRuntime,
  AgentArtsToolCall,
  AgentArtsVisual,
} from '@/api/agentarts'

export type AgentArtsTurnStatus = 'pending' | 'success' | 'error' | 'cancelled'

export interface AgentArtsTurn {
  id: string
  role: 'user' | 'assistant'
  content: string
  status: AgentArtsTurnStatus
  toolCalls: AgentArtsToolCall[]
  sources: string[]
  actions: AgentArtsAction[]
  visual?: AgentArtsVisual | null
  visualFrames: AgentArtsVisual[]
  sessionId?: string
  runtime?: AgentArtsRuntime
  elapsedMs?: number
}

export interface AgentArtsRuntimeRow {
  label: string
  value: string
}

/** 决赛演示固定四问：证据、演算、复合意图、教材来源。 */
export const AGENTARTS_QUICK_QUESTIONS = [
  '读取我 6.3 的学习证据',
  '用 BFS 演算 A—B、A—C、B—D、C—E',
  '先看 6.3 证据，再讲讲 BFS',
  '6.3 教材原文里 BFS 用什么数据结构',
] as const

/** 正式任务编排演示：创建、确认、进入、提示、提交都在同一个对话里完成。 */
export const AGENTARTS_TASK_QUESTIONS = [
  '开始学习 6.3 图的遍历',
  '确认并开始当前任务',
  '进入当前活动',
  '给我一点提示',
] as const

/** 图示演示：图、树、队列、栈、KMP 和最短路径。 */
export const AGENTARTS_VISUAL_QUESTIONS = [
  '用栈演示 A、B 入栈后出栈',
  '演示循环队列 容量 4 入队 1、2、3 出队 再入队 4',
  '先序遍历二叉树：根 A，左 B，右 C',
  'KMP 匹配主串 ABABABC，模式串 ABABC',
  'Dijkstra 求 A 到 C 的最短路径，边 A-B 1、B-C 1、A-C 3',
] as const

/** 更多专用结构：AVL、B 树、散列表、稀疏矩阵、广义表、多路归并、置换选择、败者树。 */
export const AGENTARTS_MORE_VISUAL_QUESTIONS = [
  'AVL 插入 1、2、3、4、5',
  'B 树 阶 3 插入 1、2、3、4、5',
  '链地址哈希 表长 5 插入 1、6、11',
  '稀疏矩阵三元组 (0,0)=5、(0,2)=3、(2,1)=7',
  '广义表 (a,(b,c),d)',
  '多路归并 1,4,7 | 2,5,8 | 3,6,9',
  '置换选择 内存 3 输入 5,3,8,1,4,7',
  '败者树 4 个叶子',
  '并查集 父指针 0,0,1,2 操作 union 0 1 union 1 2',
] as const

let turnSequence = 0

export function newAgentArtsTurnId(): string {
  turnSequence += 1
  return `agentarts-turn-${turnSequence}`
}

export function createAgentArtsTurn(role: AgentArtsTurn['role'], content = ''): AgentArtsTurn {
  return {
    id: newAgentArtsTurnId(),
    role,
    content,
    status: role === 'assistant' ? 'pending' : 'success',
    toolCalls: [],
    sources: [],
    actions: [],
    visualFrames: [],
  }
}

/** 页面只消费白名单字段；即使后端未来多返回内容，也不把原始工具参数带进 DOM。 */
export function assistantTurnFromResponse(
  response: AgentArtsChatResponse,
  elapsedMs: number,
): AgentArtsTurn {
  return {
    id: newAgentArtsTurnId(),
    role: 'assistant',
    content: response.response,
    status: 'success',
    toolCalls: response.tool_calls
      .filter(item => typeof item.name === 'string' && item.name.trim())
      .map(item => ({ name: item.name.trim(), error: Boolean(item.error) })),
    sources: response.sources
      .filter(item => typeof item === 'string' && item.trim())
      .map(item => item.trim()),
    actions: (response.actions ?? [])
      .filter(item => item.kind === 'learning_task' && item.run_id)
      .slice(0, 3)
      .map(item => ({
        kind: 'learning_task' as const,
        run_id: item.run_id,
        goal: item.goal,
        status: item.status,
        label: item.label ?? '',
        activity_id: item.activity_id ?? '',
      })),
    visual: response.visual ?? null,
    visualFrames: (response.visual_frames?.length
      ? response.visual_frames
      : response.visual ? [response.visual] : []),
    sessionId: response.session_id,
    runtime: response.runtime,
    elapsedMs,
  }
}

export function agentArtsStatusLabel(status: AgentArtsTurnStatus): string {
  if (status === 'pending') return '进行中'
  if (status === 'success') return 'success'
  if (status === 'cancelled') return '已取消'
  return '错误'
}

/** 运行详情只展示可公开字段：不包含思维链、系统提示词、令牌或完整载荷。 */
export function agentArtsRuntimeRows(turn: AgentArtsTurn): AgentArtsRuntimeRow[] {
  return [
    { label: '运行时', value: turn.runtime?.name || '未返回' },
    { label: '镜像', value: turn.runtime?.image || '未配置' },
    { label: '状态', value: agentArtsStatusLabel(turn.status) },
    {
      label: '工具',
      value: turn.toolCalls.length
        ? turn.toolCalls.map(item => item.error ? `${item.name}（错误）` : item.name).join(' / ')
        : '本轮未调用工具',
    },
    { label: '会话', value: turn.sessionId || '未返回' },
    { label: '来源', value: turn.sources.length ? turn.sources.join('；') : '本轮未返回来源' },
    { label: '耗时', value: typeof turn.elapsedMs === 'number' ? `${turn.elapsedMs} ms` : '—' },
  ]
}
