<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { Check, ChevronDown } from 'lucide-vue-next'
import type { ChapterStatus } from '@/api/studyPlan'
import { statusLabels } from './model'

const props = defineProps<{
  chapters: ChapterStatus[]
  currentChapter?: string | null
  currentSection?: string | null
  focusCurrent?: boolean
}>()

const expanded = ref(new Set<string>())
const showFullChapter = ref(false)
const timeline = ref<HTMLOListElement | null>(null)
watch(
  () => [props.currentChapter, ...props.chapters.map(chapter => chapter.chapter_uid)],
  () => {
    const preferred = props.chapters.find(chapter => chapter.chapter_uid === props.currentChapter)
      ?? props.chapters.find(chapter => chapter.progress.in_progress > 0)
      ?? props.chapters.find(chapter => chapter.progress.verified < chapter.progress.total)
      ?? props.chapters[0]
    expanded.value = new Set(preferred ? [preferred.chapter_uid] : [])
    showFullChapter.value = false
  },
  { immediate: true },
)

function toggle(chapterUid: string) {
  if (expanded.value.has(chapterUid)) expanded.value.delete(chapterUid)
  else expanded.value.add(chapterUid)
}

async function revealCurrent() {
  const chapter = props.chapters.find(item => item.sections.some(section => section.section_uid === props.currentSection))
  if (!chapter) return
  expanded.value.add(chapter.chapter_uid)
  await nextTick()
  const section = timeline.value?.querySelector('.is-current')
  section?.scrollIntoView({ block: 'nearest' })
  section?.querySelector<HTMLElement>('a,button')?.focus({ preventScroll: true })
}

defineExpose({ revealCurrent })

function chapterState(chapter: ChapterStatus) {
  if (chapter.progress.total > 0 && chapter.progress.verified >= chapter.progress.total) return 'verified'
  if (props.currentChapter === chapter.chapter_uid || chapter.progress.in_progress > 0) return 'active'
  return 'pending'
}

function visibleSections(chapter: ChapterStatus) {
  if (props.focusCurrent && !showFullChapter.value && props.currentChapter === chapter.chapter_uid) {
    const current = chapter.sections.find(section => section.section_uid === props.currentSection)
    if (current) return [current]
  }
  return chapter.sections
}
</script>

<template>
  <ol ref="timeline" class="chapter-list" aria-label="课程章节">
    <li v-for="chapter in chapters" :key="chapter.chapter_uid" class="chapter"
      :class="chapterState(chapter)">
      <span class="chapter-marker" aria-hidden="true"><Check v-if="chapterState(chapter) === 'verified'" :size="15" /></span>
      <div class="chapter-body">
        <h3>
          <button class="chapter-toggle" type="button" :aria-expanded="expanded.has(chapter.chapter_uid)"
            @click="toggle(chapter.chapter_uid)">
            <span class="chapter-title">{{ chapter.chapter_name }}</span>
            <span class="chapter-count">
              <span v-if="chapterState(chapter) === 'verified'">已通过</span>
              <span v-else-if="chapterState(chapter) === 'active'">学习中</span>
              <span v-else-if="!chapter.progress.verified">待学习</span>
              <span v-else>{{ chapter.progress.verified }} / {{ chapter.progress.total }} 节通过</span>
            </span>
            <ChevronDown :size="17" class="chapter-chevron" />
          </button>
        </h3>
        <ul v-if="expanded.has(chapter.chapter_uid)" class="section-list">
          <li v-for="section in visibleSections(chapter)" :key="section.section_uid" class="section-row"
            :class="{ 'is-current': section.section_uid === currentSection }">
            <div class="section-copy">
              <strong>{{ section.section_name }}</strong>
              <small :class="section.status">{{ statusLabels[section.status] }}</small>
              <slot v-if="section.section_uid === currentSection" name="current-meta" :section="section" />
            </div>
            <slot name="section" :section="section" :current="section.section_uid === currentSection" />
          </li>
          <li v-if="!chapter.sections.length" class="section-empty">本章暂无可显示的小节</li>
          <li v-if="focusCurrent && currentChapter === chapter.chapter_uid && chapter.sections.length > 1 && chapter.sections.some(section => section.section_uid === currentSection)" class="show-sections">
            <button type="button" :aria-expanded="showFullChapter" @click="showFullChapter = !showFullChapter">
              {{ showFullChapter ? '只看当前小节' : '查看本章全部 ' + chapter.sections.length + ' 小节' }}
            </button>
          </li>
        </ul>
      </div>
    </li>
  </ol>
</template>

<style scoped lang="scss">
.chapter-list { position: relative; display: grid; gap: 0; list-style: none; padding: 0; margin: 0; }
.chapter-list::before { content: ''; position: absolute; left: 12px; top: 26px; bottom: 26px; width: 1px; background: var(--border-strong); }
.chapter { display: grid; position: relative; grid-template-columns: 26px minmax(0, 1fr); gap: 12px; }
.chapter-marker { display: grid; place-items: center; width: 25px; height: 25px; margin-top: 14px; background: var(--bg-primary); border: 1px solid var(--border-strong); border-radius: 50%; color: var(--text-tertiary); }
.verified .chapter-marker { background: var(--soft-right-bg); color: var(--green); border-color: color-mix(in srgb, var(--green), transparent 64%); }
.active .chapter-marker { background: var(--accent-soft); border-color: var(--color-primary); }
.active .chapter-marker::after { content: ''; width: 9px; height: 9px; border-radius: 50%; background: var(--color-primary); }
.active .chapter-body { background: var(--accent-soft); border-radius: var(--radius-md); }
.chapter:not(:first-child) .chapter-body { margin-top: 3px; }
.chapter-toggle { min-height: 54px; width: 100%; padding: 7px 11px; display: flex; gap: 10px; align-items: center; text-align: left; border-bottom: 1px solid var(--bg-divider); color: var(--text-primary); }
.chapter-toggle:hover { background: color-mix(in srgb, var(--accent-soft) 50%, transparent); }
.chapter-title { flex: 1; font-size: 15px; font-weight: 720; min-width: 0; }
.chapter-count { font-size: 12px; color: var(--text-tertiary); white-space: nowrap; font-weight: 550; }
.verified .chapter-count,.section-copy .verified { color: var(--green); }
.active .chapter-count,.section-copy .in_progress { color: var(--color-primary); }
.section-copy .observed_difficulty { color: var(--orange); }
.chapter-chevron { color: var(--text-tertiary); flex-shrink: 0; }
.chapter-toggle[aria-expanded='true'] .chapter-chevron { transform: rotate(180deg); }
.section-list { padding: 2px 11px 7px; list-style: none; }
.section-row { display: flex; align-items: center; flex-wrap: wrap; justify-content: space-between; gap: 7px 12px; padding: 9px 0; border-bottom: 1px solid var(--bg-divider); scroll-margin-top: 12px; }
.section-row:last-child { border-bottom: 0; }
.section-copy { flex: 1 1 180px; min-width: 0; }
.section-copy strong { display: block; color: var(--text-primary); font-size: 14px; font-weight: 630; overflow-wrap: anywhere; }
.section-copy small,.section-empty { font-size: 12px; color: var(--text-tertiary); }
.is-current .section-copy strong { color: var(--color-primary); }
.section-empty { padding: 10px 0; }
.show-sections button { color: var(--color-primary); font-size: 13px; font-weight: 630; min-height: 34px; }
.show-sections button:hover { text-decoration: underline; }
@media (max-width: 540px) {
  .chapter { gap: 5px; }
  .chapter-toggle { padding-inline: 7px; gap: 6px; min-height: 50px; }
  .section-list { padding-inline: 8px; }
}
</style>
