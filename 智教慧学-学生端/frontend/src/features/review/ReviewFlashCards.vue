<script setup lang="ts">
/** 概念闪卡：正面先回忆，点击翻面看生成时点快照。 */
import type { ReviewItem } from '@/api/consolidation'
import { reviewItemMeta, type ReviewRating } from './model'

defineProps<{
  loading: boolean
  items: ReviewItem[]
  flippedIds: Set<number>
  gradingId: number | null
  focusSet: Set<string>
}>()

const emit = defineEmits<{
  toggle: [id: number]
  grade: [item: ReviewItem, rating: ReviewRating]
  remove: [item: ReviewItem]
}>()
</script>

<template>
  <section v-if="!loading && !items.length" class="home-panel tip-panel">
    <span class="tip-kicker">概念卡</span>
    <p>暂无到期的概念卡。<br>在知识图谱节点详情点「加入复习」，次日进入队列。</p>
  </section>

  <section v-else-if="items.length" class="home-panel cards-panel">
    <header class="panel-head">
      <div class="panel-heading">
        <h2 class="panel-title">概念闪卡</h2>
        <p class="panel-sub">点击翻面回忆</p>
      </div>
      <span class="count-chip mono">{{ items.length }}</span>
    </header>
    <div class="card-grid">
      <div v-for="it in items" :key="it.id" class="flash-card" :class="{ flipped: flippedIds.has(it.id), focus: focusSet.has(String(it.id)) }">
        <button class="flash-inner" type="button" :aria-pressed="flippedIds.has(it.id)" @click="emit('toggle', it.id)">
          <span class="flash-face flash-front" :aria-hidden="flippedIds.has(it.id)">
            <span class="flash-round mono">{{ reviewItemMeta(it) }}</span>
            <span class="flash-name">{{ it.kg_node_name }}</span>
            <span class="flash-hint">点击翻面 · 先自己回忆</span>
          </span>
          <span class="flash-face flash-back" :aria-hidden="!flippedIds.has(it.id)">
            <span class="flash-desc">{{ it.card_meta?.description || '生成时该节点暂无描述' }}</span>
            <span v-if="it.card_meta?.chapter_path" class="flash-src">{{ it.card_meta.chapter_path }}</span>
            <span class="flash-snap">生成时点快照 · 仅供参考</span>
          </span>
        </button>
        <div class="flash-actions">
          <button class="grade-btn forget" type="button" :disabled="gradingId !== null" @click.stop="emit('grade', it, 'forget')">忘了</button>
          <button class="grade-btn hard" type="button" :disabled="gradingId !== null" @click.stop="emit('grade', it, 'hard')">费劲</button>
          <button class="grade-btn good" type="button" :disabled="gradingId !== null" @click.stop="emit('grade', it, 'good')">顺利</button>
          <button class="flash-remove" type="button" :disabled="gradingId !== null" @click.stop="emit('remove', it)">移除</button>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped lang="scss">
.home-panel {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 20px;
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.panel-heading {
  min-width: 0;
}

.panel-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
}

.panel-sub {
  margin: 3px 0 0;
  font-size: 10.5px;
  color: var(--text-tertiary);
}

.count-chip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 26px;
  height: 24px;
  padding: 0 8px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 700;
}

/* 概念卡/提示 */
.tip-panel {
  padding: 16px 18px;

  .tip-kicker {
    font-size: 11px;
    font-weight: 700;
    color: var(--text-secondary);
  }

  p {
    margin: 5px 0 0;
    font-size: 11px;
    line-height: 1.65;
    color: var(--text-tertiary);
  }
}

.card-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 12px;
}

.flash-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.flash-card.focus .flash-inner {
  outline: 2px solid var(--accent-border);
  outline-offset: 3px;
  border-radius: 12px;
}

.flash-inner {
  position: relative;
  min-height: 150px;
  cursor: pointer;
  perspective: 900px;
}

.flash-face {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--bg-divider);
  background: var(--bg-container);
  backface-visibility: hidden;
  transition: transform 0.35s ease, border-color 0.2s ease, background 0.2s ease;
  text-align: center;
}

.flash-inner:hover .flash-face {
  border-color: var(--accent-border);
}

.flash-back {
  transform: rotateY(180deg);
  background: var(--bg-content);
}

.flash-card.flipped .flash-front {
  transform: rotateY(180deg);
}

.flash-card.flipped .flash-back {
  transform: rotateY(0deg);
}

.flash-name {
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
}

.flash-round {
  font-size: 10px;
  color: var(--text-tertiary);
}

.flash-hint {
  font-size: 10px;
  color: var(--text-tertiary);
}

.flash-desc {
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-primary);
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 5;
  -webkit-box-orient: vertical;
}

.flash-src {
  font-size: 10px;
  color: var(--color-primary);
}

.flash-snap {
  font-size: 9px;
  color: var(--text-tertiary);
  opacity: 0.8;
}

.flash-actions {
  display: flex;
  gap: 6px;
  align-items: center;
}

.flash-remove {
  margin-left: auto;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid transparent;
  background: none;
  font-size: 11px;
  color: var(--text-tertiary);
  transition: all 0.2s ease;

  &:hover {
    color: var(--red);
    border-color: var(--red);
  }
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

@media (max-width: 740px) {
  .home-panel {
    padding: 16px;
    border-radius: 14px;
  }
}
</style>
