<script setup lang="ts">
/** 现有练习/工作台反馈区内嵌的错误做法确认卡（不新开页面/路由）。 */
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  submitMisconceptionFeedback, type MisconceptionCandidate,
} from '@/api/learningProcess'

const props = defineProps<{
  candidates: MisconceptionCandidate[]
  message?: string
  method?: string | null
  courseId?: number | null
  kgId?: number | null
  kgNodeUid?: string | null
  kgNodeName?: string | null
}>()
const emit = defineEmits<{ resolved: [{ choice: string; recorded: boolean }] }>()

const busy = ref(false)
const done = ref('')
const otherOpen = ref(false)
const otherText = ref('')

const visible = computed(() => props.candidates.slice(0, 3))

async function answer(choice: 'confirmed' | 'rejected' | 'other', ruleIds = visible.value.map(item => item.rule_id)) {
  if (busy.value) return
  if (choice === 'other') {
    otherOpen.value = true
    return
  }
  await send(choice, ruleIds, null)
}

async function send(choice: 'confirmed' | 'rejected' | 'other', ruleIds: string[], words: string | null) {
  busy.value = true
  try {
    const result = await submitMisconceptionFeedback({
      course_id: props.courseId ?? null,
      kg_id: props.kgId ?? null,
      kg_node_uid: props.kgNodeUid ?? null,
      kg_node_name: props.kgNodeName ?? null,
      method: props.method?.trim() || null,
      rule_ids: ruleIds,
      choice,
      own_words: words,
    })
    done.value = result.message || '已记录'
    ElMessage.success(result.message || '已记录你的反馈')
    emit('resolved', { choice, recorded: Boolean(result.recorded) })
    otherOpen.value = false
  } catch (error: any) {
    ElMessage.error(error?.message || '反馈提交失败')
  } finally {
    busy.value = false
  }
}

function submitOther() {
  const text = otherText.value.trim()
  if (text.length > 500) {
    ElMessage.error('个人想法最多 500 字')
    return
  }
  void send('other', [], text || null)
}
</script>

<template>
  <section v-if="visible.length || otherOpen || message" class="misconception-card" aria-label="错误做法候选确认">
    <header class="misconception-head">
      <div>
        <strong>我猜你可能是这么想的</strong>
        <small>程序对照复算，只作解释候选；确认不会改判分、掌握度或公共规则。</small>
      </div>
    </header>
    <ul v-if="visible.length" class="candidate-list">
      <li v-for="item in visible" :key="item.rule_id">
        <span class="candidate-title">{{ item.title }}</span>
        <span class="candidate-claim">{{ item.guess }}</span>
        <small v-if="item.probe">核对：{{ item.probe }}</small>
      </li>
    </ul>
    <p v-if="!visible.length && message" class="feedback-none">{{ message }}</p>
    <p v-if="done" class="feedback-done">{{ done }}</p>
    <div v-else class="feedback-actions">
      <template v-if="visible.length">
        <button type="button" class="aly-btn" :disabled="busy" @click="answer('confirmed')">对，我确实这么想</button>
        <button type="button" class="aly-btn-ghost" :disabled="busy" @click="answer('rejected')">不对，不是这么想</button>
      </template>
      <button type="button" class="aly-btn-ghost" :disabled="busy" @click="answer('other')">都不是，说说我的想法</button>
    </div>
    <div v-if="otherOpen" class="other-box">
      <textarea
        v-model="otherText"
        maxlength="500"
        rows="2"
        placeholder="只保存为你的个人反馈（≤500 字），不会改公共错误规则"
      />
      <button type="button" class="aly-btn" :disabled="busy" @click="submitOther">提交个人想法</button>
    </div>
  </section>
</template>

<style scoped lang="scss">
.misconception-card {
  display: grid;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid var(--accent-border);
  border-radius: 10px;
  background: var(--accent-soft);
}
.misconception-head div { display: grid; gap: 3px; }
.misconception-head strong { font-size: 12.5px; color: var(--text-primary); }
.misconception-head small { font-size: 10.5px; color: var(--text-tertiary); }
.candidate-list { margin: 0; padding: 0; list-style: none; display: grid; gap: 8px; }
.candidate-list li { display: grid; gap: 2px; padding: 8px 10px; border-radius: 8px; background: var(--bg-secondary); }
.candidate-title { font-size: 12px; font-weight: 700; color: var(--text-primary); }
.candidate-claim { font-size: 11.5px; color: var(--text-secondary); }
.candidate-list small { font-size: 10.5px; color: var(--text-tertiary); }
.feedback-actions, .other-box { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.feedback-done { margin: 0; font-size: 11.5px; color: var(--text-secondary); }
.feedback-none { margin: 0; font-size: 11.5px; color: var(--text-tertiary); }
.other-box textarea {
  flex: 1;
  min-width: 180px;
  background: var(--bg-primary);
  color: var(--text-primary);
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  padding: 8px;
  font-size: 12px;
}
</style>
