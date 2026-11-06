/** 图谱路由不可用文案：区分"不存在/不可访问/未完成"，不泄露跨账号资源身份。 */

export interface GraphStatusLike {
  status?: string | null
}

export interface CourseBindingLike {
  kg_id?: number | null
}

/** 图谱列表里找不到该图，或图状态不可用时，给出可执行且不泄露的说明。 */
export function describeGraphError(graph: GraphStatusLike | null | undefined): string {
  if (!graph) return '该图谱不存在、不可访问或尚未构建完成，请返回图谱列表核对'
  if (graph.status === 'completed') return ''
  if (graph.status === 'failed') return '该图谱构建失败，请重新上传文档'
  return '该图谱还没有构建完成'
}

/** 按学科进入图谱时，先区分"学科不可见/未绑定"再判断图状态。 */
export function describeCourseGraphError(
  course: CourseBindingLike | null | undefined,
  graph: GraphStatusLike | null | undefined,
): string {
  if (!course) return '该学科不存在或当前账号不可访问'
  if (course.kg_id == null) return '该学科还没有绑定知识图谱，请先上传文档构建'
  return describeGraphError(graph)
}
