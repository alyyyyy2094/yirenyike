/**
 * 学习洞察 API — 学习日历 / 周报（纵向触达，2026-10-11 立项实现）。
 * 聚合口径见 backend insights_service：UTC 日切、周起始周一、streak 宽口径。
 */
import request from '@/utils/request'

export interface CalendarDay {
  date: string
  answered: number
  correct: number
  /** 学习时长（页面可见时长近似，time-on-task 埋点） */
  minutes: number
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
  /** 学习时长分钟数（time-on-task 埋点） */
  minutes: number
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

/** 学习时长段（time-on-task 埋点上报载荷；纯构造逻辑见 utils/studyTime.ts） */
export interface TimeLogPayload {
  scene: 'practice' | 'review' | 'knowledge'
  duration_seconds: number
  started_at: string
  ended_at: string
  /** 题目级有效计时（EP-1）：总停留仍为 duration_seconds，有效时间另记。 */
  question_id?: number
  effective_seconds?: number
  effective_capped?: boolean
}

/** 时长批量上报（合批心跳 + 页面卸载 keepalive 两通道；失败安静丢弃）
 *  useStudyTimer 走原生 fetch(keepalive) 上报（axios 包装不保活），此函数供契约登记与非常规调用。 */
export const postTimeLog = (logs: TimeLogPayload[]): Promise<{ recorded: number }> => {
  return request.post('/learning/time-log', { logs })
}
