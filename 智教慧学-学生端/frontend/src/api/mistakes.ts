import request from '@/utils/request'

/** 错题模式条目 —— 按课程/图谱/知识点汇总的当前错题（只读客观统计） */
export interface MistakePattern {
  course_id: number | null
  kg_id: number | null
  node_name: string | null
  /** 当前不同错题数（按每题最后保存的判分，非作答次数） */
  wrong_question_count: number
  /** 题型 → 当前错题数（题库原始类型码，缺值为 unknown） */
  question_type_counts: Record<string, number>
  /** 该组当前错题的记录最大创建时间（非最近重做时间，不可用于推断趋势） */
  last_recorded_at: string | null
  summary: string
}

export interface MistakePatternsResponse {
  total_wrong_questions: number
  total_patterns: number
  items: MistakePattern[]
  basis: string
}

/** 当前错题按知识点/题型只读汇总
 *  @param courseId 可选，按课程过滤
 *  @param limit 条目上限（1~500，默认 100；只截断 items，total_* 为全量）
 */
export const fetchMistakePatterns = (courseId?: number, limit = 100): Promise<MistakePatternsResponse> => {
  return request.get<MistakePatternsResponse>('/mistakes/patterns', {
    params: { course_id: courseId, limit }
  })
}

/** 单个知识点的共性误区归纳（LLM，软证据仅供参考） */
export interface MistakeInsightItem {
  node_name: string
  /** 共性误区（一句话提炼理解偏差，非表面错误） */
  mistake: string
  /** 具体可执行的补救动作 */
  suggestion: string
}

export interface MistakeInsightResponse {
  insights: MistakeInsightItem[]
  /** 本次归纳依据的错题明细条数（0 = 无当前错题，未调用 LLM） */
  detail_count: number
  /** 错题明细达到上限，可能未含全部错题 */
  truncated: boolean
}

/** 错题共性误区归纳（手动触发；失败降级为空归纳，客观统计不受影响） */
export const fetchMistakeInsight = (courseId?: number): Promise<MistakeInsightResponse> => {
  return request.post<MistakeInsightResponse>('/mistakes/insight', { course_id: courseId ?? null })
}
