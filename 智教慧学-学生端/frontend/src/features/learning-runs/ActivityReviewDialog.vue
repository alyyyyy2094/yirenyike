<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { X } from 'lucide-vue-next'
import { isAxiosError } from 'axios'
import { learningRunsApi, type LearningActivity, type LearningActivityReview, type LearningRun } from '@/api/learningRuns'
import { useAuthStore } from '@/stores/auth'
import { displayActivityTitle } from './displayTitle'
import ReadingPane from './ReadingPane.vue'
import LearningMarkdown from './LearningMarkdown.vue'
import LearningTree from './LearningTree.vue'
import LearningExampleGraph from './LearningExampleGraph.vue'

const props = defineProps<{ run: LearningRun }>()
const auth = useAuthStore()
const dialog = ref<HTMLDialogElement>()
const steps = ref<HTMLElement>()
const detail = ref<HTMLElement>()
const selection = ref('')
const record = ref<LearningActivityReview>()
const loading = ref(false)
const error = ref('')
let requestId = 0

const labels = { learn: '阅读资料', practice: '练习', independent_check: '独立验证' }
const canReview = (item: LearningActivity) => item.attempt?.answer_saved
  || (item.mode === 'learn' && item.status === 'completed')
const selected = computed(() => props.run.activities.find(item => item.id === selection.value))
const exercise = computed(() => record.value?.content?.external_exercise)
const graphExercise = computed(() => exercise.value && 'graph' in exercise.value ? exercise.value : null)
const partition = computed(() => record.value?.content?.quick_partition_practice
  ?? record.value?.content?.quick_partition_verification)

const readingFocus = ref<string>()

async function choose(item: LearningActivity, focusId?: string) {
  if (!canReview(item)) return
  const request = ++requestId
  selection.value = item.id
  readingFocus.value = focusId
  record.value = undefined
  loading.value = true
  error.value = ''
  if (detail.value) detail.value.scrollTop = 0
  try {
    const result = await learningRunsApi.review(item.id)
    if (request === requestId && dialog.value?.open) record.value = result
  } catch (failure) {
    if (request !== requestId) return
    const message = isAxiosError(failure) ? failure.response?.data?.detail : null
    error.value = typeof message === 'string' ? message : '这一步暂时无法读取，请重试。'
  } finally {
    if (request === requestId) loading.value = false
  }
}

function open(activityId?: string, focusId?: string) {
  if (!dialog.value || dialog.value.open) return
  dialog.value.showModal()
  const reviewable = props.run.activities.filter(canReview)
  const initial = reviewable.find(item => item.id === activityId) ?? reviewable[reviewable.length - 1]
  if (initial) {
    void choose(initial, initial.id === activityId ? focusId : undefined)
    void nextTick(() => steps.value?.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' }))
  }
}

function reset() {
  requestId += 1
  selection.value = ''
  readingFocus.value = undefined
  record.value = undefined
  error.value = ''
  loading.value = false
}

watch(() => auth.sessionVersion, () => {
  dialog.value?.close()
  reset()
}, { flush: 'sync' })

defineExpose({ open })
</script>

<template>
  <dialog ref="dialog" class="ws-reader-dialog activity-review" aria-labelledby="activity-review-title"
    @close="reset" @keydown.esc.stop>
    <header class="ws-reader-header">
      <h2 id="activity-review-title">回看步骤</h2>
      <button type="button" class="ws-icon-btn" aria-label="关闭回看" @click="dialog?.close()"><X :size="18" /></button>
    </header>
    <div class="activity-review-layout">
      <nav ref="steps" class="activity-review-steps" aria-label="本次学习步骤">
        <ol>
          <li v-for="item in run.activities" :key="item.id">
            <button type="button" :disabled="!canReview(item)" :aria-current="item.id === selection ? 'step' : undefined"
              @click="choose(item)">
              <span>{{ item.position + 1 }}. {{ labels[item.mode] }}</span>
              <strong>{{ displayActivityTitle(item.title) }}</strong>
              <small>{{ item.id === run.current_activity_id ? '当前步骤' : item.attempt?.answer_saved ? (item.attempt.correct ? '已答对' : '已提交') : item.status === 'completed' ? '已读' : item.status === 'replaced' ? '已换题' : '未完成' }}</small>
            </button>
          </li>
        </ol>
      </nav>
      <div ref="detail" class="activity-review-detail" :aria-busy="loading">
        <h3 v-if="selected">{{ displayActivityTitle(selected.title) }}</h3>
        <p v-if="loading" class="ws-muted" role="status">正在读取这一步…</p>
        <div v-else-if="error">
          <p class="ws-note ws-danger" role="alert">{{ error }}</p>
          <button v-if="selected" type="button" class="ws-btn" @click="choose(selected, readingFocus)">重新读取</button>
        </div>
        <ReadingPane v-else-if="record?.kind === 'reading'" :key="selection" review :focus-id="readingFocus"
          :body="record.content.body ?? ''" :reading="record.content.reading_guide" :example="record.content.worked_example"
          :guide="record.content.public_guide" :study-points="record.content.study_points" label="" :disabled="false" />
        <div v-else-if="record?.kind === 'answer'">
          <p class="ws-muted">{{ record.receipt.correct ? '作答正确' : '还需练习' }}{{ record.receipt.assisted ? ' · 使用过帮助' : '' }}</p>
          <p v-if="record.notice" class="ws-note">{{ record.notice }}</p>
          <p v-if="record.content" class="question">{{ partition?.instructions ?? record.content.question_description }}</p>
          <p v-if="partition">初始数组：[{{ partition.values.join('，') }}]</p>
          <LearningTree v-if="record.content?.diagram" :diagram="record.content.diagram" label="当时的题图" />
          <LearningExampleGraph v-if="graphExercise" :graph="graphExercise.graph" :step="{ text: '', order: graphExercise.visited }" />
          <p v-if="exercise?.form === 'circular_trace'">队列容量 {{ exercise.capacity }} · {{ exercise.operations.map(value => value === null ? '出队' : `入队 ${value}`).join(' → ') }}</p>
          <ul v-if="record.content?.question_options && Object.keys(record.content.question_options).length" class="review-options">
            <li v-for="(text, key) in record.content.question_options" :key="key">
              {{ Array.isArray(record.content.question_options) ? text : `${key}. ${text}` }}
            </li>
          </ul>
          <dl class="review-answers">
            <dt>你的答案</dt><dd>{{ record.student_answer ?? '—' }}</dd>
            <template v-if="record.correct_answer">
              <dt>参考答案</dt><dd>{{ record.correct_answer }}</dd>
            </template>
          </dl>
          <template v-if="record.explanation">
            <h4>解析</h4>
            <LearningMarkdown :content="record.explanation" />
          </template>
        </div>
        <p v-else class="ws-muted">完成阅读或提交作答后，就能在这里回看。</p>
      </div>
    </div>
    <footer class="ws-reader-footer">
      <button type="button" class="ws-btn" @click="dialog?.close()">{{ run.status === 'active' ? '返回当前进度' : '返回任务' }}</button>
    </footer>
  </dialog>
</template>

<style scoped>
.activity-review { width: min(920px, calc(100% - 32px)); }
.activity-review-layout { display: grid; grid-template-columns: minmax(155px, 220px) minmax(0, 1fr); min-height: 0; overflow: auto; }
.activity-review-steps { border-inline-end: 1px solid var(--bg-divider); overflow-y: auto; padding: 12px; }
.activity-review-steps ol { list-style: none; display: grid; gap: 7px; margin: 0; padding: 0; }
.activity-review-steps button { display: grid; justify-content: stretch; gap: 4px; width: 100%; height: 100%; padding: 9px; text-align: start; border: 1px solid var(--bg-divider); border-radius: 9px; color: var(--text-primary); background: var(--bg-primary); cursor: pointer; font: inherit; }
.activity-review-steps button[aria-current] { border-color: var(--color-primary); background: var(--accent-soft); }
.activity-review-steps button:disabled { opacity: .65; cursor: default; }
.activity-review-steps span, .activity-review-steps small, .review-answers dt { color: var(--text-secondary); font-size: 12px; }
.activity-review-steps strong { font-size: 13px; overflow-wrap: anywhere; }
.activity-review-detail { min-width: 0; padding: 18px; overflow-y: auto; overflow-wrap: anywhere; }
.activity-review-detail h3 { margin: 0 0 12px; }
.review-options { padding-inline-start: 1.5em; }
.review-answers { display: grid; gap: 4px; padding: 12px; background: var(--bg-primary); border-radius: 10px; }
.review-answers dd { margin: 0 0 6px; }
@media (max-width: 620px) {
  .activity-review-layout { display: block; }
  .activity-review-steps { overflow-x: auto; border-inline-end: 0; border-bottom: 1px solid var(--bg-divider); }
  .activity-review-steps ol { grid-auto-flow: column; grid-auto-columns: minmax(130px, 45%); }
  .activity-review-detail { padding: 14px; overflow: visible; }
}
</style>
