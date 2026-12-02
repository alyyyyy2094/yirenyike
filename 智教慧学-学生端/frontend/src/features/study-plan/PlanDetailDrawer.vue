<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowRight, X } from 'lucide-vue-next'
import type { StudyPlanRead } from '@/api/studyPlan'
import { formatDate, weeklyMinutesLabel } from './model'

const props = defineProps<{
  open: boolean
  plan: StudyPlanRead | null
}>()
const emit = defineEmits<{ close: []; contract: [] }>()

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
    <div v-if="open && plan" class="detail-backdrop" @click.self="emit('close')">
        <aside class="detail-drawer" role="dialog" aria-modal="true" aria-label="路线说明与期限推算">
          <header class="detail-head">
            <div>
              <p class="detail-eyebrow mono">学习路线</p>
              <h2>路线说明</h2>
              <p>只解释这条路线为什么这样排；不重排步骤、不创建任务。</p>
            </div>
            <button ref="closeBtn" class="detail-close" type="button" aria-label="关闭" @click="emit('close')">
              <X :size="20" />
            </button>
          </header>

          <div class="detail-scroll">
            <section class="detail-block">
              <h3>为什么这样排</h3>
              <p v-if="plan.rationale">{{ plan.rationale }}</p>
              <p v-else class="detail-muted">当前路线没有附加排序理由；仍按证据快照和步骤顺序执行。</p>
            </section>

            <section class="detail-block">
              <h3>目标与约束</h3>
              <p v-if="plan.goal_text">目标：{{ plan.goal_text }}</p>
              <p v-else class="detail-muted">未填写额外目标，按整门课当前证据安排。</p>
              <div class="detail-chips">
                <span>{{ weeklyMinutesLabel(plan.weekly_minutes) }}</span>
                <span v-if="plan.deadline">期限 {{ formatDate(plan.deadline) }}</span>
                <span v-if="plan.confirmed_at">确认于 {{ formatDate(plan.confirmed_at) }}</span>
              </div>
            </section>

            <section v-if="plan.schedule" class="detail-block">
              <h3>期限推算</h3>
              <p class="detail-note">{{ plan.schedule.note }}</p>
              <div class="detail-stats mono">
                <span>剩余 {{ plan.schedule.remaining_steps }} 步</span>
                <span>{{ plan.schedule.remaining_minutes }} 分钟</span>
                <span>{{ plan.schedule.weeks_needed }} 周</span>
                <span>预计 {{ formatDate(plan.schedule.estimated_finish_date) }}</span>
              </div>
              <p v-if="plan.schedule.on_time === true" class="detail-ok">按当前节奏可以在期限内完成。</p>
              <p v-else-if="plan.schedule.on_time === false" class="detail-warn">
                按当前节奏预计会超期{{ plan.schedule.margin_days != null ? ` ${Math.abs(plan.schedule.margin_days)} 天` : '' }}。
              </p>
              <div v-if="plan.schedule.weeks.length" class="week-chips">
                <span v-for="week in plan.schedule.weeks" :key="week.week" class="week-chip">
                  第 {{ week.week }} 周 · {{ week.minutes }} 分钟
                  <small v-if="week.focus.length">{{ week.focus.slice(0, 2).join('、') }}</small>
                </span>
              </div>
            </section>

            <section class="detail-block">
              <h3>下一步怎么变</h3>
              <p>学情变化后，先看调整建议；生成新草案不会自动确认，当前路线在确认前保持不变。</p>
            </section>
          </div>

          <footer class="detail-foot">
            <button class="aly-btn-ghost" type="button" @click="emit('contract')">
              查看目标合同 <ArrowRight :size="14" />
            </button>
            <button class="aly-btn-ghost" type="button" @click="emit('close')">关闭</button>
          </footer>
        </aside>
      </div>
  </Teleport>
</template>

<style scoped lang="scss">
.detail-backdrop {
  position: fixed;
  inset: 0;
  z-index: 80;
  display: flex;
  justify-content: flex-end;
  background: rgba(5, 5, 5, .58);
  backdrop-filter: blur(3px);
}

.detail-drawer {
  display: flex;
  flex-direction: column;
  width: min(520px, 100%);
  height: 100%;
  overflow: hidden;
  border-left: 1px solid var(--border-strong);
  background: var(--bg-secondary);
  box-shadow: -22px 0 60px rgba(0, 0, 0, .38);
}

.detail-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 24px 24px 16px;
  border-bottom: 1px solid var(--bg-divider);
}

.detail-eyebrow {
  margin: 0 0 4px;
  font-size: 10px;
  letter-spacing: .08em;
  color: var(--color-primary);
}

.detail-head h2 {
  margin: 0;
  font-size: 22px;
  font-weight: 800;
  color: var(--text-primary);
}

.detail-head p:not(.detail-eyebrow) {
  margin: 6px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.detail-close {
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

.detail-close:hover {
  color: var(--color-primary);
  border-color: var(--accent-border);
}

.detail-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 18px 24px 24px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.detail-block {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding-bottom: 16px;
  border-bottom: 1px dashed var(--bg-divider);
}

.detail-block:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}

.detail-block h3 {
  margin: 0;
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);
}

.detail-block p {
  margin: 0;
  font-size: 12px;
  line-height: 1.75;
  color: var(--text-secondary);
}

.detail-muted,
.detail-note {
  color: var(--text-tertiary) !important;
  font-size: 11px !important;
}

.detail-ok {
  color: var(--green) !important;
  font-size: 11px !important;
}

.detail-warn {
  color: var(--orange) !important;
  font-size: 11px !important;
}

.detail-chips,
.detail-stats {
  display: flex;
  gap: 7px;
  flex-wrap: wrap;
}

.detail-chips span,
.detail-stats span {
  padding: 3px 8px;
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--text-tertiary);
  font-size: 10px;
}

.week-chips {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.week-chip {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 9px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-container);
  font-size: 10px;
  color: var(--text-secondary);
}

.week-chip small {
  color: var(--text-tertiary);
  font-size: 9px;
}

.detail-foot {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  padding: 14px 24px;
  border-top: 1px solid var(--bg-divider);
  background: var(--bg-container);
}

.detail-enter-active,
.detail-leave-active {
  transition: opacity .2s ease;
}

.detail-enter-active .detail-drawer,
.detail-leave-active .detail-drawer {
  transition: transform .24s ease;
}

.detail-enter-from,
.detail-leave-to {
  opacity: 0;
}

.detail-enter-from .detail-drawer,
.detail-leave-to .detail-drawer {
  transform: translateX(24px);
}

@media (max-width: 620px) {
  .detail-head {
    padding: 18px 16px 14px;
  }

  .detail-scroll {
    padding: 14px 16px 18px;
  }

  .detail-foot {
    padding: 12px 16px;
  }
}
</style>
