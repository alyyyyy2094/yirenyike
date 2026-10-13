<script setup lang="ts">
/**
 * 覆盖分析 —— 题库覆盖缺口全景（M1 只读）+ 缺口补题（M2 双锚定）。
 * 三档口径 = "有题"：红=零题 / 黄=1~2 题 / 绿≥3 题——与掌握度染色同视觉语言但
 * 语义不同（题源口径，图例明牌）；章节聚合后端按"包含"边层级并集。
 * 缺口补题：教材切片锚内容 + 同课程近题锚风格 → 草稿勾选确认 → ingest 落库
 * （服务端二次净化；kg_node_name 服务端强制为缺口节点）。
 * 数据接口：/practice/coverage、/practice/questions/coverage-generate（+共用 ingest）。
 */
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  fetchCourses,
  fetchCoverage,
  generateCoverageQuestions,
  ingestQuestions,
  type CoverageResponse,
  type QuestionDraft,
} from '@/api/practice'

const loading = ref(true)
const courseId = ref<number | null>(null)
const coverage = ref<CoverageResponse | null>(null)

const TIER_LABEL: Record<string, string> = { uncovered: '零题', thin: '偏薄', covered: '已覆盖' }

/** 最痛缺口取前 10（后端已按"有作答且掌握<0.3 置顶"排好） */
const topGaps = computed(() => (coverage.value?.priority_gaps ?? []).slice(0, 10))
const expandedChapters = ref<Set<string>>(new Set())

function toggleChapter(name: string) {
  if (expandedChapters.value.has(name)) {
    expandedChapters.value.delete(name)
  } else {
    expandedChapters.value.add(name)
  }
}

onMounted(async () => {
  try {
    const courses = await fetchCourses()
    if (!courses.length) {
      loading.value = false
      return
    }
    courseId.value = courses[0].course_id
    await refresh()
  } catch {
    ElMessage.error('获取覆盖分析失败')
  } finally {
    loading.value = false
  }
})

async function refresh() {
  if (courseId.value == null) return
  coverage.value = await fetchCoverage(courseId.value)
  // 默认展开有缺口的章节（前 4 个），已覆盖满的章收起
  expandedChapters.value = new Set(
    (coverage.value?.chapters ?? [])
      .filter((c) => c.uncovered > 0)
      .slice(0, 4)
      .map((c) => c.name),
  )
}

// ---------- 缺口补题（确认制） ----------
const dialogVisible = ref(false)
const gapNode = ref('')
const gapCount = ref(3)
const generating = ref(false)
const drafts = ref<QuestionDraft[]>([])
const checked = ref<boolean[]>([])
const sources = ref<{ chapter_path: string | null; source: string | null }[]>([])

function openGenerate(nodeName: string) {
  gapNode.value = nodeName
  gapCount.value = 3
  drafts.value = []
  sources.value = []
  dialogVisible.value = true
}

async function runGenerate() {
  if (courseId.value == null) return
  generating.value = true
  drafts.value = []
  sources.value = []
  try {
    const resp = await generateCoverageQuestions(courseId.value, gapNode.value, gapCount.value)
    drafts.value = resp.drafts
    checked.value = resp.drafts.map(() => true)
    sources.value = resp.sources
    if (!resp.drafts.length) ElMessage.warning('生成失败，请重试')
  } catch {
    ElMessage.error('生成失败（AI 服务不可用或该知识点无教材切片），请重试')
  } finally {
    generating.value = false
  }
}

const TYPE_LABEL: Record<string, string> = {
  single_choice: '单选', multiple_choice: '多选', true_false: '判断',
  fill_blank: '填空', Q_A: '简答', Fill_blanks: '填空',
}

const ingesting = ref(false)

async function confirmIngest() {
  if (courseId.value == null) return
  const chosen = drafts.value.filter((_, i) => checked.value[i])
  if (!chosen.length) {
    ElMessage.warning('先勾选要入库的草稿')
    return
  }
  ingesting.value = true
  try {
    const resp = await ingestQuestions(chosen, courseId.value)
    ElMessage.success(`已入库 ${resp.ingested} 道「${gapNode.value}」题目，即刻可练`)
    const warnCount = resp.warnings?.length ?? 0
    if (warnCount) {
      ElMessage.warning(`${warnCount} 处选项规范提醒，可在题库中复核`)
    }
    dialogVisible.value = false
    await refresh()
  } catch {
    ElMessage.error('入库失败，请重试')
  } finally {
    ingesting.value = false
  }
}
</script>

<template>
  <div class="coverage-panel">
    <!-- 图例与口径明牌 -->
    <div class="legend-row">
      <span class="legend-item"><span class="dot red"></span>零题</span>
      <span class="legend-item"><span class="dot yellow"></span>1~2 题</span>
      <span class="legend-item"><span class="dot green"></span>≥3 题</span>
      <span class="legend-note">覆盖 = 有题，仅代表题源存在，不反映题目质量；缺口随图谱/题库变化实时查询</span>
    </div>

    <div v-if="loading" class="aly-empty"><span>正在分析…</span></div>

    <div v-else-if="!courseId" class="aly-empty">
      <span>还没有学科课程——先在知识库建立基准图谱并绑定课程</span>
    </div>

    <div v-else-if="coverage && !coverage.graph_available" class="aly-empty">
      <span>课程未绑定基准图或图服务不可用，无法分析覆盖</span>
    </div>

    <template v-else-if="coverage">
      <!-- 总览 -->
      <div class="summary-row">
        <div class="stat-block">
          <span class="stat-num">{{ coverage.summary.total_nodes }}</span>
          <span class="stat-label">知识点</span>
        </div>
        <div class="stat-block red">
          <span class="stat-num">{{ coverage.summary.uncovered }}</span>
          <span class="stat-label">零题缺口</span>
        </div>
        <div class="stat-block yellow">
          <span class="stat-num">{{ coverage.summary.thin }}</span>
          <span class="stat-label">偏薄（1~2 题）</span>
        </div>
        <div class="stat-block green">
          <span class="stat-num">{{ coverage.summary.covered }}</span>
          <span class="stat-label">已覆盖（≥3 题）</span>
        </div>
      </div>

      <!-- 最痛缺口（有作答且掌握低且无题 → 个性化链路对该点失效） -->
      <section v-if="topGaps.length" class="gap-section">
        <h3 class="section-title">最痛缺口 <span class="section-sub">学过但掌握低且没题练——推荐/组卷/复习对该点失效</span></h3>
        <div class="gap-list">
          <div v-for="g in topGaps" :key="g.kg_node_name" class="gap-row">
            <span class="dot red"></span>
            <span class="gap-name">{{ g.kg_node_name }}</span>
            <span class="gap-chapter">{{ g.chapter }}</span>
            <span v-if="g.mastery !== null" class="gap-mastery mono">掌握 {{ Math.round(g.mastery * 100) }}%</span>
            <button class="aly-btn gap-btn" @click="openGenerate(g.kg_node_name)">AI 出题</button>
          </div>
        </div>
      </section>

      <!-- 按章分组全景 -->
      <section class="chapters">
        <h3 class="section-title">按章覆盖</h3>
        <div v-for="ch in coverage.chapters" :key="ch.name" class="chapter-block">
          <button class="chapter-head" @click="toggleChapter(ch.name)">
            <span class="chapter-arrow">{{ expandedChapters.has(ch.name) ? '▾' : '▸' }}</span>
            <span class="chapter-name">{{ ch.name }}</span>
            <span class="chapter-stat mono" :class="{ bad: ch.uncovered > 0 }">
              缺口 {{ ch.uncovered }} / {{ ch.total_nodes }}
            </span>
          </button>
          <div v-if="expandedChapters.has(ch.name)" class="node-list">
            <div v-for="n in ch.nodes" :key="n.kg_node_name" class="node-row" :class="n.tier">
              <span class="dot" :class="n.tier === 'uncovered' ? 'red' : n.tier === 'thin' ? 'yellow' : 'green'"></span>
              <span class="node-name" :title="n.kg_node_name">{{ n.kg_node_name }}</span>
              <span class="node-count mono">{{ n.question_count }} 题</span>
              <span class="node-mastery mono">{{ n.mastery !== null ? `掌握 ${Math.round(n.mastery * 100)}%` : '' }}</span>
              <button
                v-if="n.tier !== 'covered'"
                class="aly-btn-ghost node-btn"
                @click="openGenerate(n.kg_node_name)"
              >AI 出题</button>
            </div>
          </div>
        </div>
      </section>

      <!-- 缺口补题 dialog（确认制：草稿勾选 → ingest 二次净化落库） -->
      <el-dialog v-model="dialogVisible" :title="`缺口补题 · ${gapNode}`" width="680px" append-to-body>
        <p class="ai-note">
          双锚定生成：内容限定在该知识点的教材切片，风格参考本课程已有题；挂接固定为「{{ gapNode }}」。
          LLM 只产草稿，<b>请逐题核对后再入库</b>。
        </p>
        <div class="ai-row">
          <span class="ai-label">数量</span>
          <el-input-number v-model="gapCount" :min="1" :max="5" size="small" />
          <button class="aly-btn" :disabled="generating" @click="runGenerate">
            {{ generating ? '生成中…（LLM 出题较慢）' : '生成草稿' }}
          </button>
          <span v-if="sources.length" class="ai-src mono">
            锚定切片：{{ sources.map(s => s.chapter_path || s.source).join('；') }}
          </span>
        </div>

        <template v-if="drafts.length">
          <div class="ai-drafts">
            <label v-for="(d, i) in drafts" :key="i" class="ai-draft">
              <input v-model="checked[i]" type="checkbox" />
              <div class="draft-body">
                <div class="draft-head">
                  <span class="draft-type">{{ TYPE_LABEL[d.question_type] ?? d.question_type }}</span>
                  <span class="draft-diff">难度 {{ d.question_difficulty }}</span>
                  <span class="draft-node">挂接「{{ d.kg_node_name }}」</span>
                </div>
                <p class="draft-desc">{{ d.question_description }}</p>
                <p v-if="d.question_options?.length" class="draft-options mono">{{ d.question_options.join('　') }}</p>
                <p class="draft-answer">答案：{{ d.question_answer }}</p>
                <p v-if="d.question_explanation" class="draft-expl">{{ d.question_explanation }}</p>
              </div>
            </label>
          </div>
          <div class="settle-actions">
            <button class="aly-btn" :disabled="ingesting" @click="confirmIngest">
              {{ ingesting ? '入库中…' : `确认入库（${checked.filter(Boolean).length} 道）` }}
            </button>
          </div>
        </template>
      </el-dialog>
    </template>
  </div>
</template>

<style scoped lang="scss">
.legend-row {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 16px;
  flex-wrap: wrap;

  .legend-item {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    color: var(--text-tertiary);
  }

  .legend-note {
    font-size: 11px;
    color: var(--text-tertiary);
    opacity: 0.85;
  }
}

.dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  display: inline-block;
  flex-shrink: 0;

  &.red { background: var(--red); }
  &.yellow { background: #e6a23c; }
  &.green { background: var(--green); }
}

.summary-row {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  margin-bottom: 18px;
}

.stat-block {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: center;

  .stat-num {
    font-size: 22px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .stat-label {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  &.red .stat-num { color: var(--red); }
  &.yellow .stat-num { color: #e6a23c; }
  &.green .stat-num { color: var(--green); }
}

.section-title {
  margin: 0 0 10px;
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);

  .section-sub {
    margin-left: 8px;
    font-size: 11px;
    font-weight: 400;
    color: var(--text-tertiary);
  }
}

.gap-section {
  margin-bottom: 20px;
}

.gap-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.gap-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);

  .gap-name {
    font-size: 13px;
    font-weight: 600;
    color: var(--text-primary);
  }

  .gap-chapter {
    flex: 1;
    font-size: 11px;
    color: var(--text-tertiary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .gap-mastery {
    font-size: 11px;
    color: var(--red);
  }

  .gap-btn {
    font-size: 11px;
    padding: 4px 10px;
  }
}

.chapter-block {
  margin-bottom: 10px;
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  overflow: hidden;
}

.chapter-head {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border: none;
  background: transparent;
  cursor: pointer;
  text-align: left;

  .chapter-arrow {
    color: var(--text-tertiary);
    font-size: 12px;
  }

  .chapter-name {
    flex: 1;
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .chapter-stat {
    font-size: 11px;
    color: var(--text-tertiary);

    &.bad { color: var(--red); }
  }
}

.node-list {
  border-top: 1px dashed var(--bg-divider);
  padding: 4px 12px 8px;
}

.node-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 5px 0;

  .node-name {
    flex: 1;
    font-size: 12px;
    color: var(--text-primary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .node-count {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .node-mastery {
    width: 76px;
    font-size: 11px;
    color: var(--text-tertiary);
    text-align: right;
  }

  .node-btn {
    font-size: 11px;
    padding: 2px 8px;
  }

  &.uncovered .node-name { color: var(--red); }
}

// AI dialog
.ai-note {
  margin: 0 0 10px;
  font-size: 12px;
  color: var(--text-tertiary);

  b { color: var(--red); }
}

.ai-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;

  .ai-label {
    font-size: 12px;
    color: var(--text-tertiary);
  }

  .ai-src {
    font-size: 11px;
    color: var(--text-tertiary);
    word-break: break-all;
  }
}

.ai-drafts {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 380px;
  overflow-y: auto;
  margin-bottom: 12px;
}

.ai-draft {
  display: flex;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  cursor: pointer;

  input { align-self: flex-start; margin-top: 3px; }

  .draft-body { flex: 1; }

  .draft-head {
    display: flex;
    gap: 10px;
    margin-bottom: 4px;

    .draft-type {
      font-size: 11px;
      font-weight: 700;
      color: var(--color-primary);
    }

    .draft-diff, .draft-node {
      font-size: 11px;
      color: var(--text-tertiary);
    }
  }

  .draft-desc {
    margin: 0 0 4px;
    font-size: 13px;
    color: var(--text-primary);
  }

  .draft-options {
    margin: 0 0 4px;
    font-size: 12px;
    color: var(--text-primary);
    opacity: 0.9;
  }

  .draft-answer {
    margin: 0 0 2px;
    font-size: 12px;
    color: var(--green);
  }

  .draft-expl {
    margin: 0;
    font-size: 11px;
    color: var(--text-tertiary);
  }
}

.settle-actions {
  display: flex;
  gap: 10px;
}
</style>
