import request from '@/utils/request'

export interface TaskSubmitResponse {
  task_id: string
  status: string
  status_url: string
  result_url: string
}

export interface KgBuildStatusResponse {
  task_id: string
  status: 'pending' | 'processing' | 'completed' | 'failed'
  chunks?: number
  nodes?: number
  edges?: number
  error?: string
  /** chunk 级构建进度（改善项 5；处理中时后端从 Redis 透出） */
  progress?: { stage: string; done: number; total: number; updated_at?: number }
}

export interface KgBuildResult {
  chunks: number
  nodes: number
  edges: number
  status: string
  error?: string
}

export async function submitKgBuild(
  file: File,
  courseId?: number,
  scope: 'base' | 'material' = 'material',
): Promise<TaskSubmitResponse> {
  const formData = new FormData()
  formData.append('file', file)
  if (courseId != null) {
    formData.append('course_id', String(courseId))
  }
  formData.append('scope', scope)
  return request.post('/kg/build', formData, { timeout: 310000 }) as unknown as TaskSubmitResponse
}

export async function getKgBuildStatus(taskId: string): Promise<KgBuildStatusResponse> {
  return request.get(`/kg/build/status/${taskId}`) as unknown as KgBuildStatusResponse
}

export async function getKgBuildResult(taskId: string): Promise<KgBuildResult> {
  return request.get(`/kg/build/result/${taskId}`) as unknown as KgBuildResult
}

// ---- 追加合并（改善项 1）：笔记/讲义并入基准图，合并预览确认制 ----

export interface MergeNodePlanItem {
  name: string
  type: string
  existing_type?: string | null
  description?: string
  match_type?: 'exact' | 'alias' | null
  canonical_name?: string | null
  suggest_name?: string | null
  suggest_similarity?: number | null
  /** 默认并入门槛命中（类型一致 + 相似度 ≥0.80 + 名字互含）——前端据此默认勾选 */
  suggest_default?: boolean | null
}

export interface MergePlan {
  target_graph: string
  new_nodes: MergeNodePlanItem[]
  merge_nodes: MergeNodePlanItem[]
  new_edges: number
  merge_edges: number
}

export type MergePhase =
  | 'pending' | 'processing' | 'pending_confirm'
  | 'completed' | 'failed' | 'discarded'

export interface MergePreviewResponse {
  task_id: string
  status: MergePhase
  chunks?: number
  nodes?: number
  edges?: number
  error?: string
  plan?: MergePlan
}

export interface MergeConfirmResponse {
  task_id: string
  status: 'completed'
  created: number
  merged: number
  edges_created: number
  edges_skipped: number
  total_nodes: number
  total_edges: number
  chunks_ingested?: number
  description_fused?: number
  aliases_written?: number
  alias_ignored?: string[]
  annexation_blocked?: number
  /** 预览中用户剔除的节点数（不落库，相关边一并丢弃） */
  excluded_nodes?: number
  /** 确认后自动生成的挂接建议条数 */
  attachment_suggestions?: number
}

export interface MergeSubmitResponse extends TaskSubmitResponse {
  kg_graph_id?: number
  target_graph_name?: string
}

export async function submitMergeUpload(file: File, targetGraphId?: number): Promise<MergeSubmitResponse> {
  const formData = new FormData()
  formData.append('file', file)
  if (targetGraphId != null) {
    formData.append('target_graph_id', String(targetGraphId))
  }
  return request.post('/kg/merge/upload', formData) as unknown as MergeSubmitResponse
}

export async function submitMergeText(
  filename: string,
  content: string,
  targetGraphId?: number,
): Promise<MergeSubmitResponse> {
  const body: Record<string, unknown> = { filename, content }
  if (targetGraphId != null) body.target_graph_id = targetGraphId
  return request.post('/kg/merge/upload-text', body) as unknown as MergeSubmitResponse
}

export async function getMergePreview(taskId: string): Promise<MergePreviewResponse> {
  return request.get(`/kg/merge/preview/${taskId}`) as unknown as MergePreviewResponse
}

export async function confirmMerge(
  taskId: string,
  aliasMerges?: { alias: string; target: string }[],
  excludedNodes?: string[],
): Promise<MergeConfirmResponse> {
  return request.post(`/kg/merge/confirm/${taskId}`, {
    alias_merges: aliasMerges ?? [],
    excluded_nodes: excludedNodes ?? [],
  }) as unknown as MergeConfirmResponse
}

export async function discardMerge(taskId: string): Promise<{ task_id: string; status: string }> {
  return request.post(`/kg/merge/discard/${taskId}`) as unknown as { task_id: string; status: string }
}
