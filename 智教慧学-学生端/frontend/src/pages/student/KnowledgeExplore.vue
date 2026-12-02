<template>
  <div class="aly-page kg-shell">
    <header class="learning-map-heading course-heading">
      <div>
        <h1>知识地图</h1>
        <p v-if="skillTreeMode">从前置知识已具备的知识点开始练习。也可以点选一个目标，查看需要先补哪几站。</p>
        <p v-else>按教材章节找到要学的内容，再查看可读材料、练习和验证要求。</p>
      </div>
      <nav v-if="store.graphData" class="map-views course-tabs" aria-label="知识地图视图">
        <router-link class="course-tab" :aria-current="showChapters ? 'page' : undefined" :to="{ query: { graphId: selectedGraphId } }">教材目录</router-link>
        <router-link class="course-tab" :aria-current="!showChapters && !skillTreeMode ? 'page' : undefined" :to="{ query: { view: 'graph', graphId: selectedGraphId } }">关系图</router-link>
        <router-link class="course-tab" :aria-current="skillTreeMode ? 'page' : undefined" :to="{ query: { view: 'skill', graphId: selectedGraphId } }">前置路径</router-link>
      </nav>
    </header>
    <!-- 图谱选择器 -->
    <div class="kg-header">
      <el-select
        v-model="selectedGraphId"
        placeholder="选择图谱"
        aria-label="选择知识图谱"
        size="default"
        style="width: 260px"
        @change="onGraphSelect"
      >
        <el-option
          v-for="g in store.graphList"
          :key="g.id"
          :label="g.original_filename"
          :value="g.id"
        >
          <span>{{ g.original_filename }}</span>
          <span v-if="g.status === 'failed'" class="graph-status-tag">失败</span>
          <span v-else-if="g.status === 'pending'" class="graph-status-tag pending">构建中</span>
        </el-option>
      </el-select>
      <span v-if="sharedGraph" class="graph-status-tag">共享教材 · 只读</span>
      <button v-if="selectedGraphId && !sharedGraph" class="aly-btn-ghost danger" @click="handleDelete">
        <svg viewBox="0 0 24 24" class="btn-ico"><path d="M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6h14z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
        删除图谱
      </button>
    </div>

    <!-- 图谱主体 -->
    <div class="kg-container">
      <!-- 加载状态 -->
      <div v-if="store.loading" class="kg-state">
        <el-skeleton :rows="5" animated />
        <p class="state-text">正在加载知识图谱...</p>
      </div>

      <!-- 错误状态 -->
      <div v-else-if="store.error" class="kg-state">
        <p class="state-err">{{ store.error.type === 'network' ? '网络错误' : '加载失败' }}</p>
        <p class="state-sub">{{ store.error.message }}</p>
        <button class="aly-btn" @click="store.retryLoadGraphData()">重试</button>
      </div>

      <!-- 空状态 -->
      <div v-else-if="store.isEmpty" class="kg-state">
        <AlyIllustration name="graph" />
        <p class="state-text">还没有构建知识图谱</p>
        <button class="aly-btn" @click="$router.push('/student/library')">去知识库上传文档</button>
      </div>

      <section v-else-if="store.graphData && showChapters" class="textbook-contents" aria-labelledby="textbook-title">
        <h2 id="textbook-title">按章学习</h2>
        <p v-if="!textbookChapters.length">这份图谱还没有教材章节。可切到关系图查找知识点。</p>
        <p v-else-if="!currentCourseId">这份图谱还未绑定课程，可以浏览目录。</p>
        <article v-for="chapter in textbookChapters" :key="chapter.value" class="textbook-chapter">
          <div class="textbook-chapter-heading">
            <h3>{{ chapter.label }}</h3>
            <router-link v-if="currentCourseId" class="aly-btn-ghost" :to="{ path: '/student/plan', query: { chapter: chapter.label, course: currentCourseId } }">复习本章</router-link>
          </div>
          <ul v-if="chapter.children?.length" class="textbook-sections">
            <li v-for="section in chapter.children" :key="section.value" class="textbook-section">
              <span class="textbook-section-name">{{ section.label }}</span>
              <RouterLink v-if="currentCourseId" class="textbook-checkpoint"
                :to="{ path: '/student/evidence', query: { course_id: currentCourseId, topic: section.label.split(' ')[0] } }">检查点 →</RouterLink>
            </li>
          </ul>
        </article>
      </section>
      <!-- 图谱视图 -->
      <template v-else-if="store.graphData">
        <div class="kg-toolbar">
          <!-- 技能树是全图知识点视图（依赖边跨章），章/节钻取无意义故隐藏 -->
          <div v-if="!skillTreeMode" class="chapter-selector">
            <el-cascader
              v-model="chapterPathIds"
              :options="chapterOptions"
              :props="chapterSelectorProps"
              clearable
              filterable
              aria-label="选择章或节"
              size="small"
              placeholder="选择章 / 节"
              @change="onChapterPathChange"
            />
          </div>
          <div class="kg-search-wrapper">
            <el-autocomplete
              v-model="store.searchQuery"
              :fetch-suggestions="querySearch"
              placeholder="查找知识点"
              aria-label="查找知识点"
              :prefix-icon="Search"
              clearable
              size="small"
              @select="onSearchSelect"
            />
          </div>
          <div class="kg-controls">
            <span v-if="drillPath.length || overviewMode" class="current-scope-summary">{{ currentScopeSummary }}</span>
            <el-tooltip content="单击查看详情；双击章节进入下一级；双击知识点查看关联子图">
              <el-tag type="info" plain size="small">双击进入下一级</el-tag>
            </el-tooltip>
            <el-button
              size="small"
              :type="overviewMode ? 'primary' : 'default'"
              :plain="!overviewMode"
              @click="toggleOverview"
            >全图总览</el-button>
            <el-tooltip content="专属闯关视图：知识点按教材章序分层（第1章在上、合并笔记章靠后），解锁由依赖边决定——前置全部掌握才解锁后继；名字上色点 = 所属章，左侧可学清单直达刷题">
              <el-button
                size="small"
                :type="skillTreeMode ? 'primary' : 'default'"
                :plain="!skillTreeMode"
                @click="toggleSkillTree"
              >学习路径</el-button>
            </el-tooltip>
            <el-switch
              v-if="skillTreeMode"
              v-model="skillEdgesAll"
              active-text="全部前置关系"
              aria-label="显示全部前置关系"
              size="small"
            />
            <el-switch
              v-if="overviewMode"
              v-model="focusEssentials"
              active-text="聚焦重点"
              aria-label="聚焦重点知识点"
              size="small"
              @change="onFocusEssentialsChange"
            />
            <el-tooltip content="只看薄弱与未学的知识点（含章节骨架）——从统计直达该补的课">
              <el-button
                size="small"
                :type="weakUnlearnedOnly ? 'danger' : 'default'"
                :plain="!weakUnlearnedOnly"
                @click="toggleWeakUnlearned"
              >薄弱 {{ weakUnlearnedStats.weak }} · 未学 {{ weakUnlearnedStats.unlearned }}</el-button>
            </el-tooltip>
            <el-button
              v-if="isKnowledgePointLevel"
              size="small"
              :type="weakOnly ? 'warning' : 'default'"
              :plain="!weakOnly"
              @click="weakOnly = !weakOnly"
            >只看薄弱</el-button>
            <el-switch v-model="showLabels" active-text="标签" aria-label="显示节点标签" size="small" />
            <el-button-group size="small">
              <el-button :icon="ZoomIn" aria-label="放大图谱" title="放大图谱" @click="zoomIn" />
              <el-button :icon="ZoomOut" aria-label="缩小图谱" title="缩小图谱" @click="zoomOut" />
              <el-button :icon="Refresh" aria-label="重置图谱视图" title="重置图谱视图" @click="resetView" />
            </el-button-group>
          </div>
        </div>

        <!-- 面包屑导航 -->
        <div v-if="drillPath.length > 0" class="kg-breadcrumb">
          <button type="button" class="breadcrumb-item" @click="drillPath = []">全部章节</button>
          <template v-for="(node, idx) in drillPath" :key="node.id">
            <span class="breadcrumb-sep">&gt;</span>
            <button
              type="button"
              class="breadcrumb-item"
              :class="{ active: idx === drillPath.length - 1 }"
              :aria-current="idx === drillPath.length - 1 ? 'page' : undefined"
              @click="drillPath = drillPath.slice(0, idx + 1)"
            >
              {{ node.name }}
            </button>
          </template>
        </div>

        <!-- 图例 -->
        <div v-if="overviewMode" class="kg-legend">
          <span class="legend-label">三维总览 · 球色表示章节，外环表示掌握度；章名常显，选中后查看关系</span>
        </div>
        <div v-else class="kg-legend">
          <div class="legend-item" style="cursor: default">
            <span class="legend-label mastery-legend-title">节点颜色表示掌握度：</span>
          </div>
          <div class="legend-item" style="cursor: default">
            <span class="legend-dot" :style="{ background: '#10B981' }" />
            <span class="legend-label">已掌握 ≥70%</span>
          </div>
          <div class="legend-item" style="cursor: default">
            <span class="legend-dot" :style="{ background: '#F59E0B' }" />
            <span class="legend-label">进行中 30%~70%</span>
          </div>
          <div class="legend-item" style="cursor: default">
            <span class="legend-dot" :style="{ background: '#EF4444' }" />
            <span class="legend-label">薄弱 &lt;30%</span>
          </div>
          <div class="legend-item" style="cursor: default">
            <span class="legend-dot" :style="{ background: '#94A3B8' }" />
            <span class="legend-label">未学过</span>
          </div>
          <div v-if="skillTreeMode" class="legend-item" style="cursor: default">
            <span class="legend-label legend-hint">灰色节点表示前置未掌握，可点开查看补齐路径；名字旁色点表示所属章</span>
          </div>
          <div v-if="skillTreeMode" class="legend-item" style="cursor: default">
            <span class="legend-label legend-hint">默认只点亮悬停节点和它的前置链路；灰色虚线表示尚未解锁；打开「全部前置关系」可看全量</span>
          </div>
          <!-- 学习状态角标图例（2026-10-17）：与掌握度染色并列的第二信息层 -->
          <div class="legend-item legend-divider" style="cursor: default" />
          <div class="legend-item" style="cursor: default">
            <span class="legend-label mastery-legend-title">节点角标表示我的待处理项：</span>
          </div>
          <div
            v-for="def in NODE_BADGE_DEFS"
            :key="def.key"
            class="legend-item"
            style="cursor: default"
          >
            <span class="legend-badge" :style="{ '--badge-color': def.color }">
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path :d="def.icon" fill="none" stroke="currentColor" stroke-width="2"
                      stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </span>
            <span class="legend-label">{{ def.label }}</span>
          </div>
          <div class="legend-item" style="cursor: default">
            <span class="legend-label legend-note legend-hint">数字表示条数；图谱缩小时只保留图标</span>
          </div>
          <template v-if="isKnowledgePointLevel">
            <div class="legend-item legend-divider" style="cursor: default" />
            <div
              v-for="(color, type) in TYPE_COLORS"
              :key="type"
              class="legend-item"
              style="cursor: default"
            >
              <span class="legend-dot legend-dot-hollow" :style="{ borderColor: color }" />
              <span class="legend-label">{{ type }}</span>
            </div>
            <div class="legend-item relation-legend-item">
              <span class="relation-line dependency-line" />
              <span class="legend-label">依赖 / 前提</span>
            </div>
            <div class="legend-item relation-legend-item">
              <span class="relation-line semantic-line" />
              <span class="legend-label">其他关系（按类型着色）</span>
            </div>
          </template>
        </div>

        <!-- 图容器 + 详情面板 -->
        <div class="kg-chart-wrapper">
          <KnowledgeUniverse3D
            v-if="overviewMode"
            ref="graphRef3D"
            :data="currentGraphData!"
            :overview-data="store.graphData || undefined"
            :show-labels="showLabels"
            :focus-node-id="focusNodeId"
            @view-stats="universeStats = $event"
            @node-click="handleNodeClick"
            @node-dbl-click="handleNodeDoubleClick"
          />
          <KnowledgeGraph2D
            v-else
            ref="graphRef2D"
            :data="currentGraphData!"
            :show-labels="showLabels"
            :show-mastery-wave="true"
            :layout-mode="skillTreeMode ? 'skill' : overviewMode ? 'cluster' : 'force'"
            :focus-node-id="focusNodeId"
            :skill-edges-all="skillEdgesAll"
            @node-click="handleNodeClick"
            @node-dbl-click="handleNodeDoubleClick"
          />
          <GraphDetailPanel
            v-if="store.selectedNode"
            :node="store.selectedNode"
            :read-only="sharedGraph"
            :relation-node-ids="visibleRelationNodeIds"
            :course-id="currentCourseId"
            :allow-task="skillTreeMode"
            @close="store.selectNode(null)"
            @practice="goToNodePractice"
            @practice-question="goPracticeQuestion"
            @split-done="reloadAfterSplit"
            @plan-path="openPrereqPath"
            @learning-task="goSkillTask(store.selectedNode!)"
          />
          <!-- 技能树面板（M2）：闯关进度摘要 + 可学清单（左侧，避让右侧详情面板） -->
          <div v-if="skillTreeMode && skillSummary" class="skill-panel">
            <div class="skill-head">
              <h2>{{ prereqPath ? '学习顺序' : '现在可以学' }}</h2>
              <el-button text size="small" @click="toggleSkillTree">关闭</el-button>
            </div>
            <div class="skill-progress">
              <div class="skill-progress-track">
                <div class="skill-progress-fill" :style="{ width: skillProgressPct }" />
              </div>
              <span class="skill-progress-text">
                已掌握 {{ skillSummary.mastered }} / {{ skillTotal }} · 可开始 {{ skillSummary.unlocked }} · 未解锁 {{ skillSummary.locked }} · 进行中 {{ skillSummary.learning }}
              </span>
            </div>
            <!-- 学习路径模式（学习路径立项 M1）：目标前置闭包清单，返回可学清单按钮切换 -->
            <template v-if="prereqPath">
              <div class="skill-path-head">
                <span class="skill-path-target">目标：{{ pathTargetName }}</span>
                <el-button text size="small" @click="clearPathGoal()">← 返回可学清单</el-button>
              </div>
              <p class="skill-note">
                已达标 {{ prereqPath.total - prereqPath.totalInClosure }} / {{ prereqPath.total }} 个知识点 · 达到 70% 后推荐下一站
              </p>
              <div class="skill-path-recommend">
                <template v-if="prereqPath.stops.length">
                  <strong>{{ prereqPath.stops[0].node.id === pathGoal?.targetId ? '前置已补齐，接下来练目标' : '下一步建议' }}：{{ prereqPath.stops[0].node.name }}</strong>
                  <el-button type="primary" size="small" :disabled="currentCourseId == null" @click="goSkillPractice(prereqPath.stops[0].node)">开始练习 →</el-button>
                  <el-button size="small" :disabled="currentCourseId == null" @click="goSkillTask(prereqPath.stops[0].node)">带入持续学习任务</el-button>
                  <RouterLink v-if="currentCourseId" class="aly-btn-ghost"
                    :to="{ path: '/student/evidence', query: { course_id: currentCourseId, topic: prereqPath.stops[0].node.name } }">按知识点回练</RouterLink>
                </template>
                <strong v-else>目标及前置知识均已达标，路径已完成 ✓</strong>
                <span v-if="currentCourseId == null" class="skill-note">此图尚未绑定课程，暂不能进入对应练习</span>
              </div>
              <div v-if="prereqPath.truncated" class="skill-note skill-path-truncated">
                路径过长已截断：仅展示前 {{ PREREQ_PATH_CAP }} 站，其余 {{ prereqPath.truncated }} 站建议按章分批补齐
              </div>
              <div class="skill-group">
                <button
                  v-for="(stop, i) in prereqPath.stops"
                  :key="stop.node.id"
                  class="skill-row"
                  :disabled="i > 0 || currentCourseId == null"
                  @click="goSkillPractice(stop.node)"
                >
                  <span class="skill-path-idx">{{ i + 1 }}</span>
                  <span class="skill-name" :title="stop.node.name">
                    {{ stop.cycleMembers?.map(n => n.name).join('、') || stop.node.name }}
                    <em v-if="stop.cycleMembers" class="skill-path-cycle" :title="(stop.cycleMembers ?? []).map(n => n.name).join('、')">互为前置</em>
                    <em v-else-if="(stop.node.mastery ?? 0) > 0" class="skill-path-learning">进行中</em>
                  </span>
                  <span class="skill-go">{{ i === 0 ? '当前站 →' : '待前置' }}</span>
                </button>
              </div>
            </template>
            <template v-else>
            <p v-if="pathError" class="skill-note" role="alert">{{ pathError }}</p>
            <p class="skill-note">清单按教材顺序列出可以开始练习的知识点。想学某个尚未解锁的知识点时，选中它查看需要先补的内容。</p>
            <div v-if="!skillGroups.length" class="skill-empty aly-empty">
              <span>暂无可学知识点——全部已掌握或被前置锁定</span>
            </div>
            <div v-for="g in skillGroups" :key="g.chapter" class="skill-group">
              <div class="skill-chapter">{{ g.chapter }}（{{ g.nodes.length }}）</div>
              <button v-for="n in g.nodes" :key="n.id" class="skill-row" @click="goSkillPractice(n)">
                <span class="skill-name" :title="n.name">{{ n.name }}</span>
                <span class="skill-go">去练 →</span>
              </button>
            </div>
            </template>
          </div>
          <!-- 知识点关联子图（双击知识点弹出，1-hop 邻域） -->
          <KnowledgeSubgraphOverlay
            v-if="subgraphCenter"
            :center="subgraphCenter"
            :data="subgraphData"
            :loading="subgraphLoading"
            :max-neighbors="SUBGRAPH_MAX_NEIGHBORS"
            :truncated="subgraphTruncated"
            @close="closeSubgraph"
            @drill="openSubgraph"
          />
          <!-- 知识点层空状态 -->
          <div
            v-if="isKnowledgePointLevel && currentGraphData && currentGraphData.nodes.length === 0"
            class="kg-empty-overlay"
          >
            <div class="kg-empty-text">
              <span class="empty-icon">📭</span>
              <p>该节暂无知识点</p>
            </div>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Search, ZoomIn, ZoomOut, Refresh } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useKnowledgeStore } from '@/stores/knowledge'
import KnowledgeGraph2D from '@/components/KnowledgeGraph2D.vue'
import KnowledgeUniverse3D from '@/components/KnowledgeUniverse3D.vue'
import KnowledgeSubgraphOverlay from '@/components/KnowledgeSubgraphOverlay.vue'
import GraphDetailPanel from '@/components/GraphDetailPanel.vue'
import AlyIllustration from '@/components/aly/AlyIllustration.vue'
import { useGraph } from '@/composables/useGraph'

import { parseHierarchy, getVisibleData, tryDrillInto } from '@/utils/kgHierarchy'
import { computeSkillStates, skillStateSummary, unlockedUnlearned, PREREQ_RELATIONS, chapterOrderOf, compareSectionRank, computeMainChapters, computeChapterRootNames, PREREQ_PATH_CAP, type PrereqPath } from '@/utils/skillTree'
import { chapterColorOf } from '@/constants/knowledgeColors'
import { NODE_BADGE_DEFS } from '@/utils/nodeBadges'
import { useStudyTimer } from '@/composables/useStudyTimer'
import { fetchNodeNeighbors } from '@/api/knowledge'
import { fetchCourses, type Course } from '@/api/practice'
import { readSkillPathGoal, resolveSkillPath, skillGoalQuery, skillPracticeRoute, skillTaskRoute } from '@/utils/skillPath'
import { describeCourseGraphError, describeGraphError } from '@/utils/graphRoute'
import type { GraphNode, GraphData, NeighborsGraph } from '@/api/knowledge'

const route = useRoute()
const showChapters = computed(() => route.query.view !== 'graph' && route.query.view !== 'skill' && !route.query.skillTarget && !route.query.skillTargetUid)
const $router = useRouter()
const store = useKnowledgeStore()
const graphRef2D = ref<InstanceType<typeof KnowledgeGraph2D>>()
const graphRef3D = ref<InstanceType<typeof KnowledgeUniverse3D>>()
const universeStats = ref({ shownRelations: 0, scope: '全部章节' })
const { showLabels, handleSearch } = useGraph()

// 学习时长埋点（time-on-task）：页面可见时长近似，卸载/隐藏时安静上报
useStudyTimer('knowledge')
const selectedGraphId = ref<number | null>(null)
const sharedGraph = computed(() => Boolean(store.graphList.find(g => g.id === selectedGraphId.value)?.is_public))
const courses = ref<Course[]>([])
// "只看薄弱"过滤器（知识点层视图生效）：仅显示有记录且掌握度 <0.3 的知识点
const weakOnly = ref(false)
// 全图总览（可视化第二批）：整图按章节聚簇布局一次看全课程结构
const overviewMode = ref(false)
// 聚焦重点（总览默认开）：骨架章 ∪ 枢纽（度数前 20%）∪ 薄弱（有记录 <0.3）∪ 搜索焦点
const focusEssentials = ref(true)
const focusNodeId = ref<string | null>(null)
// 薄弱/未学视图（可视化第三批）：骨架章 ∪ 未学 ∪ 薄弱——与聚焦重点互斥
const weakUnlearnedOnly = ref(false)
// 技能树闯关（M1）：状态计算纯前端（图数据+掌握度现成零新接口），与总览/薄弱视图互斥。
// 口径：解锁线 0.7 与染色绿档同线；"依赖/前提"边 source=前置→target=依赖方；
// 前置环宁解锁勿假锁；锁定只作用于未学节点（见 utils/skillTree.ts）
const skillTreeMode = ref(false)
// 技能树依赖边显示（2026-10-14 降噪）：默认只点亮悬停/前置链路相关边，
// "全部依赖边"开关恢复常规强度全显
const skillEdgesAll = ref(false)
const skillStates = computed(() =>
  computeSkillStates(store.graphData?.nodes ?? [], store.graphData?.edges ?? []),
)
const skillSummary = computed(() =>
  skillTreeMode.value ? skillStateSummary(skillStates.value) : null,
)
const skillList = computed(() =>
  skillTreeMode.value ? unlockedUnlearned(skillStates.value, store.graphData?.nodes ?? []) : [],
)

/** 章级组（"第N章"直接挂接，章头概念）排同序号子章组（"N.x"）前的次级键 */
function chapterLevelRank(name: string): number {
  return /第\d+章/.test(name) ? 0 : 1
}

/** 可学清单按章分组（parseHierarchy 并集语义：跨章共享知识点多章同现不藏） */
const skillGroups = computed(() => {
  if (!skillTreeMode.value) return []
  const h = hierarchy.value
  const groups: { chapter: string; nodes: GraphNode[] }[] = []
  const seen = new Set<string>()
  if (h) {
    const byChapter = [...h.chapterKnowledgePoints.entries()]
      .map(([chapterId, kps]) => ({
        chapter: h.nodeMap.get(chapterId)?.name || '未命名章',
        nodes: kps.filter((n) => skillStates.value.get(n.id)?.state === 'unlocked'),
      }))
      .filter((g) => g.nodes.length > 0)
      // 组序与技能树视图分层同口径：教材章序优先（音序会把"11 排在 1.2 前"）；
      // 同章序号时「第N章」直接挂接组（章头概念）排在 N.x 子章组前
      .sort((a, b) =>
        chapterOrderOf(a.chapter) - chapterOrderOf(b.chapter)
        || chapterLevelRank(a.chapter) - chapterLevelRank(b.chapter)
        || a.chapter.localeCompare(b.chapter, 'zh-CN'))
    for (const g of byChapter) {
      for (const n of g.nodes) seen.add(n.id)
      groups.push(g)
    }
  }
  const orphans = skillList.value.filter((n) => !seen.has(n.id))
  if (orphans.length) groups.push({ chapter: '未挂接知识点', nodes: orphans })
  return groups
})

function toggleSkillTree() {
  skillTreeMode.value = !skillTreeMode.value
  prereqPath.value = null
  if (route.query.skillTarget || route.query.view === 'skill') clearPathGoal(!skillTreeMode.value)
  if (skillTreeMode.value) {
    overviewMode.value = false
    weakUnlearnedOnly.value = false
    drillPath.value = []
    weakOnly.value = false
    store.selectNode(null)
  }
}

// ── 学习路径模式（学习路径立项 M1）：详情面板「生成补齐路径」→ 面板切换为路径清单 ──
const prereqPath = ref<PrereqPath | null>(null)
const pathTargetName = ref('')
const pathGoal = computed(() => readSkillPathGoal(route.query))
const pathError = ref('')

function clearPathGoal(exit = false) {
  const { skillTarget: _target, skillTargetUid: _uid, view: _view, ...query } = route.query
  prereqPath.value = null
  pathError.value = ''
  $router.replace({ path: route.path, query: { ...query, ...(exit ? {} : { view: 'skill' }) } })
}

// 返回或刷新时只恢复目标身份，进度必须用当前登录学生的新图数据计算。
watch(() => [store.graphData, route.query.skillTarget, route.query.skillTargetUid, route.query.view], () => {
  prereqPath.value = null
  pathError.value = ''
  if (route.query.view === 'skill' || pathGoal.value) {
    skillTreeMode.value = true
    overviewMode.value = false
    weakUnlearnedOnly.value = false
    drillPath.value = []
  } else if (route.query.view === 'graph' || showChapters.value) {
    skillTreeMode.value = false
    // 关系图默认进入全图总览；否则顶层只有课程根节点，学生看不到知识结构。
    if (route.query.view === 'graph') overviewMode.value = true
  }
  const goal = pathGoal.value, data = store.graphData
  if (!goal || !data || selectedGraphId.value !== goal.graphId) return
  try {
    const resolved = resolveSkillPath(goal, data)
    prereqPath.value = resolved.path
    pathTargetName.value = resolved.target.name
  } catch (e) { pathError.value = e instanceof Error ? e.message : '路径读取失败' }
})

function openPrereqPath() {
  const target = store.selectedNode
  if (!target || target.type === 'Chapter') return
  const data = store.graphData
  if (!data) return
  if (!selectedGraphId.value) return
  $router.replace({ path: route.path, query: { view: 'skill', ...skillGoalQuery({ graphId: selectedGraphId.value, targetId: target.id, targetUid: target.uid || undefined }) } })
}

/** 仅带入身份草稿，课程、专题及原目标闭包由后端核验。 */
function goSkillTask(node: GraphNode) {
  const courseId = currentCourseId.value, graphId = selectedGraphId.value
  if (!node || node.type === 'Chapter' || !graphId || courseId == null || !node.uid) {
    ElMessage.warning('此站缺少课程或稳定身份，请继续原练习'); return
  }
  const target = pathGoal.value ?? { graphId, targetId: node.id, targetUid: node.uid }
  if (!target.targetUid) { ElMessage.warning('原目标缺少稳定身份，请重新选择'); return }
  $router.push(skillTaskRoute(target, courseId, node))
}

/** 可学清单行 → 直达刷题流（有课程走面板同款；无课程回退 kg_node_name 转发通道） */
function goSkillPractice(node: GraphNode) {
  const courseId = currentCourseId.value
  if (skillTreeMode.value && selectedGraphId.value) {
    if (courseId == null) { ElMessage.warning('此图尚未绑定课程，暂不能进入对应练习'); return }
    const goal = pathGoal.value ?? { graphId: selectedGraphId.value, targetId: node.id, targetUid: node.uid || undefined }
    try {
      const resolved = resolveSkillPath(goal, store.graphData!)
      const first = resolved.path.stops[0]?.node
      if (!first) return
      $router.push(skillPracticeRoute(goal, courseId, first))
    } catch (e) { ElMessage.warning(e instanceof Error ? e.message : '路径暂不可用') }
    return
  }
  if (courseId == null) {
    $router.push({ path: '/student/practice', query: { kg_node_name: node.name } })
    return
  }
  $router.push({
    path: '/student/practice/panel',
    query: { module: String(courseId), kgNodeName: node.name },
  })
}

/** 全图口径统计（排除章节节点）：薄弱=有记录且 <0.3，未学=无做题记录 */
const weakUnlearnedStats = computed(() => {
  let weak = 0
  let unlearned = 0
  for (const node of store.graphData?.nodes ?? []) {
    if (node.type === 'Chapter') continue
    if (node.mastery == null) unlearned += 1
    else if (node.mastery < 0.3) weak += 1
  }
  return { weak, unlearned }
})
const currentCourseId = computed(() => (
  courses.value.filter(c => c.kg_id === selectedGraphId.value).length === 1
    ? courses.value.find(c => c.kg_id === selectedGraphId.value)!.course_id : null
))

// 掌握度映射：节点名 → 掌握度(0~1 | null=未学过)，用于节点球"装水"染色。
// 数据来自图数据接口的 with_mastery 合入（后端按图绑定课程拉取当前学生掌握度，
// 知识点=直查值、章/节=子级平均），无需再单独拉层级树。
const masteryMap = computed<Record<string, number | null>>(() => {
  const map: Record<string, number | null> = {}
  for (const node of store.graphData?.nodes ?? []) {
    map[node.name] = node.mastery ?? null
  }
  return map
})

/** 技能树视图（M2）章归属标注：知识点 → 主章（名 + 章色），复用 utils/skillTree 的
 *  computeMainChapters（与锁定判定的同章口径完全一致）：直接挂接章上溯到根章直接子章、
 *  多父取教材序最小。章色按章名 zh-CN 序稳定分配（见 constants/knowledgeColors），
 *  未挂接的知识点不给色点。 */
const skillChapterAssignments = computed(() => {
  const map = new Map<string, { name: string; color: string }>()
  if (!store.graphData) return map
  const mainChapters = computeMainChapters(store.graphData.nodes, store.graphData.edges)
  const names = [...new Set([...mainChapters.values()].filter(c => c !== '未挂接'))]
  for (const [nodeId, chapter] of mainChapters) {
    if (chapter === '未挂接') continue
    map.set(nodeId, { name: chapter, color: chapterColorOf(names, chapter) })
  }
  return map
})

/** 技能树层内小节组（2026-10-14 降噪，P1）：主章内直接挂接小节名——在知识点的直接
 *  挂接章里，取根章与主章一致、深度最大（最具体）者；直接挂主章本身 → ''（章头直挂组，
 *  布局排序最前）。上溯口径与 computeMainChapters 一致（computeChapterRootNames）。
 *  布局按小节组聚拢排序后，同小节的相关概念不再被纯音序打散到行首行尾。 */
const skillSectionAssignments = computed(() => {
  const map = new Map<string, string>()
  if (!store.graphData) return map
  const rootNames = computeChapterRootNames(store.graphData.nodes, store.graphData.edges)
  const nodeById = new Map(store.graphData.nodes.map(n => [n.id, n]))
  const directParents = new Map<string, string[]>()
  for (const e of store.graphData.edges) {
    if ((e.relationship_name || '').trim() !== '包含') continue
    const s = nodeById.get(e.source)
    const t = nodeById.get(e.target)
    if (!s || !t || s.type !== 'Chapter' || s.id === t.id || t.type === 'Chapter') continue
    const arr = directParents.get(t.id) || []
    arr.push(s.id)
    directParents.set(t.id, arr)
  }
  for (const [nodeId, main] of skillChapterAssignments.value) {
    const candidates = (directParents.get(nodeId) || [])
      .map(id => ({ id, info: rootNames.get(id) }))
      .filter(c => c.info && c.info.root === main.name)
    if (!candidates.length) {
      map.set(nodeId, '')
      continue
    }
    candidates.sort((a, b) => (b.info!.depth - a.info!.depth) || a.id.localeCompare(b.id))
    const best = candidates[0]!
    const name = nodeById.get(best.id)?.name || ''
    map.set(nodeId, name === main.name ? '' : name)
  }
  return map
})

/** 技能树闯关进度（M2 进度摘要）：已掌握 / 全部知识点 · 可解锁强调 */
const skillTotal = computed(() => {
  const s = skillSummary.value
  return s ? s.locked + s.unlocked + s.learning + s.mastered : 0
})
const skillProgressPct = computed(() => {
  const s = skillSummary.value
  return s && skillTotal.value ? `${Math.round((s.mastered / skillTotal.value) * 100)}%` : '0%'
})

// 钻取状态
const drillPath = ref<GraphNode[]>([])
const chapterPathIds = ref<string[]>([])
const chapterSelectorProps = {
  checkStrictly: true,
  emitPath: true,
  value: 'value',
  label: 'label',
  children: 'children',
}

// 钻取路径改变时回到本层完整视图。
watch(drillPath, () => {
  chapterPathIds.value = drillPath.value.map(node => node.id)
  store.selectNode(null)
})

const TYPE_COLORS: Record<string, string> = {
  Concept: '#7C3AED', Algorithm: '#F59E0B', DataStructure: '#10B981',
  Protocol: '#3B82F6', Principle: '#EC4899', Term: '#94A3B8',
  Technology: '#06B6D4', Model: '#F97316',
}

// 层级结构（依赖 store.graphData）
const hierarchy = computed(() => {
  if (!store.graphData) return null
  return parseHierarchy(store.graphData)
})

interface ChapterOption {
  value: string
  label: string
  children?: ChapterOption[]
}

const chapterOptions = computed<ChapterOption[]>(() => {
  if (!hierarchy.value) return []
  const buildOption = (node: GraphNode, visited: Set<string>): ChapterOption => {
    if (visited.has(node.id)) return { value: node.id, label: node.name }
    const nextVisited = new Set(visited).add(node.id)
    const children = [...(hierarchy.value?.chapterChildren.get(node.id) || [])]
      .sort((a, b) => compareSectionRank(a.name, b.name))
      .map(child => buildOption(child, nextVisited))
    return {
      value: node.id,
      label: node.name,
      ...(children.length ? { children } : {}),
    }
  }
  return [...hierarchy.value.topLevelChapters]
    .sort((a, b) => chapterOrderOf(a.name) - chapterOrderOf(b.name))
    .map(node => buildOption(node, new Set()))
})

const textbookChapters = computed(() => {
  const isNumberedChapter = (option: ChapterOption) => /^第\s*\d+\s*章/.test(option.label)
  return chapterOptions.value.flatMap(option => {
    if (isNumberedChapter(option)) return [option]
    return option.children?.filter(isNumberedChapter) ?? []
  })
})

function onChapterPathChange(value: string[] | string | null) {
  if (!hierarchy.value || !Array.isArray(value) || value.length === 0) {
    drillPath.value = []
    return
  }
  drillPath.value = value
    .map(id => hierarchy.value?.nodeMap.get(id))
    .filter((node): node is GraphNode => Boolean(node))
}

// 当前层级应展示的图谱数据。进入具体小节后切换为“知识点掌握度 + 关系”视图。
const currentGraphData = computed<GraphData | null>(() => {
  if (!store.graphData || !hierarchy.value) return store.graphData

  // 注入掌握度（节点名 → 掌握度 0~1 | null=未学过），用于节点球"装水"染色
  const injectMastery = (nodes: GraphNode[]) =>
    nodes.map(n => ({ ...n, mastery: masteryMap.value[n.name] ?? null }))

  // 技能树模式：给未学且被前置锁定的节点打展示标记（KG2D 灰显 + 🔒）
  const markLocked = (nodes: GraphNode[]) =>
    skillTreeMode.value
      ? nodes.map(n => ({ ...n, locked: skillStates.value.get(n.id)?.state === 'locked' }))
      : nodes

  // 技能树专属视图（M2）：全图知识点（章/节不参与闯关）+ 仅"依赖/前提"边，
  // 交给 KG2D 按依赖分层布局；节点注入锁定标记与顶层章归属（名字上色点标注）
  if (skillTreeMode.value) {
    const nodes = injectMastery(store.graphData.nodes)
      .filter(node => node.type !== 'Chapter')
      .map(node => {
        const chapter = skillChapterAssignments.value.get(node.id)
        return {
          ...node,
          locked: skillStates.value.get(node.id)?.state === 'locked',
          chapterColor: chapter?.color,
          chapterName: chapter?.name,
          skillSection: skillSectionAssignments.value.get(node.id) || '',
        }
      })
    const nodeIds = new Set(nodes.map(node => node.id))
    const edges = store.graphData.edges.filter(edge => (
      nodeIds.has(edge.source)
      && nodeIds.has(edge.target)
      && PREREQ_RELATIONS.has((edge.relationship_name || '').trim())
    ))
    const nodeTypes: Record<string, number> = {}
    for (const node of nodes) nodeTypes[node.type] = (nodeTypes[node.type] || 0) + 1
    return {
      nodes,
      edges,
      stats: {
        total_nodes: nodes.length,
        total_edges: edges.length,
        node_types: nodeTypes,
      },
    }
  }

  // 全图总览：整图渲染（KG2D 章节聚簇布局）。默认"聚焦重点"——
  // 骨架章 ∪ 枢纽（度数前 20%）∪ 薄弱（有记录 <0.3）∪ 搜索焦点；"聚焦重点"开关
  // 随时看全量；"薄弱/未学"统计卡点击进入薄弱/未学视图（骨架章 ∪ 未学 ∪ 薄弱）
  if (overviewMode.value) {
    const all = injectMastery(store.graphData.nodes)
    let nodes: GraphNode[]
    if (weakUnlearnedOnly.value) {
      nodes = all.filter(node => (
        node.type === 'Chapter'
        || node.mastery == null
        || (node.mastery != null && node.mastery < 0.3)
        || node.id === focusNodeId.value
      ))
    } else {
      nodes = focusEssentials.value && all.length > 40
        ? essentialNodes(all)
        : all
    }
    const nodeIds = new Set(nodes.map(node => node.id))
    const edges = store.graphData.edges.filter(edge => (
      nodeIds.has(edge.source) && nodeIds.has(edge.target)
    ))
    const nodeTypes: Record<string, number> = {}
    for (const node of nodes) nodeTypes[node.type] = (nodeTypes[node.type] || 0) + 1
    return {
      nodes,
      edges,
      stats: {
        total_nodes: nodes.length,
        total_edges: edges.length,
        node_types: nodeTypes,
      },
    }
  }

  const base = getVisibleData(store.graphData, drillPath.value, hierarchy.value)
  const projectedBase = base

  const currentChapter = drillPath.value[drillPath.value.length - 1]
  const isSectionView = drillPath.value.length >= 2
    || (drillPath.value.length === 1
      && (hierarchy.value.chapterChildren.get(currentChapter?.id || '')?.length || 0) === 0)

  if (isSectionView) {
    const knowledgeNodes = injectMastery(projectedBase.nodes).filter(node => node.type !== 'Chapter')
    // "只看薄弱"过滤器：仅保留有记录且掌握度 <0.3 的知识点（无记录不算薄弱）
    const nodes = markLocked(weakOnly.value
      ? knowledgeNodes.filter(node => node.mastery != null && node.mastery < 0.3)
      : knowledgeNodes)
    const nodeIds = new Set(nodes.map(node => node.id))
    const edges = projectedBase.edges.filter(edge => (
      nodeIds.has(edge.source)
      && nodeIds.has(edge.target)
    ))
    const nodeTypes: Record<string, number> = {}
    for (const node of nodes) nodeTypes[node.type] = (nodeTypes[node.type] || 0) + 1
    return {
      nodes,
      edges,
      stats: {
        total_nodes: nodes.length,
        total_edges: edges.length,
        node_types: nodeTypes,
      },
    }
  }

  return {
    ...projectedBase,
    nodes: markLocked(injectMastery(projectedBase.nodes)),
  }
})

/** 聚焦重点筛选：骨架章 ∪ 枢纽（度数前 20%）∪ 薄弱（有记录 <0.3）∪ 搜索焦点 */
function essentialNodes(all: GraphNode[]): GraphNode[] {
  const sorted = [...all].sort((a, b) => (b.degree || 0) - (a.degree || 0))
  const hubCount = Math.max(10, Math.round(all.length * 0.2))
  const hubIds = new Set(sorted.slice(0, hubCount).map(node => node.id))
  return all.filter(node => (
    node.type === 'Chapter'
    || hubIds.has(node.id)
    || (node.mastery != null && node.mastery < 0.3)
    || node.id === focusNodeId.value
  ))
}

function toggleOverview() {
  overviewMode.value = !overviewMode.value
  skillTreeMode.value = false
  if (overviewMode.value) {
    showLabels.value = false
    drillPath.value = []
    weakOnly.value = false
    store.selectNode(null)
    focusEssentials.value = false
    weakUnlearnedOnly.value = false
  } else {
    weakUnlearnedOnly.value = false
  }
}

/** 统计卡点击：不在总览则进入总览并直接进入薄弱/未学视图；在总览则切换该视图 */
function toggleWeakUnlearned() {
  skillTreeMode.value = false
  if (!overviewMode.value) {
    overviewMode.value = true
    drillPath.value = []
    weakOnly.value = false
    store.selectNode(null)
    focusEssentials.value = false
    weakUnlearnedOnly.value = true
    return
  }
  weakUnlearnedOnly.value = !weakUnlearnedOnly.value
  if (weakUnlearnedOnly.value) focusEssentials.value = false
}

function onFocusEssentialsChange(value: string | number | boolean) {
  // 聚焦重点与薄弱/未学视图互斥
  if (value) weakUnlearnedOnly.value = false
}

const currentScopeSummary = computed(() => {
  const data = currentGraphData.value
  if (!data) return ''
  if (skillTreeMode.value) {
    return `技能树视图 · ${data.nodes.length} 知识点 · ${data.edges.length} 依赖边`
  }
  if (overviewMode.value) {
    const mode = weakUnlearnedOnly.value ? '薄弱/未学视图' : focusEssentials.value ? '聚焦重点' : '全量'
    return `三维 · ${mode} · 载入 ${data.nodes.length} 节点 · 显示 ${universeStats.value.shownRelations}/${data.edges.length} 条关系 · ${universeStats.value.scope}`
  }
  const knowledgeCount = data.nodes.filter(node => node.type !== 'Chapter').length
  if (isKnowledgePointLevel.value) {
    const connectedIds = new Set<string>()
    for (const edge of data.edges) {
      connectedIds.add(edge.source)
      connectedIds.add(edge.target)
    }
    const isolatedCount = data.nodes.filter(node => !connectedIds.has(node.id)).length
    const dependencyCount = data.edges.filter(edge => (
      edge.relationship_name === '依赖' || edge.relationship_name === '前提'
    )).length
    const semanticCount = data.edges.length - dependencyCount
    return `本节 ${knowledgeCount} 个知识点 · 前置/后置 ${dependencyCount} 条 · 其他关系 ${semanticCount} 条${isolatedCount ? ` · ${isolatedCount} 个节点暂无直接关系` : ''}`
  }
  return `${data.nodes.filter(node => node.type === 'Chapter').length} 个下级章节`
})

const visibleRelationNodeIds = computed(() => new Set(
  (currentGraphData.value?.nodes ?? []).map(node => node.id),
))

// 是否在知识点层（控制图例和类型筛选）
const isKnowledgePointLevel = computed(() => {
  if (drillPath.value.length === 0) return false
  const currentChapter = drillPath.value[drillPath.value.length - 1]
  const subSections = hierarchy.value?.chapterChildren.get(currentChapter.id)
  // 知识点层：进入任意具体小节（支持更深层级）或无子节的章节。
  return drillPath.value.length >= 2 || (drillPath.value.length === 1 && (subSections?.length || 0) === 0)
})

function handleNodeClick(node: GraphNode) {
  // 单击只负责选中并查看详情。
  store.selectNode(node)
}

function handleNodeDoubleClick(node: GraphNode) {
  if (!hierarchy.value) return
  if (node.type === 'Chapter') {
    // 总览中双击章 → 退出总览，进入该章的层级钻取
    if (overviewMode.value) {
      overviewMode.value = false
      drillPath.value = tryDrillInto(node, [], hierarchy.value) ?? []
      store.selectNode(null)
      return
    }
    const newPath = tryDrillInto(node, drillPath.value, hierarchy.value)
    if (newPath !== null) drillPath.value = newPath
    store.selectNode(null)
    return
  }
  // 知识点：双击打开以它为中心的关联子图（1-hop 邻域），层级钻取到此为止
  openSubgraph(node)
}

// ---------- 知识点关联子图（1-hop 邻域） ----------

const subgraphCenter = ref<GraphNode | null>(null)
const subgraphData = ref<NeighborsGraph | null>(null)
const subgraphLoading = ref(false)
const SUBGRAPH_MAX_NEIGHBORS = 40
// 邻居超过上限被截断时提示（total_neighbors 是后端统计的完整邻居数）
const subgraphTruncated = computed(() => (
  subgraphData.value != null
  && subgraphData.value.nodes.length - 1 < (subgraphCenter.value ? subgraphData.value.total_neighbors : 0)
))

async function openSubgraph(node: GraphNode) {
  subgraphCenter.value = node
  subgraphLoading.value = true
  subgraphData.value = null
  try {
    const graph = await fetchNodeNeighbors(store.currentGraphName || undefined, node.id, SUBGRAPH_MAX_NEIGHBORS)
    // 注入掌握度（masteryMap 覆盖全图节点名，邻居必在其中），档位染色与主视图一致
    graph.nodes = graph.nodes.map(n => ({ ...n, mastery: masteryMap.value[n.name] ?? null }))
    subgraphData.value = graph
  } catch (e) {
    console.error('加载关联子图失败:', e)
    ElMessage.error('关联子图加载失败，请重试')
    subgraphCenter.value = null
  } finally {
    subgraphLoading.value = false
  }
}

function closeSubgraph() {
  subgraphCenter.value = null
  subgraphData.value = null
}

/** 同名异义拆分完成：刷新图数据（拆出的新节点与重定向的边落库后可见） */
async function reloadAfterSplit() {
  const graphName = store.currentGraphName
  if (graphName) {
    await store.loadGraphData(graphName, true)
  }
}

function goToNodePractice() {
  const node = store.selectedNode
  const courseId = currentCourseId.value
  if (!node || courseId == null) {
    ElMessage.warning('当前节点暂无对应题目合集')
    return
  }

  // 技能树中直接查看当前节点题目也带回程身份；原有直练入口保留，面板会提示缺少的前置。
  if (skillTreeMode.value && selectedGraphId.value && node.type !== 'Chapter') {
    const goal = pathGoal.value && prereqPath.value?.nodeIds.includes(node.id)
      ? pathGoal.value : { graphId: selectedGraphId.value, targetId: node.id, targetUid: node.uid || undefined }
    $router.push(skillPracticeRoute(goal, courseId, node))
    return
  }

  $router.push({
    path: '/student/practice/panel',
    query: {
      module: String(courseId),
      kgNodeName: node.name,
    },
  })
}

/** 到期复习条目里的具体题目：直接进练习面板做这一道 */
function goPracticeQuestion(questionId: number) {
  $router.push({
    path: '/student/practice/panel',
    query: { questionId: String(questionId), idList: String(questionId), randomIndex: '0' },
  })
}

function querySearch(query: string, cb: (results: any[]) => void) {
  if (!query.trim()) return cb([])
  handleSearch(query).then(() => {
    const data = currentGraphData.value
    const results = (data?.nodes ?? [])
      .filter((n: { name: string }) => n.name.toLowerCase().includes(query.toLowerCase()))
      .slice(0, 10)
      .map((n: { name: string; id: string }) => ({ value: n.name, nodeId: n.id }))
    cb(results)
  })
}

function onSearchSelect(item: { value: string; nodeId: string }) {
  const data = currentGraphData.value
  focusNodeId.value = item.nodeId  // 焦点节点名字常显（标签分级）并在聚焦重点下保留
  const node = data?.nodes.find((n: { id: string }) => n.id === item.nodeId)
  if (node) {
    handleNodeClick(node)
  }
}

function zoomIn() {
  if (overviewMode.value) { graphRef3D.value?.zoomIn(); return }
  graphRef2D.value?.zoomIn()
}

function zoomOut() {
  if (overviewMode.value) { graphRef3D.value?.zoomOut(); return }
  graphRef2D.value?.zoomOut()
}

function resetView() {
  if (overviewMode.value) { graphRef3D.value?.resetView(); return }
  graphRef2D.value?.resetView()
}

function onGraphSelect(graphId: number) {
  drillPath.value = []  // 切换图谱时重置钻取路径
  const graph = store.graphList.find(g => g.id === graphId)
  if (graph && graph.status === 'completed') {
    $router.push({ query: { graphId } })
  }
}

async function handleDelete() {
  if (!selectedGraphId.value) return
  const graph = store.graphList.find(g => g.id === selectedGraphId.value)
  if (!graph) return
  try {
    await ElMessageBox.confirm(
      `确定要删除图谱"${graph.original_filename}"吗？此操作不可恢复。`,
      '确认删除',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' }
    )
  } catch {
    return // 用户取消
  }
  try {
    await store.deleteKgGraph(graph.id, graph.graph_name)
    ElMessage.success('图谱已删除')
    selectedGraphId.value = null
  } catch (e: any) {
    ElMessage.error(e?.message || '删除图谱失败')
  }
}

async function loadGraphByRoute() {
  // 优先处理学科跳转：module 为学科（course_id），通过 kg_graphs.course_id 找到对应图谱
  const moduleId = route.query.module ? Number(route.query.module) : null
  if (moduleId) {
    await selectGraphByCourse(moduleId)
    return
  }

  const graphId = route.query.graphId ? Number(route.query.graphId) : null
  if (graphId) {
    store.currentGraphId = graphId
    selectedGraphId.value = graphId
    const graph = store.graphList.find(g => g.id === graphId)
    if (graph && graph.status === 'completed') {
      await store.loadGraphData(graph.graph_name, Boolean(route.query.skillTarget))
    } else {
      // 列表按账号可见范围过滤：查不到也可能是他人私有图，不能统一说成"未构建完成"
      store.error = { type: 'not_found', message: describeGraphError(graph) }
    }
  } else {
    const recentCompleted = store.graphList.find(g => g.status === 'completed')
    if (recentCompleted) {
      store.currentGraphId = recentCompleted.id
      selectedGraphId.value = recentCompleted.id
      await store.loadGraphData(recentCompleted.graph_name)
    } else {
      const recent = store.graphList[0]
      if (recent) {
        store.currentGraphId = recent.id
        selectedGraphId.value = recent.id
        if (recent.status === 'completed') {
          await store.loadGraphData(recent.graph_name)
        } else if (recent.status === 'failed') {
          store.error = { type: 'not_found', message: '该图谱构建失败，请重新上传文档' }
        }
      }
    }
  }
}

/**
 * 根据学科（course_id）选择对应知识图谱。
 * 通过 kg_graphs.course_id 建立 学科 → 图谱 的映射关系。
 */
async function selectGraphByCourse(courseId: number) {
  const course = courses.value.find(c => c.course_id === courseId)
  const graph = course?.kg_id != null ? store.graphList.find(g => g.id === course.kg_id) : undefined
  if (graph) {
    store.currentGraphId = graph.id
    selectedGraphId.value = graph.id
  }
  const message = describeCourseGraphError(course, graph)
  if (!graph || message) {
    store.error = { type: 'not_found', message }
    return
  }
  await store.loadGraphData(graph.graph_name)
}

watch(() => [route.query.graphId, route.query.module], () => {
  drillPath.value = []
  loadGraphByRoute()
})

onMounted(async () => {
  await Promise.all([store.loadGraphList(), fetchCourses().then(data => { courses.value = data }).catch(() => { courses.value = [] })])
  drillPath.value = []
  await loadGraphByRoute()
})
</script>

<style scoped lang="scss">
.skill-path-recommend { display: flex; flex-direction: column; gap: 10px; padding: 12px; margin: 10px 0; border: 1px solid var(--bg-divider); border-radius: 10px; font-size: 13px; }
.skill-path-recommend .el-button { align-self: flex-start; }
.skill-row:disabled { opacity: .55; cursor: default; }
.kg-shell {
  display: flex;
  flex-direction: column;
}

.learning-map-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px 20px;
  margin-bottom: 18px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--bg-divider);
}
.learning-map-heading h1 { margin: 0 0 6px; font-size: var(--page-heading-size); }
.learning-map-heading p { margin: 0; color: var(--text-secondary); font-size: 13px; line-height: 1.7; }
.map-views, .textbook-chapter-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.map-views [aria-current="page"] { color: var(--color-primary); }
.textbook-contents { max-width: var(--page-width); width: 100%; margin: 0 auto; padding: 10px 0 28px; overflow: auto; }
.textbook-contents h2 { font-size: 19px; margin-bottom: 16px; }
.textbook-chapter { padding: 16px 0; border-top: 1px solid var(--bg-divider); }
.textbook-chapter-heading { justify-content: space-between; }
.textbook-chapter h3 { margin: 0; font-size: 16px; }
.textbook-sections {
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
  color: var(--text-secondary);
}
.textbook-section {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 40px;
  padding: 8px 0;
  border-top: 1px solid var(--bg-divider);
  line-height: 1.6;
}
.textbook-section-name { min-width: 0; }
.textbook-checkpoint {
  flex: none;
  color: var(--text-tertiary);
  font-size: 12px;
  white-space: nowrap;
}
.textbook-checkpoint:hover { color: var(--color-primary); }

.kg-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  padding: 0 2px;
  margin-bottom: 14px;

  .btn-ico {
    width: 14px;
    height: 14px;
  }

  .danger:hover {
    color: var(--red);
    border-color: var(--red);
  }
}

.graph-status-tag {
  color: var(--red);
  margin-left: 8px;
  font-size: 12px;

  &.pending {
    color: var(--orange);
  }
}

.kg-container {
  display: flex;
  flex-direction: column;
  flex: 1 0 auto;
  min-height: 520px;
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  overflow: hidden;
}

.kg-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  height: 100%;
  padding: 48px;

  .state-text {
    margin: 0;
    color: var(--text-secondary);
    font-size: 14px;
  }

  .state-err {
    margin: 0;
    font-size: 16px;
    font-weight: 700;
    color: var(--red);
  }

  .state-sub {
    margin: 0;
    font-size: 12px;
    color: var(--text-tertiary);
  }

  .empty-graph-icon {
    font-size: 40px;
  }
}

.kg-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 16px;
  padding: 12px 20px;
  background: var(--bg-container);
  border-bottom: 1px solid var(--bg-divider);
}

.current-scope-summary {
  color: var(--text-tertiary);
  font-size: 12px;
  white-space: nowrap;
}

.chapter-selector {
  width: 300px;
  flex-shrink: 0;

  :deep(.el-cascader) {
    width: 100%;
  }
}

.kg-search-wrapper {
  flex: 1;
  max-width: 320px;
}

.kg-controls {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 12px;
}

.kg-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 8px 20px;
  background: var(--bg-container);
  border-bottom: 1px solid var(--bg-divider);
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 4px;
  cursor: pointer;
  font-size: 11px;
  color: var(--text-tertiary);
  transition: all 0.2s;

  &:hover {
    background: var(--bg-content);
  }

  &.inactive {
    opacity: 0.4;
  }
}

.legend-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

/* 掌握度档位图例：标题 + 类型色空心点 + 分隔线 */
.mastery-legend-title {
  font-weight: 600;
  color: var(--text-secondary);
}

.legend-dot-hollow {
  background: transparent !important;
  border: 2px solid currentColor;
}

/* 学习状态角标图例：小圆底 + 类型色图标，与图谱节点角标同色 */
.legend-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  color: var(--badge-color, #e2e8f0);
  background: color-mix(in srgb, var(--badge-color, #64748b) 20%, transparent);
  border: 1px solid color-mix(in srgb, var(--badge-color, #64748b) 72%, transparent);

  svg {
    width: 10px;
    height: 10px;
  }
}

.legend-note {
  color: var(--text-tertiary);
  font-size: 10px;
}

.legend-divider {
  width: 1px;
  height: 14px;
  padding: 0;
  background: var(--bg-divider);
  margin: 0 4px;
}

.relation-line {
  width: 20px;
  height: 2px;
  border-radius: 2px;
}

.dependency-line {
  background: #38bdf8;
  box-shadow: 0 0 6px #38bdf8;
}

.semantic-line {
  background: #a78bfa;
  box-shadow: 0 0 6px #a78bfa;
}

.kg-chart-wrapper {
  flex: 1;
  min-height: 320px;
  position: relative;
  overflow: hidden;
}

/* 手机/窄屏：工具栏和图例会自然堆叠，容器改为随内容增高，由整页滚动。 */
@media (max-width: 900px) {
  .kg-container {
    flex: 0 0 auto;
    min-height: 0;
    overflow: visible;
  }

  .kg-chart-wrapper {
    flex: 0 0 auto;
    min-height: 340px;
  }

  .kg-legend {
    padding: 10px 12px;
  }

  .legend-hint {
    display: none;
  }
}

/* 技能树可学清单：左侧浮层（避让右侧详情面板），与详情面板同级 z-index */
.skill-panel {
  position: absolute;
  left: 16px;
  top: 16px;
  width: 300px;
  max-height: calc(100% - 32px);
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px 16px;
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  overflow-y: auto;
  z-index: 20;
}

.skill-head {
  display: flex;
  align-items: center;
  gap: 8px;

  h2 {
    margin: 0;
    font-size: 14px;
    color: var(--text-primary);
    flex: 1;
    flex-shrink: 0;
    white-space: nowrap;
  }
}

/* 闯关进度摘要（M2）：已掌握占比进度条 + 四态计数行 */
.skill-progress {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.skill-progress-track {
  height: 6px;
  border-radius: 3px;
  background: var(--bg-content);
  overflow: hidden;
}

.skill-progress-fill {
  height: 100%;
  border-radius: 3px;
  background: linear-gradient(90deg, var(--color-primary), #a855f7);
  transition: width 0.5s ease;
}

.skill-progress-text {
  font-size: 10px;
  color: var(--text-tertiary);
  line-height: 1.5;
}

.skill-note {
  margin: 0;
  font-size: 11px;
  color: var(--text-tertiary);
  line-height: 1.6;
}

/* 学习路径模式：目标行与截断提示 */
.skill-path-head {
  display: flex;
  align-items: center;
  gap: 8px;

  .skill-path-target {
    flex: 1;
    font-size: 12px;
    font-weight: 600;
    color: var(--text-primary);
  }
}

.skill-path-truncated {
  color: var(--el-color-warning);
}

.skill-empty {
  padding: 16px;
  font-size: 12px;
}

.skill-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.skill-chapter {
  font-size: 11px;
  font-weight: 700;
  color: var(--text-tertiary);
  letter-spacing: 0.04em;
  margin-top: 6px;
}

.skill-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-primary);
  cursor: pointer;
  text-align: left;
  transition: all 0.2s ease;

  &:hover {
    border-color: var(--accent-border);
    background: var(--accent-soft);

    .skill-go { color: var(--color-primary); }
  }

  /* 学习路径模式：站序号 / 互为前置环标注 / 进行中标注 */
  .skill-path-idx {
    flex-shrink: 0;
    width: 20px;
    height: 20px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border-radius: 50%;
    background: var(--accent-soft);
    color: var(--color-primary);
    font-size: 11px;
    font-weight: 600;
  }

  .skill-path-cycle,
  .skill-path-learning {
    display: inline-block;
    margin-left: 6px;
    padding: 0 5px;
    border-radius: var(--radius-sm);
    font-size: 10px;
    font-style: normal;
    vertical-align: 1px;
  }

  .skill-path-cycle {
    border: 1px solid var(--el-color-warning);
    color: var(--el-color-warning);
  }

  .skill-path-learning {
    border: 1px solid var(--el-color-primary);
    color: var(--el-color-primary);
  }

  .skill-name {
    flex: 1;
    min-width: 0;
    font-size: 12px;
    color: var(--text-primary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .skill-go {
    font-size: 10px;
    color: var(--text-tertiary);
    flex-shrink: 0;
  }
}

.kg-breadcrumb {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 20px;
  background: var(--bg-primary);
  border-bottom: 1px solid var(--bg-divider);
  font-size: 13px;
}

.breadcrumb-item {
  padding: 2px 0;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  cursor: pointer;
  transition: color 0.2s;
  max-width: 240px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;

  &:hover {
    color: var(--text-primary);
  }

  &.active {
    color: var(--color-primary);
    font-weight: 600;
  }
}

.breadcrumb-sep {
  color: var(--text-tertiary);
  font-size: 11px;
}

.kg-empty-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(5, 5, 5, 0.6);
  backdrop-filter: blur(2px);
  z-index: 50;
  pointer-events: none;
}

.kg-empty-text {
  text-align: center;
  color: var(--text-tertiary);

  .empty-icon {
    font-size: 40px;
    display: block;
    margin-bottom: 8px;
  }

  p {
    margin: 0;
    font-size: 14px;
  }
}
</style>
