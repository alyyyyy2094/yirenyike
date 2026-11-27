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
  icon: string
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
      { path: '/student/home', label: '主页', match: ['/student/home', '/student/dashboard'], icon: 'M3 10.5L12 3l9 7.5M5 9.5V21h5v-6h4v6h5V9.5' },
      { path: '/student/study', label: '课程学情', match: ['/student/study'], icon: 'M3 3v18h18M7 15l4-6 3 3 5-8' },
      { path: '/student/route', label: '学习路线', match: ['/student/route'], icon: 'M8 2v4M16 2v4M3 8h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z' },
      { path: '/student/evidence', label: '学习档案', match: ['/student/evidence'], icon: 'M4 4h16v16H4zM8 8h8M8 12h8M8 16h5' },
      { path: '/student/plan', label: '对话工作台', match: ['/student/plan', '/preview/learning'], icon: 'M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z' },
    ],
  },
  {
    title: '知识',
    items: [
      { path: '/student/library', label: '知识库', match: ['/student/library'], icon: 'M12 3c4.97 0 9 1.34 9 3s-4.03 3-9 3-9-1.34-9-3 4.03-3 9-3zM3 6v12c0 1.66 4.03 3 9 3s9-1.34 9-3V6M3 12c0 1.66 4.03 3 9 3s9-1.34 9-3' },
      { path: '/student/knowledge', label: '知识图谱', match: ['/student/knowledge'], icon: 'M5 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm14 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM5 22a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM19 4a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7 8l10 8M7 18.5 17 6' },
    ],
  },
  {
    title: '练习',
    items: [
      { path: '/student/practice', label: '题目练习', match: ['/student/practice'], icon: 'M17 3a2.83 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z' },
      { path: '/student/mistakes', label: '错题共性', match: ['/student/mistakes'], icon: 'M3 3v18h18M8 17v-5m4 5V8m4 9v-3' },
    ],
  },
  {
    title: 'AI 助学',
    items: [
      { path: '/student/chat', label: 'AI 对话', match: ['/student/chat'], icon: 'M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z' },
      { path: '/student/runtime', label: '运行时实验', match: ['/student/runtime'], icon: 'M12 2v4m0 12v4M2 12h4m12 0h4M5 5l2.5 2.5m9 9L19 19M19 5l-2.5 2.5m-9 9L5 19' },
      { path: '/student/methods', label: '方法演示', match: ['/student/methods'], icon: 'M4 5h16M4 12h10M4 19h7M17 12l3 3-3 3' },
    ],
  },
  {
    title: '巩固',
    items: [
      { path: '/student/rescue', label: '期末急救', match: ['/student/rescue'], icon: 'M12 2v4m0 12v4M2 12h4m12 0h4M5 5l2.5 2.5m9 9L19 19M19 5l-2.5 2.5m-9 9L5 19' },
      { path: '/student/review', label: '今日复习', match: ['/student/review'], icon: 'M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6' },
      { path: '/student/stuck', label: '卡点本', match: ['/student/stuck'], icon: 'M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z' },
    ],
  },
  {
    title: '设置',
    items: [
      { path: '/student/preferences', label: '偏好设置', match: ['/student/preferences'], icon: 'M4 21v-7m0-4V3m8 18v-9m0-4V3m8 18v-5m0-4V3M1 14h6M9 8h6m2 8h6' },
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
          <span v-if="expanded" class="nav_label">返回</span>
        </button>

        <RouterLink to="/student/home" class="logo">
          <svg viewBox="0 0 24 24" class="logo_svg" aria-hidden="true">
            <path d="M12 2L3 7v10l9 5 9-5V7l-9-5zm0 2.3L18.6 8 12 11.7 5.4 8 12 4.3zM5 9.7l6 3.4v6.6l-6-3.4V9.7zm8 10V13.1l6-3.4v6.6l-6 3.4z" fill="currentColor" />
          </svg>
          <span v-if="expanded" class="logo_text">一人一课</span>
        </RouterLink>

        <nav class="nav">
          <template v-for="group in navGroups" :key="group.title">
            <div v-if="expanded" class="nav_group">{{ group.title }}</div>
            <RouterLink
              v-for="item in group.items"
              :key="item.path"
              :to="item.path"
              class="nav_item"
              :class="{ active: isActive(item) }"
              :title="expanded ? undefined : item.label"
            >
              <svg viewBox="0 0 24 24" class="nav_icon" aria-hidden="true">
                <path :d="item.icon" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
              <span v-if="expanded" class="nav_label">{{ item.label }}</span>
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
            <span v-if="expanded" class="nav_label">{{ theme === 'dark' ? '白色主题' : '深色主题' }}</span>
          </button>

          <button class="nav_item" title="退出登录" @click="handleLogout">
            <svg viewBox="0 0 24 24" class="nav_icon" aria-hidden="true">
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
            <span v-if="expanded" class="nav_label">退出登录</span>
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
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  color: var(--color-primary);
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
</style>
