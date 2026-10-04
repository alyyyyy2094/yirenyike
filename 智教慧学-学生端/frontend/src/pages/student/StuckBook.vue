<script setup lang="ts">
/**
 * 卡点本 —— 对话困惑的结构化沉淀（落地方案·方向三 3.1，待接入）。
 * 界面先行：按知识点分组的折叠卡 + 来源/状态徽标 + 只看未解决过滤；
 * 数据模型 stuck_points(kg_id, node_name, description, evidence, status, source)。
 */
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import ApiPanel from '@/components/aly/ApiPanel.vue'
import { STUCK_ENDPOINTS } from '@/api/planned'

const onlyOpen = ref(true)

interface StuckItem {
  id: number
  node: string
  desc: string
  evidence: string
  source: '对话' | '点评'
  status: 'open' | 'resolved'
  time: string
}

const demoItems = ref<StuckItem[]>([
  { id: 1, node: 'B+ 树', desc: '混淆了非叶节点与叶节点的存储内容', evidence: '「非叶节点也存数据记录吧？」', source: '对话', status: 'open', time: '2026-09-30' },
  { id: 2, node: '红黑树', desc: '旋转后颜色调整的判断顺序记不清', evidence: '两次追问叔叔节点颜色分支', source: '对话', status: 'open', time: '2026-09-29' },
  { id: 3, node: '范式判断', desc: '部分函数依赖与传递依赖的区分', evidence: '简答题评语标注困惑点', source: '点评', status: 'resolved', time: '2026-09-27' },
])

const groups = computed(() => {
  const filtered = demoItems.value.filter((i) => (onlyOpen.value ? i.status === 'open' : true))
  const map = new Map<string, StuckItem[]>()
  for (const it of filtered) {
    if (!map.has(it.node)) map.set(it.node, [])
    map.get(it.node)!.push(it)
  }
  return Array.from(map.entries()).map(([node, items]) => ({ node, items }))
})

function resolve(it: StuckItem) {
  it.status = 'resolved'
  ElMessage.info('已在界面标记——PATCH /stuck-points/{id} 待接入，接入后落库')
}

function redo(it: StuckItem) {
  void it
  ElMessage.info('卡点重做练习：POST /stuck-points/{id}/redo 待接入')
}
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <header class="page-head">
        <div>
          <h1 class="page-title">卡点本 <span class="aly-badge aly-badge-orange">待接入</span></h1>
        </div>
        <button class="aly-btn-ghost filter-btn" :class="{ on: onlyOpen }" @click="onlyOpen = !onlyOpen">
          {{ onlyOpen ? '只看未解决 ✓' : '只看未解决' }}
        </button>
      </header>

      <section class="section">
        <div v-if="groups.length === 0" class="aly-empty">
          <span>没有未解决的卡点——对话中暴露困惑后，这里会出现重做清单</span>
        </div>

        <div v-for="g in groups" :key="g.node" class="stuck-group">
          <div class="group-head">
            <span class="group-node">{{ g.node }}</span>
            <span class="group-count mono">{{ g.items.length }} 条</span>
          </div>
          <div v-for="it in g.items" :key="it.id" class="stuck-row" :class="{ resolved: it.status === 'resolved' }">
            <div class="row-meta">
              <span class="aly-badge" :class="it.source === '对话' ? 'aly-badge-accent' : 'aly-badge-orange'">{{ it.source }}</span>
              <span v-if="it.status === 'resolved'" class="aly-badge aly-badge-green">已解决</span>
              <span class="row-time mono">{{ it.time }}</span>
            </div>
            <div class="row-desc">{{ it.desc }}</div>
            <div class="row-evidence">{{ it.evidence }}</div>
            <div class="row-actions">
              <button v-if="it.status === 'open'" class="aly-btn-ghost act" @click="resolve(it)">标记解决</button>
              <button class="aly-btn-ghost act" @click="redo(it)">去重做</button>
            </div>
          </div>
        </div>
      </section>

      <ApiPanel :endpoints="STUCK_ENDPOINTS" title="卡点本接口" />
    </div>
  </div>
</template>

<style scoped lang="scss">
.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;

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
    max-width: 640px;
  }

  .filter-btn {
    flex-shrink: 0;

    &.on {
      color: var(--color-primary);
      border-color: var(--accent-border);
    }
  }
}

.section {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.stuck-group {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  overflow: hidden;
}

.group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 18px;
  border-bottom: 1px solid var(--bg-divider);

  .group-node {
    font-size: 14px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .group-count {
    font-size: 11px;
    color: var(--color-primary);
  }
}

.stuck-row {
  padding: 14px 18px;
  border-bottom: 1px solid var(--bg-divider);
  display: flex;
  flex-direction: column;
  gap: 6px;

  &:last-child {
    border-bottom: none;
  }

  &.resolved {
    opacity: 0.55;
  }

  .row-meta {
    display: flex;
    align-items: center;
    gap: 8px;

    .row-time {
      font-size: 11px;
      color: var(--text-tertiary);
    }
  }

  .row-desc {
    font-size: 13px;
    font-weight: 600;
    color: var(--text-primary);
  }

  .row-evidence {
    font-size: 12px;
    color: var(--text-tertiary);
    border-left: 2px solid var(--accent-border);
    padding-left: 10px;
  }

  .row-actions {
    display: flex;
    gap: 8px;
    margin-top: 4px;

    .act {
      padding: 4px 12px;
      font-size: 11px;
    }
  }
}
</style>
