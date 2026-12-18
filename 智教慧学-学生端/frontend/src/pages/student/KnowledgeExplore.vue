<template>
  <div class="aly-page kg-shell">
    <header class="learning-map-heading course-heading">
      <div>
        <h1>知识地图</h1>
        <p v-if="skillTreeMode">从前置知识已具备的知识点开始练习。也可以点选一个目标，查看需要先补哪几站。</p>
        <p v-else>按教材章节找到要学的内容，再查看可读材料、练习和验证要求。</p>
      </div>
      <nav v-if="store.graphData" v-indicator class="map-views course-tabs" aria-label="知识地图视图">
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
        <button class="aly-btn" @click="$router.push(STUDENT_LIBRARY)">去知识库上传文档</button>
      </div>

      <section v-else-if="store.graphData && showChapters" class="textbook-contents" aria-labelledby="textbook-title">
        <h2 id="textbook-title">按章学习</h2>
        <p v-if="!textbookChapters.length">这份图谱还没有教材章节。可切到关系图查找知识点。</p>
        <p v-else-if="!currentCourseId">这份图谱还未绑定课程，可以浏览目录。</p>
        <article v-for="chapter in textbookChapters" :key="chapter.value" class="textbook-chapter">
          <div class="textbook-chapter-heading">
            <h3>{{ chapter.label }}</h3>
            <router-link v-if="currentCourseId" class="aly-btn-ghost" :to="{ path: STUDENT_PLAN, query: { chapter: chapter.label, course: currentCourseId } }">复习本章</router-link>
          </div>
          <ul v-if="chapter.children?.length" class="textbook-sections">
            <li v-for="section in chapter.children" :key="section.value" class="textbook-section">
              <span class="textbook-section-name">{{ section.label }}</span>
              <RouterLink v-if="currentCourseId" class="textbook-checkpoint"
                :to="{ path: STUDENT_EVIDENCE, query: { course_id: currentCourseId, topic: section.label.split(' ')[0] } }">检查点 →</RouterLink>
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
            <el-tag v-if="hasPersonalMarks" type="warning" plain size="small" data-testid="personal-legend">橙色描边：我的资料 / 错题</el-tag>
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
                    :to="{ path: STUDENT_EVIDENCE, query: { course_id: currentCourseId, topic: prereqPath.stops[0].node.name } }">按知识点回练</RouterLink>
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
import { vIndicator } from '@/motion'
import { STUDENT_EVIDENCE, STUDENT_LIBRARY, STUDENT_PLAN, STUDENT_PRACTICE, STUDENT_PRACTICE_PANEL } from '@/router/paths'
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
import { useKnowledgeGraphModel } from './useKnowledgeGraphModel'
import { useKnowledgeSubgraph } from './useKnowledgeSubgraph'
import { useKnowledgeGraphInteraction } from './useKnowledgeGraphInteraction'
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
const hasPersonalMarks = computed(() => (store.graphData?.nodes ?? []).some(
  node => (node.personal_attachment_count ?? 0) > 0 || (node.wrong_count ?? 0) > 0,
))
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
    $router.push({ path: STUDENT_PRACTICE, query: { kg_node_name: node.name } })
    return
  }
  $router.push({
    path: STUDENT_PRACTICE_PANEL,
    query: { module: String(courseId), kgNodeName: node.name },
  })
}

/** 全图口径统计（排除章节节点）：薄弱=有记录且 <0.3，未学=无做题记录 */
// 钻取状态
const drillPath = ref<GraphNode[]>([])
const chapterPathIds = ref<string[]>([])
// 钻取路径改变时回到本层完整视图。
watch(drillPath, () => {
  chapterPathIds.value = drillPath.value.map(node => node.id)
  store.selectNode(null)
})

const {
  TYPE_COLORS,
  skillStates,
  skillSummary,
  skillList,
  skillGroups,
  hierarchy,
  chapterOptions,
  textbookChapters,
  chapterSelectorProps,
  weakUnlearnedStats,
  currentCourseId,
  masteryMap,
  skillChapterAssignments,
  skillSectionAssignments,
  skillTotal,
  skillProgressPct,
  currentGraphData,
  currentScopeSummary,
  visibleRelationNodeIds,
  isKnowledgePointLevel,
  onChapterPathChange,
} = useKnowledgeGraphModel({
  store,
  route,
  courses,
  selectedGraphId,
  drillPath,
  weakOnly,
  overviewMode,
  focusEssentials,
  focusNodeId,
  weakUnlearnedOnly,
  skillTreeMode,
  universeStats,
})
const { SUBGRAPH_MAX_NEIGHBORS, subgraphCenter, subgraphData, subgraphLoading, subgraphTruncated, openSubgraph, closeSubgraph } =
  useKnowledgeSubgraph(store, masteryMap)
const { handleNodeClick, handleNodeDoubleClick, zoomIn, zoomOut, resetView } =
  useKnowledgeGraphInteraction({ store, hierarchy, overviewMode, drillPath, openSubgraph, graphRef2D, graphRef3D })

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
    path: STUDENT_PRACTICE_PANEL,
    query: {
      module: String(courseId),
      kgNodeName: node.name,
    },
  })
}

/** 到期复习条目里的具体题目：直接进练习面板做这一道 */
function goPracticeQuestion(questionId: number) {
  $router.push({
    path: STUDENT_PRACTICE_PANEL,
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

<style scoped lang="scss" src="./knowledgeExplore.scss"></style>
