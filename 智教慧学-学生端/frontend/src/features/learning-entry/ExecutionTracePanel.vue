<script setup lang="ts">
import { ref } from 'vue'
import type { ExecutionTrace } from '@/types/api-generated'
import { useRuntimeTransport } from './runtimeTransport'

const props = defineProps<{ turnId: string }>()
const { api } = useRuntimeTransport()
const trace = ref<ExecutionTrace>()
const loading = ref(false)
const failed = ref(false)

async function load() {
  if (loading.value) return
  loading.value = true
  failed.value = false
  try {
    trace.value = await api.trace(props.turnId)
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

function toggle(event: Event) {
  if ((event.target as HTMLDetailsElement).open) void load()
}

const names: Record<string, string> = {
  agentarts: 'AgentArts', ecs: 'ECS', turn_started: '开始执行', capability_selected: '选择教学能力',
  tool_finished: '工具返回', artifact_validated: '校验结果', turn_finished: '回合结束',
  prerequisite_gap: '先修缺口', prerequisite_probe_observed: '前置检查结果',
  turn_failed: '执行失败', turn_cancelled: '执行已停止', wait_created: '等待学生回复',
  formal_effect_applied: '学习记录已更新', '/route-capability': '意图路由', '/v2/plan': '学习规划',
  '/replan-local': '调整计划', '/choose-learning-tool': '选择工具', '/workspace/step': '工作台决策',
  '/teaching/step': '教学协调', '/tutor': '学习辅导', '/diagnose': '答题诊断',
  '/understand-goal': '理解目标', '/ask-section': '章节答疑', '/tutor-section': '章节辅导',
  '/extract-drawing-intent': '理解绘图要求', deterministic: '规则判断', cache: '缓存命中',
  llm: '模型判断', model: '模型判断', returned: '已返回', failed: '失败', rejected: '未采纳',
  validated: '已通过', demo: '算例演示', tutor: '答疑辅导', task: '学习任务', practice: '练习',
  simulate_example: '算例模拟（simulate_example）',
  waiting: '等待回复', accepted: '已受理', running: '执行中', finished: '已完成', cancelled: '已停止',
}
function label(value?: string | null) {
  return value ? names[value] ?? value : '未记录'
}
</script>

<template>
  <details class="execution" @toggle="toggle">
    <summary>执行链路</summary>
    <div class="report" aria-live="polite">
      <div class="heading">
        <span v-if="loading">正在读取本轮记录…</span>
        <span v-else-if="failed">读取失败，请重试</span>
        <span v-else-if="trace">受理位置 {{ label(trace.accepted_site) }} · {{ label(trace.status) }}</span>
        <button type="button" :disabled="loading" @click="load">刷新</button>
      </div>
      <template v-if="trace && !failed">
        <div>回合号 <code>{{ trace.turn_id }}</code></div>
        <p v-if="!trace.steps.length">本轮暂无执行位置记录。</p>
        <ol v-else>
          <li v-for="(step, i) in trace.steps" :key="i">
            <div v-if="step.execution_id && step.execution_id !== trace.steps[i-1]?.execution_id">
              执行号 <code>{{ step.execution_id }}</code>
            </div>
            <div class="step">
              <time :datetime="step.at">{{ new Date(step.at).toLocaleTimeString('zh-CN', { hour12: false }) }}</time>
              <strong>{{ label(step.site) }}</strong>
              <span :title="step.operation">{{ label(step.operation) }}</span>
              <span v-if="step.detail">{{ label(step.detail) }}</span>
              <span v-if="step.status !== 'recorded'">{{ label(step.status) }}</span>
              <span v-if="step.duration_ms != null">{{ step.duration_ms }} ms</span>
            </div>
          </li>
        </ol>
      </template>
    </div>
  </details>
</template>

<style scoped>
.execution { margin-top: 8px; font-size: 13px; line-height: 1.65; overflow-wrap: anywhere; }
summary { cursor: pointer; width: fit-content; }
.report { margin-top: 6px; padding: 10px 14px; border-radius: 10px; background: color-mix(in srgb, currentColor 5%, transparent); }
.heading, .step { display: flex; align-items: baseline; flex-wrap: wrap; gap: 2px 10px; }
.heading { justify-content: space-between; font-weight: 600; }
button { background: none; color: inherit; border: none; font: inherit; cursor: pointer; }
button:hover { text-decoration: underline; }
ol { list-style: none; margin: 0; padding: 0; }
.step { padding: 4px 0; }
time, code { font-size: 12px; font-variant-numeric: tabular-nums; opacity: .85; user-select: text; }
</style>
