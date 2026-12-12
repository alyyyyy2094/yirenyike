const TRUE_VALUES = new Set(['1', 'true', 'yes', 'on'])

/** 前后端开关默认都关闭；只有比赛演示构建显式设置 VITE_AGENTARTS_DEMO_ENABLED=true。 */
export function isAgentArtsDemoEnabled(
  value: unknown = import.meta.env.VITE_AGENTARTS_DEMO_ENABLED,
): boolean {
  return typeof value === 'string' && TRUE_VALUES.has(value.trim().toLowerCase())
}
