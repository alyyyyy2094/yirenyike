<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  personalizationApi,
  type StrategyAttributionLongTerm,
  type StrategyAttributionRow,
} from '@/api/personalization'

const props = defineProps<{ courseId: number | null }>()

const data = ref<StrategyAttributionLongTerm | null>(null)
const loading = ref(false)
const error = ref('')
const windowDays = ref(30)

const rows = computed<StrategyAttributionRow[]>(() =>
  (data.value?.by_strategy ?? []).filter(item => item.attempts > 0).slice(0, 8),
)
const hasSample = computed(() => (data.value?.sample_size ?? 0) > 0)

async function load() {
  if (!props.courseId) {
    data.value = null
    return
  }
  loading.value = true
  error.value = ''
  try {
    data.value = await personalizationApi.strategyAttributionLongTerm(
      props.courseId, windowDays.value,
    )
  } catch (exc) {
    data.value = null
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    loading.value = false
  }
}

watch(() => [props.courseId, windowDays.value], load, { immediate: true })

function percent(value: number | null) {
  return value == null ? '样本不足' : `${Math.round(value * 100)}%`
}

function strategyLabel(strategy: string) {
  return {
    explain: '讲解', predict: '先预测', contrast: '对比', recalculate: '复算',
    prerequisite: '补先修', practice: '出题带练', reflect: '反思', verify: '核对',
    clarify: '澄清', finish: '收尾',
  }[strategy] ?? strategy
}
</script>

<template>
  <section class="aly-panel strategy-panel" aria-label="教学策略效果">
    <div class="strategy-head">
      <div>
        <h3>教学策略效果</h3>
        <p>按策略尝试后的同课程作答和复习流水做时间关联；只说明关联，不是因果结论，也不改判分或掌握度。</p>
      </div>
      <label class="strategy-window">
        窗口
        <select v-model.number="windowDays" :disabled="loading">
          <option :value="30">30 天</option>
          <option :value="90">90 天</option>
          <option :value="180">180 天</option>
        </select>
      </label>
    </div>

    <p v-if="error" class="strategy-error" role="alert">{{ error }}</p>
    <p v-else-if="!courseId" class="strategy-muted">先选择课程。</p>
    <p v-else-if="loading" class="strategy-muted">读取中…</p>
    <p v-else-if="!hasSample" class="strategy-muted">
      这个窗口内还没有教学策略尝试；先完成一次带提示或讲解的学习对话再来看。
    </p>

    <template v-else>
      <div class="strategy-summary">
        <span>窗口内策略尝试 <strong>{{ data?.sample_size }}</strong> 次</span>
        <span>复习流水只统计带课程字段的新记录；旧日志不计入。</span>
      </div>
      <div class="strategy-table-wrap">
        <table class="strategy-table">
          <thead>
            <tr>
              <th>策略</th>
              <th>尝试</th>
              <th>后续作答</th>
              <th>后续正确率</th>
              <th>未受助正确率</th>
              <th>后续复习</th>
              <th>保持率</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.strategy">
              <td>{{ strategyLabel(row.strategy) }}</td>
              <td>{{ row.attempts }}</td>
              <td>{{ row.followup_attempts }}</td>
              <td>{{ percent(row.followup_accuracy) }}</td>
              <td>{{ percent(row.independent_followup_rate) }}</td>
              <td>{{ row.retention_reviews }}</td>
              <td>{{ percent(row.retention_rate) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="strategy-note">{{ data?.note }}</p>
    </template>
  </section>
</template>

<style scoped lang="scss">
.strategy-panel { display: flex; flex-direction: column; gap: 10px; }
.strategy-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.strategy-head h3 { margin: 0; font-size: 15px; color: var(--text-primary); }
.strategy-head p { margin: 5px 0 0; max-width: 720px; font-size: 11px; line-height: 1.7; color: var(--text-tertiary); }
.strategy-window { display: inline-flex; align-items: center; gap: 6px; font-size: 11px; color: var(--text-tertiary); }
.strategy-window select { padding: 4px 7px; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); background: var(--bg-content); color: var(--text-primary); font: inherit; }
.strategy-summary { display: flex; justify-content: space-between; gap: 10px; flex-wrap: wrap; font-size: 11px; color: var(--text-tertiary); }
.strategy-summary strong { color: var(--text-primary); }
.strategy-table-wrap { overflow-x: auto; }
.strategy-table { width: 100%; min-width: 620px; border-collapse: collapse; font-size: 11px; }
.strategy-table th, .strategy-table td { padding: 7px 8px; border-bottom: 1px solid var(--bg-divider); text-align: left; white-space: nowrap; }
.strategy-table th { color: var(--text-tertiary); font-weight: 600; }
.strategy-table td { color: var(--text-secondary); }
.strategy-note { margin: 0; font-size: 11px; line-height: 1.7; color: var(--text-tertiary); }
.strategy-muted, .strategy-error { margin: 0; font-size: 11px; color: var(--text-tertiary); }
.strategy-error { color: var(--red); }
@media (max-width: 640px) {
  .strategy-table { min-width: 560px; }
}
</style>
