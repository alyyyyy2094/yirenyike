/** 学生端路径与路由名的唯一来源；页面不再直接写 `/student/...` 字面量。 */
import type { LocationQueryRaw } from 'vue-router'

export const STUDENT_HOME = '/student/home'
export const STUDENT_STUDY = '/student/study'
export const STUDENT_ROUTE = '/student/route'
export const STUDENT_EVIDENCE = '/student/evidence'
export const STUDENT_PLAN = '/student/plan'
export const STUDENT_METHODS = '/student/methods'
export const STUDENT_LIBRARY = '/student/library'
export const STUDENT_KNOWLEDGE = '/student/knowledge'
export const STUDENT_PRACTICE = '/student/practice'
export const STUDENT_PRACTICE_PANEL = '/student/practice/panel'
export const STUDENT_OPERATION = '/student/practice/operation'
export const STUDENT_MISTAKES = '/student/mistakes'
export const STUDENT_CHAT = '/student/chat'
export const STUDENT_AGENTARTS_CHAT = '/student/chat/agentarts'
export const STUDENT_REVIEW = '/student/review'
export const STUDENT_STUCK = '/student/stuck'
export const STUDENT_RESCUE = '/student/rescue'
export const STUDENT_PREFERENCES = '/student/preferences'

export const LOGIN_PATH = '/login'
export const REGISTER_PATH = '/register'
export const PREVIEW_LEARNING_PATH = '/preview/learning'

export const ROUTE_NAMES = {
  login: 'login',
  register: 'register',
  preview: 'preview',
  previewLearning: 'preview-learning',
  student: 'student',
  home: 'student-home',
  study: 'student-study',
  route: 'student-route',
  evidence: 'student-evidence',
  plan: 'student-plan',
  methods: 'student-methods',
  library: 'student-library',
  knowledge: 'student-knowledge',
  practice: 'student-practice',
  practicePanel: 'student-practice-panel',
  operation: 'student-operation',
  mistakes: 'student-mistakes',
  chat: 'student-chat',
  agentartsChat: 'student-agentarts-chat',
  review: 'student-review',
  stuck: 'student-stuck',
  rescue: 'student-rescue',
  preferences: 'student-preferences',
  notFound: 'not-found',
} as const

function location(path: string, query?: LocationQueryRaw) {
  return query ? { path, query } : { path }
}

export const homeRoute = (query?: LocationQueryRaw) => location(STUDENT_HOME, query)
export const studyRoute = (query?: LocationQueryRaw) => location(STUDENT_STUDY, query)
export const routePageRoute = (query?: LocationQueryRaw) => location(STUDENT_ROUTE, query)
export const evidenceRoute = (query?: LocationQueryRaw) => location(STUDENT_EVIDENCE, query)
export const planRoute = (query?: LocationQueryRaw) => location(STUDENT_PLAN, query)
export const methodsRoute = (query?: LocationQueryRaw) => location(STUDENT_METHODS, query)
export const libraryRoute = (query?: LocationQueryRaw) => location(STUDENT_LIBRARY, query)
export const knowledgeRoute = (query?: LocationQueryRaw) => location(STUDENT_KNOWLEDGE, query)
export const practiceRoute = (query?: LocationQueryRaw) => location(STUDENT_PRACTICE, query)
export const practicePanelRoute = (query?: LocationQueryRaw) => location(STUDENT_PRACTICE_PANEL, query)
export const operationRoute = (query?: LocationQueryRaw) => location(STUDENT_OPERATION, query)
export const mistakesRoute = (query?: LocationQueryRaw) => location(STUDENT_MISTAKES, query)
export const chatRoute = (query?: LocationQueryRaw) => location(STUDENT_CHAT, query)
export const agentartsChatRoute = (query?: LocationQueryRaw) => location(STUDENT_AGENTARTS_CHAT, query)
export const reviewRoute = (query?: LocationQueryRaw) => location(STUDENT_REVIEW, query)
export const stuckRoute = (query?: LocationQueryRaw) => location(STUDENT_STUCK, query)
export const rescueRoute = (query?: LocationQueryRaw) => location(STUDENT_RESCUE, query)
export const preferencesRoute = (query?: LocationQueryRaw) => location(STUDENT_PREFERENCES, query)
export const loginRoute = (query?: LocationQueryRaw) => location(LOGIN_PATH, query)
export const registerRoute = (query?: LocationQueryRaw) => location(REGISTER_PATH, query)
export const previewLearningRoute = (query?: LocationQueryRaw) => location(PREVIEW_LEARNING_PATH, query)
