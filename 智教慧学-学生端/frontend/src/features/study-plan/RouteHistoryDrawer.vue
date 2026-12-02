<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { X } from 'lucide-vue-next'
import type { StudyPlanHistoryItem } from '@/api/studyPlan'
import { formatDate, planStatusLabels, weeklyMinutesLabel } from './model'

const props = defineProps<{
  open: boolean
  items: StudyPlanHistoryItem[]
}>()
const emit = defineEmits<{ close: [] }>()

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
    <div v-if="open" class="history-backdrop" @click.self="emit('close')">
        <aside class="history-drawer" role="dialog" aria-modal="true" aria-label="路线版本历史">
          <header class="history-head">
            <div>
              <p class="history-eyebrow mono">学习路线</p>
              <h2>版本历史</h2>
              <p>保留每次草案和已确认路线；只读，不影响当前任务。</p>
            </div>
            <button ref="closeBtn" class="history-close" type="button" aria-label="关闭" @click="emit('close')">
              <X :size="20" />
            </button>
          </header>

          <div class="history-scroll">
            <p v-if="!items.length" class="history-empty">还没有路线版本。</p>
            <article v-for="item in items" :key="item.plan_id" class="history-item">
              <div class="history-item-head">
                <span class="history-version mono">
                  {{ item.plan_version ? `版本 ${item.plan_version}` : '草案' }}
                </span>
                <span class="history-status" :class="`status-${item.status}`">
                  {{ planStatusLabels[item.status] }}
                </span>
                <span class="history-date mono">{{ formatDate(item.confirmed_at || item.created_at) }}</span>
              </div>
              <p class="history-meta">
                {{ item.completed_count }}/{{ item.step_count }} 步已完成
                · {{ weeklyMinutesLabel(item.weekly_minutes) }}
                <template v-if="item.goal_text"> · 目标：{{ item.goal_text }}</template>
              </p>
              <p class="history-diff">{{ item.diff.summary }}</p>
              <div v-if="item.diff.added.length || item.diff.removed.length" class="diff-chips">
                <span v-for="name in item.diff.added.slice(0, 3)" :key="`add-${name}`" class="diff-chip diff-add">
                  + {{ name }}
                </span>
                <span v-for="name in item.diff.removed.slice(0, 3)" :key="`remove-${name}`" class="diff-chip diff-remove">
                  − {{ name }}
                </span>
              </div>
            </article>
          </div>
        </aside>
      </div>
  </Teleport>
</template>

<style scoped lang="scss">
.history-backdrop {
  position: fixed;
  inset: 0;
  z-index: 80;
  display: flex;
  justify-content: flex-end;
  background: rgba(5, 5, 5, .58);
  backdrop-filter: blur(3px);
}

.history-drawer {
  display: flex;
  flex-direction: column;
  width: min(520px, 100%);
  height: 100%;
  overflow: hidden;
  border-left: 1px solid var(--border-strong);
  background: var(--bg-secondary);
  box-shadow: -22px 0 60px rgba(0, 0, 0, .38);
}

.history-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 24px 24px 16px;
  border-bottom: 1px solid var(--bg-divider);
}

.history-eyebrow {
  margin: 0 0 4px;
  font-size: 10px;
  letter-spacing: .08em;
  color: var(--color-primary);
}

.history-head h2 {
  margin: 0;
  font-size: 22px;
  font-weight: 800;
  color: var(--text-primary);
}

.history-head p:not(.history-eyebrow) {
  margin: 6px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.history-close {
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

.history-close:hover {
  color: var(--color-primary);
  border-color: var(--accent-border);
}

.history-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 18px 24px 24px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.history-empty {
  margin: 0;
  font-size: 12px;
  color: var(--text-tertiary);
}

.history-item {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 11px 12px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-container);
}

.history-item-head {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
}

.history-version {
  font-size: 11px;
  font-weight: 700;
  color: var(--text-primary);
}

.history-status {
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--text-tertiary);
  font-size: 9px;
}

.history-status.status-active { color: var(--green); }
.history-status.status-draft { color: var(--color-primary); }
.history-status.status-ended,
.history-status.status-superseded,
.history-status.status-archived { color: var(--text-tertiary); }

.history-date {
  margin-left: auto;
  font-size: 9px;
  color: var(--text-tertiary);
}

.history-meta {
  margin: 0;
  font-size: 10px;
  line-height: 1.55;
  color: var(--text-tertiary);
}

.history-diff {
  margin: 0;
  font-size: 11px;
  line-height: 1.55;
  color: var(--text-secondary);
}

.diff-chips {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}

.diff-chip {
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 9px;
}

.diff-add {
  color: var(--green);
  background: rgba(69, 208, 158, .1);
}

.diff-remove {
  color: var(--orange);
  background: rgba(216, 102, 77, .1);
}

.history-enter-active,
.history-leave-active {
  transition: opacity .2s ease;
}

.history-enter-active .history-drawer,
.history-leave-active .history-drawer {
  transition: transform .24s ease;
}

.history-enter-from,
.history-leave-to {
  opacity: 0;
}

.history-enter-from .history-drawer,
.history-leave-to .history-drawer {
  transform: translateX(24px);
}

@media (max-width: 620px) {
  .history-head {
    padding: 18px 16px 14px;
  }

  .history-scroll {
    padding: 14px 16px 18px;
  }

  .history-head h2 {
    font-size: 19px;
  }

  .history-date {
    margin-left: 0;
  }
}
</style>
