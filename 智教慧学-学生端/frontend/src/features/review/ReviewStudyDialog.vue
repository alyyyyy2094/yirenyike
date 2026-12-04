<script setup lang="ts">
/** 先回忆 → 核对 → 自评弹层；只负责展示和发出动作，请求状态由页面持有。 */
import type { ReviewItem, ReviewStudy } from '@/api/consolidation'
import { reviewItemTitle, studySwapLabel, type ReviewRating } from './model'

defineProps<{
  open: boolean
  item: ReviewItem | null
  study: ReviewStudy | null
  loading: boolean
  error: string
  reveal: boolean
  gradingId: number | null
}>()

const emit = defineEmits<{
  close: []
  retry: [reveal: boolean]
  reveal: []
  grade: [rating: ReviewRating]
  swap: [item: ReviewItem]
}>()
</script>

<template>
  <Teleport to="body">
    <Transition name="study-fade">
      <div v-if="open" class="study-backdrop" @click.self="emit('close')">
        <section class="study-card" role="dialog" aria-modal="true" :aria-label="`先回忆：${item ? reviewItemTitle(item) : ''}`">
          <header class="study-head">
            <div>
              <p class="study-kicker mono">先回忆 · 再核对</p>
              <h2>{{ item ? reviewItemTitle(item) : '复习' }}</h2>
            </div>
            <button class="study-close" type="button" aria-label="关闭" @click="emit('close')">×</button>
          </header>

          <div v-if="loading" class="study-loading" role="status">正在准备回忆内容…</div>
          <div v-else-if="error" class="study-error" role="alert">
            <p>{{ error }}</p>
            <button class="aly-btn-ghost" type="button" @click="emit('retry', reveal)">重新读取</button>
          </div>
          <template v-else-if="study">
            <p class="study-step">第一步 · 只看题干，先自己回忆</p>
            <p class="study-prompt">{{ study.prompt }}</p>

            <template v-if="study.stage === 'recall'">
              <div class="study-actions">
                <button class="aly-btn" type="button" :disabled="loading" @click="emit('reveal')">显示参考内容</button>
                <button class="aly-btn-ghost" type="button" @click="emit('close')">先不看了</button>
              </div>
            </template>
            <template v-else>
              <div class="study-reference">
                <p v-if="study.reference?.text"><strong>参考内容：</strong>{{ study.reference.text }}</p>
                <p v-if="study.reference?.explanation"><strong>解释：</strong>{{ study.reference.explanation }}</p>
                <p v-if="study.reference?.chapter_path" class="study-source">{{ study.reference.chapter_path }}</p>
                <p v-else-if="study.stage === 'reference_unavailable'" class="study-source">
                  暂无可用参考内容；请按真实感受自评，不会因此伪造掌握度或完成记录。
                </p>
              </div>

              <p class="study-step">第二步 · 核对后按真实感受自评</p>
              <div class="study-grade">
                <button class="grade-btn forget" type="button" :disabled="gradingId !== null" @click="emit('grade', 'forget')">忘了</button>
                <button class="grade-btn hard" type="button" :disabled="gradingId !== null" @click="emit('grade', 'hard')">费劲</button>
                <button class="grade-btn good" type="button" :disabled="gradingId !== null" @click="emit('grade', 'good')">顺利</button>
              </div>
              <div class="study-actions">
                <button class="aly-btn-ghost" type="button" @click="item && emit('swap', item)">{{ item ? studySwapLabel(item) : '换题验证' }}</button>
                <button class="aly-btn-ghost" type="button" @click="emit('close')">稍后再评</button>
              </div>
            </template>
          </template>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped lang="scss">
/* 先回忆 → 再核对 → 自评 */
.study-backdrop {
  position: fixed;
  inset: 0;
  z-index: 90;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgba(0, 0, 0, 0.55);
  backdrop-filter: blur(6px);
}

.study-card {
  width: min(640px, 100%);
  max-height: 82vh;
  overflow: auto;
  padding: 20px 22px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  background: var(--bg-secondary);
  box-shadow: 0 24px 70px rgba(0, 0, 0, 0.35);
}

.study-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 12px;

  h2 {
    margin: 3px 0 0;
    font-size: 16px;
    color: var(--text-primary);
    overflow-wrap: anywhere;
  }
}

.study-kicker {
  margin: 0;
  font-size: 10px;
  letter-spacing: 0.08em;
  color: var(--color-primary);
}

.study-close {
  flex: 0 0 auto;
  width: 30px;
  height: 30px;
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
}

.study-close:hover {
  color: var(--text-primary);
  border-color: var(--accent-border);
}

.study-loading,
.study-error {
  padding: 18px 0;
  font-size: 12px;
  color: var(--text-secondary);
}

.study-error p {
  margin: 0 0 10px;
}

.study-step {
  margin: 14px 0 6px;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: var(--text-tertiary);
}

.study-prompt {
  margin: 0;
  padding: 12px 14px;
  border: 1px solid var(--bg-divider);
  border-radius: 10px;
  background: var(--bg-container);
  font-size: 13px;
  line-height: 1.75;
  color: var(--text-primary);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.study-reference {
  margin-top: 10px;
  padding: 12px 14px;
  border: 1px solid var(--accent-border);
  border-radius: 10px;
  background: var(--accent-soft);
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-secondary);
  overflow-wrap: anywhere;

  p {
    margin: 0 0 6px;
  }

  p:last-child {
    margin-bottom: 0;
  }
}

.study-source {
  color: var(--text-tertiary);
  font-size: 10.5px;
}

.study-grade,
.study-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}

.grade-btn {
  padding: 5px 8px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--text-secondary);
  font-family: var(--font-sans);
  font-size: 10.5px;
  font-weight: 600;
  transition: all 0.15s ease;

  &.forget:hover {
    color: var(--orange);
    background: color-mix(in srgb, var(--orange) 12%, transparent);
  }

  &.hard:hover {
    color: var(--text-primary);
    background: var(--bg-secondary);
  }

  &.good:hover {
    color: var(--green);
    background: color-mix(in srgb, var(--green) 12%, transparent);
  }

  &:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }
}

.study-fade-enter-active,
.study-fade-leave-active {
  transition: opacity 0.16s ease;
}

.study-fade-enter-from,
.study-fade-leave-to {
  opacity: 0;
}

@media (max-width: 560px) {
  .study-backdrop {
    align-items: flex-end;
    padding: 12px;
  }

  .study-card {
    max-height: 88vh;
  }
}
</style>
