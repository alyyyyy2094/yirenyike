<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { LearningDiagnosis } from '@/api/learningRuns'

const props = defineProps<{ record: LearningDiagnosis; disabled: boolean }>()
const emit = defineEmits<{ check: [answers: Record<string,string>]; update: [] }>()
const answers = ref<Record<string,string>>({})
watch(() => props.record.id, () => { answers.value = {} })
const result = computed(() => props.record.result)
const ready = computed(() => (result.value?.skill_checks ?? []).every(c => !!answers.value[c.id]))
</script>

<template>
  <section v-if="result?.teaching" class="teaching-diagnosis" aria-label="前置能力与卡点核验">
    <h4>本题已经核对的事实</h4><p>{{ result.teaching.observation }}</p>
    <details><summary>本人背景与证据边界</summary><p v-for="line in result.teaching.background" :key="line">{{ line }}</p></details>
    <h4>相关前置能力</h4>
    <p v-for="skill in result.teaching.skills" :key="skill.skill_id"><strong>{{ skill.title }}</strong>：{{ skill.prerequisite }}</p>
    <h4 v-if="result.skill_gaps?.length">{{ result.assessment && !result.analysis_after_checks ? '核验前的可能卡点' : '可能卡在哪里（待核验）' }}</h4>
    <article v-for="gap in result.skill_gaps" :key="gap.skill_id">
      <p><strong>{{ result.teaching.skills.find(s => s.skill_id === gap.skill_id)?.title }}</strong>：{{ gap.statement }}</p>
      <p class="muted">依据：{{ gap.supporting_evidence_ids.map(id => '证据' + ((result?.observations?.findIndex(e => e.evidence_id === id) ?? -1) + 1)).join('、') }}。仍不确定：{{ gap.uncertainty }}</p>
    </article>
    <template v-if="result.assessment">
      <h4>核验后怎样继续</h4><p>{{ result.assessment.summary }}</p>
      <p v-for="item in result.assessment.skills" :key="item.skill_id"><strong>{{ result.teaching.skills.find(s => s.skill_id === item.skill_id)?.title }}：</strong>{{ item.feedback }}<br />本次选择：{{ result.skill_checks?.find(c => c.skill_id === item.skill_id)?.options.find(o => o.value === item.answer)?.text ?? item.answer }}</p>
      <p><strong>针对性辅导：</strong>{{ result.assessment.suggestion }}</p>
      <button v-if="!result.analysis_after_checks" :disabled="disabled" @click="emit('update')">根据核验结果更新分析</button>
      <p v-else class="muted">本次分析已参考这组核验结果。</p>
    </template>
    <template v-else-if="result.skill_checks?.length">
      <h4>用小问题区分原因</h4><p class="muted">这组核验不计分、不计独立通过，也不调用模型。回答保存后可更新分析。</p>
      <fieldset v-for="check in result.skill_checks" :key="check.id" :disabled="disabled">
        <legend>{{ check.question }}</legend>
        <label v-for="option in check.options" :key="option.value"><input v-model="answers[check.id]" type="radio" :name="record.id + check.id" :value="option.value" />{{ option.text }}</label>
      </fieldset>
      <button :disabled="disabled || !ready" @click="emit('check', { ...answers })">提交核验，查看下一步</button>
    </template>
  </section>
</template>

<style scoped>
.teaching-diagnosis { border-left: 3px solid var(--color-primary); padding-left: 16px; margin: 16px 0; }
h4 { margin: 16px 0 8px; font-size: 14px; } p { line-height: 1.85; font-size: 13px; }
.muted, details { color: var(--text-tertiary); font-size: 12px; }
fieldset { margin: 14px 0; padding: 14px; border: 1px solid var(--bg-divider); border-radius: 8px; }
legend { font-size: 13px; line-height: 1.8; } label { display: flex; align-items: start; gap: 8px; padding: 6px 0; font-size: 13px; }
button { font: inherit; font-size: 12px; padding: 9px 14px; border: 1px solid var(--bg-divider); border-radius: 7px; background: var(--bg-secondary); color: var(--text-primary); cursor: pointer; }
button:disabled { opacity: .5; cursor: default; }
</style>
