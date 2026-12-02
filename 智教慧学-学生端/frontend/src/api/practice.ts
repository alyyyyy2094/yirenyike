import type { LearningWriteReceipt } from './learningReliability'
import request from '@/utils/request'

/** AI 出题草稿（视频笔记出题/覆盖缺口补题共用；确认制：前端勾选后走 ingestQuestions 落库） */
export interface QuestionDraft {
  kg_id?: number | null
  kg_node_uid?: string | null
  question_type: string
  question_description: string
  question_options: string[] | null
  question_answer: string
  question_explanation: string | null
  kg_node_name: string | null
  question_difficulty: number
}

export interface QuestionIngestResult {
  ingested: number
  skipped: { index: number; reason: string }[]
  /** 选项质量 lint 提醒（卷题清理立项 M2）：已入库，随响应透出供前端明牌 */
  warnings: { index: number; warning: string }[]
  course_id: number
}

/** AI 出题草稿确认入库（服务端二次净化：题型码白名单/选项答案一致性/难度 clamp） */
export const ingestQuestions = (items: QuestionDraft[], courseId?: number): Promise<QuestionIngestResult> => {
  return request.post('/practice/questions/ingest', { course_id: courseId ?? null, items })
}

// ==================== 题库覆盖缺口分析（M1 只读全景 + M2 缺口补题，docs/plans/一人一课-题库覆盖缺口分析） ====================

export type CoverageTier = 'uncovered' | 'thin' | 'covered'

export interface CoverageNode {
  kg_node_name: string
  question_count: number
  tier: CoverageTier
  mastery: number | null
}

export interface CoverageChapter {
  name: string
  total_nodes: number
  uncovered: number
  nodes: CoverageNode[]
}

export interface CoverageGap {
  kg_node_name: string
  chapter: string
  mastery: number | null
}

export interface CoverageResponse {
  course_id: number
  graph_available: boolean
  summary: { total_nodes: number; uncovered: number; thin: number; covered: number }
  chapters: CoverageChapter[]
  priority_gaps: CoverageGap[]
}

/** 覆盖度全景（实时查询：红=零题/黄=1~2/绿≥3，题源口径非掌握度口径） */
export const fetchCoverage = (courseId: number): Promise<CoverageResponse> => {
  return request.get<CoverageResponse>('/practice/coverage', { params: { course_id: courseId } })
}

export interface CoverageGenerateResult {
  kg_node_name: string
  drafts: QuestionDraft[]
  sources: { chapter_path: string | null; source: string | null }[]
}

/** 缺口补题草稿（双锚定：教材切片锚内容 + 同课程近题锚风格；草稿不入库，走 ingestQuestions 确认） */
export const generateCoverageQuestions = (
  courseId: number,
  kgNodeName: string,
  count = 3,
): Promise<CoverageGenerateResult> => {
  return request.post<CoverageGenerateResult>(
    '/practice/questions/coverage-generate',
    { course_id: courseId, kg_node_name: kgNodeName, count },
    { timeout: 200000 },
  )
}

export interface Course {
  course_id: number;
  course_name: string;
  course_description?: string;
  kg_id?: number;
  created_at: string;
  updated_at: string;
}

export interface Question {
  question_id: number;
  kg_id?: number | null;
  kg_node_uid?: string | null;
  question_description: string;
  question_answer: string;
  question_options?: any;
  question_type: string;
  question_difficulty: number;
  question_explanation?: string;
  course_id: number;
  kg_node_name?: string;
  /** 来源试卷（M3 卷题入库）；null=常规题库题 */
  source_paper_id?: number | null;
  created_at: string;
  updated_at: string;
}

export interface ExerciseRecordCreate {
  question_id: number;
  course_id: number;
  kg_node_name?: string;
  question_type: string;
  question_difficulty: number;
  do_stu_answer: string;
  /** P3 过程信号：本题用过的最高提示级别 / 是否看过讲解（仅标注） */
  hint_level?: number;
  used_lecture?: boolean;
}

export interface ExerciseRecord {
  receipt?: LearningWriteReceipt
  do_id: number;
  question_id: number;
  stu_id: number;
  course_id?: number;
  kg_node_name?: string;
  question_type?: string;
  question_difficulty?: number;
  do_stu_answer: string;
  do_score?: number | null;
  do_isTrue?: boolean | null;
  iserror_firstly?: boolean | null;
  assisted?: boolean | null;
  misconception?: string | null;
  misconception_id?: string | null;
  created_at: string;
}

export interface ExerciseRecordListItem {
  do_id: number;
  question_id: number;
  question_description: string;
  course_name?: string;
  question_type?: string;
  question_difficulty?: number;
  do_stu_answer: string;
  assisted?: boolean | null;
  do_score?: number | null;
  do_isTrue?: boolean | null;
  kg_node_name?: string;
  created_at: string;
}

// practice API 调用封装
export const fetchCourses = (): Promise<Course[]> => {
  return request.get<Course[]>('/practice/courses')
}

export const fetchQuestions = (courseId?: number, kgNodeName?: string, difficulty?: number): Promise<Question[]> => {
  return request.get<Question[]>('/practice/questions', {
    params: { course_id: courseId, kg_node_name: kgNodeName, difficulty }
  })
}

export const fetchQuestionById = (questionId: number): Promise<Question> => {
  return request.get<Question>(`/practice/questions/${questionId}`)
}

/** 刷题流抽题（2026-10-12 跳过沉底修订）：四档 未做→做错→跳过→排除已做对
 *  @param kgNodeNames 章节下知识点集合；空=不限知识点
 *  @param excludeQuestionId 排除刚做过的题
 *  @param sourcePaperId 来源试卷过滤（试卷模块随机刷）
 *  excludeQuestionIds 排除本轮已见题（flowRound 承载，服务端上限 1000 并 422 校验）
 *  preferEasy 目标学习同档内先易后难；自由练习默认随机
 *  question 为 null = 范围内已刷完；served_tier 明牌本轮命中档（耗尽=exhausted）
 */
export const fetchNextQuestion = (
  courseId: number,
  kgNodeNames: string[] = [],
  excludeQuestionId?: number,
  sourcePaperId?: number,
  excludeQuestionIds: number[] = [],
  preferEasy = false,
): Promise<{
  question: Question | null
  stats: {
    total: number
    untouched: number
    wrong: number
    skipped: number
    done_right: number
    served_tier: 'untouched' | 'wrong' | 'skipped' | 'exhausted'
  }
  reason_code?: 'session_exhausted' | 'completed' | 'empty_scope'
}> => {
  return request.get('/practice/next-question', {
    params: {
      course_id: courseId,
      kg_node_names: kgNodeNames.join(','),
      exclude_question_id: excludeQuestionId,
      exclude_question_ids: excludeQuestionIds.length ? excludeQuestionIds.join(',') : undefined,
      source_paper_id: sourcePaperId,
      prefer_easy: preferEasy || undefined,
    }
  })
}

/** 刷题流跳过落痕（跳过沉底立项 M1）：未判分行记"已见未做"，抽题池据此沉底；不算作答 */
export const skipQuestion = (questionId: number): Promise<{ skipped: boolean }> =>
  request.post(`/practice/questions/${questionId}/skip`)

/** 课程全部题目的做题三态：'right' | 'wrong'；无键 = 未做 */
export const fetchQuestionStatus = (courseId: number): Promise<Record<string, 'right' | 'wrong'>> => {
  return request.get<{ status: Record<string, 'right' | 'wrong'> }>('/practice/question-status', {
    params: { course_id: courseId }
  }).then(resp => resp.status)
}

/** 提交答案并存储做题记录 */
export const submitExerciseRecord = (data: ExerciseRecordCreate, requestId?: string): Promise<ExerciseRecord> => {
  return request.post<ExerciseRecord>('/practice/submit', data, requestId ? { headers: { 'Idempotency-Key': requestId } } : undefined)
}

/** 获取做题记录
 *  @param courseId 可选，按学科筛选
 *  @param wrongOnly 可选，仅获取错题
 */
export const fetchExerciseRecords = (courseId?: number, wrongOnly?: boolean): Promise<ExerciseRecordListItem[]> => {
  return request.get<ExerciseRecordListItem[]>('/practice/exercise-records', {
    params: { course_id: courseId, wrong_only: wrongOnly }
  })
}

/** 获取按学科分组的错题记录
 *  返回格式：{ [course_id]: { course_name, records: [...] } }
 */
export const fetchWrongRecordsGrouped = (): Promise<Record<number, { course_name: string; records: ExerciseRecordListItem[] }>> => {
  return request.get<Record<number, { course_name: string; records: ExerciseRecordListItem[] }>>('/practice/wrong-records/grouped')
}

/** 仪表盘 - 为你推荐：学科下未做过的新题，按掌握度薄弱加权（薄弱知识点的题优先；无掌握度记录退化为随机）
 *  返回：{ question: Question | null, random_index: number, id_list: number[] }
 */
export const fetchDashboardNewQuestion = (courseId: number): Promise<{ question: Question | null; random_index: number; id_list: number[] }> => {
  return request.get('/practice/dashboard/new-question', {
    params: { course_id: courseId }
  })
}

/** 仪表盘 - 获取学科下做题记录中的随机题目（做题记录用）
 *  返回：{ question: Question | null, random_index: number, id_list: number[] }
 */
export const fetchDashboardRecordQuestion = (courseId: number): Promise<{ question: Question | null; random_index: number; id_list: number[] }> => {
  return request.get('/practice/dashboard/record-question', {
    params: { course_id: courseId }
  })
}
