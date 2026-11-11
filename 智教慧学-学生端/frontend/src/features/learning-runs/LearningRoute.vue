<script setup lang="ts">
import { Map as MapIcon } from 'lucide-vue-next'
import CourseRoutePanel from './CourseRoutePanel.vue'
import { useLearningWorkspaceContext } from './workspaceContext'

defineProps<{ mode: 'discover' | 'execute' }>()
const ws = useLearningWorkspaceContext()
const {
  route, goalSession, goalScope, chapterQuery, chapterSummary, chapterLoading, chapterError,
  loadChapterSummary, minutes, courseId, disabled, chapterActionLabels,
  chapterProgressLabels, chapterVerificationLabels, chapterReasonLabels, chapterEvidenceText,
  chapterReadinessText, startChapterStep, startRouteNext, diagnoseChapterStep,
  sectionDiagnosisLoading, diagnosisSectionUid, courseRoute, courseRouteLoading, courseRouteError,
  refreshCourseRoute, viewCourseChapter, startCourseStep, scopeSequence, sequenceStatus,
  sequenceRun, startSequenceStep, currentRun, modeLabels,
} = ws

const activityState: Record<string, string> = {
  completed: '已完成', replaced: '已换题', in_progress: '当前活动', pending: '待完成',
}
</script>

<template>
  <div class="learning-route">
    <template v-if="mode === 'discover'">
      <template v-if="!goalSession?.plan">
        <section class="ws-card chapter-route-card" aria-label="章节学习路线">
        <div class="ws-card-head">
          <div>
            <p class="ws-eyebrow"><MapIcon :size="13" /> 学习路线</p>
            <h2>章节学习清单</h2>
          </div>
          <router-link v-if="route.query.chapter" class="ws-link" to="/student/knowledge">返回教材目录</router-link>
        </div>
        <p class="ws-muted">查看一章的小节就绪、本人证据与推荐顺序；每次只创建一个单节任务，不生成跨节巨型任务。</p>
        <div class="form-row">
          <input v-model="chapterQuery" maxlength="120" placeholder="例如：第6章 图 / 图这一章" aria-label="章节名称" />
          <button :disabled="chapterLoading || !courseId || !chapterQuery.trim()" @click="loadChapterSummary()">
            {{ chapterLoading ? '正在读取…' : '查看章节序列' }}
          </button>
        </div>
        <p v-if="chapterError" class="ws-note ws-danger">{{ chapterError }}</p>
        <template v-if="chapterSummary">
          <h3>{{ chapterSummary.chapter_name || chapterSummary.message }}</h3>
          <p v-if="chapterSummary.status !== 'resolved'" class="ws-muted">{{ chapterSummary.message }}</p>
          <div v-if="chapterSummary.status !== 'resolved' && chapterSummary.options.length" class="ws-target-list">
            <button v-for="option in chapterSummary.options" :key="option.section_uid" @click="chapterQuery = option.section_name; loadChapterSummary()">
              {{ option.section_name }}
            </button>
          </div>
          <template v-if="chapterSummary.status === 'resolved'">
            <p class="chapter-progress" role="status">
              已完成 {{ chapterSummary.progress.completed }} / {{ chapterSummary.progress.total }} · 进行中 {{ chapterSummary.progress.in_progress }} · 未开始 {{ chapterSummary.progress.not_started }}；独立验证通过 {{ chapterSummary.progress.verified }}。
              推荐顺序：进行中 → 薄弱/到期 → 未开始 → 已完成。
            </p>
            <div v-if="chapterSummary.route" class="ws-note chapter-route">
              <h4>学习路线</h4>
              <p class="ws-muted">{{ chapterSummary.route.message }} 按每次 {{ chapterSummary.route.minutes_per_session }} 分钟估算，共 {{ chapterSummary.route.total_minutes }} 分钟，约 {{ chapterSummary.route.estimated_sessions }} 次。</p>
              <ol>
                <li v-for="phase in chapterSummary.route.phases" :key="phase.phase_id">
                  <strong>{{ phase.title }}</strong>（{{ phase.total_minutes }} 分钟）<span class="ws-muted">{{ phase.reason }} 阶段目标：{{ phase.milestone }}</span>
                </li>
              </ol>
              <button v-if="chapterSummary.route.next_step" class="ws-btn primary" :disabled="disabled || !courseId" @click="startRouteNext">
                开始路线下一步：{{ chapterSummary.route.next_step.section_name }}（{{ chapterActionLabels[chapterSummary.route.next_step.action] }}）
              </button>
            </div>
            <p v-if="!chapterSummary.sequence.length" class="ws-muted">本章暂无可安排的小节。</p>
            <div v-for="step in chapterSummary.sequence" :key="step.section_uid" class="chapter-row" :class="{ recommended: step.order === 1 }">
              <div class="chapter-main">
                <strong><span class="chapter-order">{{ step.order }}</span>{{ step.section_name }}<span class="chapter-state">{{ chapterProgressLabels[step.progress.status] }} · {{ chapterVerificationLabels[step.progress.verification_status] }}</span></strong>
                <small>{{ chapterEvidenceText(step.section_uid) }}</small>
                <small>{{ chapterReadinessText(step.section_uid) }}</small>
                <small>推荐理由：{{ chapterReasonLabels[step.reason] }}<template v-if="step.priority"> · 优先级 {{ step.priority }}</template></small>
              </div>
              <div class="ws-actions">
                <button :disabled="disabled || !courseId || sectionDiagnosisLoading" @click="diagnoseChapterStep(step)">
                  {{ sectionDiagnosisLoading && diagnosisSectionUid === step.section_uid ? '正在诊断…' : '诊断本节' }}
                </button>
                <button :disabled="disabled || !courseId" @click="startChapterStep(step)">{{ chapterActionLabels[step.action] }}</button>
              </div>
            </div>
            <p class="ws-muted">“继续本节”回到已保存任务；其他按钮会按该小节 UID 新建一个单节任务，确认安排后再开始。</p>
          </template>
        </template>
      </section>

      <CourseRoutePanel v-if="goalScope?.status === 'resolved' && (goalScope.kind === 'course' || goalScope.kind === 'chapters') && courseRoute"
        :route="courseRoute" :title="goalScope.kind === 'chapters' ? '多章学习路线' : '整门课学习路线'" :disabled="disabled"
        @start="startCourseStep" @view-chapter="viewCourseChapter" />
      <section v-if="goalScope?.status === 'resolved' && (goalScope.kind === 'course' || goalScope.kind === 'chapters') && (courseRouteLoading || courseRouteError)" class="ws-card">
        <p v-if="courseRouteLoading" class="ws-muted" role="status">正在生成课程路线…</p>
        <p v-if="courseRouteError" class="ws-note ws-danger">{{ courseRouteError }}</p>
        <button v-if="courseRouteError" :disabled="courseRouteLoading" @click="refreshCourseRoute">重试读取课程路线</button>
      </section>

      <section v-if="scopeSequence.length" class="ws-card sequence-route" aria-label="顺序学习目标">
        <p class="ws-eyebrow">顺序路线</p>
        <p class="ws-muted">{{ goalScope?.message }} 每步仍是单节任务，按顺序推进。</p>
        <ol>
          <li v-for="(option, index) in scopeSequence" :key="option.uid">
            <span>{{ index + 1 }}. {{ option.name }}</span>
            <small class="ws-muted">{{ sequenceStatus(option.uid) }}</small>
            <button :disabled="disabled || !courseId" @click="startSequenceStep(option)">
              {{ sequenceRun(option.uid) ? '继续/查看' : '开始本节' }}
            </button>
          </li>
        </ol>
      </section>
      </template>

      <section v-else class="ws-card goal-route-placeholder">
        <p class="ws-eyebrow"><MapIcon :size="13" /> 学习路线</p>
        <h2>{{ goalSession?.confirmed ? '目标已确认' : '确认目标后查看逐节路线' }}</h2>
        <p class="ws-muted">
          {{ goalSession?.confirmed ? '逐节路线与“开始路线下一步”在左侧目标卡中；确认后可直接开始下一步。' : '左侧目标卡已生成安排。核对范围、方法和完成依据并确认后，这里会显示审核路线与下一步；确认前不展示旧的章节清单。' }}
        </p>
      </section>
    </template>

    <template v-else>
      <section v-if="currentRun" class="ws-card run-steps-card" aria-label="本次任务步骤">
        <div class="ws-card-head">
          <div>
            <p class="ws-eyebrow">本次任务</p>
            <h2>路线与进度</h2>
          </div>
          <span class="ws-badge">{{ currentRun.activities.filter(item => item.status === 'completed').length }} / {{ currentRun.activities.length }}</span>
        </div>
        <ol class="run-steps">
          <li v-for="activity in currentRun.activities" :key="activity.id" :class="[activity.status, { current: activity.id === currentRun.current_activity_id }]">
            <span class="step-dot" aria-hidden="true" />
            <div>
              <strong>{{ activity.title }}</strong>
              <small>{{ modeLabels[activity.mode] }} · {{ activityState[activity.status] ?? activity.status }}</small>
            </div>
          </li>
        </ol>
        <p class="ws-muted">当前活动在右侧专注区完成；诊断与辅导从当前活动打开，不打断学习。</p>
      </section>
      <section v-else-if="!goalSession" class="ws-card">
        <p class="ws-muted">确认目标后会在这里显示本次任务步骤。</p>
      </section>
    </template>
  </div>
</template>
