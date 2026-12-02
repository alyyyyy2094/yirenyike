<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowRight, RefreshCw, X } from 'lucide-vue-next'
import type { PlanRevisionChange, PlanRevisionProposal, StudyPlanRead } from '@/api/studyPlan'

const props = defineProps<{
  open: boolean
  plan: StudyPlanRead | null
  proposal: PlanRevisionProposal | null
  loading?: boolean
  error?: string
  generating?: boolean
}>()
const emit = defineEmits<{
  close: []
  retry: []
  regenerate: []
}>()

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
  return kindOrder.filter(kind => result[kind]?.length).map(kind => ({
    kind,
    label: kindLabels[kind] ?? kind,
    items: result[kind],
  }))
})

const closeBtn = ref<HTMLButtonElement>()
let lastFocused: HTMLElement | null = null

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && props.open) emit('close')
}

watch(() => props.open, async open => {
  if (open) {
    lastFocused = document.activeElement as HTMLElement | null
    await nextTick()
    closeBtn.value?.focus()
  } else {
    await nextTick()
    lastFocused?.focus()
  }
})

onMounted(() => document.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => document.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="adjust-backdrop" @click.self="emit('close')">
        <aside class="adjust-drawer" role="dialog" aria-modal="true" aria-label="调整学习路线">
          <header class="adjust-head">
            <div>
              <p class="adjust-eyebrow mono">学习路线</p>
              <h2>调整路线</h2>
              <p>先看系统建议，再决定是否生成新草案；确认前不会改动当前路线。</p>
            </div>
            <button ref="closeBtn" class="adjust-close" type="button" aria-label="关闭" @click="emit('close')">
              <X :size="20" />
            </button>
          </header>

          <div class="adjust-scroll">
            <p v-if="loading" class="adjust-state">正在读取修订建议…</p>
            <div v-else-if="error" class="adjust-state error" role="alert">
              <p>{{ error }}</p>
              <button class="aly-btn-ghost" type="button" @click="emit('retry')">
                <RefreshCw :size="14" /> 重新读取
              </button>
            </div>
            <p v-else-if="!proposal" class="adjust-state">暂无修订建议。</p>
            <p v-else-if="proposal.status === 'none'" class="adjust-state">
              {{ proposal.message || '当前没有已确认路线，先生成并确认草案。' }}
            </p>
            <template v-else>
              <p class="adjust-summary">{{ proposal.summary }}</p>
              <div class="adjust-groups">
                <section v-for="group in groups" :key="group.kind" class="adjust-group">
                  <header>
                    <span class="group-tag" :class="`kind-${group.kind}`">{{ group.label }}</span>
                    <span class="group-count">{{ group.items.length }} 步</span>
                  </header>
                  <ul>
                    <li v-for="item in group.items.slice(0, 6)" :key="`${group.kind}:${item.section_uid}:${item.method || ''}`">
                      <span class="change-section">{{ item.section_name }}</span>
                      <span v-if="item.method" class="change-method mono">{{ item.method }}</span>
                      <span class="change-reason">{{ item.reason }}</span>
                    </li>
                  </ul>
                  <p v-if="group.items.length > 6" class="group-more">
                    还有 {{ group.items.length - 6 }} 步；生成新草案会按完整建议处理。
                  </p>
                </section>
              </div>
              <div class="adjust-actions">
                <button
                  class="aly-btn"
                  type="button"
                  :disabled="!plan || generating"
                  @click="emit('regenerate')"
                >
                  {{ generating ? '正在生成…' : '按当前证据生成新草案' }}
                  <ArrowRight v-if="!generating" :size="15" />
                </button>
                <span>不会自动确认；生成后仍需你核对再确认。</span>
              </div>
              <p class="adjust-note">{{ proposal.note }}</p>
            </template>
          </div>

          <footer class="adjust-foot">
            <button class="aly-btn-ghost" type="button" @click="emit('close')">先不调整</button>
            <span>只读建议；不改判分、掌握度或任务。</span>
          </footer>
        </aside>
      </div>
  </Teleport>
</template>

<style scoped lang="scss">
.adjust-backdrop {
  position: fixed;
  inset: 0;
  z-index: 80;
  display: flex;
  justify-content: flex-end;
  background: rgba(5, 5, 5, .58);
  backdrop-filter: blur(3px);
}

.adjust-drawer {
  display: flex;
  flex-direction: column;
  width: min(500px, 100%);
  height: 100%;
  overflow: hidden;
  border-left: 1px solid var(--border-strong);
  background: var(--bg-secondary);
  box-shadow: -22px 0 60px rgba(0, 0, 0, .38);
}

.adjust-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 24px 24px 16px;
  border-bottom: 1px solid var(--bg-divider);
}

.adjust-eyebrow {
  margin: 0 0 4px;
  font-size: 10px;
  letter-spacing: .08em;
  color: var(--color-primary);
}

.adjust-head h2 {
  margin: 0;
  font-size: 22px;
  font-weight: 800;
  color: var(--text-primary);
}

.adjust-head p:not(.adjust-eyebrow) {
  margin: 6px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.adjust-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  border: 1px solid var(--bg-divider);
  border-radius: 50%;
  background: var(--bg-content);
  color: var(--text-secondary);
}

.adjust-close:hover {
  color: var(--color-primary);
  border-color: var(--accent-border);
}

.adjust-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 18px 24px 24px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.adjust-state {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-tertiary);
}

.adjust-state.error {
  color: var(--red);
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.adjust-state p {
  margin: 0;
}

.adjust-summary {
  margin: 0;
  font-size: 13px;
  line-height: 1.8;
  color: var(--text-secondary);
}

.adjust-groups {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.adjust-group {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.adjust-group header {
  display: flex;
  align-items: center;
  gap: 7px;
}

.group-tag {
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--bg-divider);
  font-size: 9px;
  color: var(--text-tertiary);
}

.group-tag.kind-remove_verified { color: var(--green); border-color: rgba(69, 208, 158, .35); }
.group-tag.kind-keep_weak { color: var(--orange); border-color: rgba(216, 102, 77, .35); }
.group-tag.kind-add_weak { color: var(--color-primary); border-color: var(--accent-border); }
.group-tag.kind-stale { color: var(--red); border-color: rgba(255, 65, 85, .35); }

.group-count {
  font-size: 10px;
  color: var(--text-tertiary);
}

.adjust-group ul {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
  max-height: 260px;
  overflow: auto;
}

.adjust-group li {
  display: flex;
  align-items: baseline;
  gap: 7px;
  flex-wrap: wrap;
  padding: 8px 10px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-container);
  font-size: 11px;
  line-height: 1.55;
}

.change-section {
  color: var(--text-secondary);
  font-weight: 600;
}

.change-method {
  font-size: 9px;
  color: var(--text-tertiary);
}

.change-reason {
  color: var(--text-tertiary);
}

.group-more {
  margin: 0;
  font-size: 10px;
  line-height: 1.5;
  color: var(--text-tertiary);
}

.adjust-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 4px;
}

.adjust-actions span {
  font-size: 10px;
  line-height: 1.5;
  color: var(--text-tertiary);
}

.adjust-note {
  margin: 0;
  font-size: 10px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.adjust-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 14px 24px;
  border-top: 1px solid var(--bg-divider);
  background: var(--bg-container);
}

.adjust-foot span {
  font-size: 10px;
  color: var(--text-tertiary);
  text-align: right;
}

.adjust-enter-active,
.adjust-leave-active {
  transition: opacity .2s ease;
}

.adjust-enter-active .adjust-drawer,
.adjust-leave-active .adjust-drawer {
  transition: transform .24s ease;
}

.adjust-enter-from,
.adjust-leave-to {
  opacity: 0;
}

.adjust-enter-from .adjust-drawer,
.adjust-leave-to .adjust-drawer {
  transform: translateX(24px);
}

@media (max-width: 620px) {
  .adjust-head {
    padding: 18px 16px 14px;
  }

  .adjust-scroll {
    padding: 14px 16px 18px;
  }

  .adjust-foot {
    padding: 12px 16px;
  }

  .adjust-head h2 {
    font-size: 19px;
  }

  .adjust-foot {
    align-items: flex-start;
    flex-direction: column;
  }

  .adjust-foot span {
    text-align: left;
  }
}
</style>
