<script setup lang="ts">
import { ChevronRight } from 'lucide-vue-next'
import type { ChapterStatus, SectionStatus } from '@/api/studyPlan'
import CourseTimeline from './CourseTimeline.vue'

defineProps<{ chapters: ChapterStatus[], next?: SectionStatus | null }>()
const emit = defineEmits<{ select: [section: SectionStatus] }>()
</script>

<template>
  <section class="course-map" aria-label="整门课地图">
    <header><h2>课程章节</h2><span v-if="chapters.length">{{ chapters.length }} 章</span></header>
    <CourseTimeline v-if="chapters.length" :chapters="chapters" :current-chapter="next?.chapter_uid" :current-section="next?.section_uid">
      <template #section="{ section }">
        <button type="button" class="section-evidence" :aria-label="'查看依据 · ' + section.section_name" @click="emit('select', section)">
          查看依据 <ChevronRight :size="15" />
        </button>
      </template>
    </CourseTimeline>
    <p v-else class="aly-panel map-empty">当前课程没有可展示的章节。</p>
  </section>
</template>

<style scoped lang="scss">
.course-map { display: grid; gap: 8px; min-width: 0; }
.course-map header { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; border-bottom: 1px solid var(--bg-divider); padding-bottom: 9px; }
.course-map h2 { font-size: 18px; color: var(--text-primary); font-weight: 730; }
.course-map header span { font-size: 13px; color: var(--text-tertiary); }
.section-evidence { min-height: 35px; display: inline-flex; align-items: center; gap: 4px; color: var(--color-primary); font-size: 13px; font-weight: 640; }
.section-evidence:hover { text-decoration: underline; }
.map-empty { font-size: 14px; }
</style>
