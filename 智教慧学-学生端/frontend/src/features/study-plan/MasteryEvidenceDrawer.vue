<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { AlertCircle, RefreshCw, X } from 'lucide-vue-next'
import { readMasteryEvidence, type MasteryEvidence } from '@/api/learningReliability'
import { effectLabel, effectStateLabel } from '@/features/learning-runs/learningReceipt'
import { useWriteReceipt } from '@/composables/useWriteReceipt'
import { formatUtcDateTime } from '@/utils/datetime'
import { masteryScore } from '@/utils/mastery'

const props = defineProps<{
  open: boolean
  courseId: number | null
  nodeName: string
  nodeUid: string | null
}>()
const emit = defineEmits<{ close: [] }>()

const loading = ref(false)
const error = ref('')
const evidence = ref<MasteryEvidence | null>(null)
const busyReceipt = ref<string | null>(null)
const closeBtn = ref<HTMLButtonElement>()
const receiptState = useWriteReceipt<unknown>({
  kind: 'practice',
  successMessage: '',
  pendingMessage: '',
  errorMessage: '',
})

const masteryText = computed(() => {
  const state = evidence.value?.mastery
  if (!state) return '暂无掌握度记录'
  return `${masteryScore(state.mastery)} · ${state.mastery_status}`
})
const coverageText = computed(() => {
  const item = evidence.value
  if (!item) return ''
  return `已练 ${item.answered_question_coverage} 道不同题 · 独立通过 ${item.independent_passes} 次`
})
const pendingCount = computed(() => evidence.value?.pending_receipts.length ?? 0)
const hasDetails = computed(() => Boolean(
  evidence.value && (evidence.value.exercises.length || evidence.value.task_attempts.length
    || evidence.value.operation_attempts.length),
))

async function load() {
  if (!props.courseId || !props.nodeUid) return
  loading.value = true
  error.value = ''
  try {
    evidence.value = await readMasteryEvidence(props.courseId, props.nodeUid)
  } catch (err: any) {
    error.value = err?.response?.data?.detail || '掌握度依据读取失败'
    evidence.value = null
  } finally {
    loading.value = false
  }
}

async function recover(requestId: string) {
  if (busyReceipt.value) return
  busyReceipt.value = requestId
  try {
    const synced = await receiptState.recoverById(requestId, () => load())
    if (!synced) {
      await load()
      error.value = receiptState.lastPending.value
        ? '仍有记录未同步，可稍后再试'
        : receiptState.lastError.value?.response?.data?.detail || '恢复失败，请稍后重试'
    }
  } finally {
    busyReceipt.value = null
  }
}

function resultLabel(correct: boolean | null | undefined, score: number | null | undefined): string {
  if (correct === true) return '正确'
  if (correct === false) return '需重练'
  if (score != null) return `得分 ${score}`
  return '未判定'
}

function assistedLabel(assisted: boolean | null | undefined): string {
  if (assisted === true) return '使用过帮助'
  if (assisted === false) return '未使用帮助'
  return '帮助记录未记录'
}

function close() {
  emit('close')
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && props.open) close()
}

let previousOverflow = ''
let lastFocused: HTMLElement | null = null
watch(() => [props.open, props.nodeUid, props.courseId], async ([open]) => {
  if (open) {
    lastFocused = document.activeElement as HTMLElement | null
    await nextTick()
    closeBtn.value?.focus()
    previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    await load()
  } else {
    document.body.style.overflow = previousOverflow
    evidence.value = null
    error.value = ''
    await nextTick()
    lastFocused?.focus()
  }
})

onMounted(() => document.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKeydown)
  document.body.style.overflow = previousOverflow
})
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="mastery-backdrop" @click.self="close">
        <aside class="mastery-drawer" role="dialog" aria-modal="true" :aria-label="`${nodeName} 掌握度依据`">
          <header class="mastery-head">
            <div>
              <p class="mastery-eyebrow mono">掌握度依据 · 只读</p>
              <h2>{{ nodeName }}</h2>
              <p v-if="evidence" class="mastery-sub">{{ masteryText }}</p>
            </div>
            <button ref="closeBtn" class="mastery-close" type="button" aria-label="关闭" @click="close">
              <X :size="20" />
            </button>
          </header>

          <div class="mastery-body">
            <div v-if="loading" class="mastery-state" role="status">正在读取本人证据…</div>
            <div v-else-if="error && !evidence" class="mastery-state error" role="alert">
              <AlertCircle :size="16" />
              <span>{{ error }}</span>
              <button class="aly-btn-ghost" type="button" @click="load">重试</button>
            </div>
            <template v-else-if="evidence">
              <p v-if="error" class="mastery-inline-error" role="alert">{{ error }}</p>

              <section class="mastery-metrics">
                <div>
                  <span>当前掌握度</span>
                  <strong>{{ masteryText }}</strong>
                  <small v-if="evidence.mastery">
                    作答 {{ evidence.mastery.answered_count }} · 正确 {{ evidence.mastery.correct_count }}
                    · 置信 {{ evidence.mastery.confidence }}
                  </small>
                  <small v-else>还没有可解释的掌握度账本行</small>
                </div>
                <div>
                  <span>题目覆盖</span>
                  <strong class="mono">{{ evidence.answered_question_coverage }}</strong>
                  <small>道不同题已作答</small>
                </div>
                <div>
                  <span>独立通过</span>
                  <strong class="mono">{{ evidence.independent_passes }}</strong>
                  <small>次未受助独立验证</small>
                </div>
                <div>
                  <span>复习流水</span>
                  <strong class="mono">{{ evidence.review_count }}</strong>
                  <small>次原账本复习</small>
                </div>
              </section>

              <p class="mastery-line-note">{{ coverageText }}</p>
              <p class="mastery-line-note">
                最近学习时间：{{ evidence.last_evidence_at ? formatUtcDateTime(evidence.last_evidence_at) : '未记录' }}
              </p>

              <section class="mastery-block">
                <div class="mastery-block-head">
                  <h3>仍缺验证的能力</h3>
                  <span>只列已登记的验证范围</span>
                </div>
                <div v-if="evidence.verification_scopes.length" class="scope-chips">
                  <span v-for="scope in evidence.verification_scopes" :key="scope" class="scope-chip">{{ scope }}</span>
                </div>
                <p v-else class="mastery-muted">该知识点尚未接入可验证方法；当前只能解释已有作答和复习记录。</p>
              </section>

              <section v-if="pendingCount" class="mastery-block">
                <div class="mastery-block-head">
                  <h3>待同步记录</h3>
                  <span>{{ pendingCount }} 条</span>
                </div>
                <div v-for="receipt in evidence.pending_receipts" :key="receipt.request_id" class="pending-row">
                  <div class="pending-effects">
                    <span v-for="(state, effect) in receipt.effects" :key="effect" :class="`state-${state}`">
                      {{ effectLabel(String(effect)) }}：{{ effectStateLabel(state) }}
                    </span>
                  </div>
                  <button class="aly-btn-ghost" type="button" :disabled="busyReceipt !== null" @click="recover(receipt.request_id)">
                    <RefreshCw :size="13" />
                    {{ busyReceipt === receipt.request_id ? '恢复中…' : '恢复' }}
                  </button>
                </div>
              </section>

              <details v-if="evidence.exercises.length" class="mastery-details" open>
                <summary>普通作答记录（最近 {{ evidence.exercises.length }} 条）</summary>
                <ul class="mastery-list">
                  <li v-for="item in evidence.exercises" :key="`ex-${item.record_id}`">
                    <span class="record-title">题目 #{{ item.question_id }}</span>
                    <span class="record-tag" :class="{ good: item.correct === true, bad: item.correct === false }">
                      {{ resultLabel(item.correct, item.score) }}
                    </span>
                    <span class="record-meta">难度 {{ item.difficulty ?? '未记录' }} · {{ assistedLabel(item.assisted) }}</span>
                    <span class="record-time">{{ formatUtcDateTime(item.first_recorded_at) }}</span>
                  </li>
                </ul>
              </details>

              <details v-if="evidence.task_attempts.length" class="mastery-details">
                <summary>任务作答记录（最近 {{ evidence.task_attempts.length }} 条）</summary>
                <ul class="mastery-list">
                  <li v-for="item in evidence.task_attempts" :key="`task-${item.attempt_id}`">
                    <span class="record-title">{{ item.mode }} · {{ item.status }}</span>
                    <span class="record-tag" :class="{ good: item.correct === true, bad: item.correct === false }">
                      {{ resultLabel(item.correct, item.score) }}
                    </span>
                    <span class="record-meta">{{ assistedLabel(item.assisted) }}</span>
                    <span class="record-time">{{ formatUtcDateTime(item.submitted_at) }}</span>
                  </li>
                </ul>
              </details>

              <details v-if="evidence.operation_attempts.length" class="mastery-details">
                <summary>操作题记录（最近 {{ evidence.operation_attempts.length }} 条）</summary>
                <ul class="mastery-list">
                  <li v-for="item in evidence.operation_attempts" :key="`op-${item.record_id}`">
                    <span class="record-title">操作题 #{{ item.question_id }}</span>
                    <span class="record-tag" :class="{ good: item.correct, bad: !item.correct }">
                      {{ item.correct ? '正确' : '需重练' }}
                    </span>
                    <span class="record-meta">{{ item.retried ? '有错步重试' : '一次走通' }}</span>
                    <span class="record-time">{{ formatUtcDateTime(item.created_at) }}</span>
                  </li>
                </ul>
              </details>

              <p v-if="!hasDetails" class="mastery-muted">
                还没有普通作答、任务作答或操作题记录；掌握度只从已有证据解释，不推断未发生的学习。
              </p>
            </template>
          </div>

          <footer class="mastery-foot">
            <span>只解释本人已有证据；查看明细不改分、不重复提交。</span>
            <button class="aly-btn-ghost" type="button" @click="close">关闭</button>
          </footer>
        </aside>
      </div>
  </Teleport>
</template>

<style scoped lang="scss">
.mastery-backdrop {
  position: fixed;
  inset: 0;
  z-index: 95;
  display: flex;
  justify-content: flex-end;
  background: rgba(0, 0, 0, 0.5);
  backdrop-filter: blur(4px);
}

.mastery-drawer {
  width: min(560px, 100%);
  height: 100%;
  display: flex;
  flex-direction: column;
  background: var(--bg-secondary);
  border-left: 1px solid var(--bg-divider);
  box-shadow: -20px 0 60px rgba(0, 0, 0, 0.3);
}

.mastery-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  padding: 18px 20px 14px;
  border-bottom: 1px solid var(--bg-divider);

  h2 {
    margin: 3px 0 0;
    font-size: 17px;
    color: var(--text-primary);
    overflow-wrap: anywhere;
  }
}

.mastery-eyebrow {
  margin: 0;
  font-size: 10px;
  letter-spacing: 0.08em;
  color: var(--color-primary);
}

.mastery-sub {
  margin: 4px 0 0;
  font-size: 11px;
  color: var(--text-tertiary);
}

.mastery-close {
  flex: 0 0 auto;
  width: 32px;
  height: 32px;
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
}

.mastery-close:hover {
  color: var(--text-primary);
  border-color: var(--accent-border);
}

.mastery-body {
  flex: 1;
  overflow: auto;
  padding: 16px 20px;
}

.mastery-state {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 18px 0;
  font-size: 12px;
  color: var(--text-secondary);
}

.mastery-state.error {
  flex-wrap: wrap;
  color: #d8664d;
}

.mastery-inline-error {
  margin: 0 0 10px;
  padding: 8px 10px;
  border: 1px solid rgba(216, 102, 77, 0.4);
  border-radius: 8px;
  background: rgba(216, 102, 77, 0.08);
  font-size: 11px;
  color: #d8664d;
}

.mastery-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;

  > div {
    padding: 10px 12px;
    border: 1px solid var(--bg-divider);
    border-radius: 9px;
    background: var(--bg-container);
  }

  span {
    display: block;
    font-size: 10px;
    color: var(--text-tertiary);
  }

  strong {
    display: block;
    margin-top: 3px;
    font-size: 14px;
    color: var(--text-primary);
  }

  small {
    display: block;
    margin-top: 3px;
    font-size: 10px;
    line-height: 1.5;
    color: var(--text-tertiary);
  }
}

.mastery-line-note {
  margin: 9px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.mastery-block {
  margin-top: 16px;
}

.mastery-block-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 7px;

  h3 {
    margin: 0;
    font-size: 12px;
    color: var(--text-primary);
  }

  span {
    font-size: 10px;
    color: var(--text-tertiary);
  }
}

.scope-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.scope-chip {
  padding: 4px 8px;
  border: 1px solid var(--accent-border);
  border-radius: 999px;
  background: var(--accent-soft);
  font-size: 10px;
  color: var(--text-secondary);
}

.mastery-muted {
  margin: 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--text-tertiary);
}

.pending-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px dashed var(--bg-divider);
}

.pending-effects {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 8px;
  font-size: 10.5px;
  color: var(--text-tertiary);

  .state-success { color: #45d09e; }
  .state-pending { color: #d59a3a; }
  .state-blocked { color: #d8664d; }
}

.mastery-details {
  margin-top: 14px;
  border-top: 1px solid var(--bg-divider);
  padding-top: 10px;

  summary {
    cursor: pointer;
    font-size: 11.5px;
    font-weight: 600;
    color: var(--text-primary);
  }
}

.mastery-list {
  margin: 8px 0 0;
  padding: 0;
  list-style: none;

  li {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 3px 8px;
    padding: 7px 0;
    border-bottom: 1px dashed var(--bg-divider);
  }
}

.record-title {
  font-size: 11.5px;
  color: var(--text-primary);
  overflow-wrap: anywhere;
}

.record-tag {
  justify-self: end;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--bg-container);
  font-size: 10px;
  color: var(--text-secondary);

  &.good { color: #45d09e; }
  &.bad { color: #d8664d; }
}

.record-meta,
.record-time {
  font-size: 10px;
  color: var(--text-tertiary);
}

.record-time {
  justify-self: end;
  white-space: nowrap;
}

.mastery-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 20px;
  border-top: 1px solid var(--bg-divider);
  font-size: 10.5px;
  color: var(--text-tertiary);
}

.mastery-drawer-enter-active,
.mastery-drawer-leave-active {
  transition: opacity 0.18s ease;
}

.mastery-drawer-enter-from,
.mastery-drawer-leave-to {
  opacity: 0;
}

@media (max-width: 560px) {
  .mastery-drawer {
    width: 100%;
  }

  .mastery-metrics {
    grid-template-columns: 1fr;
  }
}
</style>
