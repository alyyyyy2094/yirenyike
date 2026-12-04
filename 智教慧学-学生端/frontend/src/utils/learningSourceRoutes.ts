import { planRoute } from '@/router/paths'

/** 复习/操作/计划入口只携带来源草稿；课程、专题与身份仍由服务端核对。 */
export const reviewTaskRoute = (id: number) => planRoute({ from_review: String(id) })
export const operationTaskRoute = (id: number) => planRoute({ from_operation: String(id) })
export const planTaskRoute = (id: number) => planRoute({ from_plan: String(id) })
