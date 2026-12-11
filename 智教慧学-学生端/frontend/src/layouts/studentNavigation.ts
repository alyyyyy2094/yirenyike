import type { LearningIconName } from '@/components/LearningIcon.vue'
import { isAgentArtsDemoEnabled } from '@/api/agentarts'
import {
  STUDENT_AGENTARTS_CHAT, STUDENT_CHAT, STUDENT_EVIDENCE, STUDENT_HOME, STUDENT_KNOWLEDGE, STUDENT_LIBRARY,
  STUDENT_METHODS, STUDENT_MISTAKES, STUDENT_PLAN, STUDENT_PRACTICE, STUDENT_PREFERENCES,
  STUDENT_RESCUE, STUDENT_REVIEW, STUDENT_ROUTE, STUDENT_STUCK, STUDENT_STUDY,
} from '@/router/paths'

interface StudentNavItem {
  path: string
  label: string
  icon: LearningIconName
}

export const primaryNavigation: StudentNavItem[] = [
  { path: STUDENT_HOME, label: '首页', icon: 'home' },
  { path: STUDENT_ROUTE, label: '学习路线', icon: 'route' },
  { path: STUDENT_PLAN, label: '学习工作台', icon: 'workbench' },
  { path: STUDENT_PRACTICE, label: '题目练习', icon: 'practice' },
  { path: STUDENT_REVIEW, label: '今日复习', icon: 'review' },
  { path: STUDENT_LIBRARY, label: '学习资料', icon: 'library' },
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
      { path: STUDENT_STUDY, label: '课程学情', icon: 'status' },
      { path: STUDENT_EVIDENCE, label: '学习档案', icon: 'evidence' },
      { path: STUDENT_MISTAKES, label: '错题共性', icon: 'mistakes' },
      { path: STUDENT_STUCK, label: '卡点本', icon: 'stuck' },
    ],
  },
  {
    label: '学习工具',
    items: [
      { path: STUDENT_KNOWLEDGE, label: '知识地图', icon: 'graph' },
      { path: STUDENT_METHODS, label: '方法演示', icon: 'methods' },
      ...(isAgentArtsDemoEnabled()
        ? [{ path: STUDENT_AGENTARTS_CHAT, label: 'AgentArts 竞赛版', icon: 'runtime' as const }]
        : []),
      { path: STUDENT_CHAT, label: 'AI 答疑', icon: 'chat' },
      { path: STUDENT_RESCUE, label: '期末急救', icon: 'rescue' },
    ],
  },
]

// 运行时实验是内部调试页，保留直达地址，不进入学生导航。
export const secondaryNavigation: StudentNavItem[] = secondaryNavigationGroups.flatMap(group => group.items)

export const preferencesItem: StudentNavItem = { path: STUDENT_PREFERENCES, label: '偏好设置', icon: 'preferences' }

export const studentNavigation = [...primaryNavigation, ...secondaryNavigation, preferencesItem]
