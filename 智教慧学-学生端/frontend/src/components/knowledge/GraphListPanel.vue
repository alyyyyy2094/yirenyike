<script setup lang="ts">
/**
 * 图谱清单面板 —— 基准库管理主体（改善项 2/3/5 落地版）。
 * 图谱清单带 scope 分级徽标（base 基准图 / material 资料图）+ 过滤 + 改标记；
 * 质量报告区展示选中图谱的构建质量（失败 chunk/剪枝/章节覆盖率/耗时），
 * 旧图未采集质量数据时明牌占位。建库动作走「导入建图」标签（emit('import')）。
 */
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import AlyIllustration from '@/components/aly/AlyIllustration.vue'
import {
  fetchGraphList,
  setGraphScope,
  type KgGraphInfo,
} from '@/api/knowledge'

const emit = defineEmits<{ import: [] }>()
const router = useRouter()

const graphs = ref<KgGraphInfo[]>([])
const loaded = ref(false)
const scopeFilter = ref<'all' | 'base' | 'material'>('all')
const selectedId = ref<number | null>(null)

const filtered = computed(() =>
  scopeFilter.value === 'all' ? graphs.value : graphs.value.filter(g => g.scope === scopeFilter.value),
)
const selected = computed(() => graphs.value.find(g => g.id === selectedId.value) ?? null)

const scopeLabel: Record<string, string> = { base: '基准图', material: '资料图' }

async function load() {
  loaded.value = false
  try {
    graphs.value = await fetchGraphList()
  } catch {
    graphs.value = []
  } finally {
    loaded.value = true
  }
}
onMounted(load)

async function toggleScope(g: KgGraphInfo) {
  const target = g.scope === 'base' ? 'material' : 'base'
  try {
    const updated = await setGraphScope(g.id, target)
    g.scope = updated.scope
    ElMessage.success(target === 'base'
      ? '已设为基准图：笔记合并的目标、受误删保护'
      : '已改为资料图：可自由删除重建')
  } catch (e: any) {
    const detail = e?.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '修改标记失败')
  }
}

const pct = (v: number | undefined) =>
  v === undefined ? '--' : `${Math.round(v * 100)}%`
</script>

<template>
  <div class="panel-body">
    <section class="section">
      <div class="graph-toolbar">
        <div class="aly-section-title">图谱清单</div>
        <div class="scope-tabs">
          <button
            v-for="t in [
              { key: 'all', label: '全部' },
              { key: 'base', label: '基准图' },
              { key: 'material', label: '资料图' },
            ]"
            :key="t.key"
            class="tab-btn"
            :class="{ active: scopeFilter === t.key }"
            @click="scopeFilter = t.key as 'all' | 'base' | 'material'"
          >
            {{ t.label }}
          </button>
        </div>
        <button class="aly-btn" @click="emit('import')">上传教材建库</button>
      </div>
      <!-- 加载骨架 -->
      <div v-if="!loaded" class="skel-list">
        <div v-for="i in 3" :key="i" class="aly-skeleton skel-row" :style="{ width: 96 - i * 6 + '%' }" />
      </div>

      <!-- 空态 -->
      <div v-else-if="filtered.length === 0" class="aly-empty">
        <AlyIllustration name="graph" />
        <span>{{ scopeFilter === 'all' ? '还没有任何图谱——从规范教材开始建第一张基准图' : '该分级下暂无图谱' }}</span>
      </div>

      <!-- 图谱列表 -->
      <ul v-else class="graph-list">
        <li
          v-for="g in filtered"
          :key="g.id"
          class="graph-row"
          :class="{ selected: g.id === selectedId }"
          @click="selectedId = g.id"
        >
          <span
            class="aly-badge scope-badge"
            :class="g.scope === 'base' ? 'aly-badge-green' : 'aly-badge-orange'"
            :title="g.scope === 'base' ? '基准图：笔记合并的目标，删除受保护' : '资料图：可自由删除重建'"
            @click.stop="toggleScope(g)"
          >
            {{ scopeLabel[g.scope] }}
          </span>
          <span class="graph-name">{{ g.graph_name }}</span>
          <span class="graph-src">{{ g.original_filename || '—' }}</span>
          <span class="aly-badge" :class="g.status === 'completed' ? 'aly-badge-green' : 'aly-badge-orange'">
            {{ g.status || '未知' }}
          </span>
          <span class="graph-stat mono">{{ g.node_count ?? 0 }} 节点 · {{ g.edge_count ?? 0 }} 边</span>
        </li>
      </ul>
      <p class="hint-line">点「基准图/资料图」徽标可切换分级；基准图是笔记合并的目标并受误删保护（先改回资料图才能删）。</p>
    </section>

    <section class="section">
      <div class="aly-section-title">
        质量报告
        <span v-if="selected" class="quality-graph-name">{{ selected.graph_name }}</span>
      </div>
      <div v-if="!selected" class="aly-empty"><span>在上方清单中点选一张图谱查看构建质量</span></div>
      <template v-else>
        <div v-if="selected.quality_report" class="quality-grid">
          <div class="quality-item">
            <span class="q-label">切片 / 失败</span>
            <span class="q-value mono">
              {{ selected.quality_report.chunks ?? '--' }}
              <em class="q-failed" v-if="selected.quality_report.failed_chunks">/ {{ selected.quality_report.failed_chunks }}</em>
              <em class="q-ok" v-else>/ 0</em>
            </span>
          </div>
          <div class="quality-item">
            <span class="q-label">剪枝剔除节点</span>
            <span class="q-value mono">{{ selected.quality_report.pruned_nodes ?? '--' }}</span>
          </div>
          <div class="quality-item">
            <span class="q-label">章节覆盖率</span>
            <span class="q-value mono">{{ pct(selected.quality_report.chapter_coverage) }}</span>
          </div>
          <div class="quality-item">
            <span class="q-label">构建耗时</span>
            <span class="q-value mono">{{ selected.quality_report.elapsed_seconds ?? '--' }}s</span>
          </div>
        </div>
        <div v-else class="aly-empty">
          <span>该图谱构建于质量采集上线之前，暂无报告——重新构建后可查看（失败 chunk / 剪枝 / 章节覆盖率 / 耗时）</span>
        </div>
      </template>
    </section>

  </div>
</template>

<style scoped lang="scss">
.section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.graph-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;

  .aly-section-title {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .aly-btn {
    margin-left: auto;
  }
}

.scope-tabs {
  display: flex;
  gap: 4px;

  .tab-btn {
    padding: 4px 12px;
    font-size: 12px;
    border: 1px solid var(--bg-divider);
    background: transparent;
    color: var(--text-tertiary);
    border-radius: 999px;
    cursor: pointer;
    transition: all 0.15s ease;

    &.active {
      color: var(--text-primary);
      border-color: var(--accent-border);
      background: var(--bg-content);
    }
  }
}

.hint-line {
  font-size: 11px;
  color: var(--text-tertiary);
}

.graph-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.skel-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.skel-row {
  height: 46px;
}

.graph-row {
  display: flex;
  align-items: center;
  gap: 14px;
  background: var(--bg-secondary);
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  padding: 13px 16px;
  cursor: pointer;
  transition: all 0.2s ease;

  &:hover,
  &.selected {
    background: var(--bg-content);
    border-color: var(--accent-border);
  }

  .scope-badge {
    cursor: pointer;
    flex-shrink: 0;
  }

  .graph-name {
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
    width: 220px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .graph-src {
    flex: 1;
    min-width: 0;
    font-size: 11px;
    color: var(--text-tertiary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .graph-stat {
    font-size: 11px;
    color: var(--text-tertiary);
    flex-shrink: 0;
  }
}

.quality-graph-name {
  font-size: 11px;
  font-weight: 400;
  color: var(--text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.quality-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
}

.quality-item {
  border: 1px dashed var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;

  .q-label {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .q-value {
    font-size: 22px;
    font-weight: 700;
    color: var(--text-primary);

    .q-failed {
      font-style: normal;
      font-size: 13px;
      color: var(--orange);
    }

    .q-ok {
      font-style: normal;
      font-size: 13px;
      color: var(--text-tertiary);
    }
  }
}
</style>
