/** 前端课程目录唯一入口：统一使用题库侧的课程表（含 kg_id），不再另取 learning catalogs。 */
import { fetchCourses } from './practice'

export interface CourseCatalogItem {
  course_id: number
  course_name: string
}

export async function fetchCourseCatalog(): Promise<CourseCatalogItem[]> {
  const rows = await fetchCourses()
  return rows.map(row => ({ course_id: row.course_id, course_name: row.course_name }))
}
