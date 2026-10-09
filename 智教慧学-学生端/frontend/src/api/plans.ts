/** 学习计划（方向五结构化核销）API 封装 */
import request from '@/utils/request'

export interface PlanAction {
  type: string
  note: string
}

export interface PlanItemOut {
  id: number
  kg_node_name: string
  /** 生成时快照 0~1 */
  current_mastery: number
  /** 掌握度账本现值 0~1（无作答记录为 null） */
  live_mastery: number | null
  target_mastery: number
  actions: PlanAction[]
  status: 'pending' | 'done'
  done_at: string | null
  done_reason: 'mastery_reached' | 'manual' | null
}

export interface PlanDetail {
  weak_points?: string[]
  weekly_plan?: Array<{ week: number; theme: string; tasks: string[]; exercises: string }>
  priority_focus?: string[]
}

export interface CurrentPlan {
  plan_id: number
  course_id: number
  course_name: string
  week_label: string
  overall_goal: string | null
  plan_detail: PlanDetail | null
  progress: { total: number; done: number }
  items: PlanItemOut[]
  created_at: string | null
}

/** 当前 active 学习计划（每学科一份；生成新计划使旧的转 superseded） */
export const fetchCurrentPlans = (): Promise<{ plans: CurrentPlan[] }> => {
  return request.get('/learning/plans/current')
}

/** 移除计划项（条目可增删纪律；仅本人计划内的条目可删） */
export const deletePlanItem = (id: number): Promise<{ removed: boolean }> => {
  return request.delete(`/learning/plans/items/${id}`)
}
