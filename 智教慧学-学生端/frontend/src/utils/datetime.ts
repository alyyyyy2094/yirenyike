/**
 * 后端时间字段语义（两种时钟并存，展示层必须区分）：
 * - created_at / last_recorded_at：数据库 server_default func.now()，按 UTC 存储（无时区标记）；
 * - due_date 等由 Python datetime.now() 计算的字段：按服务器本地时间存储。
 * 对无时区标记的 ISO 串，JS `new Date()` 会按浏览器本地时区解析——
 * created_at 类字段在 UTC+8 下会显示成 8 小时前，必须显式按 UTC 解释。
 */

/** 解析后端 ISO 串：无时区标记的按 UTC 解释（追加 Z），带标记的原样解析 */
export function parseUtcIso(value?: string | null): Date | null {
  if (!value) return null
  const hasZone = /[zZ]$/.test(value) || /[+-]\d{2}:?\d{2}$/.test(value)
  const d = new Date(hasZone ? value : value + 'Z')
  return isNaN(d.getTime()) ? null : d
}

const pad = (n: number) => String(n).padStart(2, '0')

/** created_at 类字段 → 本地时区 "YYYY-MM-DD HH:mm"；无效值返回空串 */
export function formatUtcDateTime(value?: string | null): string {
  const d = parseUtcIso(value)
  if (!d) return ''
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/** created_at 类字段 → 本地时区 "YYYY-MM-DD"；无效值回退原串前 10 位 */
export function formatUtcDate(value?: string | null): string {
  const d = parseUtcIso(value)
  if (!d) return (value || '').slice(0, 10)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
