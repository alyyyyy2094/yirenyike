<script setup lang="ts">
import { vIndicator } from '@/motion'
import { STUDENT_LIBRARY, STUDENT_STUDY } from '@/router/paths'
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  Archive, ArrowLeft, Brain, ChartNoAxesCombined, FileText, RefreshCw, Sparkles, Target,
} from 'lucide-vue-next'
import ContractRoutePanel from '@/features/study-plan/ContractRoutePanel.vue'
import AbilityProfilePanel from '@/features/study-plan/AbilityProfilePanel.vue'
import EvidenceSnapshotPanel from '@/features/study-plan/EvidenceSnapshotPanel.vue'
import LearningMemoryPanel from '@/features/study-plan/LearningMemoryPanel.vue'
import StrategyAttributionPanel from '@/features/study-plan/StrategyAttributionPanel.vue'
import WeaknessProfilePanel from '@/features/study-plan/WeaknessProfilePanel.vue'
import { useStudyPlan } from '@/features/study-plan/useStudyPlan'

type TabKey = 'overview' | 'weakness' | 'strategy' | 'memory' | 'contract'
const tabs = [
  { key: 'overview' as const, label: '证据快照', icon: Archive, hint: '事实、观察与未知' },
  { key: 'weakness' as const, label: '弱点画像', icon: Target, hint: '待补、待验证与已解决' },
  { key: 'strategy' as const, label: '策略效果', icon: ChartNoAxesCombined, hint: '哪些讲法更有帮助' },
  { key: 'memory' as const, label: '学习记忆', icon: Brain, hint: '细节记忆与最近记录' },
  { key: 'contract' as const, label: '目标合同', icon: FileText, hint: '目标原话与成功证据' },
]
const route = useRoute()
const validTab = (value: unknown): value is TabKey =>
  typeof value === 'string' && tabs.some(tab => tab.key === value)
const activeTab = ref<TabKey>(validTab(route.query.tab) ? route.query.tab : 'overview')
const activeMeta = computed(() => tabs.find(tab => tab.key === activeTab.value) ?? tabs[0])
const aiResultOpen = ref(false)

const {
  router, courses, courseId, status, coursesLoading, statusError,
  explaining, explanation, explainError, evidence, evidenceLoading, evidenceError,
  loadCourses, loadStatus, loadEvidence, explainStatus,
} = useStudyPlan()

function selectTab(key: TabKey) {
  activeTab.value = key
  void router.replace({ query: { ...route.query, tab: key } })
}

function onCourseChange() {
  void Promise.allSettled([loadStatus(), loadEvidence()])
}

async function refresh() {
  await Promise.allSettled([loadStatus(), loadEvidence()])
}

async function explain() {
  aiResultOpen.value = true
  await explainStatus()
}

onMounted(async () => {
  await loadCourses()
  if (courseId.value) await Promise.allSettled([loadStatus(), loadEvidence()])
})
</script>

<template>
  <div class="aly-page evidence-page">
    <div class="aly-container evidence-shell">
      <header class="evidence-topbar course-heading">
        <div class="topbar-title">
          <button class="back-link" type="button" @click="router.push(STUDENT_STUDY)">
            <ArrowLeft :size="14" /> 返回课程学情
          </button>
          <h1>学习档案</h1>
          <p class="topbar-sub">浏览学习证据、薄弱点、策略、记忆与目标。</p>
        </div>
        <div class="topbar-actions">
          <label v-if="courses.length" class="course-select">
            <span>课程</span>
            <select v-model="courseId" @change="onCourseChange">
              <option v-for="course in courses" :key="course.course_id" :value="course.course_id">
                {{ course.course_name }}
              </option>
            </select>
          </label>
          <button class="aly-btn-ghost" type="button" :disabled="explaining || !status" @click="explain">
            <Sparkles :size="14" /> {{ explaining ? '生成中…' : 'AI 解释' }}
          </button>
          <button class="aly-btn-ghost" type="button" @click="refresh">
            <RefreshCw :size="14" /> 刷新
          </button>
        </div>
      </header>

      <section v-if="aiResultOpen" class="aly-panel ai-result-panel" aria-label="AI 解释课程学情">
        <div class="ai-result-head">
          <p class="ai-eyebrow mono"><Sparkles :size="13" /> AI 只读解释</p>
          <button class="ai-close" type="button" @click="aiResultOpen = false">收起</button>
        </div>
        <p v-if="explaining" class="ai-muted">正在生成…只把已有规则结论交给模型；不新增证据、不写评级或掌握度。</p>
        <p v-if="explanation" class="ai-result">{{ explanation.explanation }}</p>
        <p v-if="explainError" class="ai-error" role="alert">{{ explainError }}</p>
        <p v-if="statusError" class="ai-error" role="alert">{{ statusError }}</p>
      </section>

      <p v-if="statusError && !aiResultOpen" class="status-error" role="alert">{{ statusError }}</p>

      <section v-if="coursesLoading && !courses.length" class="aly-panel loading-state" role="status">
        <span class="loading-spinner" />
        <p>正在读取课程目录…</p>
      </section>

      <section v-else-if="!courses.length" class="aly-panel empty-state">
        <p>当前没有已就绪的课程目录。请先在知识库准备课程图谱与审核资源。</p>
        <router-link class="aly-btn-ghost" :to="STUDENT_LIBRARY">去知识库</router-link>
      </section>

      <template v-else>
        <nav v-indicator class="archive-tabs course-tabs" aria-label="学习档案分区">
          <button
            v-for="tab in tabs"
            :key="tab.key"
            type="button"
            class="archive-tab course-tab"
            :class="{ active: activeTab === tab.key }"
            :aria-pressed="activeTab === tab.key"
            @click="selectTab(tab.key)"
          >
            <component :is="tab.icon" :size="15" />
            <span>{{ tab.label }}</span>
            <small>{{ tab.hint }}</small>
          </button>
        </nav>

        <section class="archive-content" :aria-label="activeMeta.label">
          <template v-if="activeTab === 'overview'">
            <EvidenceSnapshotPanel
              :snapshot="evidence"
              :loading="evidenceLoading"
              :error="evidenceError"
              @retry="loadEvidence"
            />
            <AbilityProfilePanel :course-id="courseId" />
          </template>
          <WeaknessProfilePanel v-else-if="activeTab === 'weakness'" :course-id="courseId" />
          <StrategyAttributionPanel v-else-if="activeTab === 'strategy'" :course-id="courseId" />
          <LearningMemoryPanel v-else-if="activeTab === 'memory'" :course-id="courseId" />
          <ContractRoutePanel v-else-if="activeTab === 'contract'" :course-id="courseId" />
        </section>

        <footer class="evidence-foot">
          <span>档案只保留已有证据和只读建议；任务、判分和掌握度仍按原账本。</span>
          <button class="aly-btn-ghost" type="button" @click="router.push(STUDENT_STUDY)">
            <ArrowLeft :size="14" /> 回到课程学情
          </button>
        </footer>
      </template>
    </div>
  </div>
</template>

<style scoped lang="scss">
.evidence-page {
  padding-top: 24px;
}

.evidence-shell {
  gap: var(--section-gap);
}

.evidence-topbar {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  padding: 0 2px;
}

.back-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 0;
  margin-bottom: 8px;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-size: 11px;
}

.back-link:hover {
  color: var(--color-primary);
}

.topbar-title h1 {
  margin: 0;
  font-size: var(--page-heading-size);
  line-height: 1.25;
  font-weight: 800;
  color: var(--text-primary);
}

.topbar-sub {
  margin: 6px 0 0;
  max-width: 720px;
  font-size: 11px;
  line-height: 1.65;
  color: var(--text-tertiary);
}

.topbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.course-select {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--text-tertiary);
}

.course-select > span {
  flex: none;
  white-space: nowrap;
}

.course-select select {
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  padding: 6px 10px;
  background: var(--bg-content);
  color: var(--text-primary);
  font: inherit;
  font-size: 11px;
}

.ai-result-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px 16px;
}

.ai-result-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.ai-close {
  padding: 3px 8px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 10px;
  cursor: pointer;

  &:hover {
    color: var(--color-primary);
    border-color: var(--accent-border);
  }
}

.ai-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin: 0;
  font-size: 10px;
  letter-spacing: .06em;
  color: var(--color-primary);
}

.ai-muted {
  margin: 0;
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.6;
}

.ai-result,
.ai-error {
  margin: 0;
  padding: 0;
  font-size: 12px;
  line-height: 1.8;
  white-space: pre-wrap;
}

.ai-result {
  color: var(--text-secondary);
}

.ai-error {
  color: var(--red);
}

.status-error {
  margin: 0;
  padding: 8px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 45%, var(--bg-divider));
  border-radius: 10px;
  color: var(--red);
  font-size: 11px;
  line-height: 1.6;
}

.archive-tabs {
  display: flex;
  gap: 7px;
  flex-wrap: wrap;
  padding: 4px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  background: var(--bg-container);
}

.archive-tab {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 9px 12px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  text-align: left;
  transition: background .16s ease, border-color .16s ease, color .16s ease;
}

.archive-tab span {
  font-size: 12px;
  font-weight: 700;
}

.archive-tab small {
  font-size: 9px;
  color: var(--text-tertiary);
}

.archive-tab:hover {
  background: var(--bg-content);
}

.archive-tab.active {
  border-color: var(--accent-border);
  background: var(--accent-soft);
  color: var(--color-primary);
}

.archive-tab.active small {
  color: var(--text-secondary);
}

.archive-content {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.evidence-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 14px 2px 8px;
  border-top: 1px dashed var(--bg-divider);
}

.evidence-foot span {
  font-size: 10px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.loading-state {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 28px 20px;
  color: var(--text-secondary);
  font-size: 12px;
}

.loading-spinner {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: 2px solid var(--bg-divider);
  border-top-color: var(--color-primary);
  animation: evidence-spin .9s linear infinite;
}

@keyframes evidence-spin {
  to { transform: rotate(360deg); }
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 40px 20px;
  color: var(--text-secondary);
  text-align: center;
}

@media (max-width: 720px) {
  .evidence-page {
    padding-inline: var(--page-gutter);
  }

  .evidence-topbar {
    align-items: flex-start;
  }

  .topbar-actions {
    width: 100%;
  }

  .course-select {
    flex: 1;
  }

  .course-select select {
    width: 100%;
  }

  .ai-result-panel {
    padding: 12px 14px;
  }

  .archive-tabs {
    flex-wrap: nowrap;
    overflow-x: auto;
    mask-image: linear-gradient(to right, #000 calc(100% - 28px), transparent);
    -webkit-mask-image: linear-gradient(to right, #000 calc(100% - 28px), transparent);
  }

  .archive-tab {
    flex: 0 0 auto;
  }

  .archive-tab small {
    display: none;
  }

  .evidence-foot .aly-btn-ghost {
    width: 100%;
    justify-content: center;
  }
}
.archive-content > *, .ai-result-panel { animation: rise var(--motion-base) var(--out); }
.ai-result { max-width: 46em; line-height: 1.8; }
</style>
