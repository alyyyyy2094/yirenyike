import request from '@/utils/request'

export interface GraphNode {
  id: string
  uid?: string | null
  name: string
  type: string
  description: string
  degree: number
  /** 当前学生掌握度 0~1；null/undefined = 未学过（无做题记录），与 0 分（学过全错）区分 */
  mastery?: number | null
  /** 掌握度证据量分档（with_mastery=true 合入）；技能树解锁还要求至少 medium */
  mastery_confidence?: 'none' | 'low' | 'medium' | 'high' | null
  /** 技能树模式注入的展示标记（非接口字段）：前置未掌握锁定，前端灰显 + 🔒 */
  locked?: boolean
  /** 技能树视图（M2）注入的展示标记（非接口字段）：知识点所属顶层章（名字上色点 + hover 章名） */
  chapterColor?: string
  chapterName?: string
  /** 技能树视图注入的展示标记（非接口字段）：主章内直接挂接小节名（层内分组排序，''=章头直挂组） */
  skillSection?: string
  /** 学习状态角标（with_states=true 合入；本人按节点名计数，仅 >0 才挂字段） */
  stuck_open?: number
  mistake_active?: number
  review_due?: number
  /** 个人资料已确认挂接数（with_personal=true，UID 优先） */
  personal_attachment_count?: number
  /** 本人真实错题记录数（with_personal=true，UID 优先） */
  wrong_count?: number
  personal_status?: string
  /** 课程邻居补学情时返回的本人作答证据；未作答节点不返回。 */
  answered_count?: number
  correct_count?: number
}

export interface GraphEdge {
  source: string
  target: string
  relationship_name: string
  description?: string
  /** 边合同分层（backbone/fact/pedagogy）；旧图可能没有。 */
  layer?: string
  /** 仅事实层且关系词为依赖/前提时为 true；普通关联不得当作先修。 */
  prerequisite?: boolean
  confidence?: string | null
  review_status?: string | null
}

export interface GraphStats {
  total_nodes: number
  total_edges: number
  node_types: Record<string, number>
}

export interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
  stats: GraphStats
}

export interface SearchResult {
  results: Array<{
    id: string
    name: string
    type: string
    description: string
  }>
}

export interface KgGraphInfo {
  id: number
  graph_name: string
  original_filename: string
  course_id: number | null
  node_count: number
  edge_count: number
  chunk_count: number
  status: 'pending' | 'completed' | 'failed'
  /** 图谱分级（改善项 3）：base 基准图（合并目标、误删保护）/ material 资料图 */
  scope: 'base' | 'material'
  /** 公共教材只读；个人创建的图谱可修改。 */
  is_public?: boolean
  /** 构建质量报告（改善项 5 + 依赖边体检）；旧图无此数据为 null */
  quality_report: GraphQualityReport | null
  created_at: string
}

/** 依赖边体检报告（2026-10-12 立项：建图完成自动体检，与 ai 侧 dependency_audit.py 同一实现） */
export interface DependencyAuditReport {
  knowledge_points: number
  prereq_edges: number
  zero_prereq_count: number
  hubs_without_prereq: Array<{ name: string; chapter: string; degree: number; downstream: string[] }>
  cycles: Array<{ members: string[]; inner_edges: string[] }>
  cross_chapter_suspicious: Array<{ source: string; target: string; source_chapter: string; target_chapter: string }>
  same_chapter_edges_count: number
  chapter_distribution: Record<string, number>
}

/** 构建质量报告（改善项 5） */
export interface GraphQualityReport {
  chunks?: number
  failed_chunks?: number
  nodes?: number
  edges?: number
  pruned_nodes?: number
  isolated_removed?: number
  chapter_coverage?: number
  elapsed_seconds?: number
  dependency_audit?: DependencyAuditReport
}

/** 构建质量报告（改善项 5） */
export interface BuildQualityResponse {
  graph_id: number
  graph_name: string
  status: string
  quality_report: GraphQualityReport
}

export interface DeleteGraphStats {
  graph_id: number
  graph_name: string
  original_filename: string
  node_count: number
  edge_count: number
  chunk_count: number
  status: string
}

export async function fetchGraphStats(graphId: number): Promise<DeleteGraphStats> {
  return request.get(`/knowledge/graphs/${graphId}/stats`)
}

export async function fetchGraphList(scope?: 'base' | 'material'): Promise<KgGraphInfo[]> {
  return request.get('/knowledge/graphs', { params: scope ? { scope } : {} })
}

/** 修改图谱分级标记（改善项 3）：base 基准图 / material 资料图 */
export async function setGraphScope(graphId: number, scope: 'base' | 'material'): Promise<KgGraphInfo> {
  return request.put(`/knowledge/graphs/${graphId}/scope`, { scope })
}

/** 构建质量报告（改善项 5）；旧图未采集返回 404 */
export async function fetchBuildQuality(graphId: number): Promise<BuildQualityResponse> {
  return request.get(`/kg/build/quality/${graphId}`)
}

export async function fetchGraphData(
  graphName?: string,
  withStates = false,
  withPersonal = false,
): Promise<GraphData> {
  const params: Record<string, string> = {}
  if (graphName) params.graph_name = graphName
  // with_mastery：后端按当前学生合入节点掌握度（0~1；null=未学过），图未绑课程时安静降级
  params.with_mastery = 'true'
  // with_states：合入本人学习状态角标计数（未解决卡点/活跃共性/到期复习）；仅图谱页需要
  if (withStates) params.with_states = 'true'
  // with_personal：合入本人已确认个人资料挂接数与 UID 优先错题统计
  if (withPersonal) params.with_personal = 'true'
  return request.get('/kg/graph/data', { params })
}

/** 以指定节点为中心的 1-hop 关联子图（GraphData 同构，额外带中心与邻居总数） */
export interface NeighborsGraph extends GraphData {
  center_id: string
  total_neighbors: number
  mastery_status?: string
}
export async function fetchNodeNeighbors(
  graphName: string | undefined,
  nodeId: string,
  maxNeighbors = 40,
  courseId?: number,
): Promise<NeighborsGraph> {
  const params: Record<string, string | number> = { node_id: nodeId, max_neighbors: maxNeighbors }
  if (graphName) params.graph_name = graphName
  if (courseId != null) params.course_id = courseId
  return request.get('/kg/graph/neighbors', { params })
}

// ── 节点学习状态明细（图谱节点角标点开后的列表）──

export interface StuckStateItem {
  id: number
  description: string
  evidence: string
  source: string
  created_at?: string | null
}

export interface MistakeStateItem {
  id: number
  description: string
  suggestion: string
  question_type?: string | null
  source: string
}

export interface ReviewStateItem {
  id: number
  target_type: 'question' | 'node' | 'card'
  question_id?: number | null
  question_stem?: string | null
  card_meta?: Record<string, unknown> | null
  due_date: string
  overdue_days: number
}

export interface NodeStateDetails {
  node_name: string
  stuck_points: StuckStateItem[]
  mistake_patterns: MistakeStateItem[]
  review_items: ReviewStateItem[]
}

/** 单个知识点的学习状态明细（卡点描述 / 共性内容 / 到期复习的具体题目）；只读 */
export async function fetchNodeStateDetails(
  graphName: string | undefined,
  nodeName: string,
  nodeUid?: string | null,
): Promise<NodeStateDetails> {
  const params: Record<string, string> = { node_name: nodeName }
  if (nodeUid) params.node_uid = nodeUid
  if (graphName) params.graph_name = graphName
  return request.get('/kg/graph/node-states', { params })
}

export interface PersonalAttachmentState {
  material_id: number
  filename: string
  quote: string
  chunk_id: string
  base_node_uid: string | null
  base_node_name: string
  confirmed_at?: string | null
}

export interface PersonalNodeStates {
  status: 'ok' | 'unavailable'
  node_uid?: string | null
  node_name?: string | null
  attachments: PersonalAttachmentState[]
  wrong_count: number
  mistake_active: number
  stuck_open: number
  last_wrong_at?: string | null
}

/** 节点详情：本人已确认资料片段 + UID 优先错题/卡点统计（只读且仅本人） */
export async function fetchPersonalStates(
  params: { nodeUid?: string | null; nodeName?: string | null; courseId?: number | null; graphName?: string | null },
): Promise<PersonalNodeStates> {
  const query: Record<string, string | number> = {}
  if (params.nodeUid) query.node_uid = params.nodeUid
  if (params.nodeName) query.node_name = params.nodeName
  if (params.courseId != null) query.course_id = params.courseId
  if (params.graphName) query.graph_name = params.graphName
  return request.get('/kg/graph/personal-states', { params: query }) as unknown as PersonalNodeStates
}

export async function searchNodes(query: string, graphName?: string): Promise<SearchResult> {
  const params: Record<string, string> = { q: query }
  if (graphName) params.graph_name = graphName
  return request.get('/kg/graph/search', { params })
}

export async function deleteGraph(graphId: number): Promise<{ status: string; graph_id: number }> {
  return request.delete(`/knowledge/graphs/${graphId}`)
}

// ---- 知识图谱编辑 CRUD ----

export interface CreatedNode {
  node_id: string
  name: string
  type: string
  description: string
}

export interface UpdatedNode {
  node_id: string
  name: string
  type: string
  description: string
}

export interface DeleteNodeResult {
  deleted_node_id: string
  deleted_edge_count: number
}

export interface CreatedEdge {
  source_node_id: string
  target_node_id: string
  relationship_name: string
  description: string
}

export interface UpdatedEdge {
  source_node_id: string
  target_node_id: string
  relationship_name: string
  description: string
}

export interface DeleteEdgeResult {
  source_node_id: string
  target_node_id: string
}

export async function createNode(
  graphName: string,
  name: string,
  type: string,
  description: string,
): Promise<CreatedNode> {
  return request.post('/kg/graph/node', { graph_name: graphName, name, type, description })
}

export async function updateNode(
  graphName: string,
  nodeId: string,
  fields: Partial<{ name: string; type: string; description: string }>,
): Promise<UpdatedNode> {
  return request.put(`/kg/graph/node/${encodeURIComponent(nodeId)}`, {
    graph_name: graphName,
    ...fields,
  })
}

export async function deleteNode(
  graphName: string,
  nodeId: string,
): Promise<DeleteNodeResult> {
  return request.delete(`/kg/graph/node/${encodeURIComponent(nodeId)}`, {
    params: { graph_name: graphName },
  })
}

export async function createEdge(
  graphName: string,
  sourceId: string,
  targetId: string,
  relationshipName: string,
  description?: string,
): Promise<CreatedEdge> {
  return request.post('/kg/graph/edge', {
    graph_name: graphName,
    source_node_id: sourceId,
    target_node_id: targetId,
    relationship_name: relationshipName,
    description: description ?? '',
  })
}

export async function updateEdge(
  graphName: string,
  sourceId: string,
  targetId: string,
  fields: Partial<{ relationship_name: string; description: string }>,
): Promise<UpdatedEdge> {
  return request.put('/kg/graph/edge', {
    graph_name: graphName,
    source_node_id: sourceId,
    target_node_id: targetId,
    ...fields,
  })
}

export async function deleteEdge(
  graphName: string,
  sourceId: string,
  targetId: string,
): Promise<DeleteEdgeResult> {
  return request.delete('/kg/graph/edge', {
    params: {
      graph_name: graphName,
      source_node_id: sourceId,
      target_node_id: targetId,
    },
  })
}

// ==================== 图谱版本迁移（改善项 7） ====================

export interface MigrationMapping {
  old_name: string
  old_uid: string | null
  new_name: string
  new_uid: string
  match_type: 'exact' | 'alias' | 'vector'
  similarity: number
}

export interface MigrationPlanResponse {
  task_id: string
  old_graph_name: string
  new_graph_name: string
  mappings: MigrationMapping[]
  unmatched: { old_name: string; old_uid: string | null; suggestion?: { name: string; similarity: number } | null }[]
}

/** 生成版本迁移配对预览（确认制，不落库） */
export async function generateMigrationPlan(oldGraphId: number, newGraphId: number): Promise<MigrationPlanResponse> {
  return request.post('/kg/migration/plan', { old_graph_id: oldGraphId, new_graph_id: newGraphId })
}

/** 执行迁移：确认的映射对改写学习记录，基准图角色交给新图 */
export async function confirmMigration(
  taskId: string,
  confirmed: { old_name: string; new_name: string }[],
): Promise<{ pairs_executed: number; mastery_migrated: number; questions_migrated: number; base_graph: string }> {
  return request.post(`/kg/migration/confirm/${taskId}`, { confirmed })
}

// ── 同名异义节点拆分（改善项 6 延伸）──

export interface SplitSense {
  chapter_id: string
  chapter_name: string
  edges: { dir: 'in' | 'out'; peer_id: string; peer_name: string; peer_type: string; rel: string; desc: string }[]
  suggested_new_name: string
}

export interface SplitAnalyzeResponse {
  task_id: string
  graph_name: string
  node: { id: string; name: string; type: string; description: string; uid: string | null }
  splittable: boolean
  reason: string
  senses: SplitSense[]
  questions: { id: number; type: string; stem: string }[]
  mastery_count: number
  edge_total: number
}

/** 同名异义分析：节点关联边按对端顶层章聚成语境簇（确认制，不落库） */
export async function analyzeNodeSplit(graphName: string, nodeName: string): Promise<SplitAnalyzeResponse> {
  return request.post('/kg/split/analyze', { graph_name: graphName, node_name: nodeName })
}

/** 确认拆分：新建拆分节点并重定向所选语境簇的边（题目/掌握度保留在原名节点） */
export async function confirmNodeSplit(
  taskId: string,
  senseIndex: number,
  newName: string,
): Promise<{ moved_edges: number; new_name: string; chapter_name: string }> {
  return request.post(`/kg/split/confirm/${taskId}`, { sense_index: senseIndex, new_name: newName })
}
