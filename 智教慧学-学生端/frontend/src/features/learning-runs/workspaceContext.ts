import { inject, type InjectionKey } from 'vue'
import type { LearningWorkspaceContext } from './useLearningWorkspace'

export const learningWorkspaceKey: InjectionKey<LearningWorkspaceContext> = Symbol('learning-workspace')

export function useLearningWorkspaceContext(): LearningWorkspaceContext {
  const workspace = inject(learningWorkspaceKey)
  if (!workspace) throw new Error('学习工作台子组件必须在 LearningWorkspace 内使用')
  return workspace
}
