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
  generateMigrationPlan,
  confirmMigration,
  type KgGraphInfo,
  type MigrationPlanResponse,
  type DependencyAuditReport,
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
  if (g.is_public) { ElMessage.info('共享教材只读，个人图谱可修改分级'); return }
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

// 依赖边体检的可裁决问题计数（前置环组数 + 跨章可疑边条数）
const auditProblemCount = (audit: DependencyAuditReport) =>
  audit.cycles.length + audit.cross_chapter_suspicious.length

// ---- 版本迁移（改善项 7）：基准图重建后学习记录不清零 ----
const migDialog = ref(false)
const migLoading = ref(false)
const migPlan = ref<MigrationPlanResponse | null>(null)
const migTargetId = ref<number | null>(null)
const migChecks = ref<Record<string, boolean>>({})
const migConfirming = ref(false)
const migResult = ref('')

const baseGraph = computed(() => graphs.value.find(g => !g.is_public && g.scope === 'base'))
const migCandidates = computed(() => graphs.value.filter(g => !g.is_public && g.status === 'completed' && g.id !== baseGraph.value?.id))

function openMigration() {
  if (!baseGraph.value) {
    ElMessage.warning('当前没有基准图——迁移是把学习记录从基准图搬到新图')
    return
  }
  migPlan.value = null
  migResult.value = ''
  migTargetId.value = null
  migDialog.value = true
}

async function buildPlan() {
  if (!migTargetId.value || !baseGraph.value || migLoading.value) return
  migLoading.value = true
  try {
    const plan = await generateMigrationPlan(baseGraph.value.id, migTargetId.value)
    migPlan.value = plan
    // 同名/别名默认勾选；向量配对建议人工过目后自行勾选
    migChecks.value = Object.fromEntries(
      plan.mappings.map(m => [m.old_name, m.match_type !== 'vector']),
    )
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '配对预览生成失败')
  } finally {
    migLoading.value = false
  }
}

async function doMigrate() {
  if (!migPlan.value || migConfirming.value) return
  const picked = migPlan.value.mappings.filter(m => migChecks.value[m.old_name])
  if (!picked.length) return
  migConfirming.value = true
  try {
    const stats = await confirmMigration(migPlan.value.task_id, picked.map(m => ({ old_name: m.old_name, new_name: m.new_name })))
    migResult.value = `迁移完成：${stats.pairs_executed} 对知识点、${stats.mastery_migrated} 条掌握度、${stats.questions_migrated} 道题已改写到新图；「${stats.base_graph}」现在是基准图。建议刷新清单查看。`
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '迁移执行失败')
  } finally {
    migConfirming.value = false
  }
}

const MATCH_LABEL: Record<string, string> = { exact: '同名', alias: '别名', vector: '向量' }
const STATUS_LABEL: Record<string, string> = { completed: '已完成', pending: '排队中', processing: '构建中', failed: '构建失败' }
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
        <button class="aly-btn-ghost" @click="openMigration">版本迁移</button>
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
            {{ g.is_public ? '共享教材 · 只读' : scopeLabel[g.scope] }}
          </span>
          <span class="graph-name">{{ g.original_filename || g.graph_name }}</span>
          <span class="graph-src">{{ g.graph_name }}</span>
          <span class="aly-badge" :class="g.status === 'completed' ? 'aly-badge-green' : 'aly-badge-orange'">
            {{ STATUS_LABEL[g.status ?? ''] ?? g.status ?? '未知' }}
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
        <!-- 依赖边体检（2026-10-12 立项）：建图完成自动体检，A/B/C1 可裁决项逐条列出 -->
        <template v-if="selected.quality_report">
          <div v-if="selected.quality_report.dependency_audit" class="dep-audit">
            <div class="dep-audit-head">
              <span>依赖边体检</span>
              <span class="dep-audit-meta">
                {{ selected.quality_report.dependency_audit.prereq_edges }} 条依赖边 ·
                零前置 {{ selected.quality_report.dependency_audit.zero_prereq_count }}/{{ selected.quality_report.dependency_audit.knowledge_points }} ·
                同章边 {{ selected.quality_report.dependency_audit.same_chapter_edges_count }}（信息性）
              </span>
            </div>
            <div
              v-if="auditProblemCount(selected.quality_report.dependency_audit) > 0"
              class="dep-audit-warn"
            >
              <div v-if="selected.quality_report.dependency_audit.cycles.length" class="dep-audit-row">
                ⚠ 前置环 {{ selected.quality_report.dependency_audit.cycles.length }} 组（环内全员解锁，应定单向或删边）：
                <span v-for="c in selected.quality_report.dependency_audit.cycles" :key="c.members.join()" class="dep-audit-item">
                  {{ c.members.join('、') }}
                </span>
              </div>
              <div v-if="selected.quality_report.dependency_audit.cross_chapter_suspicious.length" class="dep-audit-row">
                ⚠ 跨章方向可疑 {{ selected.quality_report.dependency_audit.cross_chapter_suspicious.length }} 条（前置章序晚于依赖方，核对后翻转或删除）：
                <span v-for="s in selected.quality_report.dependency_audit.cross_chapter_suspicious" :key="s.source + s.target" class="dep-audit-item">
                  {{ s.source }}→{{ s.target }}
                </span>
              </div>
            </div>
            <div v-else class="dep-audit-ok">✓ 无前置环、无跨章方向可疑边</div>
            <div
              v-if="selected.quality_report.dependency_audit.hubs_without_prereq.length"
              class="dep-audit-row dep-audit-muted"
            >
              ℹ 跨章零前置枢纽（是否需要先修边，按学习体验人工裁决）：
              <span v-for="h in selected.quality_report.dependency_audit.hubs_without_prereq" :key="h.name" class="dep-audit-item">
                {{ h.name }}
              </span>
            </div>
          </div>
          <div v-else class="dep-audit dep-audit-muted">
            该图构建于依赖边体检上线之前，无体检数据——重新构建后可查看
          </div>
        </template>
        <div v-else class="aly-empty">
          <span>该图谱构建于质量采集上线之前，暂无报告——重新构建后可查看（失败 chunk / 剪枝 / 章节覆盖率 / 耗时）</span>
        </div>
      </template>
    </section>

      <!-- 版本迁移弹层（确认制） -->
      <el-dialog v-model="migDialog" title="图谱版本迁移" width="640px">
        <p class="mig-hint">
          基准图重建后，把学习记录（掌握度/题目挂接/错题/卡点）从「{{ baseGraph?.graph_name }}」迁移到新图——
          三级配对（同名 → 别名 → 向量），未确认的映射不迁移。
        </p>
        <div v-if="!migPlan" class="mig-step">
          <div class="course-row">
            <span>目标新图</span>
            <select v-model="migTargetId" class="field-input">
              <option :value="null">选择重建好的新图</option>
              <option v-for="g in migCandidates" :key="g.id" :value="g.id">{{ g.graph_name }}（{{ g.node_count }} 节点）</option>
            </select>
          </div>
          <button class="aly-btn" :disabled="!migTargetId || migLoading" @click="buildPlan">
            {{ migLoading ? '配对中…' : '生成配对预览' }}
          </button>
        </div>
        <template v-else>
          <div v-if="migResult" class="mig-result">{{ migResult }}</div>
          <template v-else>
            <p class="mig-hint">配对结果 {{ migPlan.mappings.length }} 对；未配对 {{ migPlan.unmatched.length }} 个知识点不迁移（学习记录留在课程账本，按名字继续生效）。</p>
            <div class="mig-list">
              <label v-for="m in migPlan.mappings" :key="m.old_name" class="mig-row">
                <input type="checkbox" v-model="migChecks[m.old_name]" />
                <span class="m-old">{{ m.old_name }}</span>
                <span class="m-arrow">→</span>
                <span class="m-new">{{ m.new_name }}</span>
                <span class="aly-badge" :class="m.match_type === 'exact' ? 'aly-badge-green' : m.match_type === 'alias' ? 'aly-badge-accent' : 'aly-badge-orange'">
                  {{ MATCH_LABEL[m.match_type] }}{{ m.match_type === 'vector' ? ` ${(m.similarity * 100).toFixed(0)}%` : '' }}
                </span>
              </label>
            </div>
            <div v-if="migPlan.unmatched.length" class="mig-unmatched">
              未配对：{{ migPlan.unmatched.map(u => u.old_name + (u.suggestion ? `（疑似 ${u.suggestion.name} ${(u.suggestion.similarity * 100).toFixed(0)}%，低于阈值未自动配对）` : '')).join('、') }}
            </div>
            <div class="preview-actions">
              <button class="aly-btn-ghost" @click="migPlan = null">重新选择</button>
              <button class="aly-btn" :disabled="migConfirming || !migPlan.mappings.some(m => migChecks[m.old_name])" @click="doMigrate">
                {{ migConfirming ? '迁移中…' : `确认迁移（${migPlan.mappings.filter(m => migChecks[m.old_name]).length} 对）` }}
              </button>
            </div>
          </template>
        </template>
      </el-dialog>
  </div>
</template>

.mig-hint {
  font-size: 12px;
  color: var(--text-tertiary);
  line-height: 1.6;
  margin: 0 0 12px;
}

.mig-step {
  display: flex;
  flex-direction: column;
  gap: 12px;

  .course-row {
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 12px;
    color: var(--text-primary);
  }
}

.mig-result {
  font-size: 12px;
  color: var(--text-primary);
  line-height: 1.7;
  background: var(--bg-secondary);
  border-radius: var(--radius-md);
  padding: 12px 14px;
}

.mig-list {
  max-height: 320px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 10px;
}

.mig-row {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  cursor: pointer;

  .m-old {
    color: var(--text-primary);
    width: 40%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .m-new {
    color: var(--text-primary);
    font-weight: 700;
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .m-arrow {
    color: var(--text-tertiary);
  }
}

.mig-unmatched {
  font-size: 11px;
  color: var(--text-tertiary);
  line-height: 1.6;
  margin-bottom: 10px;
}

.preview-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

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

/* 依赖边体检区块（quality_report.audit） */
.dep-audit {
  margin-top: 12px;
  border: 1px dashed var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: 12px;
}

.dep-audit-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  font-weight: 600;
  color: var(--text-primary);
}

.dep-audit-meta {
  font-weight: 400;
  color: var(--text-tertiary);
}

.dep-audit-row {
  color: var(--text-secondary);
  line-height: 1.7;
}

.dep-audit-warn .dep-audit-row {
  color: var(--el-color-warning);
}

.dep-audit-item {
  display: inline-block;
  margin: 0 4px;
  padding: 0 6px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
}

.dep-audit-ok {
  color: var(--el-color-success);
}

.dep-audit-muted {
  color: var(--text-tertiary);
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
