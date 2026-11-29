<script setup lang="ts">
import { computed } from 'vue'
import type { PlanRevisionChange, PlanRevisionProposal } from '@/api/studyPlan'

const props = defineProps<{
  proposal: PlanRevisionProposal | null
  loading?: boolean
  error?: string
  canRegenerate?: boolean
}>()
const emit = defineEmits<{ retry: []; regenerate: [] }>()

const kindLabels: Record<string, string> = {
  remove_verified: '可移除',
  keep_weak: '保留薄弱',
  add_weak: '建议新增',
  stale: '需核对',
  keep: '保留',
}
const kindOrder = ['remove_verified', 'keep_weak', 'add_weak', 'stale', 'keep']
const groups = computed(() => {
  const result: Record<string, PlanRevisionChange[]> = {}
  for (const change of props.proposal?.changes ?? []) {
    ;(result[change.kind] ||= []).push(change)
  }
  return kindOrder.filter(kind => result[kind]?.length).map(kind => ({ kind, items: result[kind] }))
})
</script>

<template>
  <section class="aly-panel revision-panel" aria-label="路线修订建议">
    <header class="panel-head">
      <div>
        <p class="eyebrow mono">P7 · A702</p>
        <h3>路线修订建议</h3>
        <p class="sub">只提议，不建任务、不改计划；生成新草案后仍需你确认。</p>
      </div>
      <button class="aly-btn-ghost" :disabled="loading" @click="emit('retry')">
        {{ loading ? '读取中…' : '刷新建议' }}
      </button>
    </header>

    <p v-if="error" class="error">{{ error }}</p>
    <div v-else-if="!proposal" class="muted">暂无修订建议。</div>
    <div v-else-if="proposal.status === 'none'" class="muted">
      {{ proposal.message || '当前没有已确认路线，先生成并确认草案。' }}
    </div>
    <template v-else>
      <p class="summary">{{ proposal.summary }}</p>
      <div class="groups">
        <div v-for="group in groups" :key="group.kind" class="group">
          <h4><span class="tag" :data-kind="group.kind">{{ kindLabels[group.kind] }}</span>{{ group.items.length }} 步</h4>
          <ul>
            <li v-for="item in group.items" :key="group.kind + item.section_uid + (item.method || '')">
              <span class="section">{{ item.section_name }}</span>
              <span v-if="item.method" class="method mono">{{ item.method }}</span>
              <span class="reason">{{ item.reason }}</span>
              <RouterLink v-if="item.diagnostic_skill" :to="{ path: '/student/plan',
                query: { skill_id: item.diagnostic_skill, course_id: proposal.course_id } }">先做短核验</RouterLink>
            </li>
          </ul>
        </div>
      </div>
      <div class="actions">
        <button class="aly-btn" :disabled="!canRegenerate || loading" @click="emit('regenerate')">
          按当前证据生成新草案
        </button>
        <span class="hint">不会自动确认；新草案生成后仍需核对再确认。</span>
      </div>
      <p class="note">{{ proposal.note }}</p>
    </template>
  </section>
</template>

<style scoped lang="scss">
.revision-panel { display: flex; flex-direction: column; gap: 12px; }
.panel-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.eyebrow { margin: 0 0 3px; font-size: 10px; color: var(--text-tertiary); letter-spacing: .05em; }
h3 { margin: 0; font-size: 15px; color: var(--text-primary); }
.sub { margin: 4px 0 0; font-size: 11px; line-height: 1.6; color: var(--text-tertiary); }
.summary { margin: 0; font-size: 12px; line-height: 1.7; color: var(--text-secondary); }
.groups { display: flex; flex-direction: column; gap: 10px; }
.group h4 { display: flex; align-items: center; gap: 6px; margin: 0 0 5px; font-size: 11px; color: var(--text-secondary); }
.tag { padding: 1px 6px; border-radius: 999px; border: 1px solid var(--bg-divider); font-size: 9px; }
.tag[data-kind="remove_verified"] { color: var(--color-success, #2f9e6f); }
.tag[data-kind="keep_weak"] { color: var(--color-warn, #d08a2e); }
.tag[data-kind="add_weak"] { color: var(--color-primary); }
.tag[data-kind="stale"] { color: var(--color-danger, #d05050); }
.group ul { display: flex; flex-direction: column; gap: 4px; margin: 0; padding: 0; list-style: none; max-height: 180px; overflow: auto; }
.group li { display: flex; gap: 6px; align-items: baseline; font-size: 11px; line-height: 1.5; }
.section { color: var(--text-secondary); }
.method { font-size: 9px; color: var(--text-tertiary); }
.reason { color: var(--text-tertiary); }
.actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.hint { font-size: 10px; color: var(--text-tertiary); }
.note { margin: 0; font-size: 10px; line-height: 1.6; color: var(--text-tertiary); }
.muted { color: var(--text-tertiary); font-size: 11px; }
.error { padding: 8px 10px; border: 1px solid var(--color-danger, #d05050); border-radius: var(--radius-sm); color: var(--color-danger, #d05050); font-size: 11px; }
</style>
