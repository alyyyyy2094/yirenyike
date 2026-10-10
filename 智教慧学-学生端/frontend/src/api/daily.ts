/** 每日触达（每日画像 / 每日一题）API 封装 */
import request from '@/utils/request'

export interface DailyWeakNode {
  node: string
  /** 0~1 */
  mastery: number
}

export interface DailyCourseSnapshot {
  course_id: number
  course_name: string
  /** 有作答节点的掌握度均值 0~1；冷启动为 null */
  mastery_avg: number | null
  /** 课程进度 0~1；无记录为 null */
  process: number | null
  weak_top: DailyWeakNode[]
  answered_yesterday: number
  correct_yesterday: number
  /** 今日做题统计（判分钩子失效快照后惰性重算，答完回刷） */
  answered_today: number
  correct_today: number
}

export interface DailyProfileSnapshot {
  courses: DailyCourseSnapshot[]
  generated_at: string
}

export interface DailyQuestionInfo {
  question_id: number
  question_description: string
  question_type: string
  question_difficulty: number
  kg_node_name: string | null
  course_id: number
  /** 当日是否已作答（实时核对，不落库存） */
  answered_today: boolean
}

export interface DailyToday {
  date: string
  profile: DailyProfileSnapshot | null
  question: DailyQuestionInfo | null
}

/** 当日画像快照 + 每日一题（当日行缺失时后端惰性生成，幂等） */
export const fetchDailyToday = (): Promise<DailyToday> => {
  return request.get('/daily/today')
}
