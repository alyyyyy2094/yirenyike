<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, type Component } from 'vue'
import {
  AlertTriangle, ArrowRight, CheckCircle2, Clock, Play, RotateCcw, Sparkles,
} from 'lucide-vue-next'
import type { AttentionKind, CourseAttentionItem } from '@/api/studyPlan'
import { reviewIdsFromRefs } from './model'

const props = defineProps<{
  items: CourseAttentionItem[]
  loading?: boolean
}>()
const emit = defineEmits<{
  open: [item: CourseAttentionItem]
  evidence: [item: CourseAttentionItem]
  review: [item: CourseAttentionItem]
  archive: [item: CourseAttentionItem]
  route: []
}>()

const kindMeta: Record<AttentionKind, {
  label: string
  icon: Component
  tone: string
}> = {
  continue_task: { label: '继续任务', icon: Play, tone: 'continue' },
  review_due: { label: '到期复习', icon: RotateCcw, tone: 'review' },
  weak: { label: '需要处理', icon: AlertTriangle, tone: 'weak' },
  verify: { label: '待验证', icon: CheckCircle2, tone: 'verify' },
  start: { label: '可以开始', icon: Sparkles, tone: 'start' },
}

const isNarrow = ref(false)
const showAll = ref(false)
let media: MediaQueryList | null = null

function syncNarrow(event: MediaQueryList | MediaQueryListEvent) {
  isNarrow.value = event.matches
  if (!event.matches) showAll.value = true
}

onMounted(() => {
  media = window.matchMedia('(max-width: 720px)')
  syncNarrow(media)
  media.addEventListener('change', syncNarrow)
})

onBeforeUnmount(() => media?.removeEventListener('change', syncNarrow))

const visibleItems = computed(() =>
  isNarrow.value && !showAll.value ? props.items.slice(0, 2) : props.items)

function metaOf(item: CourseAttentionItem) {
  return kindMeta[item.kind]
}

function hasReviewRefs(item: CourseAttentionItem) {
  return reviewIdsFromRefs(item.evidence_refs).length > 0
}
</script>

<template>
  <section class="attention-block aly-panel" aria-label="优先处理">
    <header class="attention-head">
      <div>
        <p class="attention-eyebrow mono">优先处理</p>
        <h2>今天先做这几件</h2>
        <p class="attention-sub">按紧急程度排序；每项只保留一个主入口。</p>
      </div>
      <span class="attention-count mono">{{ items.length }} 项</span>
    </header>

    <div v-if="loading && !items.length" class="attention-loading">
      <span class="loading-dot" />
      <span class="loading-dot" />
      <span class="loading-dot" />
      正在整理优先项…
    </div>
    <div v-else-if="!items.length" class="attention-empty">
      <div class="empty-mark"><CheckCircle2 :size="22" /></div>
      <div>
        <strong>当前没有需要优先处理的事项</strong>
        <p>可以按学习路线继续新内容，或到学习档案查看完整证据。</p>
      </div>
      <button class="aly-btn-ghost" type="button" @click="emit('route')">
        去学习路线 <ArrowRight :size="14" />
      </button>
    </div>

    <div v-else class="attention-list stagger">
      <article
        v-for="(item, index) in visibleItems"
        :key="`${item.kind}:${item.section_uid || item.title}`"
        class="attention-card"
        :class="`tone-${metaOf(item).tone}`"
      >
        <span class="attention-rail" aria-hidden="true" />
        <div class="attention-icon">
          <component :is="metaOf(item).icon" :size="18" />
        </div>
        <div class="attention-body">
          <div class="attention-kicker">
            <span class="attention-kind">{{ metaOf(item).label }}</span>
            <span v-if="index === 0" class="attention-first">建议先做</span>
          </div>
          <h3>{{ item.title }}</h3>
          <p class="attention-reason">{{ item.reason }}</p>
          <div class="attention-meta">
            <span v-if="item.minutes"><Clock :size="12" />约 {{ item.minutes }} 分钟</span>
            <span v-if="item.sample_size">涉及 {{ item.sample_size }} 条记录</span>
          </div>
        </div>
        <div class="attention-actions">
          <button
            type="button"
            :class="index === 0 ? 'aly-btn' : 'aly-btn-ghost'"
            @click="emit('open', item)"
          >
            {{ item.action_label }} <ArrowRight :size="14" />
          </button>
          <details v-if="item.section_uid || hasReviewRefs(item)" class="attention-more">
            <summary>更多</summary>
            <div class="attention-menu">
              <button
                v-if="item.section_uid"
                type="button"
                @click="emit('evidence', item)"
              >
                看证据
              </button>
              <button
                v-if="hasReviewRefs(item)"
                type="button"
                @click="emit('review', item)"
              >
                去复习
              </button>
              <button type="button" @click="emit('archive', item)">
                学习档案
              </button>
            </div>
          </details>
        </div>
      </article>
      <button
        v-if="isNarrow && items.length > 2"
        class="attention-expand"
        type="button"
        @click="showAll = !showAll"
      >
        {{ showAll ? '收起，只显示前 2 条' : `显示全部 ${items.length} 项` }}
      </button>
    </div>
  </section>
</template>

<style scoped lang="scss">
.attention-block {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 22px 24px;
}

.attention-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.attention-eyebrow {
  margin: 0 0 4px;
  font-size: 10px;
  letter-spacing: .08em;
  color: var(--color-primary);
}

.attention-head h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 800;
  color: var(--text-primary);
}

.attention-sub {
  margin: 5px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.attention-count {
  padding: 4px 10px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  font-size: 10px;
  color: var(--text-tertiary);
  white-space: nowrap;
}

.attention-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.attention-card {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 14px 14px 14px 18px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  background: var(--bg-container);
  transition: border-color .18s ease, transform .18s ease, background .18s ease;
}

.attention-card:hover {
  transform: translateY(-1px);
  border-color: var(--accent-border);
  background: var(--bg-secondary);
}

.attention-rail {
  position: absolute;
  left: 0;
  top: 12px;
  bottom: 12px;
  width: 3px;
  border-radius: 999px;
  background: var(--text-tertiary);
}

.tone-continue .attention-rail { background: var(--color-primary); }
.tone-review .attention-rail { background: var(--orange); }
.tone-weak .attention-rail { background: var(--red); }
.tone-verify .attention-rail { background: var(--green); }
.tone-start .attention-rail { background: #5b9bd5; }

.attention-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  border-radius: 10px;
  color: var(--text-secondary);
  background: var(--bg-content);
}

.tone-continue .attention-icon { color: var(--color-primary); background: var(--accent-soft); }
.tone-review .attention-icon { color: var(--orange); background: rgba(216, 102, 77, .12); }
.tone-weak .attention-icon { color: var(--red); background: rgba(255, 65, 85, .1); }
.tone-verify .attention-icon { color: var(--green); background: rgba(69, 208, 158, .1); }
.tone-start .attention-icon { color: #6aaee8; background: rgba(91, 155, 213, .12); }

.attention-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.attention-kicker {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
}

.attention-kind {
  font-size: 10px;
  font-weight: 700;
  letter-spacing: .04em;
  color: var(--text-tertiary);
}

.attention-first {
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--color-primary);
  font-size: 9px;
  font-weight: 700;
}

.attention-body h3 {
  margin: 0;
  font-size: 14px;
  line-height: 1.45;
  font-weight: 700;
  color: var(--text-primary);
}

.attention-reason {
  margin: 0;
  font-size: 12px;
  line-height: 1.65;
  color: var(--text-secondary);
}

.attention-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 2px;
  font-size: 10px;
  color: var(--text-tertiary);
}

.attention-meta span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.attention-actions {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
  flex-shrink: 0;
}

.attention-actions .aly-btn,
.attention-actions .aly-btn-ghost {
  padding: 6px 12px;
  font-size: 12px;
  white-space: nowrap;
}

.attention-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-size: 10px;
}

.attention-link:hover {
  color: var(--color-primary);
}

.attention-more {
  position: relative;
}

.attention-more summary {
  cursor: pointer;
  list-style: none;
  color: var(--text-tertiary);
  font-size: 10px;
  text-align: right;
}

.attention-more summary::-webkit-details-marker {
  display: none;
}

.attention-more summary::after {
  content: ' ▾';
}

.attention-more[open] summary::after {
  content: ' ▴';
}

.attention-menu {
  position: absolute;
  right: 0;
  top: calc(100% + 4px);
  z-index: 5;
  display: flex;
  flex-direction: column;
  min-width: 110px;
  padding: 4px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-secondary);
  box-shadow: 0 10px 24px rgba(0, 0, 0, .22);
}

.attention-menu button {
  padding: 6px 9px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 11px;
  text-align: left;
}

.attention-menu button:hover {
  background: var(--bg-content);
  color: var(--color-primary);
}

.attention-expand {
  align-self: center;
  padding: 6px 12px;
  border: 1px dashed var(--bg-divider);
  border-radius: 999px;
  background: transparent;
  color: var(--text-tertiary);
  font-size: 11px;
}

.attention-empty {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  padding: 16px;
  border: 1px dashed var(--bg-divider);
  border-radius: var(--radius-md);
  background: var(--bg-container);
}

.empty-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  color: var(--green);
  background: rgba(69, 208, 158, .1);
}

.attention-empty strong {
  display: block;
  font-size: 13px;
  color: var(--text-primary);
}

.attention-empty p {
  margin: 3px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.attention-empty .aly-btn-ghost {
  margin-left: auto;
}

.attention-loading {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 14px;
  color: var(--text-tertiary);
  font-size: 11px;
}

.loading-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-primary);
  animation: dot-pulse 1.1s ease-in-out infinite;
}

.loading-dot:nth-child(2) { animation-delay: .15s; }
.loading-dot:nth-child(3) { animation-delay: .3s; }

@keyframes dot-pulse {
  0%, 80%, 100% { opacity: .25; transform: translateY(0); }
  40% { opacity: 1; transform: translateY(-2px); }
}

@media (max-width: 720px) {
  .attention-block {
    padding: 18px 16px;
  }

  .attention-card {
    flex-wrap: wrap;
    padding: 14px 14px 14px 17px;
  }

  .attention-body {
    flex-basis: calc(100% - 48px);
  }

  .attention-actions {
    width: 100%;
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
    padding-left: 46px;
  }

  .attention-actions .aly-btn,
  .attention-actions .aly-btn-ghost {
    flex: 1;
    justify-content: center;
  }

  .attention-empty .aly-btn-ghost {
    margin-left: 0;
    width: 100%;
    justify-content: center;
  }
}
</style>
