<script setup lang="ts">
import type { Question } from '@/api/practice'
import PracticeAiReport from '@/features/learning-runs/PracticeAiReport.vue'
import { usePracticeAsk } from './usePracticeAsk'

const props = defineProps<{
  question: Question | null
  submitted: boolean
  hasRecord: boolean
  submittedAnswer: string
}>()

const {
  askMessages,
  askInput,
  askRunning,
  askLogEl,
  guidedOn,
  guidedLevel,
  usedLecture,
  aiAnalysis,
  aiLoading,
  showAiAnalysis,
  sendAsk,
  setGuidedMode,
  requestGuided,
  triggerAiAnalysis,
  captureAskSnapshot,
  resetAsk,
} = usePracticeAsk({
  question: () => props.question,
  submitted: () => props.submitted,
  hasRecord: () => props.hasRecord,
  submittedAnswer: () => props.submittedAnswer,
})

function getGuidedSignals() {
  return { level: guidedLevel.value, usedLecture: usedLecture.value }
}

defineExpose({ captureAskSnapshot, resetAsk, getGuidedSignals, setGuidedMode })
</script>

<template>
  <div class="glass-card flex-card ask-panel">
    <h3 class="title-red">AI 分析与解惑</h3>
    <div class="scroll-area">
      <div class="ask-log" ref="askLogEl" v-if="askMessages.length">
        <div
          v-for="(m, i) in askMessages"
          :key="i"
          class="ask-msg"
          :class="m.role"
        >
          <span class="ask-role">{{ m.role === 'user' ? '我' : 'AI' }}</span>
          <span class="ask-text">
            <span v-if="m.meta" class="guided-meta-tag">
              {{ m.meta.strategy_name }} · {{ m.meta.lecture ? '讲解' : `提示 ${m.meta.level ?? '?'}/3` }}
            </span>
            <span v-if="m.streaming && !m.content" class="ask-waiting" role="status">正在生成回复…</span>
            {{ m.content }}<span v-if="m.streaming" class="ask-cursor">▌</span>
          </span>
        </div>
      </div>
      <PracticeAiReport
        :analysis="aiAnalysis"
        :loading="aiLoading"
        :visible="showAiAnalysis"
        :can-analyze="props.submitted"
        @analyze="triggerAiAnalysis"
      />
      <div class="spacer"></div>
    </div>

    <div class="ask-guided-row">
      <button
        class="guided-toggle"
        :class="{ on: guidedOn }"
        title="引导模式不直接给答案，按提示阶梯引导你自己得出结论"
        @click="setGuidedMode(!guidedOn)"
      >
        {{ guidedOn ? '✓ 引导模式' : '引导模式' }}
      </button>
      <template v-if="guidedOn">
        <template v-if="!props.submitted">
          <button
            v-for="n in 3"
            :key="n"
            class="guided-chip"
            :disabled="askRunning"
            @click="requestGuided(n)"
          >提示 {{ n }}</button>
          <span class="guided-note">不给直接答案，逐步引导</span>
        </template>
        <template v-else>
          <button class="guided-chip unveil" :disabled="askRunning" @click="requestGuided(0, true)">看讲解</button>
          <span class="guided-note">已判分，进入讲解模式</span>
        </template>
      </template>
    </div>
    <div class="ask-input-row">
      <input
        v-model="askInput"
        class="ask-input"
        :placeholder="props.submitted ? '针对这道题继续追问…' : '哪里没看懂？直接问（不必先作答）'"
        @keyup.enter="sendAsk"
      />
      <button class="ask-send" :disabled="askRunning || !askInput.trim()" @click="sendAsk">
        {{ askRunning ? '…' : '发送' }}
      </button>
    </div>
  </div>
</template>

<style scoped lang="scss">
.title-red { color: var(--text-primary); margin: 0; }
h3 { margin: 0 0 12px; font-size: 14px; font-weight: 700; color: var(--text-primary); flex-shrink: 0; }
.scroll-area { flex: 1; overflow-y: auto; min-height: 0; padding-right: 6px; }
.spacer { height: 12px; flex-shrink: 0; }
.ask-panel {
  .ask-log { display: flex; flex-direction: column; gap: 8px; padding: 8px 10px; margin-bottom: 8px; background: var(--bg-primary); border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); }
  .ask-msg { display: flex; gap: 8px; font-size: 12px; line-height: 1.6; }
  .ask-role { flex-shrink: 0; font-size: 10px; font-weight: 700; padding: 1px 8px; border-radius: 999px; height: fit-content; margin-top: 2px; }
  .ask-text { flex: 1; min-width: 0; white-space: pre-wrap; word-break: break-word; }
  .ask-cursor { color: var(--color-primary); animation: blink 1s step-start infinite; }
  .ask-msg.user .ask-role { background: var(--accent-soft); color: var(--color-primary); }
  .ask-msg.user .ask-text { color: var(--text-secondary); }
  .ask-msg.assistant .ask-role { background: color-mix(in srgb, var(--green) 15%, transparent); color: var(--green); }
  .ask-msg.assistant .ask-text { color: var(--text-primary); }
  .ask-guided-row { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; padding-bottom: 2px; }
  .guided-toggle { padding: 4px 10px; border-radius: 999px; border: 1px solid var(--bg-divider); background: transparent; color: var(--text-tertiary); font-size: 11px; font-weight: 600; cursor: pointer; transition: all 0.18s ease; }
  .guided-toggle:hover { color: var(--text-primary); border-color: var(--accent-border); }
  .guided-toggle.on { background: var(--accent-soft); border-color: var(--accent-border); color: var(--color-primary); }
  .guided-chip { padding: 4px 10px; border-radius: 999px; border: 1px solid var(--accent-border); background: transparent; color: var(--color-primary); font-size: 11px; font-weight: 600; cursor: pointer; transition: all 0.18s ease; }
  .guided-chip:hover:not(:disabled) { background: var(--accent-soft); }
  .guided-chip.unveil { border-style: dashed; color: var(--text-secondary); border-color: var(--bg-divider); }
  .guided-chip.unveil:hover:not(:disabled) { color: var(--color-primary); border-color: var(--accent-border); }
  .guided-chip:disabled { opacity: 0.5; cursor: not-allowed; }
  .guided-note { font-size: 11px; color: var(--text-tertiary); }
  .guided-meta-tag { display: inline-block; margin-right: 6px; padding: 1px 8px; border-radius: 999px; border: 1px solid var(--accent-border); background: var(--accent-soft); color: var(--color-primary); font-size: 10px; font-weight: 600; white-space: nowrap; }
  .ask-input-row { display: flex; gap: 8px; }
  .ask-input { flex: 1; min-width: 0; background: var(--bg-primary); border: 1px solid var(--bg-divider); border-radius: 999px; padding: 8px 14px; font-size: 12px; color: var(--text-primary); outline: none; transition: border-color 0.2s ease; }
  .ask-input:focus { border-color: var(--accent-border); }
  .ask-input::placeholder { color: var(--text-tertiary); }
  .ask-send { flex-shrink: 0; padding: 7px 16px; border-radius: 999px; border: 1px solid var(--accent-border); background: var(--accent-soft); color: var(--color-primary); font-size: 12px; font-weight: 600; cursor: pointer; }
  .ask-send:disabled { opacity: 0.5; cursor: not-allowed; }
}
@keyframes blink {
  50% { opacity: 0; }
}
</style>
