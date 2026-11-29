<script setup lang="ts">
/**
 * 错题共性 —— 文本型状态输入（输入与消费思路·输入 4）。
 * 单题是噪声，共性才是信号。客观统计"当前错几道"（每题最后保存的判分），
 * 不统计作答次数、不做时间趋势；LLM 误区归纳为可选增强（手动触发，
 * 软证据明牌仅供参考，不落库、不影响统计与掌握度）。
 */
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { fetchMistakePatterns, fetchMistakeInsight, fetchMistakePatternBook, confirmMistakePattern, patchMistakePattern, removeMistakePattern, type MistakePattern, type MistakeInsightItem, type MistakePatternEntry } from '@/api/mistakes'
import { formatUtcDate } from '@/utils/datetime'

const router = useRouter()

const loading = ref(false)
const errorText = ref('')
const totalWrong = ref(0)
const totalPatterns = ref(0)
const basis = ref('')
const items = ref<MistakePattern[]>([])

// ---- LLM 误区归纳（软证据）：手动触发，按知识点匹配展示 ----
const insightLoading = ref(false)
const insightMap = ref<Map<string, MistakeInsightItem>>(new Map())
const insightNote = ref('')

// ---- 共性本（确认制落库；与卡点同纪律，按账号隔离） ----
const bookLoading = ref(false)
const bookItems = ref<MistakePatternEntry[]>([])
const savingKey = ref('')

const insightFor = (p: MistakePattern): MistakeInsightItem | undefined =>
  (p.node_name ? insightMap.value.get(p.node_name) : undefined)

/** 条目主粒度＝知识点×题型；题型取该知识点当前错题里最多的那类 */
function dominantType(p: MistakePattern): string | null {
  const entries = Object.entries(p.question_type_counts)
  if (entries.length === 0) return null
  return entries.sort((a, b) => b[1] - a[1])[0][0]
}

/** 与后端 active_entries 的幂等键一致的展示键（图+知识点+题型） */
function entryKey(kgId: number | null, nodeName: string | null, qtype: string | null): string {
  return `${kgId ?? ''}:${nodeName ?? ''}:${qtype ?? ''}`
}

function patternKey(p: MistakePattern): string {
  return entryKey(p.kg_id, p.node_name, dominantType(p))
}

function bookHas(p: MistakePattern): boolean {
  return bookItems.value.some(b => b.status === 'active' && entryKey(b.kg_id, b.kg_node_name, b.question_type) === patternKey(p))
}

async function confirmInsight(p: MistakePattern) {
  const insight = insightFor(p)
  if (!insight) return
  const key = patternKey(p)
  if (savingKey.value) return
  savingKey.value = key
  // kg_id 与 node_name 必须成对（后端校验）；缺一即作为"未关联"共性保存（不参与对话注入）。
  const paired = p.kg_id != null && p.node_name != null
  try {
    await confirmMistakePattern({
      confirmed: true,
      description: insight.mistake,
      suggestion: insight.suggestion,
      evidence: p.summary,
      question_type: dominantType(p),
      kg_id: paired ? p.kg_id : null,
      node_name: paired ? p.node_name : null,
      course_id: p.course_id ?? null,
    })
    ElMessage.success('已记入共性本')
    await loadBook()
  } catch (err: any) {
    ElMessage.error(extractError(err, '记入共性本失败，请稍后重试'))
  } finally {
    savingKey.value = ''
  }
}

async function loadBook() {
  bookLoading.value = true
  try {
    const data = await fetchMistakePatternBook()
    bookItems.value = data.items
  } catch (err) {
    // 共性本是增强项：读取失败安静降级，不阻断错题统计主体
    console.error('读取共性本失败:', err)
  } finally {
    bookLoading.value = false
  }
}

async function toggleEntry(b: MistakePatternEntry) {
  try {
    await patchMistakePattern(b.id, { status: b.status === 'resolved' ? 'active' : 'resolved' })
    await loadBook()
  } catch (err: any) {
    ElMessage.error(extractError(err, '更新共性条目失败'))
  }
}

async function removeEntry(b: MistakePatternEntry) {
  try {
    await removeMistakePattern(b.id)
    await loadBook()
  } catch (err: any) {
    ElMessage.error(extractError(err, '移除共性条目失败'))
  }
}

async function requestInsight() {
  if (insightLoading.value || items.value.length === 0) return
  insightLoading.value = true
  insightNote.value = ''
  try {
    const data = await fetchMistakeInsight()
    insightMap.value = new Map(data.insights.map(i => [i.node_name, i]))
    if (data.insights.length === 0) {
      insightNote.value = data.detail_count > 0
        ? 'AI 未能从当前错题中归纳出共性误区（证据不足时不硬凑）'
        : '当前没有错题，无需归纳'
    }
  } catch (err: any) {
    const detail = err?.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '误区归纳失败，请稍后重试')
  } finally {
    insightLoading.value = false
  }
}

/** 再练一组：带该知识点进刷题流（未做优先 + 错题重现，与"重练本章"同款通道） */
function practiceOne(p: MistakePattern) {
  if (!p.node_name || !p.course_id) return
  router.push({
    path: '/student/practice/panel',
    query: { mode: 'flow', module: String(p.course_id), names: p.node_name },
  })
}

const TYPE_LABELS: Record<string, string> = {
  single_choice: '单选',
  multi_choice: '多选',
  true_false: '判断',
  fill_blank: '填空',
  Q_A: '简答',
  unknown: '未知',
}
const typeLabel = (t: string) => TYPE_LABELS[t] ?? t

const typeChips = (p: MistakePattern) =>
  Object.entries(p.question_type_counts)
    .map(([t, n]) => `${typeLabel(t)} ${n}`)
    .join(' · ')

/** 记录创建时间只展示日期——接口明确该字段不可用于推断趋势；created_at 为 UTC 存储，转本地日期 */
const formatRecordedAt = (iso: string | null) => formatUtcDate(iso)

/** 提取 FastAPI 错误 detail 为可读消息（惯例同 Dashboard） */
const extractError = (err: any, fallback: string): string => {
  const detail = err?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((d: any) => d.msg || JSON.stringify(d)).join('；')
  }
  return err?.message || fallback
}

const load = async () => {
  loading.value = true
  errorText.value = ''
  try {
    const data = await fetchMistakePatterns()
    totalWrong.value = data.total_wrong_questions
    totalPatterns.value = data.total_patterns
    basis.value = data.basis
    items.value = data.items
    // 客观统计刷新后旧归纳过期
    insightMap.value = new Map()
    insightNote.value = ''
  } catch (err: any) {
    console.error('获取错题统计失败:', err)
    // 401 由请求层统一清除 token 并跳登录页，这里兜接口/网络错误
    errorText.value = extractError(err, '获取错题统计失败，请稍后重试')
    ElMessage.error(errorText.value)
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  load()
  loadBook()
})
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <header class="page-head">
        <div>
          <h1 class="page-title">错题共性</h1>
          <p class="page-sub">
            按"每道题最后保存的判分"统计当前错几道；「AI 归纳误区」为可选参考，不影响统计。
          </p>
        </div>
      </header>

      <!-- 加载态 -->
      <section v-if="loading" class="section">
        <div class="aly-empty"><span>正在获取错题统计…</span></div>
      </section>

      <!-- 错误态：401 已由请求层跳登录，这里兜接口/网络错误并可重试 -->
      <section v-else-if="errorText" class="section">
        <div class="error-box">
          <span>{{ errorText }}</span>
          <button class="aly-btn-ghost" @click="load">重试</button>
        </div>
      </section>

      <template v-else>
        <!-- 统计卡：口径 = 当前不同错题数 -->
        <section class="stat-row">
          <div class="stat-card">
            <div class="stat-num mono">{{ totalWrong }}</div>
            <div class="stat-label">当前错题（道）</div>
          </div>
          <div class="stat-card">
            <div class="stat-num mono">{{ totalPatterns }}</div>
            <div class="stat-label">涉及知识点（个）</div>
          </div>
        </section>

        <!-- 空状态 -->
        <section v-if="items.length === 0" class="section">
          <div class="aly-empty">
            <span>当前没有错题，继续保持！历史作答可在「题目练习」的做题记录中按学科查看。</span>
          </div>
        </section>

        <!-- 薄弱知识点条目（按当前错题数降序，后端已排序） -->
        <section v-else class="section">
          <div class="section-head">
            <div class="aly-section-title">薄弱知识点</div>
            <button
              class="aly-btn-ghost"
              :disabled="insightLoading"
              title="按知识点归纳当前错题暴露的共性理解偏差（LLM，仅供参考）"
              @click="requestInsight"
            >
              {{ insightLoading ? '归纳中…' : (insightMap.size > 0 ? '重新归纳' : 'AI 归纳误区') }}
            </button>
          </div>
          <p v-if="insightNote" class="hint-line">{{ insightNote }}</p>
          <ul class="pattern-list">
            <li
              v-for="p in items"
              :key="`${p.course_id}-${p.kg_id}-${p.node_name ?? 'none'}`"
              class="pattern-row"
            >
              <div class="row-line" :title="p.summary">
                <span class="p-node">{{ p.node_name ?? '未关联知识点' }}</span>
                <span class="aly-badge aly-badge-accent">{{ typeChips(p) }}</span>
                <span class="p-count mono">当前错 {{ p.wrong_question_count }} 道</span>
                <span v-if="formatRecordedAt(p.last_recorded_at)" class="p-recorded">
                  记录于 {{ formatRecordedAt(p.last_recorded_at) }}
                </span>
                <button
                  class="aly-btn-ghost act"
                  :disabled="!p.node_name"
                  :title="p.node_name ? '按该知识点进刷题流（未做优先 + 错题重现）' : '未关联知识点，无抽题范围'"
                  @click="practiceOne(p)"
                >
                  再练一组 →
                </button>
                <RouterLink v-if="p.course_id && p.node_name" class="aly-btn-ghost"
                  :to="{ path: '/student/evidence', query: { course_id: p.course_id, topic: p.node_name } }">查知识点回练</RouterLink>
              </div>
              <div v-if="insightFor(p)" class="insight-box">
                <span class="insight-tag">AI 归纳 · 仅供参考</span>
                <p class="insight-line"><span class="insight-label">误区</span>{{ insightFor(p)!.mistake }}</p>
                <p v-if="insightFor(p)!.suggestion" class="insight-line">
                  <span class="insight-label">建议</span>{{ insightFor(p)!.suggestion }}
                </p>
                <div class="insight-actions">
                  <button
                    class="aly-btn-ghost act"
                    :disabled="savingKey === patternKey(p)"
                    title="把这条共性记入共性本，之后对话会针对性纠正（软证据，不计入掌握度）"
                    @click="confirmInsight(p)"
                  >
                    {{ savingKey === patternKey(p) ? '记入中…' : (bookHas(p) ? '更新共性本' : '记入共性本') }}
                  </button>
                </div>
              </div>
            </li>
          </ul>
          <p class="hint-line">
            原始错题可在「题目练习 → 做题记录」中按章查看；AI 归纳仅供参考，不计入掌握度。
          </p>
        </section>

        <!-- 共性本（确认制落库；随对话注入影响讲法，软证据不进掌握度） -->
        <section class="section">
          <div class="section-head">
            <div class="aly-section-title">共性本（已记录）</div>
            <span class="hint-line">确认后落库，对话会针对性纠正；不计入掌握度</span>
          </div>
          <div v-if="bookLoading" class="aly-empty"><span>正在读取共性本…</span></div>
          <div v-else-if="bookItems.length === 0" class="aly-empty">
            <span>还没有记录的共性条目——在上方「AI 归纳误区」的结果里点「记入共性本」。</span>
          </div>
          <ul v-else class="pattern-list">
            <li
              v-for="b in bookItems"
              :key="b.id"
              class="pattern-row"
              :class="{ 'is-resolved': b.status === 'resolved' }"
            >
              <div class="row-line">
                <span class="p-node">{{ b.kg_node_name ?? '未关联知识点' }}</span>
                <span v-if="b.question_type" class="aly-badge aly-badge-accent">{{ typeLabel(b.question_type) }}</span>
                <span class="p-count" :class="{ 'is-resolved': b.status === 'resolved' }">
                  {{ b.status === 'resolved' ? '已解决' : '进行中' }}
                </span>
                <span class="p-recorded">记于 {{ formatRecordedAt(b.created_at) }}</span>
                <button class="aly-btn-ghost act" @click="toggleEntry(b)">
                  {{ b.status === 'resolved' ? '重新打开' : '标记解决' }}
                </button>
                <button class="aly-btn-ghost act" @click="removeEntry(b)">移除</button>
              </div>
              <div class="insight-box">
                <p class="insight-line"><span class="insight-label">误区</span>{{ b.description }}</p>
                <p v-if="b.suggestion" class="insight-line">
                  <span class="insight-label">建议</span>{{ b.suggestion }}
                </p>
              </div>
            </li>
          </ul>
        </section>
      </template>

    </div>
  </div>
</template>

<style scoped lang="scss">
.page-head {
  .page-title {
    font-size: 20px;
    font-weight: 700;
    color: var(--text-primary);
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .page-sub {
    margin-top: 6px;
    font-size: 12px;
    color: var(--text-tertiary);
    line-height: 1.7;
    max-width: 620px;
  }
}

.section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.error-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  background: var(--bg-secondary);
  border: 1px solid var(--orange);
  border-radius: var(--radius-md);
  padding: 13px 16px;
  font-size: 12px;
  color: var(--orange);
}

.stat-row {
  display: flex;
  gap: 12px;
  align-items: stretch;
}

.stat-card {
  flex: 0 0 auto;
  min-width: 150px;
  background: var(--bg-secondary);
  border-radius: var(--radius-md);
  padding: 14px 18px;
  display: flex;
  flex-direction: column;
  gap: 4px;

  .stat-num {
    font-size: 24px;
    font-weight: 700;
    color: var(--orange);
  }

  .stat-label {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  &.stat-basis {
    flex: 1;
    min-width: 0;
    justify-content: center;
  }

  .stat-basis-text {
    font-size: 11px;
    color: var(--text-tertiary);
    line-height: 1.6;
  }
}

.pattern-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.pattern-row {
  display: flex;
  flex-direction: column;
  gap: 8px;
  background: var(--bg-secondary);
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  padding: 13px 16px;
  transition: all 0.2s ease;

  &:hover {
    background: var(--bg-content);
    border-color: var(--accent-border);
  }

  .row-line {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .p-node {
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
    width: 140px;
  }

  .p-count {
    font-size: 12px;
    color: var(--orange);
    font-weight: 700;
  }

  .p-recorded {
    flex: 1;
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .act {
    padding: 4px 12px;
    font-size: 11px;
  }
}

.insight-box {
  border-top: 1px dashed var(--accent-border);
  padding-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;

  .insight-tag {
    font-size: 10px;
    color: var(--text-tertiary);
    letter-spacing: 0.5px;
  }

  .insight-line {
    margin: 0;
    font-size: 12px;
    color: var(--text-primary);
    line-height: 1.6;

    .insight-label {
      display: inline-block;
      margin-right: 8px;
      padding: 0 6px;
      font-size: 10px;
      color: var(--orange);
      border: 1px solid var(--orange);
      border-radius: 999px;
      line-height: 1.5;
    }
  }
}

.insight-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 4px;
}

.pattern-row.is-resolved {
  opacity: 0.62;
}

.p-count.is-resolved {
  color: var(--green, #45d09e);
}

.hint-line {
  font-size: 11px;
  color: var(--text-tertiary);
}
</style>
