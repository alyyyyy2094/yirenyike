<script setup lang="ts">
import type { LearningRun } from '@/api/learningRuns'
defineProps<{ run: LearningRun; disabled: boolean }>()
defineEmits<{ adjust: [decisionId: string, proposalId: string, action: 'confirm' | 'dismiss'] }>()
const labels: Record<string, string> = {
  queued: '已保存受阻记录，等待分析', diagnosing: '正在分析已提交作答', waiting_diagnosis: '等待已请求的分析结果',
  awaiting_patch: '正在准备补习建议', awaiting_confirmation: '建议先补习，再回到原活动',
  completed: '本次分析已记录，继续原安排', applied: '已采纳补习，完成后返回原活动', dismissed: '已保留原安排',
  failed: '本次分析未能完成，仍可继续原活动', deferred: '暂时不能提供调整，仍可继续原活动',
  stale: '学习进度已有变化，本次建议不再适用', cancelled: '本次分析已取消',
}
const actionLabels: Record<string, string> = { review_rule: '规则回顾', practice_with_help: '分步练习' }
function readableReason(reason: string) {
  return reason.replace(/\b(?:review_rule|practice_with_help)\b/g, value => actionLabels[value]!)
}
</script>

<template>
  <section v-if="run.agent_budget || run.decisions?.length" class="decision-history" aria-label="补习建议与模型额度">
    <p v-if="run.agent_budget && !run.agent_budget.unlimited">本任务 AI 共剩余 {{ run.agent_budget.remaining }} 次；分析、规划和辅导共用额度，失败请求也占次数。</p>
    <article v-for="decision in run.decisions" :key="decision.id">
      <h3>{{ labels[decision.status] ?? '分析记录已保存' }}</h3>
      <p v-if="decision.evidence_ids.length">依据本任务内 {{ decision.evidence_ids.length }} 次已提交作答；原因仍需核验。</p>
      <template v-if="decision.proposal">
        <p>{{ readableReason(decision.proposal.reason) }}</p>
        <ol><li v-for="(activity, index) in decision.proposal.activities" :key="index">{{ activity.mode === 'learn' ? '阅读' : '练习' }}：{{ activity.title }}</li></ol>
        <p v-if="decision.proposal.activities.length">补习后返回原活动，独立验证要求保持不变。</p>
        <div v-if="decision.status === 'awaiting_confirmation' && run.status === 'active'" class="decision-actions">
          <button class="confirm" :disabled="disabled" @click="$emit('adjust', decision.id, decision.proposal.proposal_id, 'confirm')">确认补习安排</button>
          <button :disabled="disabled" @click="$emit('adjust', decision.id, decision.proposal.proposal_id, 'dismiss')">继续原安排</button>
        </div>
      </template>
    </article>
  </section>
</template>

<style scoped>
.decision-history { padding: 16px; border: 1px solid var(--border-color, #334155); border-radius: 12px; }
article + article { margin-top: 16px; }
h3 { font-size: 15px; margin: 8px 0; }
p, li { font-size: 13px; line-height: 1.7; }
.decision-actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 12px; }
button { min-height: 44px; padding: 8px 12px; border: 1px solid var(--border-color, #64748b); border-radius: 8px; background: transparent; color: inherit; cursor: pointer; }
button.confirm { border-color: var(--color-primary); font-weight: 600; }
button:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
button:disabled { opacity: .5; cursor: default; }
@media (max-width: 680px) {
  .decision-actions { flex-direction: column; }
  .decision-actions button { width: 100%; }
}
</style>
