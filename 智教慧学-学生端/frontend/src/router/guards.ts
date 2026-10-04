import type { Router } from 'vue-router'

/**
 * 路由守卫——单人自用平台，仅做登录态检查，无角色区分。
 */
export function setupGuards(router: Router) {
  router.beforeEach((to, _from, next) => {
    // Public routes: login, register - no auth check
    if (to.meta.public) {
      next()
      return
    }

    const token = localStorage.getItem('token')

    // Not logged in → redirect to login
    if (!token) {
      next('/login')
      return
    }

    next()
  })
}
