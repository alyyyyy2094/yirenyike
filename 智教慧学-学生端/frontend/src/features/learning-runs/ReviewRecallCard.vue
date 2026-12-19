<script setup lang="ts">
import { STUDENT_PLAN } from '@/router/paths'
import { computed, ref } from 'vue'
import { enterReviewRecall, submitReviewRecall, type RecallQuestion, type RecallReceipt, type ReviewItem } from '@/api/consolidation'
import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'
import { formatUtcDate } from '@/utils/datetime'
import { emitProcessEvent } from '@/api/learningProcess'

const { item } = defineProps<{ item: ReviewItem }>()
const emit = defineEmits<{ done: [] }>()
const question = ref<RecallQuestion>()
const receipt = ref<RecallReceipt>()
const choice = ref('')
const fields = ref<Record<string, string>>({})
const busy = ref(false)
const error = ref('')
const focus = computed(() => receipt.value?.focus ?? question.value?.focus)
const hasOptions = computed(() => Object.keys(question.value?.options || {}).length > 0)
const answer = computed(() => hasOptions.value ? choice.value
  : (question.value?.answer_fields || []).map(label => fields.value[label]?.trim() || '').join(','))
const valid = computed(() => hasOptions.value ? Boolean(choice.value)
  : Boolean(question.value?.answer_fields?.length) && (question.value?.answer_fields || []).every(label => fields.value[label]?.trim()))

async function act(submit = false) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const account = accountSnapshot()
    if (submit && question.value) {
      const response = await submitReviewRecall(item.id, question.value.attempt_id, answer.value)
      if (isCurrentAccount(account)) {
        receipt.value = response
        emitProcessEvent({
          event_type: 'review_recalled',
          source_type: 'review',
          source_id: item.id,
          kg_node_name: item.kg_node_name,
          payload: { result: response.correct ? 'correct' : 'incorrect' },
        })
      }
    } else {
      const response = await enterReviewRecall(item.id)
      if (isCurrentAccount(account)) {
        question.value = response
        choice.value = ''
        fields.value = {}
        emitProcessEvent({
          event_type: 'question_opened',
          source_type: 'review',
          source_id: item.id,
          kg_node_name: item.kg_node_name,
          payload: item.question_id
            ? { question_id: item.question_id, view: 'review_recall' }
            : { view: 'review_recall' },
        })
      }
    }
  } catch (err) {
    const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
    error.value = typeof detail === 'string' ? detail : '复习暂时无法完成，请再试一次。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <article class="recall-card">
    <h3>{{ item.card_meta?.title }}</h3>
    <p>你在 {{ formatUtcDate(item.card_meta?.verified_at) }} 通过了独立验证。今天换一组操作，看看还能否自己推演。</p>
    <p v-if="focus">{{ receipt ? '本次复查' : '复查内容' }}「{{ focus.actual }}」。
      <template v-if="focus.requested && !focus.matched">原定「{{ focus.requested }}」暂无可用新题。</template>
    </p>
    <p v-else-if="item.card_meta?.preferred_label">优先复查「{{ item.card_meta.preferred_label }}」。</p>
    <p v-if="item.last_result">上次复习{{ item.last_result === 'good' ? '独立答对' : '需要再练' }}。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <div v-if="receipt" role="status">
      <p><strong>{{ receipt.correct ? '本次独立答对' : '本次还需要复习' }}</strong>。正确结果是 {{ receipt.expected }}。</p>
      <p>{{ receipt.explanation }}</p>
      <p>下次到期 {{ formatUtcDate(receipt.due_date) }}</p>
      <RouterLink v-if="receipt.diagnostic_skill" :to="{ path: STUDENT_PLAN,
        query: { skill_id: receipt.diagnostic_skill, course_id: receipt.course_id } }">继续练这个检查点</RouterLink>
      <button class="aly-btn" @click="emit('done')">完成</button>
    </div>
    <form v-else-if="question" @submit.prevent="act(true)">
      <fieldset v-if="hasOptions">
        <legend>{{ question.question }}</legend>
        <label v-for="(text, key) in question.options" :key="key">
          <input v-model="choice" type="radio" :name="`recall-${item.id}`" :value="key" :disabled="busy" />
          {{ text }}
        </label>
      </fieldset>
      <fieldset v-else-if="question.answer_fields?.length" class="recall-fields">
        <legend>{{ question.question }}</legend>
        <label v-for="label in question.answer_fields" :key="label">
          {{ label }}
          <input v-model="fields[label]" type="text" :inputmode="question.field_input === 'integer' ? 'numeric' : 'text'"
            :maxlength="question.field_input === 'integer' ? 2 : 16" autocomplete="off" :disabled="busy" />
        </label>
      </fieldset>
      <button class="aly-btn" :disabled="!valid || busy">提交复习答案</button>
    </form>
    <button v-else class="aly-btn" :disabled="busy" @click="act()">开始独立复习</button>
  </article>
</template>

<style scoped>
.recall-card { padding: 16px; border: 1px solid var(--bg-divider); border-radius: 12px; background: var(--bg-container); overflow-wrap: anywhere; }
.recall-card + .recall-card { margin-top: 10px; }
h3 { margin: 0 0 8px; font-size: 14px; color: var(--text-primary); }
.recall-card p { margin: 6px 0; font-size: 12px; line-height: 1.65; color: var(--text-secondary); }
.recall-card strong { color: var(--text-primary); }
.recall-card a { color: var(--color-primary); font-size: 11px; }
fieldset { display: grid; gap: 8px; margin: 12px 0; padding: 10px 12px; border: 1px solid var(--bg-divider); border-radius: 10px; background: var(--bg-secondary); }
legend { padding: 0 4px; font-size: 12px; font-weight: 600; color: var(--text-primary); }
label { display: flex; align-items: center; gap: 8px; min-height: 32px; font-size: 12px; color: var(--text-secondary); }
input[type='radio'] { accent-color: var(--color-primary); }
input[type='text'] { width: 120px; padding: 6px 9px; border: 1px solid var(--bg-divider); border-radius: 8px; background: var(--bg-primary); color: var(--text-primary); font-family: var(--font-sans); font-size: 12px; }
</style>
