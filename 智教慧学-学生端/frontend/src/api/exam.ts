import request from '@/utils/request'

/** 试卷提交响应 —— 前端凭 task_id 轮询解析进度 */
export interface PaperSubmitResponse {
  paper_id: number
  task_id: string
  status: string
  status_url: string
}

export interface ExamQuestionItem {
  id: number
  question_no: string
  question_type: string
  content: string
  options: string[]
  score: number | null
  answer: string | null
  kg_node_name: string | null
  kg_node_uid: string | null
  /** exact / substring / semantic / manual */
  match_type: string | null
  /** 挂接置信度 0~1；未挂接为 null */
  confidence: number | null
  confirmed: boolean
  /** 选项质量 lint 提醒（卷题入库规范清理立项 M2）：确认面板标黄，只提醒不拦截 */
  lint_warnings: string[]
}

export interface PaperListItem {
  id: number
  original_filename: string
  kg_graph_id: number
  status: 'pending' | 'processing' | 'pending_confirm' | 'completed' | 'failed'
  error: string | null
  question_count: number
  total_score: number | null
  /** 已入库题库可练的题数（0=尚未入库——确认挂接 ≠ 入库可练） */
  ingested_count: number
  created_at: string | null
}

export interface PaperDetail extends PaperListItem {
  questions: ExamQuestionItem[]
  /** 已入库题库可练的题数（M3，0=尚未入库） */
  ingested_count: number
}

/** 解析状态轮询响应 —— pending_confirm 时携带题目与挂接结果 */
export interface PaperParseStatus {
  task_id: string
  status: 'processing' | 'pending_confirm' | 'failed' | 'completed'
  questions?: ExamQuestionItem[]
  question_count?: number
  error?: string | null
}

/** 复习路径单项 —— ROI = 考频 × 分值 × (1 − 掌握度)，规则引擎可复算 */
export interface RescuePathItem {
  rank: number
  kg_node_name: string
  kg_id: number
  kg_node_uid: string | null
  identity_conflict: boolean
  paper_count: number
  question_count: number
  total_score: number
  avg_score_per_paper: number
  freq_ratio: number
  score_ratio: number
  /** 无作答记录按 0 计（mastery_known=false，界面明牌） */
  mastery: number
  mastery_known: boolean
  roi: number
  advice: string | null
}

export interface RescueOverview {
  paper_count: number
  linked_question_count: number
  unlinked_question_count: number
  node_count: number
  /** 卷数 <3：样本量不足，路径仅供参考 */
  sample_warning: boolean
  items: RescuePathItem[]
}

/** 上传试卷并提交解析（multipart） */
export const submitExamPaper = (file: File, kgGraphId?: number): Promise<PaperSubmitResponse> => {
  const formData = new FormData()
  formData.append('file', file)
  if (kgGraphId != null) formData.append('kg_graph_id', String(kgGraphId))
  return request.post('/exam/papers', formData) as unknown as Promise<PaperSubmitResponse>
}

/** 轮询解析状态（terminal 时后端已把题目落库） */
export const fetchPaperStatus = (taskId: string): Promise<PaperParseStatus> => {
  return request.get(`/exam/papers/status/${taskId}`)
}

export const fetchPaperList = (): Promise<PaperListItem[]> => {
  return request.get('/exam/papers')
}

export const fetchPaperDetail = (paperId: number): Promise<PaperDetail> => {
  return request.get(`/exam/papers/${paperId}`)
}

/** 人工改挂：节点名来自图谱节点搜索结果（不做前端自定义归一化） */
export const relinkQuestion = (
  questionId: number,
  kgNodeName: string
): Promise<ExamQuestionItem> => {
  return request.put(`/exam/questions/${questionId}`, { kg_node_name: kgNodeName })
}

/** 确认落定：挂接裁决生效，回写题数与总分；全文切片进检索域（deep 可指定该卷） */
export const confirmPaper = (
  paperId: number
): Promise<{
  paper_id: number
  status: string
  question_count: number
  total_score: number | null
  chunks_ingested?: number
  chunk_note?: string
}> => {
  return request.post(`/exam/papers/${paperId}/confirm`)
}

/** 卷题入库可练（M3）：卷面无答案的题由 LLM 生成参考答案（约 1 分钟），入库后走现有练习判分闭环 */
export const ingestPaper = (
  paperId: number
): Promise<{
  paper_id: number
  ingested: number
  skipped_unlinked: number
  skipped_no_answer: number
  skipped_duplicated: number
  ingested_total: number
}> => {
  return request.post(`/exam/papers/${paperId}/ingest`)
}

export const deleteExamPaper = (paperId: number): Promise<{ status: string }> => {
  return request.delete(`/exam/papers/${paperId}`)
}

export const fetchRescueOverview = (kgGraphId?: number): Promise<RescueOverview> => {
  return request.get('/exam/overview', { params: { kg_graph_id: kgGraphId } })
}

/** 批量生成复习建议文案（LLM；失败时调用方回退规则文案） */
export const fetchRescueAdvice = (
  items: Array<{
    node_name: string
    mastery: number
    paper_count: number
    question_count: number
    total_score: number
  }>
): Promise<{ advices: Record<string, string> }> => {
  return request.post('/exam/advice', { items })
}
