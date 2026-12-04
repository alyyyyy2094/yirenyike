<script setup lang="ts">
import { STUDENT_ROUTE } from '@/router/paths'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowRight, CheckCircle2, X } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import type { StudyPlanStep } from '@/api/studyPlan'
import {
  routeVerificationApi,
  type RouteVerificationHint,
  type RouteVerificationQuestion,
  type RouteVerificationResult,
} from '@/api/routeVerification'

const props = defineProps<{
  open: boolean
  planId: number | null
  step: StudyPlanStep | null
}>()
const emit = defineEmits<{ close: [] }>()
const router = useRouter()

const loading = ref(false)
const busy = ref(false)
const error = ref('')
const question = ref<RouteVerificationQuestion | null>(null)
const hint = ref<RouteVerificationHint | null>(null)
const result = ref<RouteVerificationResult | null>(null)
const answer = ref('')
const selected = ref('')
const closeBtn = ref<HTMLButtonElement>()
let lastFocused: HTMLElement | null = null

const answerText = computed(() => selected.value || answer.value.trim())
const statusLabel = computed(() => {
  if (!result.value) return ''
  return {
    passed: '独立通过', failed: '未通过', assisted: '用过提示', exited: '已退出', stale: '路线已变化', open: '待作答',
  }[result.value.status]
})

function requestId(prefix: string) {
  const random = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`
  return `${prefix}-${random}`
}

function reset() {
  loading.value = false
  busy.value = false
  error.value = ''
  question.value = null
  hint.value = null
  result.value = null
  answer.value = ''
  selected.value = ''
}

async function load() {
  if (!props.open || !props.planId || !props.step) return
  reset()
  loading.value = true
  try {
    question.value = await routeVerificationApi.issue(props.planId, {
      request_id: requestId('route-verify'),
      step_id: props.step.id,
    })
    selected.value = question.value.options[0]?.id ?? ''
  } catch (err: any) {
    error.value = err?.response?.data?.detail || err?.message || '暂时不能发起核验，请稍后再试。'
  } finally {
    loading.value = false
  }
}

async function showHint() {
  if (!props.planId || !question.value || busy.value) return
  busy.value = true
  try {
    hint.value = await routeVerificationApi.hint(props.planId, question.value.verification_id, {
      request_id: requestId('route-hint'),
    })
  } catch (err: any) {
    error.value = err?.response?.data?.detail || err?.message || '提示暂时不可用。'
  } finally {
    busy.value = false
  }
}

async function submit(exited = false) {
  if (!props.planId || !question.value || busy.value) return
  if (!exited && !answerText.value) {
    error.value = '请先填写或选择答案。'
    return
  }
  busy.value = true
  error.value = ''
  try {
    result.value = await routeVerificationApi.submit(props.planId, question.value.verification_id, {
      request_id: requestId(exited ? 'route-exit' : 'route-submit'),
      answer: exited ? '' : answerText.value,
      used_hint: Boolean(hint.value),
      exited,
    })
  } catch (err: any) {
    error.value = err?.response?.data?.detail || err?.message || '提交失败，请稍后再试。'
  } finally {
    busy.value = false
  }
}

function openRoute() {
  emit('close')
  if (props.step) void router.push(STUDENT_ROUTE)
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && props.open) emit('close')
}

watch(() => props.open, async open => {
  if (open) {
    lastFocused = document.activeElement as HTMLElement | null
    await nextTick()
    closeBtn.value?.focus()
    await load()
  } else {
    await nextTick()
    lastFocused?.focus()
    reset()
  }
})

onMounted(() => document.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => document.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Teleport to="body">
    <div v-if="open && step" class="verify-backdrop" @click.self="emit('close')">
      <section class="verify-dialog" role="dialog" aria-modal="true" aria-label="我会了，先考我">
        <header class="verify-head">
          <div>
            <p class="verify-eyebrow mono">我会了，先考我</p>
            <h2>{{ step.section_name }}</h2>
            <p>用一道未见短题核对；不计分、不写掌握度，退出后仍按原路线继续。</p>
          </div>
          <button ref="closeBtn" class="verify-close" type="button" aria-label="关闭" @click="emit('close')">
            <X :size="20" />
          </button>
        </header>

        <div class="verify-body">
          <p v-if="loading" class="verify-muted">正在挑一道未见短题…</p>
          <p v-else-if="error" class="verify-error" role="alert">{{ error }}</p>

          <template v-else-if="question && !result">
            <section class="verify-block">
              <h3>核验范围</h3>
              <p>{{ question.basis }}</p>
              <p class="verify-muted">{{ question.scope }}</p>
            </section>
            <section class="verify-block">
              <h3>短题</h3>
              <p class="verify-prompt">{{ question.prompt }}</p>
              <div v-if="question.options.length" class="verify-options" role="radiogroup">
                <label v-for="option in question.options" :key="option.id" class="verify-option">
                  <input v-model="selected" type="radio" :value="option.id" />
                  <span>{{ option.id }}. {{ option.label }}</span>
                </label>
              </div>
              <label v-else class="verify-field">
                <span v-if="!question.options.length">按题面要求填写答案</span>
                <input v-model="answer" maxlength="2000" placeholder="填写你的答案" @keyup.enter="submit()" />
              </label>
              <p v-if="hint" class="verify-hint">提示：{{ hint.hint }}</p>
            </section>
            <section class="verify-block">
              <h3>完成标准</h3>
              <p class="verify-muted">{{ question.completion_standard }}</p>
              <p class="verify-muted">{{ question.note }}</p>
            </section>
          </template>

          <template v-else-if="result">
            <section class="verify-block verify-result" :class="result.status">
              <span class="verify-status">{{ statusLabel }}</span>
              <h3>{{ result.message }}</h3>
              <p v-if="result.explanation" class="verify-explain">{{ result.explanation }}</p>
              <p v-if="result.verified_forms.length" class="verify-muted">
                已记录题形：{{ result.verified_forms.join('、') }}；还需 {{ result.remaining_forms }} 种。
              </p>
              <p class="verify-muted">{{ result.completion_standard }}</p>
              <p class="verify-muted mono">证据 {{ result.evidence_ref }}</p>
            </section>
            <section v-if="result.adjustment" class="verify-block verify-adjustment">
              <h3><CheckCircle2 :size="17" /> 已生成待确认草案</h3>
              <p>{{ result.adjustment.summary }}</p>
              <p class="verify-muted">草案不会自动生效；到路线页核对并确认后才会替换当前路线。</p>
            </section>
          </template>
        </div>

        <footer class="verify-actions">
          <template v-if="question && !result">
            <button class="aly-btn-ghost" type="button" :disabled="busy" @click="showHint">
              {{ hint ? '提示已显示' : '给我一个提示' }}
            </button>
            <button class="aly-btn-ghost" type="button" :disabled="busy" @click="submit(true)">退出核验</button>
            <button class="aly-btn" type="button" :disabled="busy || !answerText" @click="submit()">
              {{ busy ? '正在核对…' : '提交答案' }} <ArrowRight v-if="!busy" :size="15" />
            </button>
          </template>
          <template v-else-if="result">
            <button v-if="result.adjustment" class="aly-btn" type="button" @click="openRoute">
              去路线页核对草案 <ArrowRight :size="15" />
            </button>
            <button class="aly-btn-ghost" type="button" @click="emit('close')">继续原路线</button>
          </template>
          <button v-else class="aly-btn-ghost" type="button" @click="emit('close')">关闭</button>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped lang="scss">
.verify-backdrop {
  position: fixed; inset: 0; z-index: 80; display: grid; place-items: center;
  background: rgba(8, 10, 18, .54); padding: 16px;
}
.verify-dialog {
  width: min(680px, 100%); max-height: min(88vh, 840px); overflow: auto;
  background: var(--bg-primary); border: 1px solid var(--border-strong);
  border-radius: var(--radius-lg); box-shadow: var(--shadow-lg);
}
.verify-head { display: flex; justify-content: space-between; gap: 14px; padding: 18px 20px 12px; border-bottom: 1px solid var(--bg-divider); }
.verify-head h2 { margin: 3px 0 5px; color: var(--text-primary); font-size: 20px; }
.verify-head p { margin: 0; color: var(--text-tertiary); font-size: 12px; line-height: 1.7; }
.verify-eyebrow { color: var(--color-primary) !important; font-size: 11px !important; letter-spacing: .08em; text-transform: uppercase; }
.verify-close { display: grid; place-items: center; width: 34px; height: 34px; border: 1px solid var(--bg-divider); border-radius: 50%; background: var(--bg-secondary); color: var(--text-secondary); cursor: pointer; }
.verify-body { display: grid; gap: 2px; padding: 4px 20px 8px; }
.verify-block { padding: 14px 0; border-bottom: 1px dashed var(--bg-divider); }
.verify-block:last-child { border-bottom: 0; }
.verify-block h3 { display: flex; gap: 6px; align-items: center; margin: 0 0 7px; color: var(--text-primary); font-size: 14px; }
.verify-block p { margin: 4px 0; font-size: 13px; line-height: 1.75; color: var(--text-secondary); }
.verify-prompt { white-space: pre-wrap; color: var(--text-primary) !important; }
.verify-muted { color: var(--text-tertiary) !important; font-size: 12px !important; }
.verify-error { margin: 14px 0; color: var(--red); font-size: 13px; line-height: 1.6; }
.verify-options { display: grid; gap: 7px; margin-top: 8px; }
.verify-option { display: flex; gap: 9px; align-items: flex-start; padding: 9px 11px; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); background: var(--bg-secondary); font-size: 13px; color: var(--text-primary); cursor: pointer; }
.verify-option input { margin-top: 2px; accent-color: var(--color-primary); }
.verify-field { display: grid; gap: 5px; margin-top: 8px; font-size: 12px; color: var(--text-tertiary); }
.verify-field input { min-height: 42px; padding: 8px 10px; border: 1px solid var(--border-strong); border-radius: var(--radius-sm); background: var(--bg-secondary); color: var(--text-primary); font-size: 14px; }
.verify-hint { padding: 9px 11px; border-left: 3px solid var(--color-primary); background: var(--accent-soft); color: var(--text-primary) !important; }
.verify-result h3 { font-size: 16px; }
.verify-result.passed { border-left: 3px solid var(--green); padding-left: 13px; }
.verify-result.failed { border-left: 3px solid var(--red); padding-left: 13px; }
.verify-result.assisted { border-left: 3px solid var(--orange); padding-left: 13px; }
.verify-status { display: inline-block; padding: 2px 8px; border-radius: 999px; background: var(--bg-secondary); color: var(--text-secondary); font-size: 11px; }
.verify-explain { white-space: pre-wrap; }
.verify-adjustment { background: var(--soft-right-bg); border-radius: var(--radius-md); padding: 12px; }
.verify-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; padding: 14px 20px 18px; }
@media (max-width: 560px) {
  .verify-dialog { max-height: 94vh; }
  .verify-actions > * { flex: 1 1 100%; justify-content: center; }
}
</style>
