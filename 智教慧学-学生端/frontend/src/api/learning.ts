import request from '@/utils/request'

// learning API 调用封装

// 掌握度层级树节点（学科→章节→小节→知识点）
export interface MasteryKnowledgePoint {
  name: string
  degree: number
  answered_count: number
  correct_count: number
}

export interface MasterySection {
  name: string
  degree: number
  process: number
  knowledge_points: MasteryKnowledgePoint[]
}

export interface MasteryChapter {
  name: string
  degree: number
  process: number
  sections: MasterySection[]
  knowledge_points: MasteryKnowledgePoint[]
}

export interface MasteryHierarchy {
  course_id: number
  course_name: string
  course_degree: number
  course_process: number
  chapters: MasteryChapter[]
  /** 未进入章树的真实知识点，复用原账本，不构造额外章节 */
  unassigned_knowledge_points?: MasteryKnowledgePoint[]
}

// 获取某学科下学生的掌握度层级树
export function fetchMasteryHierarchy(courseId: number): Promise<MasteryHierarchy> {
  return request.get('/learning/mastery/hierarchy', { params: { course_id: courseId } })
}

/** 获取当前学生各学科的 course_process 进度（供仪表盘使用）。
 *  返回格式：{ [course_id]: course_process }
 *  course_process 为 0~1 的浮点数，null 时返回 0。
 */
export function fetchDashboardProgress(): Promise<Record<number, number>> {
  return request.get('/learning/dashboard-progress')
}

/** 批量掌握度轻量通道（P0）：仅返回**有做题记录**的节点，名字 → 掌握度 0~1。
 *  shader 高光时刻消费：对比提交前后该知识点是否向上跨越 0.7 已掌握线。
 *  node_states 另含 answered_count/correct_count 与证据量分档 confidence（掌握度增强 P1）。
 */
export interface MasteryNodeState {
  kg_id: number | null
  kg_node_uid: string | null
  mastery: number
  mastery_status: 'weak' | 'learning' | 'mastered'
  answered_count: number
  correct_count: number
  confidence: 'none' | 'low' | 'medium' | 'high'
  updated_at: string | null
}

export function fetchMasteryBatch(
  courseId: number,
  nodeNames: string[],
): Promise<{
  course_id: number
  masteries: Record<string, number>
  node_states: Record<string, MasteryNodeState>
}> {
  return request.post('/learning/mastery/batch', {
    course_id: courseId,
    node_names: nodeNames,
  })
}
