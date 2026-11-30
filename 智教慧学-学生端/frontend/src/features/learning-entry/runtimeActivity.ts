import type { RuntimeEvent, RuntimeTraceEntry } from '@/api/teachingRuntime'

export interface RuntimeActivity {
  key: string
  label: string
  state: 'running' | 'done' | 'waiting' | 'failed'
}

const toolLabels: Record<string, string> = {
  read_visible_source: '读取课程教材',
  read_fact_card: '读取教材事实卡',
  find_reference: '查找公开资料',
  demonstrate_process: '生成算法过程',
  find_exercise: '查找可用练习',
  simulate_example: '演算示例',
  demonstrate_method: '演示方法',
  analyze_quantitative: '复算数据',
  compare_trace: '核对步骤',
  read_learning_evidence: '核对学习记录',
  read_review_due: '查看到期复习',
  verify_material_quotes: '核对引文',
  review_open_answer: '核对作答',
  list_resumable_runs: '查看可继续的任务',
}

function toolActivity(name: string, state: RuntimeActivity['state']): RuntimeActivity {
  const label = Object.prototype.hasOwnProperty.call(toolLabels, name) ? toolLabels[name] : '执行学习工具'
  return { key: 'tool-' + label, label, state }
}

export function activityFromEvent(event: RuntimeEvent): RuntimeActivity | null {
  switch (event.type) {
    case 'route_started': return { key: 'route', label: '理解问题', state: 'running' }
    case 'route_finished': return { key: 'route', label: '理解问题', state: 'done' }
    case 'model_started': return { key: 'answer', label: '组织回答', state: 'running' }
    case 'model_finished': return { key: 'answer', label: '组织回答', state: 'done' }
    case 'tool_started': return toolActivity(String(event.data.name), 'running')
    case 'tool_finished': return toolActivity(String(event.data.name), 'done')
    case 'tool_error': return toolActivity(String(event.data.name), 'failed')
    case 'expert_started': return { key: 'expert', label: '请教学专家协助', state: 'running' }
    case 'expert_finished': return { key: 'expert', label: '请教学专家协助', state: 'done' }
    case 'expert_error': return { key: 'expert', label: '请教学专家协助', state: 'failed' }
    default: return null
  }
}

export function recordActivity(activities: RuntimeActivity[], next: RuntimeActivity) {
  // 中间的模型决策用于安排工具，学生只需要看到接下来执行的动作。
  if ((next.key.startsWith('tool-') || next.key === 'expert') && activities[activities.length - 1]?.key === 'answer') {
    activities.pop()
  }
  if (activities[activities.length - 1]?.key === next.key) {
    activities[activities.length - 1] = next
  } else {
    activities.push(next)
  }
}

export function summarizeRuntimeTrace(trace: RuntimeTraceEntry[]): RuntimeActivity[] {
  const steps: RuntimeActivity[] = []
  for (const entry of trace) {
    const state = entry.status === 'failed' ? 'failed' : 'done'
    switch (entry.stage) {
      case '理解':
        recordActivity(steps, { key: 'route', label: '理解问题', state })
        break
      case '回答':
        recordActivity(steps, { key: 'answer', label: '组织回答', state })
        break
      case '工具':
        recordActivity(steps, toolActivity(entry.tool || '', state))
        break
      case '专家':
        recordActivity(steps, { key: 'expert', label: '请教学专家协助', state })
        break
      case '等待':
        if (entry.label === '等待学生补充') {
          recordActivity(steps, { key: 'wait', label: '等待你的回答', state: 'waiting' })
        }
        break
      case '正式命令':
        recordActivity(steps, { key: 'action', label: '应用学习操作', state })
        break
      case '错误':
        recordActivity(steps, { key: 'error', label: '处理遇到问题', state: 'failed' })
        break
    }
  }
  return steps
}
