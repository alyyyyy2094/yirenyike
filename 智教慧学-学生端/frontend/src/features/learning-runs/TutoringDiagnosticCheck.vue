<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useLearningWorkspaceContext } from './workspaceContext'
import TutoringBfsExample from './TutoringBfsExample.vue'

const props = defineProps<{ attemptId: string; inline?: boolean }>()
const emit = defineEmits<{ finish: [] }>()
const { tasks, diagnosesFor, busy, disabled, error, pending, currentRun, closeTutoringDrawer } = useLearningWorkspaceContext()
const records = computed(() => diagnosesFor(props.attemptId))
const quiz = computed(() => records.value.find(item => item.result?.status === 'awaiting_checks'))
const checks = computed(() => quiz.value?.result?.skill_checks ?? [])
const assessment = computed(() => quiz.value?.result?.assessment)
const bfsTopic = computed(() => {
  if (assessment.value?.followup_practice) return assessment.value.followup_practice
  // 历史小测由已保存的作答恢复安排。
  const missed = assessment.value?.skills.find(item => !item.correct)
  if (missed?.skill_id === 'bfs_queue') return 'queue'
  if (missed?.skill_id === 'bfs_discovery') return 'discovery'
  return null
})
const analysis = computed(() => [...records.value].reverse().find(item => item.result?.analysis_after_checks))
const latest = computed(() => records.value[records.value.length - 1])
const waiting = ref(false)
watch(latest, (record, _, onCleanup) => {
  const remaining = record?.status === 'pending' ? Date.parse(record.created_at) + 90_000 - Date.now() : 0
  waiting.value = remaining > 0
  if (waiting.value) {
    const timeout = setTimeout(() => { waiting.value = false }, remaining)
    onCleanup(() => clearTimeout(timeout))
  }
}, { immediate: true })
const canDiagnose = computed(() => (currentRun.value?.agent_budget?.roles.diagnosis ?? 1) > 0)
const pendingHere = computed(() => pending.value?.path.endsWith('/attempts/' + props.attemptId + '/diagnose')
  || (!!quiz.value && pending.value?.path.endsWith('/diagnoses/' + quiz.value.id + '/checks')))
const answers = ref<Record<string, string>>({})
watch(() => quiz.value?.id, () => { answers.value = {} })

function submit() {
  if (quiz.value && checks.value.every(check => answers.value[check.id])) {
    void tasks.checkSkills(quiz.value.id, { ...answers.value })
  }
}
function finish() {
  if (props.inline) emit('finish')
  else closeTutoringDrawer()
}
</script>

<template>
  <section class="diagnostic-check" aria-label="对话内小测">
    <template v-if="!quiz">
      <p v-if="inline">我们先用两道小题看看你卡在哪一步。</p>
      <button class="ws-btn" :class="{ primary: inline }" type="button" :disabled="disabled" @click="tasks.diagnose(attemptId)">
        {{ latest?.status === 'deferred' ? '重新读取小测' : '做个小测，找出卡点' }}
      </button>
      <p v-if="latest?.status === 'deferred'">{{ latest.result?.summary }}</p>
    </template>
    <form v-else-if="!assessment" @submit.prevent="submit">
      <h3>试着回答这两小题</h3>
      <p>做完后，AI 会根据你的选择给出下一步建议。小测不计成绩。</p>
      <fieldset v-for="check in checks" :key="check.id" :disabled="disabled">
        <legend>{{ check.question }}</legend>
        <label v-for="option in check.options" :key="option.value">
          <input v-model="answers[check.id]" type="radio" :name="quiz.id + check.id" :value="option.value" />
          {{ option.text }}
        </label>
      </fieldset>
      <button class="ws-btn primary" type="submit" :disabled="disabled || !checks.every(check => answers[check.id])">
        {{ busy && pendingHere ? '正在核对并分析…' : '提交小测' }}
      </button>
    </form>
    <template v-else>
      <h3>小测反馈</h3>
      <p>{{ assessment.summary }}</p>
      <ul>
        <li v-for="item in assessment.skills" :key="item.skill_id">{{ item.feedback }}</li>
      </ul>
      <div v-if="bfsTopic">
        <h3>下一步补练</h3>
        <TutoringBfsExample :key="bfsTopic" :topic="bfsTopic" targeted :continue-label="inline ? '继续独立验证' : undefined"
          @finish="finish" />
      </div>
      <template v-if="analysis?.result">
        <h3>AI 建议</h3>
        <p v-for="gap in analysis.result.skill_gaps" :key="gap.skill_id">{{ gap.statement }} {{ gap.uncertainty }}</p>
        <p>{{ analysis.result.suggestion }}</p>
      </template>
      <template v-else>
        <p>{{ assessment.suggestion }}</p>
        <p v-if="waiting" role="status">
          AI 正在根据小测分析。
          <button class="ws-btn" type="button" :disabled="disabled" @click="tasks.readCurrent()">查看最新结果</button>
        </p>
        <template v-else>
          <p class="ws-muted">小测已保存。AI 分析暂不可用。</p>
          <button v-if="canDiagnose" class="ws-btn" type="button" :disabled="disabled"
            @click="tasks.diagnose(attemptId)">重试 AI 分析</button>
        </template>
      </template>
    </template>
    <p v-if="error" class="ws-muted" role="alert">{{ error }}</p>
    <button v-if="pendingHere && !busy" class="ws-btn" type="button" @click="tasks.retry()">
      重试同一次请求
    </button>
  </section>
</template>

<style scoped>
.diagnostic-check { display: grid; gap: 8px; border: 1px solid var(--bg-divider); border-radius: 12px; padding: 12px; margin-bottom: 12px; }
form { display: grid; gap: 8px; }
h3, p, ul, fieldset { margin: 0; }
h3 { font-size: 14px; }
fieldset { min-inline-size: 0; border: 1px solid var(--bg-divider); border-radius: 8px; padding: 8px; }
legend { padding: 0 5px; }
label { display: flex; align-items: start; gap: 6px; padding: 5px 0; }
button { justify-self: start; }
</style>
