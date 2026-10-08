<script setup lang="ts">
/**
 * 复习路径面板 —— M2 聚合与冲刺排序（规则引擎，可复算）。
 * ROI = 考频权重 × 分值权重 × (1 − 掌握度)：越常考、分越重、越薄弱排得越前。
 * LLM 只补"怎么补"的建议文案（手动生成，失败回退规则摘要，不阻断排序）。
 * 明牌：卷数 <3 时样本不足提示；无作答记录的掌握度按 0 计并单独标注。
 */
import { onActivated, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  fetchRescueAdvice,
  fetchRescueOverview,
  type RescueOverview,
} from '@/api/exam'

const emit = defineEmits<{ (e: 'goUpload'): void }>()

const router = useRouter()

const loading = ref(true)
const errorText = ref('')
const overview = ref<RescueOverview | null>(null)

const advising = ref(false)

async function load() {
  loading.value = true
  errorText.value = ''
  try {
    overview.value = await fetchRescueOverview()
  } catch (e: any) {
    errorText.value = extractError(e, '复习路径获取失败')
  } finally {
    loading.value = false
  }
}
onMounted(load)
// KeepAlive 缓存下面板切换不重挂载：新卷确认落定后切过来需重新聚合
onActivated(load)

function extractError(e: any, fallback: string): string {
  const detail = e?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d: any) => d.msg).join('；')
  return e?.message || fallback
}

async function genAdvice() {
  if (!overview.value?.items.length || advising.value) return
  advising.value = true
  try {
    const resp = await fetchRescueAdvice(
      overview.value.items.map(i => ({
        node_name: i.kg_node_name,
        mastery: i.mastery,
        paper_count: i.paper_count,
        question_count: i.question_count,
        total_score: i.total_score,
      }))
    )
    for (const item of overview.value.items) {
      item.advice = resp.advices[item.kg_node_name] ?? null
    }
    ElMessage.success('建议已生成')
  } catch (e: any) {
    ElMessage.warning('建议生成失败（LLM 不可用）——排序不受影响，可稍后重试')
  } finally {
    advising.value = false
  }
}

function goPractice(nodeName: string) {
  router.push({ path: '/student/practice', query: { kg_node_name: nodeName } })
}

function masteryText(item: { mastery: number; mastery_known: boolean }): string {
  if (!item.mastery_known) return '未做题（按 0 计）'
  return `${(item.mastery * 100).toFixed(0)}%`
}
</script>

<template>
  <div class="panel-body">
    <div v-if="loading" class="aly-empty"><span>正在聚合试卷考点…</span></div>
    <div v-else-if="errorText" class="error-box">
      <span>{{ errorText }}</span>
      <button class="aly-btn-ghost" @click="load">重试</button>
    </div>
    <div v-else-if="!overview || overview.paper_count === 0" class="aly-empty path-empty">
      <span>还没有已确认的试卷——复习路径由多张卷子的考点聚合而来</span>
      <button class="aly-btn" @click="emit('goUpload')">去上传往年卷 →</button>
    </div>

    <template v-else>
      <!-- 样本量明牌 -->
      <div v-if="overview.sample_warning" class="sample-warn">
        ⚠ 当前只有 {{ overview.paper_count }} 张卷：考频分布样本量不足，路径仅供参考——传更多卷子会让排序更可信
      </div>

      <!-- 统计卡 -->
      <div class="stat-cards">
        <div class="stat-card">
          <span class="sc-num">{{ overview.paper_count }}</span>
          <span class="sc-label">已确认试卷</span>
        </div>
        <div class="stat-card">
          <span class="sc-num">{{ overview.node_count }}</span>
          <span class="sc-label">覆盖知识点</span>
        </div>
        <div class="stat-card">
          <span class="sc-num">{{ overview.linked_question_count }}</span>
          <span class="sc-label">已归类题目</span>
        </div>
        <div class="stat-card" :class="{ warn: overview.unlinked_question_count > 0 }">
          <span class="sc-num">{{ overview.unlinked_question_count }}</span>
          <span class="sc-label">未归类题（不计入）</span>
        </div>
      </div>

      <!-- 复习路径 -->
      <div class="path-head">
        <button class="aly-btn-ghost" :disabled="advising" @click="genAdvice">
          {{ advising ? '生成中…' : '生成复习建议' }}
        </button>
      </div>

      <div class="path-list">
        <div v-for="item in overview.items" :key="item.kg_node_name" class="path-row">
          <span class="rank" :class="{ top: item.rank <= 3 }">{{ item.rank }}</span>
          <div class="main">
            <div class="line-1">
              <span class="name mono">{{ item.kg_node_name }}</span>
              <span class="meta">考过 {{ item.paper_count }} 卷 · {{ item.question_count }} 题 · 共 {{ item.total_score }} 分</span>
              <span class="roi mono">ROI {{ item.roi.toFixed(2) }}</span>
            </div>
            <div class="line-2">
              <span class="mastery" :class="{ unknown: !item.mastery_known }">
                掌握度 {{ masteryText(item) }}
              </span>
              <span class="freq">考频 {{ (item.freq_ratio * 100).toFixed(0) }}% · 分值权重 {{ (item.score_ratio * 100).toFixed(0) }}%</span>
              <button class="aly-btn-ghost go-practice" @click="goPractice(item.kg_node_name)">去练一组 →</button>
            </div>
            <p v-if="item.advice" class="advice">{{ item.advice }}</p>
          </div>
        </div>
      </div>
      <p class="honest-note">基于你上传的 {{ overview.paper_count }} 张卷子计算，仅供参考；掌握度取自做题账本，没做过题的知识点按 0 计。</p>
    </template>

  </div>
</template>

<style scoped lang="scss">
.panel-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.error-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid var(--orange);
  border-radius: var(--radius-md);
  padding: 14px 18px;
  color: var(--text-secondary);
  font-size: 13px;
}

.sample-warn {
  border: 1px solid var(--orange);
  border-radius: var(--radius-md);
  padding: 10px 16px;
  font-size: 12px;
  color: var(--orange);
  background: color-mix(in srgb, var(--orange) 8%, transparent);
}

.stat-cards {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
}

.stat-card {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;

  .sc-num {
    font-size: 22px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .sc-label {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  &.warn .sc-num {
    color: var(--orange);
  }
}

.path-head {
  display: flex;
  align-items: center;
  justify-content: flex-end;
}

.path-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.path-row {
  display: flex;
  gap: 14px;
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 12px 16px;

  .rank {
    width: 28px;
    height: 28px;
    border-radius: 50%;
    background: var(--bg-primary);
    border: 1px solid var(--bg-divider);
    color: var(--text-tertiary);
    font-size: 13px;
    font-weight: 700;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;

    &.top {
      color: var(--color-primary);
      border-color: var(--accent-border);
      background: var(--accent-soft);
    }
  }

  .main {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
  }

  .line-1 {
    display: flex;
    align-items: baseline;
    gap: 12px;

    .name {
      font-size: 13px;
      font-weight: 700;
      color: var(--text-primary);
    }

    .meta {
      font-size: 11px;
      color: var(--text-tertiary);
    }

    .roi {
      margin-left: auto;
      font-size: 12px;
      color: var(--color-primary);
      font-weight: 700;
    }
  }

  .line-2 {
    display: flex;
    align-items: center;
    gap: 14px;
    font-size: 11px;
    color: var(--text-tertiary);

    .mastery.unknown {
      color: var(--orange);
    }

    .go-practice {
      margin-left: auto;
      font-size: 11px;
      padding: 2px 10px;
    }
  }

  .advice {
    font-size: 12px;
    color: var(--text-secondary);
    border-top: 1px dashed var(--bg-divider);
    padding-top: 6px;
  }
}

.honest-note {
  font-size: 11px;
  color: var(--text-tertiary);
}

.path-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}
</style>
