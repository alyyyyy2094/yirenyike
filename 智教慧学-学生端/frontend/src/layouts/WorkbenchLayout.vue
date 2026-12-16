<script setup lang="ts">
import { quietMode } from '@/motion'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, Menu, X } from 'lucide-vue-next'
import { useAuthStore } from '@/stores/auth'
import { fetchCurrentUser } from '@/api/auth'
import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'
import { readSkillPathGoal, skillReturnRoute } from '@/utils/skillPath'
import brandMark from '@/assets/brand-mark.svg'
import StudentNavigation from './StudentNavigation.vue'
import { studentNavigation } from './studentNavigation'
import { STUDENT_AGENTARTS_CHAT, STUDENT_HOME, STUDENT_PLAN, STUDENT_PRACTICE_PANEL } from '@/router/paths'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const drawer = ref<HTMLDialogElement | null>(null)
const drawerOpen = ref(false)
const menuTrigger = ref<HTMLButtonElement | null>(null)

const mobileQuery = window.matchMedia('(max-width: 850px)')

const practiceGoal = computed(() => route.path === STUDENT_PRACTICE_PANEL ? readSkillPathGoal(route.query) : null)
const canGoBack = computed(() => {
  void route.fullPath
  return Boolean(practiceGoal.value || router.options.history.state.back)
})
const locationTitle = computed(() => {
  const item = studentNavigation
    .filter(entry => route.path === entry.path || route.path.startsWith(entry.path + '/'))
    .sort((left, right) => right.path.length - left.path.length)[0]
  return route.path === STUDENT_HOME ? '我的书桌' : item?.label ?? '学习工作台'
})
const dateLabel = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'short' }).format(new Date())
const isPreview = computed(() => route.path.startsWith('/preview/'))
const workspaceFocus = computed(() => [STUDENT_PLAN, STUDENT_AGENTARTS_CHAT].includes(route.path))

function returnToSource() {
  if (practiceGoal.value) void router.push(skillReturnRoute(practiceGoal.value))
  else router.back()
}

function openDrawer() {
  drawer.value?.showModal()
  drawerOpen.value = true
}

function closeDrawer() {
  if (drawer.value?.open) drawer.value.close()
}

function onDrawerClosed() {
  drawerOpen.value = false
  if (mobileQuery.matches) menuTrigger.value?.focus()
}

function onResize() {
  if (!mobileQuery.matches) closeDrawer()
}

watch(() => route.fullPath, closeDrawer)

onMounted(() => {
  mobileQuery.addEventListener('change', onResize)
  if (auth.token && !auth.user) {
    const account = accountSnapshot()
    void fetchCurrentUser().then(profile => {
      if (isCurrentAccount(account)) auth.setUser({ ...profile, role: 'student' })
    }).catch(() => {})
  }
})

onBeforeUnmount(() => {
  mobileQuery.removeEventListener('change', onResize)
})
</script>

<template>
  <div class="course-shell aly-font" :class="{ 'workspace-focus': workspaceFocus }">
    <a class="skip-link" href="#student-content">跳到内容</a>
    <aside class="desktop-rail" aria-label="学生端侧栏">
      <RouterLink class="brand" :to="STUDENT_HOME">
        <img :src="brandMark" alt="" width="34" height="34" />一人一课
      </RouterLink>
      <StudentNavigation :public-preview="isPreview" />
    </aside>

    <div class="course-frame">
      <header class="course-topbar">
        <div class="location">
          <button ref="menuTrigger" class="mobile-menu icon-button" type="button" aria-label="打开导航"
            aria-controls="student-nav-dialog" :aria-expanded="drawerOpen" @click="openDrawer">
            <Menu :size="21" />
          </button>
          <RouterLink class="brand mobile-brand" :to="STUDENT_HOME">
            <img :src="brandMark" alt="" width="29" height="29" />一人一课
          </RouterLink>
          <button v-if="canGoBack" class="back icon-button" type="button"
            :aria-label="practiceGoal ? '返回技能树' : '返回上一页'" :title="practiceGoal ? '返回技能树' : '返回上一页'" @click="returnToSource">
            <ArrowLeft :size="19" />
          </button>
          <span class="location-title">{{ locationTitle }}</span>
        </div>
        <time class="top-date">{{ dateLabel }}</time>
      </header>
      <main id="student-content" class="course-main" tabindex="-1">
        <RouterView v-slot="{ Component }">
          <!-- 目标练习切站需要隔离页面实例，避免旧题响应覆盖新站。 -->
          <Transition :css="!quietMode" name="page" mode="out-in">
            <component :is="Component" :key="practiceGoal ? route.fullPath : route.path" />
          </Transition>
        </RouterView>
      </main>
    </div>

    <dialog id="student-nav-dialog" ref="drawer" class="mobile-rail" aria-label="学生端导航"
      @close="onDrawerClosed" @click.self="closeDrawer">
      <div class="mobile-rail-content">
        <header class="drawer-head">
          <RouterLink class="brand" :to="STUDENT_HOME" @click="closeDrawer">
            <img :src="brandMark" alt="" width="32" height="32" />一人一课
          </RouterLink>
          <button class="icon-button" type="button" aria-label="关闭导航" autofocus @click="closeDrawer"><X :size="21" /></button>
        </header>
        <StudentNavigation v-if="drawerOpen" :public-preview="isPreview" @navigate="closeDrawer" />
      </div>
    </dialog>
  </div>
</template>

<style scoped lang="scss">
.course-shell {
  display: grid;
  grid-template-columns: var(--sidebar-width) minmax(0, 1fr);
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  background: var(--bg-primary);
  color: var(--text-secondary);
}
.desktop-rail {
  display: flex;
  flex-direction: column;
  gap: 31px;
  min-height: 0;
  padding: 24px 16px 15px;
  background: var(--bg-sidebar);
  border-right: 1px solid var(--bg-divider);
}
.brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  align-self: flex-start;
  color: var(--text-primary);
  font-size: 19px;
  font-weight: 750;
  white-space: nowrap;
}
.desktop-rail > .brand { padding-left: 6px; }
html[data-theme='dark'] .brand img { filter: brightness(1.65); }
.course-frame { min-width: 0; min-height: 0; display: flex; flex-direction: column; }
.course-topbar {
  min-height: 65px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 7px var(--page-gutter);
  border-bottom: 1px solid var(--bg-divider);
  background: var(--bg-primary);
}
.location { display: flex; align-items: center; gap: 10px; min-width: 0; }
.location-title { color: var(--text-primary); font-size: 14px; font-weight: 670; }
.course-shell.workspace-focus .course-topbar { min-height: 40px; padding-block: 0; gap: 8px; }
.course-shell.workspace-focus .location-title { font-size: 12px; }
.course-shell.workspace-focus .top-date { font-size: 12px; }
.top-date { font-size: 13px; color: var(--text-tertiary); white-space: nowrap; }
.course-main { flex: 1; min-width: 0; min-height: 0; overflow: hidden; }
.course-main:focus { outline: none; }
.icon-button {
  display: inline-flex;
  width: 40px;
  height: 40px;
  align-items: center;
  justify-content: center;
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
}
.icon-button:hover { background: var(--accent-soft); color: var(--color-primary); }
.skip-link {
  position: absolute;
  z-index: 200;
  left: 14px;
  top: 12px;
  padding: 8px 14px;
  background: var(--bg-secondary);
  border-radius: var(--radius-sm);
  color: var(--color-primary);
  transform: translateY(-180%);
}
.skip-link:focus { transform: none; }
.mobile-brand,.mobile-menu { display: none; }
.mobile-rail {
  position: fixed;
  inset: 0 auto 0 0;
  margin: 0;
  width: min(306px, 88vw);
  max-width: none;
  max-height: none;
  height: 100%;
  padding: 0;
  border: 0;
  border-right: 1px solid var(--bg-divider);
  color: var(--text-primary);
  background: var(--bg-sidebar);
}
.mobile-rail::backdrop { background: var(--page-scrim); }
.mobile-rail-content { height: 100%; display: flex; flex-direction: column; padding: 14px 14px 18px; gap: 16px; }
.drawer-head { display: flex; justify-content: space-between; align-items: center; }
.drawer-head .brand { align-self: center; }
@media (max-width: 850px) {
  .course-shell { grid-template-columns: minmax(0,1fr); }
  .desktop-rail,.top-date,.location-title { display: none; }
  .course-topbar { min-height: 57px; }
  .course-shell.workspace-focus .course-topbar { min-height: 44px; padding-block: 2px; }
  .location { width: 100%; gap: 5px; }
  .mobile-menu { display: inline-flex; margin-right: 3px; order: 2; }
  .mobile-brand { display: inline-flex; font-size: 17px; margin-right: auto; align-self: center; }
  .back { order: 1; }
}
</style>
