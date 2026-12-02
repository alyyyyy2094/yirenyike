<script setup lang="ts">
/**
 * 工作台外壳 —— 移植 aly算法 的 SideNav 布局（可折叠侧边栏 + 右侧内容区）。
 * 信息架构：概览 / 知识 / 练习 / AI 助学 / 巩固 / 设置 六组导航；
 * 新功能接入 = navGroups 加一项 + router 加一条路由。
 *
 * 折叠形态：默认收起为 64px 图标栏，点击底部按钮展开/收起（不随悬停浮出），
 * 偏好存 localStorage。
 *
 * 兼容策略：route.meta.legacy 的旧页面（Element Plus 风格）包在浅色底上
 * 保持可读；新 aly 风格页面直接渲染在深色点阵底上。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox, ElMessage } from 'element-plus'
import { theme, toggleTheme } from '@/theme'
import { useAuthStore } from '@/stores/auth'
import { readSkillPathGoal, skillReturnRoute } from '@/utils/skillPath'
import brandMark from '@/assets/brand-mark.svg'
import LearningIcon, { type LearningIconName } from '@/components/LearningIcon.vue'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

// 弱动效偏好下完全跳过路由过渡，避免 transition:none 不触发 transitionend 时
// mode="out-in" 的离开回调挂起（表现为 URL 已变、页面仍停在旧组件）。
const reducedMotion = ref(false)
let motionQuery: MediaQueryList | null = null
function syncMotionPreference() {
  reducedMotion.value = motionQuery?.matches ?? false
}
onMounted(() => {
  motionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
  syncMotionPreference()
  motionQuery.addEventListener('change', syncMotionPreference)
})
onBeforeUnmount(() => motionQuery?.removeEventListener('change', syncMotionPreference))
const practiceGoal = computed(() => route.path === '/student/practice/panel' ? readSkillPathGoal(route.query) : null)
function returnToSource() {
  if (practiceGoal.value) router.push(skillReturnRoute(practiceGoal.value))
  else router.back()
}

/** 是否存在应用内上一页（vue-router 在 history.state.back 记录应用内来源；随路由切换重算） */
const canGoBack = computed(() => {
  void route.fullPath
  return Boolean(practiceGoal.value || router.options.history.state.back)
})

/** 展开状态（点击底部按钮切换，不随悬停变化） */
const expanded = ref(localStorage.getItem('ui.sidenav') === 'pinned')
const mobileNavOpen = ref(false)
const showLabels = computed(() => expanded.value || mobileNavOpen.value)

function toggleExpanded() {
  expanded.value = !expanded.value
  localStorage.setItem('ui.sidenav', expanded.value ? 'pinned' : 'collapsed')
}

function closeMobileNav() { mobileNavOpen.value = false }
watch(() => route.fullPath, closeMobileNav)

interface NavItem {
  path: string
  label: string
  /** 命中激活的路由前缀 */
  match: string[]
  icon: LearningIconName
  /** planned = 待接入模块，导航上以橙点提示 */
  planned?: boolean
}

interface NavGroup {
  title: string
  items: NavItem[]
}

const navGroups: NavGroup[] = [
  {
    title: '概览',
    items: [
      // 主页已合并原学习仪表盘（2026-10-09），旧 /student/dashboard 路由重定向到主页
      { path: '/student/home', label: '主页', match: ['/student/home', '/student/dashboard'], icon: 'home' },
      { path: '/student/study', label: '课程学情', match: ['/student/study'], icon: 'status' },
      { path: '/student/route', label: '学习路线', match: ['/student/route'], icon: 'route' },
      { path: '/student/evidence', label: '学习档案', match: ['/student/evidence'], icon: 'evidence' },
      { path: '/student/plan', label: '对话工作台', match: ['/student/plan', '/preview/learning'], icon: 'workbench' },
    ],
  },
  {
    title: '知识',
    items: [
      { path: '/student/library', label: '知识库', match: ['/student/library'], icon: 'library' },
      { path: '/student/knowledge', label: '知识图谱', match: ['/student/knowledge'], icon: 'graph' },
    ],
  },
  {
    title: '练习',
    items: [
      { path: '/student/practice', label: '题目练习', match: ['/student/practice'], icon: 'practice' },
      { path: '/student/mistakes', label: '错题共性', match: ['/student/mistakes'], icon: 'mistakes' },
    ],
  },
  {
    title: 'AI 助学',
    items: [
      { path: '/student/chat', label: 'AI 对话', match: ['/student/chat'], icon: 'chat' },
      { path: '/student/runtime', label: '运行时实验', match: ['/student/runtime'], icon: 'runtime' },
      { path: '/student/methods', label: '方法演示', match: ['/student/methods'], icon: 'methods' },
    ],
  },
  {
    title: '巩固',
    items: [
      { path: '/student/rescue', label: '期末急救', match: ['/student/rescue'], icon: 'rescue' },
      { path: '/student/review', label: '今日复习', match: ['/student/review'], icon: 'review' },
      { path: '/student/stuck', label: '卡点本', match: ['/student/stuck'], icon: 'stuck' },
    ],
  },
  {
    title: '设置',
    items: [
      { path: '/student/preferences', label: '偏好设置', match: ['/student/preferences'], icon: 'preferences' },
    ],
  },
]

function isActive(item: NavItem): boolean {
  return item.match.some((p) => route.path === p || route.path.startsWith(p + '/'))
}

function handleLogout() {
  ElMessageBox.confirm('是否确定退出当前账号？', '退出登录', {
    confirmButtonText: '确定',
    cancelButtonText: '取消',
    type: 'warning',
  })
    .then(() => {
      authStore.logout()
      ElMessage.success('已退出')
      router.push('/login')
    })
    .catch(() => {})
}
</script>

<template>
  <div class="shell aly-font">
    <button v-if="!mobileNavOpen" class="mobile-nav-toggle" aria-label="打开导航" @click="mobileNavOpen = true">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" /></svg>
    </button>
    <div v-if="mobileNavOpen" class="mobile-nav-backdrop" @click="closeMobileNav" />
    <!-- 折叠占位：宽度随展开状态变化（点击切换，不随悬停浮出） -->
    <div class="sidenav-slot" :class="{ pinned: expanded }">
      <aside class="sidenav" :class="{ expanded, 'mobile-open': mobileNavOpen }">
        <button class="nav_item back-btn" :disabled="!canGoBack" :title="practiceGoal ? '返回技能树' : '返回上一页'" @click="returnToSource">
          <svg viewBox="0 0 24 24" class="nav_icon" aria-hidden="true">
            <path d="M19 12H5M12 19l-7-7 7-7" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
          <span v-if="showLabels" class="nav_label">返回</span>
        </button>

        <RouterLink to="/student/home" class="logo" aria-label="一人一课主页">
          <img :src="brandMark" class="logo_svg" alt="" width="32" height="32" />
          <span v-if="showLabels" class="logo_text">一人一课</span>
        </RouterLink>

        <nav class="nav">
          <template v-for="group in navGroups" :key="group.title">
            <div v-if="showLabels" class="nav_group">{{ group.title }}</div>
            <RouterLink
              v-for="item in group.items"
              :key="item.path"
              :to="item.path"
              class="nav_item"
              :class="{ active: isActive(item) }"
              :title="showLabels ? undefined : item.label"
              :aria-label="item.label"
            >
              <LearningIcon :name="item.icon" class="nav_icon" />
              <span v-if="showLabels" class="nav_label">{{ item.label }}</span>
              <span v-if="item.planned" class="nav_dot" title="待接入" />
            </RouterLink>
          </template>
        </nav>

        <div class="bottom">
          <button class="nav_item" @click="toggleTheme" :title="theme === 'dark' ? '切换白色主题' : '切换深色主题'">
            <svg v-if="theme === 'dark'" viewBox="0 0 24 24" class="nav_icon" aria-hidden="true">
              <path d="M12 3a9 9 0 1 0 9 9 7 7 0 0 1-9-9z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" />
            </svg>
            <svg v-else viewBox="0 0 24 24" class="nav_icon" aria-hidden="true">
              <path d="M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zm0-13V2m0 20v-2m10-8h-2M4 12H2m16.5-6.5L17 7M7 17l-1.5 1.5m13 0L17 17M7 7L5.5 5.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
            </svg>
            <span v-if="showLabels" class="nav_label">{{ theme === 'dark' ? '白色主题' : '深色主题' }}</span>
          </button>

          <button class="nav_item" title="退出登录" @click="handleLogout">
            <svg viewBox="0 0 24 24" class="nav_icon" aria-hidden="true">
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
            <span v-if="showLabels" class="nav_label">退出登录</span>
          </button>

          <button class="collapse_btn" :title="expanded ? '收起侧栏' : '展开侧栏'" @click="toggleExpanded">
            <svg viewBox="0 0 24 24" class="nav_icon" :style="{ transform: expanded ? '' : 'rotate(180deg)' }" aria-hidden="true">
              <path d="M15 6l-6 6 6 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
            <span v-if="expanded" class="nav_label">收起侧栏</span>
          </button>
        </div>
      </aside>
    </div>

    <main class="main" :class="route.meta.legacy ? 'main-legacy' : 'main-aly dotgrid'">
      <RouterView v-slot="{ Component }">
        <!-- 弱动效偏好下直接切换组件，不依赖 transitionend；正常偏好保留过渡。
             目标练习切站重新挂载，旧题目/问答响应仅留在旧实例，不能覆盖新站。 -->
        <component v-if="reducedMotion" :is="Component"
          :key="practiceGoal ? route.fullPath : route.path" />
        <Transition v-else name="page" mode="out-in" :duration="{ enter: 260, leave: 140 }">
          <component :is="Component" :key="practiceGoal ? route.fullPath : route.path" />
        </Transition>
      </RouterView>
    </main>
  </div>
</template>

<style scoped lang="scss">
.shell {
  height: 100vh;
  display: flex;
  overflow: hidden;
  background: var(--bg-primary);
  color: var(--text-secondary);
}

/* ---------- 折叠侧边栏（收起 64px 图标栏；点击按钮切换展开 210px） ---------- */
.sidenav-slot {
  position: relative;
  width: 64px;
  height: 100%;
  flex-shrink: 0;

  &.pinned {
    width: 210px;
  }
}

.sidenav {
  position: absolute;
  top: 0;
  left: 0;
  bottom: 0;
  width: 64px;
  background: var(--bg-secondary);
  border-right: 1px solid var(--bg-divider);
  display: flex;
  flex-direction: column;
  padding: 16px 10px;
  gap: 16px;
  overflow: hidden;
  transition: width 0.25s cubic-bezier(0.25, 1, 0.5, 1);

  &.expanded {
    width: 210px;
  }
}

/* 返回键：无应用内上一页时置灰 */
.back-btn {
  margin-bottom: -6px;

  &:disabled {
    opacity: 0.35;

    &:hover {
      color: var(--text-tertiary);
      background: transparent;
    }
  }
}

.logo {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 0 6px;
  overflow: hidden;
  white-space: nowrap;
}

.logo_svg {
  width: 32px;
  height: 32px;
  flex-shrink: 0;
}

html[data-theme='dark'] .logo_svg {
  filter: brightness(1.65);
}

.logo_text {
  font-size: 16px;
  font-weight: 700;
  color: var(--text-primary);

  em {
    font-style: normal;
    font-size: 11px;
    font-weight: 600;
    color: var(--text-tertiary);
    margin-left: 4px;
  }
}

.nav {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  display: flex;
  flex-direction: column;
  gap: 3px;
  scrollbar-width: none;

  &::-webkit-scrollbar {
    display: none;
  }
}

.nav_group {
  margin: 12px 8px 2px;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.12em;
  color: var(--text-tertiary);
  text-transform: uppercase;
  white-space: nowrap;

  &:first-child {
    margin-top: 0;
  }
}

.nav_item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 9px 0 9px 13px;
  border-radius: var(--radius-sm);
  font-size: 13px;
  font-weight: 600;
  color: var(--text-tertiary);
  transition: all 0.2s ease;
  white-space: nowrap;
  overflow: visible;
  /* button 元素的 UA 默认 text-align:center 会让 flex:1 的文字标签在剩余空间居中，
     与上方 RouterLink 导航项（默认左对齐）错位——统一左对齐 */
  text-align: left;
  width: 100%;

  &:hover {
    color: var(--text-primary);
    background: var(--bg-content-hover);
  }

  &.active {
    color: var(--color-primary);
    background: var(--accent-soft);

    &::before {
      position: absolute;
      inset: 9px auto 9px 0;
      width: 2px;
      border-radius: 2px;
      background: currentColor;
      content: '';
    }
  }

  &:focus-visible {
    outline: 2px solid var(--color-primary);
    outline-offset: -2px;
  }
}

.nav_icon {
  width: 18px;
  height: 18px;
  flex-shrink: 0;
}

.nav_label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 待接入橙点：展开时居右，收起时角标在图标右上 */
.nav_dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--orange);
  flex-shrink: 0;

  .sidenav:not(.expanded) .nav_item & {
    position: absolute;
    top: 7px;
    right: 12px;
  }
}

.bottom {
  margin-top: auto;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.collapse_btn {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 9px 0 9px 13px;
  border-radius: var(--radius-sm);
  color: var(--text-tertiary);
  transition: all 0.2s ease;
  text-align: left;
  width: 100%;

  &:hover {
    color: var(--text-primary);
    background: var(--bg-content-hover);
  }

  .nav_icon {
    transition: transform 0.25s ease;
  }
}

/* ---------- 主内容区 ---------- */
.main {
  flex: 1;
  min-width: 0;
  height: 100%;
  overflow: hidden;
}

/* 新 aly 页面：深色点阵底 */
.main-aly {
  background-color: var(--bg-primary);
}

/* 旧页面（Element Plus 风格）：浅色底保持可读，后续逐页替换 */
.main-legacy {
  background: #f3f1f2;
  overflow: hidden;

  :deep(*) {
    font-family: var(--font-sans);
  }
}

/* 移动端：全局侧栏改为抽屉，避免固定占宽挤压学习工作台。 */
.mobile-nav-toggle,
.mobile-nav-backdrop {
  display: none;
}

@media (max-width: 740px) {
  .sidenav-slot,
  .sidenav-slot.pinned {
    width: 0;
  }

  .sidenav {
    z-index: 90;
    width: 210px;
    transform: translateX(-100%);
    transition: transform 0.25s cubic-bezier(0.25, 1, 0.5, 1);
  }

  .sidenav.mobile-open {
    transform: translateX(0);
  }

  .sidenav:not(.mobile-open) {
    visibility: hidden;
  }

  .collapse_btn {
    display: none;
  }

  .mobile-nav-toggle {
    position: fixed;
    top: 12px;
    left: 12px;
    z-index: 80;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    padding: 0;
    border: 1px solid var(--bg-divider);
    border-radius: 10px;
    background: var(--bg-secondary);
    color: var(--text-secondary);
    cursor: pointer;
  }

  .mobile-nav-toggle svg {
    width: 20px;
    height: 20px;
  }

  .mobile-nav-backdrop {
    position: fixed;
    inset: 0;
    z-index: 85;
    display: block;
    background: rgba(0, 0, 0, 0.45);
  }

  .main {
    width: 100%;
    padding-top: 52px;
    box-sizing: border-box;
  }
}

@media (prefers-reduced-motion: reduce) {
  .sidenav,
  .nav_item,
  .collapse_btn,
  .collapse_btn .nav_icon {
    transition: none;
  }
}
</style>
