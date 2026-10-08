import request from '@/utils/request'

/** 个人资料（合并笔记原文存档）*/

export interface MaterialItem {
  id: number
  kg_graph_id: number
  filename: string
  has_content: boolean
  created_at: string | null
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
  note: string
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
