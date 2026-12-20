<script setup lang="ts">
import VisualLab from '@/features/visual-apps/VisualLab.vue'
import { computed } from 'vue'
import { X } from 'lucide-vue-next'
import { diagnosisEvidence, diagnosisSignature, latestEvidenceDiagnosis } from '@/features/visual-entry-sources/entrySources'
import LearningDiagnosisTeaching from './LearningDiagnosisTeaching.vue'
import { useLearningWorkspaceContext } from './workspaceContext'

const ws = useLearningWorkspaceContext()
const {
  currentRun, diagnosisAttemptId, diagnosesFor, diagnosisLabels, disabled, tasks, closeDiagnosisDrawer, error,
} = ws
const latestRecord = computed(() => {
  const records = diagnosesFor(diagnosisAttemptId.value)
  return records[records.length - 1]
})
const latestDiagnosis = computed(() => latestEvidenceDiagnosis(diagnosesFor(diagnosisAttemptId.value)))
const canRetry = computed(() => ['failed', 'stale'].includes(latestRecord.value?.status ?? '')
  && (currentRun.value?.agent_budget?.roles.diagnosis ?? 1) > 0
  && ['active', 'blocked', 'completed'].includes(currentRun.value?.status ?? ''))
</script>

<template>
  <aside class="ws-drawer" role="dialog" aria-modal="true" aria-label="作答诊断">
    <header class="ws-drawer-head">
      <div>
        <p class="ws-eyebrow">诊断抽屉</p>
        <h2>作答诊断</h2>
      </div>
      <button class="ws-icon-btn" aria-label="关闭诊断" @click="closeDiagnosisDrawer"><X :size="18" /></button>
    </header>

    <div class="ws-drawer-body">
      <template v-if="diagnosisAttemptId">
        <p v-if="!diagnosesFor(diagnosisAttemptId).length" class="ws-muted">这条作答还没有诊断记录。</p>
        <button v-if="!diagnosesFor(diagnosisAttemptId).length" class="ws-btn primary" :disabled="disabled" @click="tasks.diagnose(diagnosisAttemptId)">
          开始诊断
        </button>
        <article v-for="diagnosis in diagnosesFor(diagnosisAttemptId)" :key="diagnosis.id" class="diagnosis-record" aria-live="polite">
          <div class="ws-card-head">
            <h3>作答诊断</h3>
            <span class="ws-badge">{{ diagnosisLabels[diagnosis.status] }}</span>
          </div>
          <p v-if="!diagnosis.result?.teaching">{{ diagnosis.result?.summary }}</p>
          <template v-if="diagnosis.status === 'completed' && diagnosis.result">
            <VisualLab v-if="diagnosisEvidence(diagnosis.result)" kind="diagnosis" :key="diagnosisSignature(diagnosis)" :trigger="diagnosis.id===latestDiagnosis?.id ? {auto:true} : undefined" :id="String(diagnosis.id)" />
            <p v-else class="ws-muted">这次诊断没有可用于生成实验的有效证据，不会自动发起实验。</p>
            <LearningDiagnosisTeaching :record="diagnosis"
              :disabled="disabled || !['active', 'blocked', 'completed'].includes(currentRun?.status ?? '')"
              @check="tasks.checkSkills(diagnosis.id, $event)" @update="tasks.diagnose(diagnosis.attempt_id)" />
            <p v-for="(observation, i) in diagnosis.result.observations" :key="observation.evidence_id">
              证据 {{ i + 1 }}：选择 {{ observation.answer }}，参考 {{ observation.reference_answer }}；{{ observation.correct ? '正确' : '错误' }}，{{ observation.assisted ? '使用过本题帮助' : '未使用本题帮助' }}。
            </p>
            <div v-for="(hypothesis, i) in (diagnosis.result.teaching ? [] : diagnosis.result.hypotheses)" :key="i">
              <p><strong>暂定解释 {{ i + 1 }}：</strong>{{ hypothesis.statement }}</p>
              <p>依据：{{ hypothesis.supporting_evidence_ids.map(id => '证据 ' + ((diagnosis.result?.observations?.findIndex(o => o.evidence_id === id) ?? -1) + 1)).join('、') }}</p>
              <p>仍不确定：{{ hypothesis.uncertainty }}（{{ hypothesis.confidence === 'low' ? '低' : '中等' }}置信度）</p>
            </div>
            <p v-for="need in (diagnosis.result.assessment && !diagnosis.result.analysis_after_checks ? [] : diagnosis.result.verification_needs)" :key="need">还需核验：{{ need }}</p>
            <p v-if="!diagnosis.result.assessment || diagnosis.result.analysis_after_checks"><strong>下一步建议：</strong>{{ diagnosis.result.suggestion }}</p>
            <small class="ws-muted">基于本次请求时的已提交记录 · {{ diagnosis.result.model }} · 刷新只读取已保存结果</small>
          </template>
          <p v-if="diagnosis.status === 'pending'">无需重复发起；可刷新读取。超过 90 秒仍未完成时可主动再次请求。</p>
          <p v-if="['failed', 'stale'].includes(diagnosis.status)">本次未形成可用结论；需要时主动再请求，失败也占用诊断预算。</p>
        </article>
        <p v-if="error" class="ws-note ws-danger" role="alert">{{ error }}</p>
        <button v-if="canRetry" class="ws-btn primary" :disabled="disabled" @click="tasks.diagnose(diagnosisAttemptId)">重新诊断</button>
        <p class="ws-muted">诊断只读，不改变掌握度或任务；独立验证仍以 2 道未受助变式为准。</p>
      </template>
      <p v-else class="ws-muted">提交作答后可查看作答诊断。</p>
    </div>
  </aside>
</template>
