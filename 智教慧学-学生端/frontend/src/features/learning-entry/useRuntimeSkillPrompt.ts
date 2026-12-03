import { ref, type Ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { RuntimeCommand } from '@/api/teachingRuntime'

interface RuntimeSkillPromptOptions {
  requestedSkill: Ref<string>
  conversation: Ref<string>
  busy: Ref<boolean>
  newConversation: () => Promise<void>
  runCommand: (command: RuntimeCommand, label: string) => Promise<boolean>
}

/**
 * 从检查点/技能树带 skill_id 进入对话时的“开始检查点练习”入口。
 *
 * 新对话只在创建成功且仍未切换作用域时替换 query，避免异步竞态把旧对话
 * 的参数写到新页面。
 */
export function useRuntimeSkillPrompt(options: RuntimeSkillPromptOptions) {
  const route = useRoute()
  const router = useRouter()
  const creatingTarget = ref(false)

  async function confirmSkillPractice() {
    const skillId = options.requestedSkill.value
    if (!skillId || options.busy.value || creatingTarget.value) return
    creatingTarget.value = true
    try {
      const previous = options.conversation.value
      await options.newConversation()
      if (!options.conversation.value || options.conversation.value === previous) return
      if (await options.runCommand({ kind: 'skill_practice', arguments: { skill_id: skillId } }, '开始检查点练习')) {
        const query = { ...route.query }
        delete query.skill_id
        query.conversation_id = options.conversation.value
        await router.replace({ query })
      }
    } finally {
      creatingTarget.value = false
    }
  }

  return { creatingTarget, confirmSkillPractice }
}
