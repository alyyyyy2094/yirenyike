import type { LearningIconName } from '@/components/LearningIcon.vue'

interface StudentNavItem {
  path: string
  label: string
  icon: LearningIconName
}

export const primaryNavigation: StudentNavItem[] = [
  { path: '/student/home', label: '首页', icon: 'home' },
  { path: '/student/route', label: '学习路线', icon: 'route' },
  { path: '/student/plan', label: '学习工作台', icon: 'workbench' },
  { path: '/student/practice', label: '题目练习', icon: 'practice' },
  { path: '/student/review', label: '今日复习', icon: 'review' },
  { path: '/student/library', label: '学习资料', icon: 'library' },
]

interface StudentNavGroup {
  label: string
  items: StudentNavItem[]
}

/** 二级工具按“看数据 / 用工具”分组，避免“更多工具”变成长列表黑洞。 */
export const secondaryNavigationGroups: StudentNavGroup[] = [
  {
    label: '学习数据',
    items: [
      { path: '/student/study', label: '课程学情', icon: 'status' },
      { path: '/student/evidence', label: '学习档案', icon: 'evidence' },
      { path: '/student/mistakes', label: '错题共性', icon: 'mistakes' },
      { path: '/student/stuck', label: '卡点本', icon: 'stuck' },
    ],
  },
  {
    label: '学习工具',
    items: [
      { path: '/student/knowledge', label: '知识地图', icon: 'graph' },
      { path: '/student/methods', label: '方法演示', icon: 'methods' },
      { path: '/student/chat', label: 'AI 答疑', icon: 'chat' },
      { path: '/student/rescue', label: '期末急救', icon: 'rescue' },
    ],
  },
]

// 运行时实验是内部调试页，保留直达地址，不进入学生导航。
export const secondaryNavigation: StudentNavItem[] = secondaryNavigationGroups.flatMap(group => group.items)

export const preferencesItem: StudentNavItem = { path: '/student/preferences', label: '偏好设置', icon: 'preferences' }

export const studentNavigation = [...primaryNavigation, ...secondaryNavigation, preferencesItem]
