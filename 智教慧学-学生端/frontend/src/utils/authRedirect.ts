import { LOGIN_PATH, STUDENT_HOME } from '@/router/paths'

/** 登录只恢复本站学生页面；任务身份仍由后端按登录账号核验。 */
export function safeReturnPath(value: unknown): string {
  const fallback = STUDENT_HOME
  if (typeof value !== 'string' || !/^\/student(?:\/|\?|#|$)/.test(value) || /[\u0000-\u0020\\]/.test(value)) return fallback
  try {
    const url = new URL(value, 'https://local.invalid')
    if (url.origin !== 'https://local.invalid' || !/^\/student(?:\/|$)/.test(url.pathname)) return fallback
    // 路径中的编码分隔符不作为回程，避免浏览器/路由的解码差异。
    if (/%(?:2f|5c)/i.test(url.pathname)) return fallback
    const decoded = decodeURIComponent(url.pathname)
    if (/[\u0000-\u0020\\]/.test(decoded)) return fallback
    return url.pathname + url.search + url.hash
  } catch { return fallback }
}

export function loginUrl(target: unknown): string {
  return `${LOGIN_PATH}?` + new URLSearchParams({ redirect: safeReturnPath(target) }).toString()
}
