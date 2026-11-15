import type { LearningTutoring } from '@/api/learningRuns'

export type ProcessState = 'done' | 'active' | 'pending' | 'error'

export type ProcessStep = {
  label: string
  detail?: string
  state?: ProcessState
}

const step = (label: string, detail?: string, state: ProcessState = 'done'): ProcessStep => ({ label, detail, state })

export function drawingProcess(status: 'ok' | 'clarify' | 'rejected'): ProcessStep[] {
  const common = [
    step('识别为 BFS 绘图请求', '读取消息中的无向边、起点和终止步骤'),
    step('交由 Agent 提取参数', '只取边、起点与目标步骤，不生成图'),
    step('校验图结构', '顶点不超过 6 个，边不超过 12 条'),
    step('调用确定性演算', '复用 simulate_example 生成队列与访问顺序'),
  ]
  if (status === 'ok') return [...common, step('生成 BFS 步骤卡', '已按目标步骤截取演算')]
  if (status === 'clarify') {
    return [...common.slice(0, 2), step('需要补充起点', '图参数不完整，先追问再绘图', 'active')]
  }
  return [...common.slice(0, 2), step('不是可画的 BFS 图', '未调用演算工具', 'error')]
}

export function referenceProcess(): ProcessStep[] {
  return [
    step('识别为教材检索', '读取本节/主题关键词'),
    step('检索公开 OpenDSA 索引', '只在本地索引中匹配章节'),
    step('筛选公开章节', '最多展示 3 条，不访问站外'),
  ]
}

export function exampleProcess(subject: string): ProcessStep[] {
  return [
    step('识别画图/演算请求', `本次主题：${subject}`),
    step('选择内置示例', '使用已审核的示例图或权值'),
    step('加载演算卡', '只展示过程，不计入任务进度'),
  ]
}

export function answerProcess(): ProcessStep[] {
  return [
    step('识别为本题作答', '优先于普通对话处理'),
    step('提交服务端判分', '保存作答并返回规则结果'),
    step('更新学习证据', '刷新活动、掌握度和下一步'),
  ]
}

export function nextProcess(): ProcessStep[] {
  return [
    step('识别继续/换题请求', '读取当前任务与活动状态'),
    step('打开下一活动', '按已确认路线推进'),
  ]
}

export function readProcess(): ProcessStep[] {
  return [
    step('识别阅读完成', '确认当前阅读活动'),
    step('保存阅读进度', '进入下一安排'),
  ]
}

export function helpProcess(): ProcessStep[] {
  return [
    step('识别求助请求', '读取当前题目上下文'),
    step('记录本题受助', '独立验证会另换新题'),
  ]
}

export function practiceProcess(): ProcessStep[] {
  return [
    step('识别补练请求', '读取最近一次作答'),
    step('创建补练活动', '保留原路线与进度'),
  ]
}

export function tutoringProcess(record: LearningTutoring): ProcessStep[] {
  const mode = record.reply_to_id ? '追问' : record.request_kind === 'hint' ? '提示' : '讲解'
  const citations = record.result?.citations?.length ?? 0
  const modelState: ProcessState = record.status === 'completed' ? 'done'
    : record.status === 'pending' ? 'active' : 'error'
  const replyState: ProcessState = record.status === 'completed' ? 'done'
    : record.status === 'pending' ? 'pending' : 'error'
  return [
    step(`识别为${mode}请求`, record.target_kind === 'submitted_attempt' ? '绑定已提交作答' : '绑定当前活动'),
    step('检索当前可用教材与规则', citations ? `${citations} 条本题来源` : '使用当前可见材料'),
    step('调用辅导模型并校验引用', record.result?.model ? `模型：${record.result.model}` : '等待模型返回', modelState),
    step('生成可追问的回复',
      record.status === 'completed' ? (record.result?.bfs_example ? '附带 BFS 精选导读' : '保留本题引用') : '本次未形成可用回复',
      replyState),
  ]
}
