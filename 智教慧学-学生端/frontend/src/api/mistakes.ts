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

// ---------------- 共性本（确认制落库的错题共性条目） ----------------

/** 落库的错题共性条目 —— 知识点×题型的共性误区（软证据，不进掌握度账本） */
export interface MistakePatternEntry {
  id: number
  course_id: number | null
  kg_id: number | null
  node_name: string | null
  kg_node_name: string | null
  kg_node_uid: string | null
  question_type: string | null
  /** 共性误区（一句话理解偏差） */
  description: string
  /** 补救动作 */
  suggestion: string
  /** 证据摘录（默认当条错题统计摘要） */
  evidence: string
  source: 'insight' | 'manual'
  status: 'active' | 'resolved'
  created_at: string
  updated_at: string
  resolved_at: string | null
}

export interface MistakePatternEntryList {
  total: number
  items: MistakePatternEntry[]
}

/** 确认落库一条共性条目（同知识点×题型的 active 条目按幂等刷新描述） */
export interface MistakePatternConfirmInput {
  confirmed: true
  description: string
  suggestion?: string
  evidence?: string
  question_type?: string | null
  kg_id?: number | null
  node_name?: string | null
  course_id?: number | null
}

/** 共性本清单（按当前登录学生；可选课程/状态过滤） */
export const fetchMistakePatternBook = (courseId?: number, status?: 'active' | 'resolved'): Promise<MistakePatternEntryList> => {
  return request.get<MistakePatternEntryList>('/mistake-patterns', {
    params: { course_id: courseId, status }
  })
}

/** 确认落库一条错题共性条目 */
export const confirmMistakePattern = (payload: MistakePatternConfirmInput): Promise<MistakePatternEntry> => {
  return request.post<MistakePatternEntry>('/mistake-patterns', payload)
}

/** 修改共性条目（改描述/建议/证据，或标记解决/重新打开） */
export const patchMistakePattern = (
  id: number,
  payload: { description?: string; suggestion?: string; evidence?: string; status?: 'active' | 'resolved' }
): Promise<MistakePatternEntry> => {
  return request.patch<MistakePatternEntry>(`/mistake-patterns/${id}`, payload)
}

/** 移除共性条目 */
export const removeMistakePattern = (id: number): Promise<void> => {
  return request.delete<void>(`/mistake-patterns/${id}`)
}
