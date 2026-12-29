import { createRouter, createWebHistory } from 'vue-router'
import { hasUnsavedExperiment } from '@/features/visual-apps/liveFrames'
import { setupGuards } from './guards'
import { isAgentArtsDemoEnabled } from '@/api/agentarts'
import {
  LOGIN_PATH, REGISTER_PATH, ROUTE_NAMES, STUDENT_HOME, STUDENT_PLAN,
} from './paths'

/**
 * 登录与注册使用品牌入口。学生页共用课程路线外壳与浅色、深色主题。
 * 路由名从 router/paths.ts 读取，页面导航优先使用同文件的 path builder。
 */
const router = createRouter({
  // from_stuck仅传卡点标识；课程/来源由后端核验，focus_stuck补读并高亮本人原卡（含已解决）。
  // from_skill携带课程/图及原目标/当前站UID，后端核验后带入；返回前按稳定UID核对原目标。
  history: createWebHistory(),
  routes: [
    // 登录回程由守卫保留完整学生页地址，登录页校验后返回；无有效地址时进入首页。
    // ==================== Auth ====================
    {
      path: LOGIN_PATH,
      name: ROUTE_NAMES.login,
      component: () => import('@/pages/auth/Login.vue'),
      meta: { public: true },
    },
    {
      path: REGISTER_PATH,
      name: ROUTE_NAMES.register,
      component: () => import('@/pages/auth/Register.vue'),
      meta: { public: true },
    },

    // 独立交互预览：公开演示数据，无业务请求，不放宽正式学习页的登录校验。
    {
      path: '/preview',
      name: ROUTE_NAMES.preview,
      component: () => import('@/layouts/WorkbenchLayout.vue'),
      meta: { public: true },
      children: [
        {
          path: 'learning',
          name: ROUTE_NAMES.previewLearning,
          component: () => import('@/pages/student/LearningTaskPreview.vue'),
        },
      ],
    },

    // ==================== 学习端（单人自用） ====================
    {
      path: '/student',
      name: ROUTE_NAMES.student,
      component: () => import('@/layouts/WorkbenchLayout.vue'),
      redirect: STUDENT_HOME,
      children: [
        // 书桌首页展示学习书签、个人作答日历与课程进度；旧仪表盘地址保留。
        { path: 'home', name: ROUTE_NAMES.home, component: () => import('@/pages/student/HomeHub.vue') },
        { path: 'dashboard', redirect: STUDENT_HOME },
        // 课程学情只做证据解释；学习路线独立成页；任务仍进 plan 对话工作台。
        { path: 'study', name: ROUTE_NAMES.study, component: () => import('@/pages/student/StudyStatus.vue') },
        { path: 'route', name: ROUTE_NAMES.route, component: () => import('@/pages/student/StudyRoute.vue') },
        // 学习档案：完整证据、弱点画像、策略效果、学习记忆与目标合同；默认不进入学情首屏。
        { path: 'evidence', name: ROUTE_NAMES.evidence, component: () => import('@/pages/student/StudyEvidence.vue') },
        // 默认进入双专题任务与提交后的按需诊断；公开预览仍独立。
        { path: 'agent', redirect: to => ({ path: STUDENT_PLAN, query: {
          ...to.query, assistant_mode: '1', ...(typeof to.query.turn === 'string' ? { assistant_turn: to.query.turn } : {}),
        } }) },
        { path: 'plan', name: ROUTE_NAMES.plan, component: () => import('@/features/learning-entry/StudentPlanEntry.vue') },
        // 教学运行时 P3 只读实验页：仅开发环境注册，生产不暴露。
        ...(import.meta.env.DEV
          ? [{ path: 'runtime', component: () => import('@/features/teaching-runtime/TeachingRuntimeP3.vue') }]
          : []),
        { path: 'methods', name: ROUTE_NAMES.methods, component: () => import('@/pages/student/MethodGallery.vue') },
        // 知识：知识库负责导入（图谱随导入形成），知识图谱负责查看
        { path: 'library', name: ROUTE_NAMES.library, component: () => import('@/pages/student/KnowledgeLibrary.vue') },
        // view=skill + graphId/skillTarget 只保存目标身份；从练习返回时重新读取掌握度。
        { path: 'knowledge', name: ROUTE_NAMES.knowledge, component: () => import('@/pages/student/KnowledgeExplore.vue') },
        // 练习：题目练习（含做题记录标签）+ 结构操作（过程性知识载体）
        { path: 'practice', name: ROUTE_NAMES.practice, component: () => import('@/pages/student/PracticeHome.vue') },
        { path: 'practice/panel', name: ROUTE_NAMES.practicePanel, component: () => import('@/pages/student/Practice.vue') },
        { path: 'practice/operation', name: ROUTE_NAMES.operation, component: () => import('@/pages/student/OperationPractice.vue') },
        { path: 'mistakes', name: ROUTE_NAMES.mistakes, component: () => import('@/pages/student/MistakePatterns.vue') },
        // AI 助学
        { path: 'chat', name: ROUTE_NAMES.chat, component: () => import('@/pages/student/Chat.vue') },
        // AgentArts 竞赛演示页只在显式打开开关时注册；关闭后直达地址落到 404。
        ...(isAgentArtsDemoEnabled()
          ? [{
              path: 'chat/agentarts',
              name: ROUTE_NAMES.agentartsChat,
              component: () => import('@/pages/student/AgentArtsWorkbench.vue'),
            }]
          : []),
        // 巩固
        { path: 'review', name: ROUTE_NAMES.review, component: () => import('@/pages/student/ReviewQueue.vue') },
        { path: 'stuck', name: ROUTE_NAMES.stuck, component: () => import('@/pages/student/StuckBook.vue') },
        { path: 'rescue', name: ROUTE_NAMES.rescue, component: () => import('@/pages/student/RescueCenter.vue') },
        // 设置
        { path: 'preferences', name: ROUTE_NAMES.preferences, component: () => import('@/pages/student/Preferences.vue') },
      ],
    },

    {
      path: '/',
      redirect: LOGIN_PATH,
    },
    {
      path: '/:pathMatch(.*)*',
      name: ROUTE_NAMES.notFound,
      component: () => import('@/pages/misc/404.vue'),
      meta: { public: true },
    },
  ],
})

setupGuards(router)

// 多个实验共用一次确认，账号失效时不阻碍退出。
router.beforeResolve((to, from) => {
  if (to.path === LOGIN_PATH || to.fullPath.split('#')[0] === from.fullPath.split('#')[0]) return
  if (hasUnsavedExperiment()) return window.confirm('实验进度尚未保存，离开可能丢失最近操作。确认离开吗？')
})

export default router
