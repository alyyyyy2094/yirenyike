import { STUDENT_AGENTARTS_CHAT, STUDENT_PLAN } from '@/router/paths'

/**
 * 学习工作台内部导航的落点。
 *
 * 正式工作台页和 AgentArts 竞赛页复用同一套工作台组件；任务打开、确认目标、
 * 来源草稿等内部跳转必须留在当前入口，不能从竞赛页跳回 /student/plan。
 */
export function workspaceBasePath(path: string): string {
  return path === STUDENT_AGENTARTS_CHAT ? STUDENT_AGENTARTS_CHAT : STUDENT_PLAN
}
