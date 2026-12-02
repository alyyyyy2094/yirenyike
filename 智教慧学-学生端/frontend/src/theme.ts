import { ref } from 'vue'

/**
 * 课程路线主题默认浅色，切换后保留本机选择。旧版会自动写入深色，
 * 因此新版使用独立偏好键，避免把旧默认值当作用户选择。
 */
export type ThemeName = 'dark' | 'light'

export const theme = ref<ThemeName>(
  localStorage.getItem('ui.course-theme') === 'dark' ? 'dark' : 'light',
)

export function applyTheme(t: ThemeName): void {
  theme.value = t
  document.documentElement.dataset.theme = t
  // Element Plus 暗色变量跟随主题（html.dark）
  document.documentElement.classList.toggle('dark', t === 'dark')
  localStorage.setItem('ui.course-theme', t)
}

export function toggleTheme(): void {
  applyTheme(theme.value === 'dark' ? 'light' : 'dark')
}

// 模块加载即应用，避免主题闪烁
applyTheme(theme.value)
