<script setup lang="ts">
import { STUDENT_STUDY } from '@/router/paths'
import { ref, watch } from 'vue'
import { ChevronRight, ListChecks } from 'lucide-vue-next'
import { personalizationApi, type LearnerStateSnapshot, type LearningSpine } from '@/api/personalization'
import LearnerStateCard from './LearnerStateCard.vue'

const props = defineProps<{ courseId: number, spine: LearningSpine | null, loading: boolean, failed: boolean }>()
const emit = defineEmits<{ retry: [] }>()
const learner = ref<LearnerStateSnapshot | null>(null)
const learnerError = ref('')
const learnerLoading = ref(false)

let requestVersion = 0
watch(() => props.courseId, () => {
  requestVersion += 1
  learner.value = null
  learnerError.value = ''
  learnerLoading.value = false
})

async function loadLearner() {
  if (learner.value || learnerLoading.value) return
  const version = ++requestVersion
  learnerLoading.value = true
  learnerError.value = ''
  try {
    const result = await personalizationApi.learnerState(props.courseId)
    if (version === requestVersion) learner.value = result
  } catch {
    if (version === requestVersion) learnerError.value = '学习状态读取失败，请重试。'
  } finally {
    if (version === requestVersion) learnerLoading.value = false
  }
}
</script>

<template>
  <section class="aly-panel evidence-card" aria-label="学习依据">
    <h2><ListChecks :size="19" />学习依据</h2>
    <p v-if="loading" role="status">正在读取推荐依据…</p>
    <template v-else-if="failed">
      <p role="alert">推荐依据暂不可用。</p>
      <button class="evidence-link" type="button" @click="emit('retry')">重试</button>
    </template>
    <template v-else-if="spine?.status === 'resolved'">
      <p>{{ spine.primary_action?.why || spine.why[0] || '学习后会在这里显示推荐依据。' }}</p>
      <details v-if="spine.why.length > 1 || spine.next || spine.metacognition">
        <summary>为什么这样安排</summary>
        <ul v-if="spine.why.length > 1"><li v-for="reason in spine.why" :key="reason">{{ reason }}</li></ul>
        <p v-if="spine.next">完成后，{{ spine.next.title }}<template v-if="spine.next.success_criteria"> · {{ spine.next.success_criteria }}</template></p>
        <ul v-if="spine.metacognition">
          <li>学习前 · {{ spine.metacognition.before }}</li>
          <li>学习中 · {{ spine.metacognition.during }}</li>
          <li>学习后 · {{ spine.metacognition.after }}</li>
          <li>提问 · {{ spine.metacognition.question_quality }}</li>
        </ul>
      </details>
      <details @toggle="($event.target as HTMLDetailsElement).open && loadLearner()">
        <summary>我的学习状态</summary>
        <LearnerStateCard :state="learner" :error="learnerError" :loading="learnerLoading" />
        <button v-if="learnerError" class="evidence-link" type="button" @click="loadLearner">重试</button>
      </details>
    </template>
    <p v-else>{{ spine?.message || '暂时没有可展示的学习依据。' }}</p>
    <RouterLink class="evidence-link" :to="{ path: STUDENT_STUDY, query: { course_id: courseId } }">
      查看课程学情 <ChevronRight :size="16" />
    </RouterLink>
  </section>
</template>

<style scoped lang="scss">
.evidence-card { padding: 15px 16px; display: grid; gap: 10px; font-size: 14px; }
.evidence-card h2 { display: flex; align-items: center; gap: 8px; color: var(--text-primary); font-size: 18px; font-weight: 720; }
.evidence-card h2 svg { color: var(--color-primary); }
.evidence-card p { overflow-wrap: anywhere; }
.evidence-link { min-height: 29px; color: var(--color-primary); display: inline-flex; align-items: center; gap: 4px; justify-self: start; font-weight: 670; }
.evidence-link:hover { text-decoration: underline; text-underline-offset: 3px; }
details { font-size: 13px; border-top: 1px solid var(--bg-divider); padding-top: 8px; }
details summary { cursor: pointer; font-weight: 630; }
details ul { list-style: disc; padding-left: 18px; margin-top: 6px; }
</style>
