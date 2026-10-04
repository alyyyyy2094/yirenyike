import { ref } from 'vue'

/**
 * 主题状态（dark 深底粉强调 / light 白底玫粉强调），持久化到 localStorage。
 * 移植自 aly算法 web/src/theme.ts（MIT）。
 */
export type ThemeName = 'dark' | 'light'

export const theme = ref<ThemeName>(
  localStorage.getItem('ui.theme') === 'light' ? 'light' : 'dark',
)

export function applyTheme(t: ThemeName): void {
  theme.value = t
  document.documentElement.dataset.theme = t
  // Element Plus 暗色变量跟随主题（html.dark）
  document.documentElement.classList.toggle('dark', t === 'dark')
  localStorage.setItem('ui.theme', t)
}

export function toggleTheme(): void {
  applyTheme(theme.value === 'dark' ? 'light' : 'dark')
}

// 模块加载即应用，避免主题闪烁
applyTheme(theme.value)
