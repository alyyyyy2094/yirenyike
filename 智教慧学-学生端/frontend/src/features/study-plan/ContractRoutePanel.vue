<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  studyPlanApi, type GoalContractView, type GoalRoute,
} from '@/api/studyPlan'

const props = defineProps<{ courseId: number | null }>()

const contract = ref<GoalContractView | null>(null)
const proposal = ref<GoalRoute | null>(null)
const loading = ref(false)
const proposing = ref(false)
const error = ref('')
const notice = ref('')

const anchors = computed(() => (contract.value?.anchors ?? []).slice(0, 12))
const steps = computed(() => (proposal.value?.steps ?? []).slice(0, 12))

async function load() {
  proposal.value = null
  notice.value = ''
  if (!props.courseId) {
    contract.value = null
    return
  }
  loading.value = true
  error.value = ''
  try {
    contract.value = await studyPlanApi.currentContract(props.courseId)
  } catch (exc) {
    contract.value = null
    const message = exc instanceof Error ? exc.message : String(exc)
    error.value = message.includes('404') || message.includes('还没有') ? '' : message
    notice.value = error.value ? '' : '当前课程还没有已确认的目标合同；先在学习目标入口确认目标后，这里会显示锚点和路线。'
  } finally {
    loading.value = false
  }
}

async function propose() {
  if (!contract.value) return
  proposing.value = true
  error.value = ''
  try {
    proposal.value = await studyPlanApi.routeProposal(contract.value.goal_id, contract.value.version)
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    proposing.value = false
  }
}

watch(() => props.courseId, load, { immediate: true })

function levelLabel(level: string) {
  return { section: '小节', method: '方法', micro_topic: '微知识点', misconception: '误区' }[level] ?? level
}

function statusLabel(status: string) {
  return { planned: '待推进', blocked: '受阻', reading_only: '只读' }[status] ?? status
}
</script>

<template>
  <section class="aly-panel contract-panel" aria-label="目标合同与路线草案">
    <div class="contract-head">
      <div>
        <h3>目标合同与路线草案</h3>
        <p>合同保留目标原话、成功证据和可执行锚点；草案按弱点排序，只读生成，不创建任务。</p>
      </div>
      <div class="contract-actions">
        <button class="aly-btn-ghost" type="button" :disabled="loading || !courseId" @click="load">
          {{ loading ? '读取中…' : '刷新合同' }}
        </button>
        <button class="aly-btn" type="button" :disabled="!contract || proposing" @click="propose">
          {{ proposing ? '生成中…' : '按弱点生成草案' }}
        </button>
      </div>
    </div>

    <p v-if="error" class="contract-error" role="alert">{{ error }}</p>
    <p v-else-if="notice" class="contract-muted">{{ notice }}</p>
    <p v-else-if="loading && !contract" class="contract-muted">正在读取目标合同…</p>

    <template v-else-if="contract">
      <div class="contract-outcome">
        <strong>{{ contract.outcome }}</strong>
        <span class="contract-meta">版本 {{ contract.version }} · {{ contract.status }}</span>
      </div>
      <div v-if="contract.contract.success_evidence.length" class="contract-group">
        <h4>成功证据</h4>
        <ul class="contract-list">
          <li v-for="item in contract.contract.success_evidence" :key="item">{{ item }}</li>
        </ul>
      </div>
      <div v-if="contract.contract.constraints.length" class="contract-group">
        <h4>条件与偏好</h4>
        <div class="contract-chips">
          <span v-for="item in contract.contract.constraints" :key="item">{{ item }}</span>
        </div>
      </div>

      <div class="contract-group">
        <h4>可执行锚点</h4>
        <article v-for="anchor in anchors" :key="anchor.anchor_id" class="contract-item">
          <div class="contract-item-head">
            <span class="contract-badge">{{ levelLabel(anchor.level) }}</span>
            <strong>{{ anchor.label }}</strong>
            <span class="contract-meta">{{ anchor.can_verify ? '可验证' : '只阅读' }}</span>
          </div>
          <p v-if="anchor.section_name">{{ anchor.section_name }}<template v-if="anchor.method"> · {{ anchor.method }}</template></p>
          <div v-if="anchor.verification_rule" class="contract-refs">
            <span>{{ anchor.verification_rule }}</span>
          </div>
        </article>
      </div>

      <div v-if="proposal" class="contract-group">
        <h4>弱点驱动草案</h4>
        <p class="contract-muted">{{ proposal.notes }}</p>
        <article v-for="step in steps" :key="step.step_id" class="contract-item">
          <div class="contract-item-head">
            <span class="contract-badge">{{ step.capability }}</span>
            <strong>{{ step.action }}</strong>
            <span class="contract-meta">{{ statusLabel(step.status) }} · {{ step.estimated_minutes }} 分钟</span>
          </div>
          <p v-if="step.note">{{ step.note }}</p>
        </article>
        <p v-if="proposal.blocked.length" class="contract-error">
          受阻步骤：{{ proposal.blocked.join('；') }}
        </p>
      </div>

      <p class="contract-note">
        合同路线在首次创建任务时自动写入学习路线草案；已有路线时不覆盖，可在学习路线页确认或调整。
      </p>
    </template>
  </section>
</template>

<style scoped lang="scss">
.contract-panel { display: flex; flex-direction: column; gap: 14px; }
.contract-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.contract-head h3 { margin: 0 0 4px; font-size: 14px; color: var(--text-primary); }
.contract-head p { margin: 0; font-size: 11px; line-height: 1.7; color: var(--text-tertiary); max-width: 720px; }
.contract-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.contract-outcome { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; padding: 9px 11px; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); background: var(--bg-secondary); }
.contract-outcome strong { font-size: 13px; color: var(--text-primary); }
.contract-meta { font-size: 10px; color: var(--text-tertiary); }
.contract-group { display: flex; flex-direction: column; gap: 8px; }
.contract-group h4 { margin: 0; font-size: 12px; color: var(--text-primary); }
.contract-item { padding: 9px 11px; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); background: var(--bg-secondary); }
.contract-item-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12px; }
.contract-item-head strong { color: var(--text-primary); font-weight: 600; }
.contract-item p { margin: 5px 0 0; font-size: 11px; line-height: 1.6; color: var(--text-secondary); }
.contract-badge { padding: 2px 7px; border-radius: 999px; font-size: 10px; background: var(--bg-content); color: var(--text-secondary); }
.contract-refs { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 5px; }
.contract-refs span { padding: 2px 6px; border-radius: 4px; background: var(--bg-content); font-size: 10px; color: var(--text-tertiary); }
.contract-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.contract-chips span { padding: 4px 8px; border-radius: 999px; background: var(--bg-secondary); font-size: 11px; color: var(--text-secondary); }
.contract-list { margin: 0; padding-inline-start: 18px; font-size: 11px; line-height: 1.7; color: var(--text-secondary); }
.contract-note, .contract-muted { margin: 0; font-size: 11px; line-height: 1.6; color: var(--text-tertiary); }
.contract-error { margin: 0; font-size: 11px; color: var(--red); }
</style>
