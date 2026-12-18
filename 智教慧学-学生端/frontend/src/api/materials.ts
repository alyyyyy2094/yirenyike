import request from '@/utils/request'

/** 个人资料（合并笔记原文存档）与确认制知识点挂接 */

export interface MaterialItem {
  id: number
  kg_graph_id: number
  filename: string
  has_content: boolean
  created_at: string | null
  attached_count?: number
  pending_attachment_count?: number
}

export interface MaterialListResponse {
  total: number
  items: MaterialItem[]
}

export interface MaterialDetail extends MaterialItem {
  content: string | null
}

export interface MaterialDeleteResponse {
  id: number
  deleted_chunks: number
  stale_attachments?: number
  note: string
}

export interface MaterialAttachment {
  id: number
  material_id: number | null
  material_graph_id: number
  course_id: number
  base_graph_id: number
  base_node_uid: string | null
  base_node_name: string
  entity_text: string
  quote: string | null
  chunk_id: string | null
  match_type: string
  match_score: number | null
  status: 'suggested' | 'confirmed' | 'rejected' | 'stale'
  confirmed_at: string | null
  created_at: string | null
}

export interface AttachmentListResponse {
  total: number
  items: MaterialAttachment[]
}

export async function fetchMaterials(kgGraphId?: number): Promise<MaterialListResponse> {
  const params = kgGraphId != null ? { kg_graph_id: kgGraphId } : undefined
  return request.get('/materials', { params }) as unknown as MaterialListResponse
}

export async function getMaterial(id: number): Promise<MaterialDetail> {
  return request.get(`/materials/${id}`) as unknown as MaterialDetail
}

export async function deleteMaterial(id: number): Promise<MaterialDeleteResponse> {
  return request.delete(`/materials/${id}`) as unknown as MaterialDeleteResponse
}

export async function fetchAttachments(materialId?: number, courseId?: number): Promise<AttachmentListResponse> {
  const params: Record<string, number> = {}
  if (materialId != null) params.material_id = materialId
  if (courseId != null) params.course_id = courseId
  return request.get('/materials/attachments', { params }) as unknown as AttachmentListResponse
}

export async function suggestAttachments(materialId: number, courseId?: number): Promise<AttachmentListResponse & { material_id: number }> {
  const params = courseId != null ? { course_id: courseId } : undefined
  return request.post(`/materials/${materialId}/attach/suggest`, undefined, { params }) as unknown as AttachmentListResponse & { material_id: number }
}

export async function confirmAttachment(
  attachmentId: number,
  target?: { base_node_uid?: string | null; base_node_name?: string | null },
): Promise<{ item: MaterialAttachment }> {
  return request.post(`/materials/attachments/${attachmentId}/confirm`, target ?? {}) as unknown as { item: MaterialAttachment }
}

export async function rejectAttachment(attachmentId: number): Promise<{ item: MaterialAttachment }> {
  return request.post(`/materials/attachments/${attachmentId}/reject`) as unknown as { item: MaterialAttachment }
}
