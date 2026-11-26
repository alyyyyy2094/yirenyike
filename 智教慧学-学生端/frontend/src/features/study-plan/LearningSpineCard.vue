<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  personalizationApi,
  type LearnerStateSnapshot,
  type LearningSpine,
  type SpineActionKind,
} from '@/api/personalization'
import LearnerStateCard from './LearnerStateCard.vue'

const props = defineProps<{ courseId: number | null }>()
const router = useRouter()

const spine = ref<LearningSpine | null>(null)
const learner = ref<LearnerStateSnapshot | null>(null)
const loading = ref(false)
const error = ref('')
const learnerError = ref('')
const showWhy = ref(false)
const showState = ref(false)

const action = computed(() => spine.value?.primary_action ?? null)
const plan = computed(() => spine.value?.plan ?? null)
const goal = computed(() => spine.value?.goal ?? null)
const next = computed(() => spine.value?.next ?? null)
const actionLabel = computed(() => {
  const labels: Record<SpineActionKind, string> = {
    continue_task: '继续任务', start_task: '开始学习', review: '复习',
    verify: '独立验证', plan: '确认路线', none: '查看学情',
  }
  return action.value ? labels[action.value.kind] : '查看学情'
})
const actionKindLabel = computed(() => {
  const labels: Record<SpineActionKind, string> = {
    continue_task: '继续任务', start_task: '新学习', review: '复习到期',
    verify: '独立验证', plan: '待确认', none: '暂无行动',
  }
  return action.value ? labels[action.value.kind] : '暂无行动'
})

async function load() {
  if (!props.courseId) {
    spine.value = null
    learner.value = null
    return
  }
  loading.value = true
  error.value = ''
  learnerError.value = ''
  const [spineResult, learnerResult] = await Promise.allSettled([
    personalizationApi.learningSpine(props.courseId),
    personalizationApi.learnerState(props.courseId),
  ])
  if (spineResult.status === 'fulfilled') {
    spine.value = spineResult.value
  } else {
    spine.value = null
    error.value = spineResult.reason instanceof Error ? spineResult.reason.message : String(spineResult.reason)
  }
  if (learnerResult.status === 'fulfilled') {
    learner.value = learnerResult.value
  } else {
    learner.value = null
    learnerError.value = learnerResult.reason instanceof Error ? learnerResult.reason.message : String(learnerResult.reason)
  }
  loading.value = false
}

watch(() => props.courseId, load, { immediate: true })

function goAction() {
  if (!props.courseId) return
  if (!action.value || action.value.kind === 'none') {
    void router.push('/student/study')
    return
  }
  if (action.value.kind === 'plan') {
    void router.push('/student/route')
    return
  }
  if (action.value.run_id) {
    void router.push({ path: '/student/plan', query: { task: action.value.run_id } })
    return
  }
  if (action.value.section_uid) {
    const query: Record<string, string> = {
      course_id: String(props.courseId),
      section_uid: action.value.section_uid,
    }
    if (action.value.chapter_uid) query.chapter_uid = action.value.chapter_uid
    if (action.value.capability_id) query.capability_id = action.value.capability_id
    if (action.value.method) query.method = action.value.method
    void router.push({ path: '/student/plan', query })
    return
  }
  if (action.value.kind === 'review') {
    void router.push('/student/review')
    return
  }
  void router.push('/student/study')
}

function planLabel() {
  if (!plan.value || plan.value.status === 'none') return '尚未生成学习路线'
  if (plan.value.status === 'draft') return '路线草案待确认'
  if (plan.value.position && plan.value.total) return `第 ${plan.value.position}/${plan.value.total} 步`
  return '当前路线'
}
</script>

<template>
  <section class="spine-panel aly-panel" aria-label="学习主线">
    <div class="spine-head">
      <div>
        <div class="spine-title-row">
          <h3>学习主线</h3>
          <span class="spine-readonly">只读</span>
        </div>
        <p v-if="goal?.outcome" class="spine-goal">{{ goal.outcome }}</p>
        <p v-else class="spine-goal">先确认一个目标，系统才知道今天该先做什么。</p>
      </div>
      <button class="aly-btn-ghost" type="button" :disabled="loading || !courseId" @click="load">
        {{ loading ? '读取中…' : '刷新' }}
      </button>
    </div>

    <p v-if="!courseId" class="spine-muted">先选择一门课程。</p>
    <p v-else-if="error && !spine" class="spine-error" role="alert">{{ error }}</p>
    <p v-else-if="loading && !spine" class="spine-muted">正在读取学习主线…</p>
    <p v-else-if="spine?.status === 'rejected'" class="spine-muted">{{ spine.message }}</p>

    <template v-else-if="spine">
      <div class="spine-plan-line">
        <span>{{ planLabel() }}</span>
        <span v-if="plan?.section_name" class="mono">{{ plan.section_name }}</span>
      </div>

      <section v-if="action" class="spine-action" :class="`kind-${action.kind}`">
        <div class="spine-action-head">
          <span class="spine-kind">{{ actionKindLabel }}</span>
          <strong>{{ action.title }}</strong>
          <span v-if="action.minutes" class="spine-minutes">{{ action.minutes }} 分钟</span>
        </div>
        <p v-if="action.description">{{ action.description }}</p>
        <p v-if="action.why" class="spine-why-line">为什么：{{ action.why }}</p>
        <div class="spine-action-foot">
          <button class="aly-btn" type="button" @click="goAction">{{ actionLabel }}</button>
          <span v-if="action.evidence_refs.length" class="spine-evidence">
            依据 {{ action.evidence_refs.length }} 条
          </span>
          <span v-if="spine.review_due" class="spine-review">
            今天到期复习 {{ spine.review_due }} 项
            <button v-if="action.kind !== 'review'" class="spine-link" type="button" @click="router.push('/student/review')">去复习</button>
          </span>
        </div>
      </section>
      <p v-else class="spine-muted">暂时没有可执行的下一步。</p>

      <p v-if="next" class="spine-next">
        完成后：{{ next.title }}<span v-if="next.success_criteria"> · {{ next.success_criteria }}</span>
      </p>

      <details v-if="spine.metacognition" class="spine-meta">
        <summary>任务前 / 中 / 后自检</summary>
        <ul>
          <li><strong>开始前：</strong>{{ spine.metacognition.before }}</li>
          <li><strong>进行中：</strong>{{ spine.metacognition.during }}</li>
          <li><strong>结束后：</strong>{{ spine.metacognition.after }}</li>
          <li><strong>怎么问：</strong>{{ spine.metacognition.question_quality }}</li>
        </ul>
      </details>

      <div class="spine-toggles">
        <button class="spine-link" type="button" @click="showWhy = !showWhy">
          {{ showWhy ? '收起理由' : '为什么这样排' }}
        </button>
        <button class="spine-link" type="button" @click="showState = !showState">
          {{ showState ? '收起学习状态' : '我的学习状态' }}
        </button>
      </div>

      <ul v-if="showWhy" class="spine-why-list">
        <li v-for="item in spine.why" :key="item">{{ item }}</li>
        <li v-if="!spine.why.length">还没有足够的证据解释排序。</li>
      </ul>

      <LearnerStateCard
        v-if="showState"
        :state="learner"
        :loading="loading"
        :error="learnerError"
      />

      <p class="spine-note">{{ spine.note }}</p>
    </template>
  </section>
</template>

<style scoped lang="scss">
.spine-panel { display: flex; flex-direction: column; gap: 10px; }
.spine-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.spine-title-row { display: flex; align-items: center; gap: 8px; }
.spine-title-row h3 { margin: 0; font-size: 15px; color: var(--text-primary); }
.spine-readonly { padding: 2px 7px; border: 1px solid var(--bg-divider); border-radius: 999px; font-size: 10px; color: var(--text-tertiary); }
.spine-goal { margin: 5px 0 0; font-size: 12px; line-height: 1.6; color: var(--text-secondary); max-width: 760px; }
.spine-plan-line { display: flex; flex-wrap: wrap; gap: 8px 12px; font-size: 11px; color: var(--text-tertiary); }
.spine-action { padding: 12px 14px; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); background: var(--bg-secondary); }
.spine-action.kind-review { border-color: var(--orange); }
.spine-action.kind-plan { border-color: var(--orange); }
.spine-action.kind-verify { border-color: var(--green); }
.spine-action-head { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.spine-action-head strong { font-size: 14px; color: var(--text-primary); }
.spine-kind { padding: 2px 7px; border-radius: 999px; background: var(--bg-content); font-size: 10px; color: var(--text-secondary); }
.spine-minutes { margin-left: auto; font-size: 11px; color: var(--text-tertiary); }
.spine-action p { margin: 6px 0 0; font-size: 12px; line-height: 1.6; color: var(--text-secondary); }
.spine-why-line { color: var(--text-tertiary) !important; }
.spine-action-foot { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; margin-top: 10px; }
.spine-evidence, .spine-review { font-size: 10px; color: var(--text-tertiary); }
.spine-link { padding: 0; border: 0; background: transparent; font-size: 11px; color: var(--orange); cursor: pointer; }
.spine-next { margin: 0; font-size: 11px; line-height: 1.6; color: var(--text-secondary); }
.spine-meta { font-size: 11px; color: var(--text-secondary); }
.spine-meta summary { cursor: pointer; color: var(--text-tertiary); }
.spine-meta ul { margin: 6px 0 0; padding-inline-start: 18px; line-height: 1.7; }
.spine-toggles { display: flex; gap: 14px; }
.spine-why-list { margin: 0; padding-inline-start: 18px; font-size: 11px; line-height: 1.7; color: var(--text-secondary); }
.spine-note, .spine-muted { margin: 0; font-size: 10px; line-height: 1.6; color: var(--text-tertiary); }
.spine-error { margin: 0; font-size: 11px; color: var(--red); }
</style>
