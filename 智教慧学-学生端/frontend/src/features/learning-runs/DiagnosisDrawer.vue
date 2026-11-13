<script setup lang="ts">
import { computed } from 'vue'
import { X } from 'lucide-vue-next'
import LearningMarkdown from './LearningMarkdown.vue'
import LearningDiagnosisTeaching from './LearningDiagnosisTeaching.vue'
import { useLearningWorkspaceContext } from './workspaceContext'

const ws = useLearningWorkspaceContext()
const {
  currentRun, diagnosisAttemptId, sectionDiagnosis, sectionDiagnosisLoading,
  sectionDiagnosisError, sectionTutorTurns, sectionTutorQuestion, sectionTutorLoading,
  sectionTutorHistoryLoading, sectionTutorRemaining, sectionTutorError, tutoringActionLabels,
  prerequisiteLabels, sourceKindLabel, tutorSection, askSectionErrors, restartSectionTutoring,
  askSectionInChat, diagnosesFor, diagnosisLabels, disabled, tasks, closeDiagnosisDrawer,
  openCurrentSectionDiagnosis,
  openDiagnosis, latestDiagnosableAttempt, error,
} = ws
const latestDiagnosis = computed(() => {
  const records = diagnosesFor(diagnosisAttemptId.value)
  return records[records.length - 1]
})
const canRetry = computed(() => ['failed', 'stale'].includes(latestDiagnosis.value?.status ?? '')
  && (currentRun.value?.agent_budget?.roles.diagnosis ?? 1) > 0
  && ['active', 'blocked', 'completed'].includes(currentRun.value?.status ?? ''))
</script>

<template>
  <aside class="ws-drawer" role="dialog" aria-modal="true" aria-label="作答与本节诊断">
    <header class="ws-drawer-head">
      <div>
        <p class="ws-eyebrow">诊断抽屉</p>
        <h2>{{ diagnosisAttemptId ? '作答诊断' : (sectionDiagnosis?.section_name ? `${sectionDiagnosis.section_name} · 证据诊断` : '证据诊断') }}</h2>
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

      <template v-else>
        <p v-if="sectionDiagnosisLoading" class="ws-muted" role="status">正在读取本节证据诊断…</p>
        <p v-if="sectionDiagnosisError" class="ws-note ws-danger" role="alert">{{ sectionDiagnosisError }}</p>
        <template v-if="sectionDiagnosis">
          <template v-if="sectionDiagnosis.status !== 'resolved'">
            <p class="ws-muted">这项任务暂时无法匹配到课程小节。</p>
            <button v-if="latestDiagnosableAttempt" @click="openDiagnosis(latestDiagnosableAttempt)">查看本题诊断</button>
          </template>
          <template v-else>
            <p>{{ sectionDiagnosis.message }}</p>
            <template v-if="sectionDiagnosis.tutoring">
              <p><strong>摘要：</strong>{{ sectionDiagnosis.tutoring.summary }}</p>
              <p><strong>建议：</strong>{{ tutoringActionLabels[sectionDiagnosis.tutoring.next_action] }}</p>
              <p v-if="sectionDiagnosis.tutoring.method"><strong>方法：</strong>{{ sectionDiagnosis.tutoring.method }}</p>
              <p v-if="sectionDiagnosis.tutoring.rule_explanation"><strong>规则说明：</strong>{{ sectionDiagnosis.tutoring.rule_explanation }}</p>
              <div v-if="sectionDiagnosis.tutoring.textbook_excerpt">
                <p><strong>教材摘录：</strong></p>
                <LearningMarkdown :content="sectionDiagnosis.tutoring.textbook_excerpt" />
              </div>
            </template>
            <div v-if="sectionDiagnosis.recent_errors.length">
              <h3>最近错题</h3>
              <div v-for="error in sectionDiagnosis.recent_errors" :key="error.attempt_id" class="diagnosis-row">
                <p>{{ error.question_description }}</p>
                <p class="ws-muted">你的答案 {{ error.student_answer }} · 正确答案 {{ error.correct_answer }}<template v-if="error.assisted"> · 使用过帮助</template></p>
                <p v-if="error.explanation">规则说明：{{ error.explanation }}</p>
              </div>
            </div>
            <p v-else class="ws-muted">还没有本人错题记录。</p>
            <div v-if="sectionDiagnosis.stuck_points.length">
              <h3>本人卡点</h3>
              <div v-for="point in sectionDiagnosis.stuck_points" :key="point.id" class="diagnosis-row"><p>{{ point.description }}</p></div>
            </div>
            <div v-if="sectionDiagnosis.mistake_patterns.length">
              <h3>错题共性</h3>
              <div v-for="pattern in sectionDiagnosis.mistake_patterns" :key="pattern.id" class="diagnosis-row">
                <p>{{ pattern.description }}</p><p v-if="pattern.suggestion" class="ws-muted">{{ pattern.suggestion }}</p>
              </div>
            </div>
            <div v-if="sectionDiagnosis.prerequisites.length">
              <h3>前置能力</h3>
              <ul>
                <li v-for="prerequisite in sectionDiagnosis.prerequisites" :key="prerequisite.node_uid || prerequisite.node_name">
                  {{ prerequisite.node_name }} · {{ prerequisiteLabels[prerequisite.status] }} · 掌握 {{ prerequisite.mastery_degree }} / 5<template v-if="prerequisite.relation">；{{ prerequisite.relation }}</template>
                </li>
              </ul>
            </div>
            <div v-if="sectionDiagnosis.tutoring && sectionDiagnosis.tutoring.sources.length">
              <h3>来源</h3>
              <ul><li v-for="source in sectionDiagnosis.tutoring.sources" :key="source.kind + source.id"><strong>{{ source.title }}</strong>（{{ sourceKindLabel(source.kind) }}）：{{ source.excerpt }}</li></ul>
            </div>
            <div class="section-ask">
              <h3>AI 辅导本节（多轮）</h3>
              <p class="ws-muted">只带本节当前可见教材/规则、本人最近错题与前置能力；独立额度，不改变任务、掌握度或独立验证。</p>
              <p v-if="sectionTutorHistoryLoading" class="ws-muted" role="status">正在读取上次辅导…</p>
              <div v-if="sectionTutorTurns.length" class="tutoring-thread" aria-live="polite">
                <article v-for="turn in sectionTutorTurns" :key="turn.id" class="diagnosis-row">
                  <p class="ws-muted">你：{{ turn.question }}</p>
                  <LearningMarkdown v-if="turn.answer" :content="turn.answer" />
                  <p v-if="turn.focus"><strong>本轮重点：</strong>{{ turn.focus }}</p>
                  <p v-if="turn.check_question"><strong>自检：</strong>{{ turn.check_question }}</p>
                  <p v-if="turn.error_analysis"><strong>错题分析（待核对）：</strong>{{ turn.error_analysis }}</p>
                  <ul v-if="turn.error_refs.length" class="ws-muted">
                    <li v-for="ref in turn.error_refs" :key="ref.attempt_id">错题 {{ ref.index }}：{{ ref.question }}（你选 {{ ref.student_answer }}，正确 {{ ref.correct_answer }}）</li>
                  </ul>
                  <p v-if="turn.uncertainty" class="ws-muted">仍不确定：{{ turn.uncertainty }}</p>
                  <p v-if="turn.followup" class="ws-muted">可继续核对：{{ turn.followup }}</p>
                  <ul v-if="turn.citations.length">
                    <li v-for="source in turn.citations" :key="source.source_id"><strong>{{ source.title }}</strong>（{{ sourceKindLabel(source.kind) }}）：{{ source.excerpt }}</li>
                  </ul>
                </article>
              </div>
              <p v-else-if="!sectionTutorHistoryLoading" class="ws-muted">还没有本节辅导记录，可以从一个问题开始。</p>
              <textarea v-model="sectionTutorQuestion" maxlength="1000" rows="3" placeholder="例如：为什么有向完全图有 n(n-1) 条弧？" :disabled="sectionTutorLoading" />
              <div class="ws-actions">
                <button class="ws-btn primary" :disabled="sectionTutorLoading || !sectionTutorQuestion.trim()" @click="tutorSection()">{{ sectionTutorLoading ? '正在辅导…' : (sectionTutorTurns.length ? '继续追问' : '开始辅导') }}</button>
                <button :disabled="sectionTutorLoading" @click="askSectionErrors">分析本节错题</button>
                <button v-if="sectionTutorTurns.length" :disabled="sectionTutorLoading" @click="restartSectionTutoring">重新开始</button>
                <button @click="askSectionInChat">去 AI 助学开放提问</button>
                <span v-if="sectionTutorRemaining !== null" class="ws-muted">今日还可问 {{ sectionTutorRemaining }} 次</span>
              </div>
              <p v-if="sectionTutorError" class="ws-note ws-danger" role="alert">{{ sectionTutorError }}</p>
            </div>
            <p class="ws-muted">完整辅导不绑定本次任务，不改变掌握度、复习项或独立验证；模型回答与错题分析仍需核对教材。</p>
            <p class="ws-muted">诊断只读，不改变掌握度或任务；独立验证仍以 2 道未受助变式为准。</p>
          </template>
        </template>
        <p v-if="!sectionDiagnosis && !sectionDiagnosisLoading && !sectionDiagnosisError" class="ws-muted">
          提交作答后可查看作答诊断，或读取当前小节的证据诊断。
        </p>
        <div v-if="!sectionDiagnosis && !sectionDiagnosisLoading && currentRun?.section_uid" class="ws-actions">
          <button class="ws-btn primary" :disabled="disabled" @click="openCurrentSectionDiagnosis">
            {{ sectionDiagnosisError ? '重试诊断本节' : '诊断本节' }}
          </button>
        </div>
      </template>
    </div>
  </aside>
</template>
