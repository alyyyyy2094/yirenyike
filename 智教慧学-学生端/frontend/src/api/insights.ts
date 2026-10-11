/**
 * 学习洞察 API — 学习日历 / 周报（纵向触达，2026-10-11 立项实现）。
 * 聚合口径见 backend insights_service：UTC 日切、周起始周一、streak 宽口径。
 */
import request from '@/utils/request'

export interface CalendarDay {
  date: string
  answered: number
  correct: number
}

export interface LearningCalendar {
  start_date: string
  today: string
  days: CalendarDay[]
  /** 连续有作答天数（今天未作答从昨天回溯，宽口径） */
  streak: number
}

export interface WeekStats {
  answered: number
  correct: number
  /** 新掌握知识点数（窗口内有作答且当前掌握≥0.6，近似口径） */
  mastered_nodes: number
  stuck_resolved: number
  /** 复习完成数（评分流水，2026-10-11 起积累） */
  review_done: number
}

export interface WeeklyReport {
  week_start: string
  this_week: WeekStats
  last_week: WeekStats
}

export const fetchLearningCalendar = (weeks = 26): Promise<LearningCalendar> => {
  return request.get('/learning/calendar', { params: { weeks } })
}

export const fetchWeeklyReport = (offset = 0): Promise<WeeklyReport> => {
  return request.get('/learning/weekly', { params: { offset } })
}
