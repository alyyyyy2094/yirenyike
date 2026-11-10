<script setup lang="ts">
import { computed } from 'vue'
import type { CourseRoute, CourseRouteNextStep } from '@/api/learningRuns'

const props = defineProps<{ route: CourseRoute; title?: string; disabled?: boolean }>()
const emit = defineEmits<{
  start: [step: CourseRouteNextStep]
  'view-chapter': [chapterName: string]
}>()

const actionLabels: Record<string, string> = {
  continue: '继续本节', start: '开始本节', review: '再练一次',
}
const stageLabels: Record<string, string> = {
  continue: '进行中', weak: '薄弱/到期', new: '未开始', verify: '待验证',
}
const nextStep = computed(() => props.route.next_step)

function chapterSummary(chapter: CourseRoute['chapters'][number]) {
  const { progress } = chapter
  return `已完成 ${progress.completed}/${progress.total} · 进行中 ${progress.in_progress} · 已验证 ${progress.verified}`
}
</script>

<template>
  <section class="course-route" :aria-label="title || '整门课学习路线'">
    <div class="route-head">
      <div>
        <p class="eyebrow">{{ title || '整门课路线' }}</p>
        <h3>{{ route.course_name }} · {{ route.progress.total }} 个小节</h3>
      </div>
      <span class="muted">只读预览</span>
    </div>

    <p class="route-message">{{ route.message }}</p>
    <p class="muted">
      当前进行中 {{ route.learner.in_progress_sections }} · 薄弱 {{ route.learner.weak_sections }} ·
      到期复习 {{ route.learner.review_due_sections }} · 已验证 {{ route.learner.verified_sections }}；
      按每次 {{ route.minutes_per_session }} 分钟估算，共 {{ route.total_minutes }} 分钟、约
      {{ route.estimated_sessions }} 次。
    </p>

    <button
      v-if="nextStep"
      class="primary next-step"
      :disabled="disabled"
      @click="emit('start', nextStep)"
    >
      开始路线下一步：{{ nextStep.chapter_name }} {{ nextStep.section_name }}
      （{{ actionLabels[nextStep.action] ?? nextStep.action }}）
    </button>
    <p v-else class="muted">整门课没有待推进的小节。</p>

    <div class="chapter-list">
      <article v-for="chapter in route.chapters" :key="chapter.chapter_uid" class="chapter-row">
        <div class="chapter-head">
          <strong>{{ chapter.chapter_name }}</strong>
          <span class="muted">{{ chapterSummary(chapter) }}</span>
        </div>
        <p class="muted">{{ chapter.message }}</p>
        <p v-if="chapter.route.next_step" class="chapter-next">
          下一节：{{ chapter.route.next_step.section_name }}
          <span class="stage">{{ stageLabels[chapter.route.next_step.stage] ?? chapter.route.next_step.stage }}</span>
        </p>
        <button :disabled="disabled" @click="emit('view-chapter', chapter.chapter_name)">
          查看本章路线
        </button>
      </article>
    </div>
    <p v-if="nextStep" class="muted">每步仍是单节任务；点“开始路线下一步”后仍需确认安排，不会一次创建多个任务。</p>
  </section>
</template>

<style scoped>
.course-route { display: grid; gap: 12px; padding: 16px; border: 1px solid var(--bg-divider, #334155); border-radius: 14px; background: var(--bg-container, #111827); }
.route-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }
.eyebrow { margin: 0 0 4px; color: var(--text-tertiary, #94a3b8); font-size: 12px; letter-spacing: .08em; text-transform: uppercase; }
h3 { margin: 0; font-size: 18px; }
.muted { color: var(--text-tertiary, #94a3b8); font-size: 12px; }
.route-message { margin: 0; line-height: 1.65; }
.next-step { justify-self: start; }
.chapter-list { display: grid; gap: 10px; }
.chapter-row { display: grid; gap: 6px; padding: 12px; border: 1px solid var(--bg-divider, #334155); border-radius: 12px; background: var(--bg-secondary, #1e293b); }
.chapter-head { display: flex; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.chapter-head .muted { font-size: 12px; }
.chapter-next { margin: 0; }
.stage { margin-left: 8px; padding: 2px 7px; border-radius: 99px; background: var(--bg-divider, #334155); font-size: 12px; }
button { justify-self: start; padding: 8px 12px; border: 1px solid var(--bg-divider, #334155); border-radius: 7px; background: var(--bg-secondary, #1e293b); color: var(--text-primary, #e2e8f0); cursor: pointer; }
button.primary { background: var(--color-primary, #3b82f6); border-color: var(--color-primary, #3b82f6); color: #fff; }
button:disabled { opacity: .5; cursor: default; }
</style>
