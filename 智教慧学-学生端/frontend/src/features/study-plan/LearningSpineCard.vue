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
/** 目标与课程名重复时不重复展示（课程兜底目标不是学生自己确认的目标） */
const goalLabel = computed(() => {
  const item = goal.value
  if (!item?.outcome) return null
  if (item.source === 'course' && item.outcome === spine.value?.course_name) return null
  return item.outcome
})
/** 路线当前小节；与课程名重复时不显示，避免标题下出现孤立课程名 */
const sectionLabel = computed(() => {
  const name = plan.value?.section_name
  if (!name) return null
  return name === spine.value?.course_name ? null : name
})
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
  <section class="spine-panel aly-panel" aria-label="今日学习">
    <header class="spine-head">
      <div class="spine-heading">
        <div class="spine-title-row">
          <h3>今日学习</h3>
          <span
            v-if="spine"
            class="spine-status"
            :class="`is-${spine.plan.status}`"
            :title="spine.note"
          >{{ planLabel() }}</span>
        </div>
        <p v-if="goalLabel" class="spine-goal">{{ goalLabel }}</p>
      </div>

      <div class="spine-head-actions">
        <nav class="spine-entries" aria-label="学习概览入口">
          <slot name="links" />
        </nav>
        <button
          class="spine-refresh"
          type="button"
          :disabled="loading || !courseId"
          :title="loading ? '读取中' : '刷新今日安排'"
          aria-label="刷新今日安排"
          @click="load"
        >
          <svg viewBox="0 0 24 24" :class="{ spinning: loading }" aria-hidden="true">
            <path d="M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
        </button>
      </div>
    </header>

    <p v-if="!courseId" class="spine-muted">先选择一门课程。</p>
    <p v-else-if="error && !spine" class="spine-error" role="alert">{{ error }}</p>
    <p v-else-if="loading && !spine" class="spine-muted">正在读取今日安排…</p>
    <p v-else-if="spine?.status === 'rejected'" class="spine-muted">{{ spine.message }}</p>

    <template v-else-if="spine">
      <section v-if="action" class="spine-action" :class="`kind-${action.kind}`">
        <div class="spine-action-head">
          <span class="spine-kind">{{ actionKindLabel }}</span>
          <span v-if="action.minutes" class="spine-minutes">{{ action.minutes }} 分钟</span>
        </div>
        <strong class="spine-action-title">{{ action.title }}</strong>
        <p v-if="action.description">{{ action.description }}</p>
        <div class="spine-action-foot">
          <button class="aly-btn" type="button" @click="goAction">{{ actionLabel }}</button>
          <span v-if="action.evidence_refs.length" class="spine-evidence">依据 {{ action.evidence_refs.length }} 条</span>
        </div>
      </section>
      <p v-else class="spine-muted">暂时没有可执行的下一步。</p>

      <div v-if="sectionLabel || next" class="spine-secondary">
        <p v-if="sectionLabel" class="spine-section mono">{{ sectionLabel }}</p>
        <p v-if="next" class="spine-next">
          完成后：{{ next.title }}<span v-if="next.success_criteria"> · {{ next.success_criteria }}</span>
        </p>
      </div>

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
        <button class="spine-toggle" :class="{ active: showWhy }" type="button" @click="showWhy = !showWhy">
          {{ showWhy ? '收起理由' : '为什么这样排' }}
        </button>
        <button class="spine-toggle" :class="{ active: showState }" type="button" @click="showState = !showState">
          {{ showState ? '收起学习状态' : '学习状态' }}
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
    </template>
  </section>
</template>

<style scoped lang="scss">
.spine-panel {
  display: flex;
  flex-direction: column;
  gap: 13px;
  padding: 20px;
}

.spine-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.spine-heading {
  min-width: 0;
}

.spine-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;

  h3 {
    margin: 0;
    font-size: 15px;
    font-weight: 700;
    color: var(--text-primary);
  }
}

.spine-status {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--text-tertiary);
  font-size: 10px;
  font-weight: 600;
  cursor: help;

  &.is-active {
    background: var(--accent-soft);
    color: var(--color-primary);
  }

  &.is-draft {
    background: color-mix(in srgb, var(--orange) 12%, transparent);
    color: var(--orange);
  }
}

.spine-goal {
  max-width: 680px;
  margin: 5px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.spine-head-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.spine-entries {
  display: flex;
  align-items: center;
  gap: 2px;
}

.spine-refresh {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 8px;
  background: transparent;
  color: var(--text-tertiary);
  transition: all 0.15s ease;

  svg {
    width: 15px;
    height: 15px;
  }

  &:hover:not(:disabled) {
    border-color: var(--accent-border);
    background: var(--accent-soft);
    color: var(--color-primary);
  }

  &:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }

  .spinning {
    animation: spine-spin 0.9s linear infinite;
  }
}

@keyframes spine-spin {
  to { transform: rotate(360deg); }
}

.spine-action {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 14px;
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  background: var(--bg-container);

  &.kind-review,
  &.kind-plan {
    border-color: color-mix(in srgb, var(--orange) 45%, var(--bg-divider));
  }

  &.kind-verify {
    border-color: color-mix(in srgb, var(--green) 45%, var(--bg-divider));
  }

  p {
    margin: 0;
    font-size: 12px;
    line-height: 1.65;
    color: var(--text-secondary);
  }
}

.spine-action-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.spine-kind {
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--bg-secondary);
  color: var(--text-secondary);
  font-size: 10px;
  font-weight: 700;
}

.spine-minutes {
  margin-left: auto;
  color: var(--text-tertiary);
  font-size: 10.5px;
}

.spine-action-title {
  color: var(--text-primary);
  font-size: 15px;
  font-weight: 700;
  line-height: 1.45;
}

.spine-action-foot {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  margin-top: 2px;
}

.spine-evidence {
  color: var(--text-tertiary);
  font-size: 10px;
}

.spine-secondary {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.spine-section {
  margin: 0;
  color: var(--text-tertiary);
  font-size: 10px;
}

.spine-next {
  margin: 0;
  color: var(--text-tertiary);
  font-size: 10.5px;
  line-height: 1.55;
}

.spine-meta {
  color: var(--text-secondary);
  font-size: 10.5px;

  summary {
    color: var(--text-tertiary);
    cursor: pointer;
    user-select: none;

    &:hover {
      color: var(--color-primary);
    }
  }

  ul {
    margin: 6px 0 0;
    padding-inline-start: 18px;
    line-height: 1.7;
  }
}

.spine-toggles {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: auto;
}

.spine-toggle {
  padding: 4px 9px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 10.5px;
  transition: all 0.15s ease;

  &:hover,
  &.active {
    border-color: var(--accent-border);
    background: var(--accent-soft);
    color: var(--color-primary);
  }
}

.spine-why-list {
  margin: 0;
  padding-inline-start: 18px;
  color: var(--text-secondary);
  font-size: 10.5px;
  line-height: 1.7;
}

.spine-muted {
  margin: 0;
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.6;
}

.spine-error {
  margin: 0;
  color: var(--red);
  font-size: 11px;
}
</style>
