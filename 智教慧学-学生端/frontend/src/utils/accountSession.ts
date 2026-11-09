/** 账号切换使请求、对象URL及已加载页面失效；跨标签页不能沿用旧页面身份。 */
let currentToken = typeof localStorage === 'undefined' ? null : localStorage.getItem('token')
let version = 0
const urls = new Set<string>()

export function changeAccountSession(token: string | null) {
  if (currentToken === token) return
  currentToken = token
  version += 1
  for (const url of urls) URL.revokeObjectURL(url)
  urls.clear()
}

export function accountSnapshot() {
  if (currentToken !== localStorage.getItem('token')) throw new Error('账号已在其他标签页切换，请刷新')
  return { token: currentToken, version }
}

export function isCurrentAccount(snapshot: ReturnType<typeof accountSnapshot>) {
  return snapshot.version === version && snapshot.token === localStorage.getItem('token')
}

/** 从当前 JWT 读取学生ID；刷新后 auth.user 尚未加载时仍可用于本人缓存分区。 */
export function accountStudentId(): string | null {
  try {
    const { token } = accountSnapshot()
    if (!token) return null
    const part = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    const id = String(JSON.parse(atob(part)).sub ?? '')
    return /^[1-9]\d{0,18}$/.test(id) ? id : null
  } catch { return null }
}

/** 本机个人缓存用账号ID分区；旧版无归属键保留但不自动读入任一账号。 */
export function accountStorageKey(prefix: string): string | null {
  const id = accountStudentId()
  return id ? `${prefix}:student:${id}` : null
}

export async function privateImageHtml(html: string): Promise<string> {
  const snapshot = accountSnapshot()
  const matches = [...html.matchAll(/<img\b[^>]*\bsrc=["'](\/api\/video\/notes\/shot\/[^"']+)["'][^>]*>/g)]
  for (const match of matches) {
    try {
      const response = await fetch(match[1], { headers: snapshot.token ? { Authorization: `Bearer ${snapshot.token}` } : {},
        cache: 'no-store', redirect: 'error' })
      if (!response.ok) throw new Error('截图不可用')
      const blob = await response.blob()
      if (!isCurrentAccount(snapshot)) throw new Error('账号已切换')
      const url = URL.createObjectURL(blob)
      urls.add(url)
      html = html.replace(match[0], match[0].replace(match[1], url))
    } catch {
      html = html.replace(match[0], '<span>［截图不可用或无权访问］</span>')
    }
  }
  if (!isCurrentAccount(snapshot)) throw new Error('账号已切换')
  return html
}
