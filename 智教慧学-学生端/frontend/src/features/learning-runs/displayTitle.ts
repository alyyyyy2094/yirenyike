/** 兼容早期资源标题里的内部变式哈希，例如“· 验证 2716cf”。 */
export function displayActivityTitle(title: string): string {
  return String(title || '')
    .replace(/\s*·\s*验证\s+[0-9a-f]{6}\b/gi, ' · 独立验证')
    .replace(/\s*·\s*练习\s+[0-9a-f]{6}\b/gi, ' · 练习')
}
