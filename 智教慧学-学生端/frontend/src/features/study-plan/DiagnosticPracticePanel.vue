<script setup lang="ts">
import { STUDENT_KNOWLEDGE, STUDENT_PLAN, STUDENT_REVIEW } from '@/router/paths'
import { computed, ref } from 'vue'
import { studyPlanApi, type DiagnosticCheck, type DiagnosticTopic } from '@/api/studyPlan'

const props = defineProps<{ courseId: number; checks: DiagnosticCheck[]; allowCatalog?: boolean; sectionUid?: string; sectionName?: string; topicQuery?: string }>()
const topics = ref<DiagnosticTopic[]>([])
const loading = ref(false)
const error = ref(false)
const query = ref(props.topicQuery ?? '')
const statuses = { independent: '最近一次独立核对通过', pending: '受助通过，待独立核对', observed: '发现差异，待核验' }
const shown = computed(() => props.checks.filter(check =>
  (!props.sectionUid && !props.sectionName) || check.section_uid === props.sectionUid
  || (props.sectionName && check.section && props.sectionName.startsWith(check.section + ' '))))
const matching = computed(() => {
  const key = query.value.trim().toLowerCase()
  return topics.value.filter(topic => {
    const inSection = !props.sectionName || !props.sectionUid
      || props.sectionName.startsWith(topic.section + ' ')
    return inSection && (!key || (topic.section + topic.label).toLowerCase().includes(key))
  })
})

function practice(skillId: string) {
  return { path: STUDENT_PLAN, query: { skill_id: skillId, course_id: String(props.courseId) } }
}

function origin(check: DiagnosticCheck) {
  const { conversation_id, run_id } = check.latest
  if (conversation_id) return { path: STUDENT_PLAN, query: { conversation_id, course_id: String(props.courseId) } }
  if (run_id) return { path: STUDENT_PLAN, query: { task: run_id } }
  return { path: STUDENT_REVIEW }
}

async function openCatalog(event: Event) {
  if (!(event.target as HTMLDetailsElement).open || loading.value || topics.value.length) return
  loading.value = true
  error.value = false
  try {
    const response = await studyPlanApi.diagnosticTopics()
    topics.value = response.topics
  } catch {
    error.value = true
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="diagnostic-panel" aria-label="知识点检查">
    <h4>知识点检查</h4>
    <p v-if="!shown.length">暂无对应的本人作答记录。</p>
    <details v-for="check in shown" :key="check.skill_id" class="diagnostic-check">
      <summary>{{ check.label }} · {{ statuses[check.status] }}</summary>
      <p>独立通过的题目结构 {{ check.independent_shapes }} 种<span v-if="check.latest.difference"> · 首处差异 {{ check.latest.difference }}</span></p>
      <p v-if="check.hypothesis && !check.candidates?.length">候选错因 {{ check.hypothesis.claim }} · 支持 {{ check.hypothesis.support.length }} 条 · 反证 {{ check.hypothesis.counter.length }} 条</p>
      <ul v-if="check.candidates?.length" class="candidate-list">
        <li v-for="candidate in check.candidates" :key="candidate.id">
          {{ candidate.claim }} · 支持 {{ candidate.support.length }} 条 · 反证 {{ candidate.counter.length }} 条
        </li>
      </ul>
      <p v-else-if="check.status === 'observed'">现有作答还无法区分错因。</p>
      <p v-if="check.convention">{{ check.convention }}</p>
      <p>{{ check.next_probe }}</p>
      <div class="diagnostic-links">
        <RouterLink v-if="check.section_uid"
          :to="{ path: STUDENT_PLAN, query: { section_uid: check.section_uid, course_id: courseId, return_skill_id: check.skill_id } }">打开小节</RouterLink>
        <RouterLink v-else :to="{ path: STUDENT_KNOWLEDGE }">查看教材图谱</RouterLink>
        <RouterLink :to="practice(check.skill_id)">针对性再练</RouterLink>
        <RouterLink :to="origin(check)">回看来源</RouterLink>
      </div>
    </details>
    <details v-if="allowCatalog" class="diagnostic-check" :open="topicQuery ? true : undefined" @toggle="openCatalog">
      <summary>按课程知识点找练习</summary>
      <p v-if="loading" role="status">读取课程目录中…</p>
      <p v-if="error" role="alert">读取失败，重新打开可重试。</p>
      <template v-if="topics.length">
        <label>筛选知识点 <input v-model="query" type="search" /></label>
        <ul class="diagnostic-topics">
          <li v-for="topic in matching" :key="topic.id">
            <RouterLink :to="practice(topic.id)">{{ topic.label }}</RouterLink> <small>{{ topic.section }}</small>
          </li>
        </ul>
      </template>
    </details>
  </section>
</template>

<style scoped>
.diagnostic-panel { margin-block: 12px; }
.diagnostic-panel h4, .diagnostic-panel p { margin: 6px 0; }
.diagnostic-check { border-block-start: 1px solid var(--bg-divider); padding-block: 8px; }
.diagnostic-check summary { cursor: pointer; }
.candidate-list { margin: 6px 0; padding-inline-start: 1.2rem; }
.diagnostic-links { display: flex; gap: 12px; }
.diagnostic-panel a { color: var(--color-primary); text-decoration: underline; }
.diagnostic-topics { max-height: 16rem; overflow: auto; padding-inline-start: 1.5rem; }
</style>
