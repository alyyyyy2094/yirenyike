<script setup lang="ts">
/**
 * 图谱清单面板 —— 库内图谱列表 + 质量报告占位。原「基准库」页的主体。
 * 建库动作走「导入建图」标签（emit('import') 通知父级切换）。
 */
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import request from '@/utils/request'
import ApiPanel from '@/components/aly/ApiPanel.vue'
import AlyIllustration from '@/components/aly/AlyIllustration.vue'
import { BASELIB_ENDPOINTS } from '@/api/planned'

const emit = defineEmits<{ import: [] }>()
const router = useRouter()

interface GraphInfo {
  id: number
  graph_name: string
  original_filename?: string
  status?: string
  total_nodes?: number | null
  total_edges?: number | null
}

const graphs = ref<GraphInfo[]>([])
const loaded = ref(false)

onMounted(async () => {
  try {
    const res = await request.get<GraphInfo[]>('/knowledge/graphs')
    graphs.value = Array.isArray(res) ? res : []
  } catch {
    graphs.value = []
  } finally {
    loaded.value = true
  }
})
</script>

<template>
  <div class="panel-body">
    <section class="section">
      <div class="graph-toolbar">
        <div class="aly-section-title">图谱清单 <span class="aly-badge aly-badge-orange">scope 标记待接入</span></div>
        <button class="aly-btn" @click="emit('import')">上传教材建库</button>
      </div>
      <!-- 加载骨架 -->
      <div v-if="!loaded" class="skel-list">
        <div v-for="i in 3" :key="i" class="aly-skeleton skel-row" :style="{ width: 96 - i * 6 + '%' }" />
      </div>

      <!-- 空态 -->
      <div v-else-if="graphs.length === 0" class="aly-empty">
        <AlyIllustration name="graph" />
        <span>还没有任何图谱——从规范教材开始建第一张基准图</span>
      </div>

      <!-- 图谱列表 -->
      <ul v-else class="graph-list">
        <li v-for="g in graphs" :key="g.id" class="graph-row" @click="router.push('/student/knowledge')">
          <span class="graph-name">{{ g.graph_name }}</span>
          <span class="graph-src">{{ g.original_filename || '—' }}</span>
          <span class="aly-badge" :class="g.status === 'completed' ? 'aly-badge-green' : 'aly-badge-orange'">
            {{ g.status || '未知' }}
          </span>
          <span class="graph-stat mono">{{ g.total_nodes ?? 0 }} 节点 · {{ g.total_edges ?? 0 }} 边</span>
          <span class="aly-badge aly-badge-orange">scope 待标记</span>
        </li>
      </ul>
    </section>

    <section class="section">
      <div class="aly-section-title">质量报告</div>
      <div class="quality-grid">
        <div class="quality-item"><span class="q-label">失败 chunk 数</span><span class="q-value mono">--</span></div>
        <div class="quality-item"><span class="q-label">剪枝删除节点</span><span class="q-value mono">--</span></div>
        <div class="quality-item"><span class="q-label">孤立点数</span><span class="q-value mono">--</span></div>
        <div class="quality-item"><span class="q-label">章节覆盖率</span><span class="q-value mono">--</span></div>
      </div>
    </section>

    <ApiPanel :endpoints="BASELIB_ENDPOINTS" title="基准库接口" />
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
  justify-content: space-between;
  gap: 12px;

  .aly-section-title {
    display: flex;
    align-items: center;
    gap: 8px;
  }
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

  &:hover {
    background: var(--bg-content);
    border-color: var(--accent-border);
  }

  .graph-name {
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
    width: 260px;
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
    color: var(--text-tertiary);
  }
}
</style>
