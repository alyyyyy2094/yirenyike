import { createRouter, createWebHistory } from 'vue-router'
import { setupGuards } from './guards'

/**
 * 登录与注册使用品牌入口。学生页共用课程路线外壳与浅色、深色主题。
 */
const router = createRouter({
  // from_stuck仅传卡点标识；课程/来源由后端核验，focus_stuck补读并高亮本人原卡（含已解决）。
  // from_skill携带课程/图及原目标/当前站UID，后端核验后带入；返回前按稳定UID核对原目标。
  history: createWebHistory(),
  routes: [
    // 登录回程由守卫保留完整学生页地址，登录页校验后返回；无有效地址时进入首页。
    // ==================== Auth ====================
    {
      path: '/login',
      component: () => import('@/pages/auth/Login.vue'),
      meta: { public: true },
    },
    {
      path: '/register',
      component: () => import('@/pages/auth/Register.vue'),
      meta: { public: true },
    },

    // 独立交互预览：公开演示数据，无业务请求，不放宽正式学习页的登录校验。
    {
      path: '/preview',
      component: () => import('@/layouts/WorkbenchLayout.vue'),
      meta: { public: true },
      children: [
        { path: 'learning', component: () => import('@/pages/student/LearningTaskPreview.vue') },
      ],
    },

    // ==================== 学习端（单人自用） ====================
    {
      path: '/student',
      component: () => import('@/layouts/WorkbenchLayout.vue'),
      redirect: '/student/home',
      children: [
        // 书桌首页展示学习书签、个人作答日历与课程进度；旧仪表盘地址保留。
        { path: 'home', component: () => import('@/pages/student/HomeHub.vue') },
        { path: 'dashboard', redirect: '/student/home' },
        // 课程学情只做证据解释；学习路线独立成页；任务仍进 /student/plan 对话工作台。
        { path: 'study', component: () => import('@/pages/student/StudyStatus.vue') },
        { path: 'route', component: () => import('@/pages/student/StudyRoute.vue') },
        // 学习档案：完整证据、弱点画像、策略效果、学习记忆与目标合同；默认不进入学情首屏。
        { path: 'evidence', component: () => import('@/pages/student/StudyEvidence.vue') },
        // 默认进入双专题任务与提交后的按需诊断；公开预览仍独立。
        { path: 'agent', redirect: to => ({ path: '/student/plan', query: {
          ...to.query, assistant_mode: '1', ...(typeof to.query.turn === 'string' ? { assistant_turn: to.query.turn } : {}),
        } }) },
        { path: 'plan', component: () => import('@/features/learning-entry/StudentPlanEntry.vue') },
        // 教学运行时 P3 只读实验页：仅开发环境注册，生产不暴露。
        ...(import.meta.env.DEV
          ? [{ path: 'runtime', component: () => import('@/features/teaching-runtime/TeachingRuntimeP3.vue') }]
          : []),
        { path: 'methods', component: () => import('@/pages/student/MethodGallery.vue') },
        // 知识：知识库负责导入（图谱随导入形成），知识图谱负责查看
        { path: 'library', component: () => import('@/pages/student/KnowledgeLibrary.vue') },
        // view=skill + graphId/skillTarget 只保存目标身份；从练习返回时重新读取掌握度。
        { path: 'knowledge', component: () => import('@/pages/student/KnowledgeExplore.vue') },
        // 练习：题目练习（含做题记录标签）+ 结构操作（过程性知识载体）
        { path: 'practice', component: () => import('@/pages/student/PracticeHome.vue') },
        { path: 'practice/panel', component: () => import('@/pages/student/Practice.vue') },
        { path: 'practice/operation', component: () => import('@/pages/student/OperationPractice.vue') },
        { path: 'mistakes', component: () => import('@/pages/student/MistakePatterns.vue') },
        // AI 助学
        { path: 'chat', component: () => import('@/pages/student/Chat.vue') },
        // 巩固
        { path: 'review', component: () => import('@/pages/student/ReviewQueue.vue') },
        { path: 'stuck', component: () => import('@/pages/student/StuckBook.vue') },
        { path: 'rescue', component: () => import('@/pages/student/RescueCenter.vue') },
        // 设置
        { path: 'preferences', component: () => import('@/pages/student/Preferences.vue') },
      ],
    },

    {
      path: '/',
      redirect: '/login',
    },
    {
      path: '/:pathMatch(.*)*',
      component: () => import('@/pages/misc/404.vue'),
      meta: { public: true },
    },
  ],
})

setupGuards(router)

export default router
