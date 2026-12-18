/** 五格能力只读视图 API（EP-3；只读本人，不新增页面/路由）。 */
import request from '@/utils/request'

export type AbilityDimensionId = 'remember' | 'understand' | 'operate' | 'transfer' | 'explain'
export type AbilityStatus = 'unseen' | 'helped' | 'just_learned' | 'steady'

export interface AbilityDimension {
  id: AbilityDimensionId
  label: string
  description: string
}

export interface AbilityMasteryItem {
  id: number | null
  course_id: number
  kg_id: number | null
  kg_node_uid: string
  kg_node_name: string | null
  dimension: AbilityDimensionId
  dimension_label: string
  status: AbilityStatus
  status_label: string
  evidence_count: number
  independent_count: number
  helped_count: number
  last_evidence_at: string | null
  last_independent_at: string | null
  basis: string
}

export interface AbilityProfile {
  items: AbilityMasteryItem[]
  summary: {
    total_items: number
    by_status: Record<string, number>
    by_dimension: Record<string, number>
  }
  dimensions: AbilityDimension[]
}

export const fetchAbilityProfile = (
  courseId?: number | null,
  filters?: { kg_node_uid?: string; dimension?: AbilityDimensionId },
): Promise<AbilityProfile> => {
  return request.get('/learning/ability-profile', {
    params: {
      ...(courseId ? { course_id: courseId } : {}),
      ...(filters?.kg_node_uid ? { kg_node_uid: filters.kg_node_uid } : {}),
      ...(filters?.dimension ? { dimension: filters.dimension } : {}),
    },
  })
}
