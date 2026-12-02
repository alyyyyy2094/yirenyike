<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { ChapterStatus, SectionStatus } from '@/api/studyPlan'
import { statusLabels } from './model'

const props = defineProps<{
  chapters: ChapterStatus[]
}>()
const emit = defineEmits<{ select: [section: SectionStatus] }>()

const isNarrow = ref(false)
const openChapters = ref<Set<string>>(new Set())
let media: MediaQueryList | null = null

function syncNarrow(event: MediaQueryList | MediaQueryListEvent) {
  isNarrow.value = event.matches
}

function ensureFirstChapter() {
  if (!openChapters.value.size && props.chapters.length) {
    openChapters.value = new Set([props.chapters[0].chapter_uid])
  }
}

function toggleChapter(uid: string) {
  const next = new Set(openChapters.value)
  if (next.has(uid)) next.delete(uid)
  else next.add(uid)
  openChapters.value = next
}

function chapterOpen(uid: string) {
  return !isNarrow.value || openChapters.value.has(uid)
}

onMounted(() => {
  media = window.matchMedia('(max-width: 780px)')
  syncNarrow(media)
  ensureFirstChapter()
  media.addEventListener('change', syncNarrow)
})

onBeforeUnmount(() => media?.removeEventListener('change', syncNarrow))

watch(
  () => props.chapters.map(chapter => chapter.chapter_uid).join('|'),
  () => {
    openChapters.value = new Set(
      props.chapters.length ? [props.chapters[0].chapter_uid] : [])
  },
)

const legend = [
  { tone: 'verified', label: '已独立通过' },
  { tone: 'active', label: '进行中' },
  { tone: 'weak', label: '需处理' },
  { tone: 'review', label: '到期复习' },
  { tone: 'pending', label: '未验证 / 暂无记录' },
]

function cellTone(section: SectionStatus): string {
  if (section.status === 'verified') return 'verified'
  if (section.status === 'in_progress') return 'active'
  if (section.evidence.wrong_total || section.evidence.open_stuck || section.evidence.active_mistakes) return 'weak'
  if (section.evidence.review_due) return 'review'
  if (section.status === 'pending_verification' || section.flags?.pending_verification) return 'pending'
  return 'pending'
}

function cellEmpty(section: SectionStatus): boolean {
  return Boolean(section.flags?.missing_records) || section.status === 'unevaluated'
}

function displayCode(section: SectionStatus): string {
  const match = section.section_name.match(/^\s*(\d+\.\d+)/)
  return match ? match[1] : section.section_name.slice(0, 3)
}

function cellLabel(section: SectionStatus): string {
  return `${section.section_name} · ${statusLabels[section.status]}`
}

function weakCount(chapter: ChapterStatus): number {
  return chapter.sections.filter(section => section.status !== 'verified'
    && (section.evidence.wrong_total || section.evidence.open_stuck
      || section.evidence.active_mistakes || section.status === 'in_progress'),
  ).length
}

function reviewCount(chapter: ChapterStatus): number {
  return chapter.sections.filter(section => section.evidence.review_due > 0).length
}

function chapterPercent(chapter: ChapterStatus): number {
  const total = chapter.progress.total || chapter.sections.length
  if (!total) return 0
  return Math.min(100, Math.round((chapter.progress.verified / total) * 100))
}
</script>

<template>
  <section class="map-block aly-panel" aria-label="整门课地图">
    <header class="map-head">
      <div>
        <p class="map-eyebrow mono">整门课地图</p>
        <h2>先看整体，再点开一节</h2>
        <p class="map-sub">每格一节；颜色表示行动状态，不把掌握度和困难混在一起。</p>
      </div>
      <div class="map-legend" aria-label="地图图例">
        <span v-for="item in legend" :key="item.tone" class="legend-item">
          <i class="legend-dot" :class="`tone-${item.tone}`" />{{ item.label }}
        </span>
      </div>
    </header>

    <div v-if="!chapters.length" class="map-empty">
      当前课程没有可展示的章节；请先在知识库准备课程图谱。
    </div>

    <div v-else class="map-list">
      <article v-for="chapter in chapters" :key="chapter.chapter_uid" class="map-chapter">
        <div class="map-chapter-head">
          <div class="chapter-title">
            <h3>{{ chapter.chapter_name }}</h3>
            <p>
              {{ chapter.progress.verified }}/{{ chapter.progress.total || chapter.sections.length }} 节独立通过
              <span v-if="weakCount(chapter)">· 需处理 {{ weakCount(chapter) }}</span>
              <span v-if="reviewCount(chapter)">· 待复习 {{ reviewCount(chapter) }}</span>
            </p>
          </div>
          <div class="chapter-bar" aria-hidden="true">
            <span :style="{ width: chapterPercent(chapter) + '%' }" />
          </div>
          <button
            v-if="isNarrow"
            class="chapter-toggle"
            type="button"
            :aria-expanded="chapterOpen(chapter.chapter_uid)"
            @click="toggleChapter(chapter.chapter_uid)"
          >
            {{ chapterOpen(chapter.chapter_uid) ? '收起' : '展开' }}
          </button>
        </div>
        <div v-if="chapterOpen(chapter.chapter_uid)" class="map-cells">
          <button
            v-for="section in chapter.sections"
            :key="section.section_uid"
            type="button"
            class="map-cell"
            :class="[`tone-${cellTone(section)}`, { 'cell-empty': cellEmpty(section) }]"
            :title="cellLabel(section)"
            :aria-label="cellLabel(section)"
            @click="emit('select', section)"
          >
            <span class="cell-code mono">{{ displayCode(section) }}</span>
            <i class="cell-dot" aria-hidden="true" />
          </button>
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped lang="scss">
.map-block {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 22px 24px;
}

.map-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
  flex-wrap: wrap;
}

.map-eyebrow {
  margin: 0 0 4px;
  font-size: 10px;
  letter-spacing: .08em;
  color: var(--color-primary);
}

.map-head h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 800;
  color: var(--text-primary);
}

.map-sub {
  margin: 5px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.map-legend {
  display: flex;
  gap: 10px 14px;
  flex-wrap: wrap;
  max-width: 420px;
  font-size: 10px;
  color: var(--text-tertiary);
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.legend-dot {
  width: 9px;
  height: 9px;
  border-radius: 3px;
  border: 1px solid transparent;
}

.legend-dot.tone-verified { background: rgba(69, 208, 158, .32); border-color: rgba(69, 208, 158, .6); }
.legend-dot.tone-active { background: rgba(244, 114, 182, .32); border-color: var(--accent-border); }
.legend-dot.tone-weak { background: rgba(216, 102, 77, .28); border-color: rgba(216, 102, 77, .55); }
.legend-dot.tone-review { background: rgba(91, 155, 213, .28); border-color: rgba(91, 155, 213, .6); }
.legend-dot.tone-pending { background: transparent; border-color: var(--bg-divider); }

.map-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.map-chapter {
  display: grid;
  grid-template-columns: 190px minmax(0, 1fr);
  gap: 14px;
  align-items: center;
  padding: 10px 12px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-container);
}

.map-chapter-head {
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: 0;
}

.chapter-title h3 {
  margin: 0;
  font-size: 12px;
  font-weight: 700;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.chapter-title p {
  margin: 3px 0 0;
  font-size: 10px;
  color: var(--text-tertiary);
  line-height: 1.5;
}

.chapter-title p span {
  margin-left: 4px;
}

.chapter-bar {
  height: 3px;
  border-radius: 999px;
  background: var(--bg-divider);
  overflow: hidden;
}

.chapter-bar span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--color-primary), var(--green));
  transition: width .3s ease;
}

.chapter-toggle {
  padding: 3px 9px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--text-tertiary);
  font-size: 10px;
  white-space: nowrap;
}

.chapter-toggle:hover {
  color: var(--color-primary);
  border-color: var(--accent-border);
}

.map-cells {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.map-cell {
  position: relative;
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
  width: 46px;
  height: 40px;
  border-radius: 9px;
  border: 1px solid transparent;
  background: var(--bg-secondary);
  color: var(--text-tertiary);
  transition: transform .16s ease, border-color .16s ease, background .16s ease;
}

.map-cell:hover,
.map-cell:focus-visible {
  transform: translateY(-2px);
  border-color: var(--accent-border);
  background: var(--bg-content);
}

.cell-code {
  font-size: 9px;
  font-weight: 700;
  line-height: 1;
  color: inherit;
}

.cell-dot {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: currentColor;
  opacity: .8;
}

.map-cell.tone-verified {
  color: var(--green);
  background: rgba(69, 208, 158, .08);
  border-color: rgba(69, 208, 158, .2);
}

.map-cell.tone-active {
  color: var(--color-primary);
  background: var(--accent-soft);
  border-color: var(--accent-border);
}

.map-cell.tone-weak {
  color: var(--orange);
  background: rgba(216, 102, 77, .1);
  border-color: rgba(216, 102, 77, .24);
}

.map-cell.tone-review {
  color: #6aaee8;
  background: rgba(91, 155, 213, .1);
  border-color: rgba(91, 155, 213, .28);
}

.map-cell.tone-pending {
  color: var(--text-tertiary);
  background: var(--bg-secondary);
  border-color: var(--bg-divider);
}

.map-cell.cell-empty {
  background: transparent;
  border-style: dashed;
}

.map-empty {
  padding: 18px;
  border: 1px dashed var(--bg-divider);
  border-radius: var(--radius-sm);
  text-align: center;
  color: var(--text-tertiary);
  font-size: 12px;
}

@media (max-width: 780px) {
  .map-block {
    padding: 18px 16px;
  }

  .map-chapter {
    grid-template-columns: 1fr;
    gap: 9px;
  }

  .chapter-title h3 {
    white-space: normal;
  }

  .map-cells {
    gap: 5px;
  }

  .map-cell {
    width: 42px;
    height: 38px;
  }

  .map-legend {
    max-width: none;
  }
}
</style>
