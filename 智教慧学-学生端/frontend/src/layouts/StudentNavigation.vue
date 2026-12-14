<script setup lang="ts">
import { vIndicator } from '@/motion'
import { STUDENT_PLAN } from '@/router/paths'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox, ElMessage } from 'element-plus'
import { ChevronDown, LogOut, Moon, Sun } from 'lucide-vue-next'
import { theme, toggleTheme } from '@/theme'
import { useAuthStore } from '@/stores/auth'
import LearningIcon from '@/components/LearningIcon.vue'
import { primaryNavigation, secondaryNavigation, secondaryNavigationGroups, preferencesItem, studentNavigation } from './studentNavigation'
import StudentProfile from './StudentProfile.vue'

const props = defineProps<{ publicPreview: boolean }>()
const emit = defineEmits<{ navigate: [] }>()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

/** 取最长的匹配路径，避免 /student/chat/agentarts 同时点亮父级 AI 答疑。 */
const activePath = computed(() => studentNavigation
  .map(item => item.path)
  .filter(path => route.path === path || route.path.startsWith(path + '/'))
  .sort((left, right) => right.length - left.length)[0] ?? '')
const isActive = (path: string) => activePath.value === path
  || (props.publicPreview && path === STUDENT_PLAN)
const moreActive = computed(() => secondaryNavigation.some(item => isActive(item.path)))
const moreOpen = ref(moreActive.value)
watch(moreActive, (active) => { if (active) moreOpen.value = true })

async function logout() {
  try {
    await ElMessageBox.confirm('是否确定退出当前账号？', '退出登录', {
      confirmButtonText: '确定', cancelButtonText: '取消', type: 'warning',
    })
  } catch {
    return
  }
  auth.logout()
  ElMessage.success('已退出')
  void router.push('/login')
}

function requestLogout() {
  // 先关闭移动导航的原生对话框，再打开退出确认弹窗。
  emit('navigate')
  void logout()
}
</script>

<template>
  <nav v-indicator class="student-nav" aria-label="主导航">
    <RouterLink v-for="item in primaryNavigation" :key="item.path" :to="item.path" class="nav-item"
      :class="{ active: isActive(item.path) }" :aria-current="isActive(item.path) ? 'page' : undefined" @click="emit('navigate')">
      <LearningIcon :name="item.icon" />{{ item.label }}
    </RouterLink>
    <div class="more">
      <button class="nav-item more-toggle" :class="{ 'more-active': moreActive }" type="button"
        :aria-expanded="moreOpen" @click="moreOpen = !moreOpen">
        <LearningIcon name="evidence" /><span>更多工具</span><ChevronDown :size="16" class="chevron" />
      </button>
      <div v-if="moreOpen" class="more-links">
        <div v-for="group in secondaryNavigationGroups" :key="group.label" class="nav-group">
          <p class="nav-group-label">{{ group.label }}</p>
          <RouterLink v-for="item in group.items" :key="item.path" :to="item.path" class="nav-item"
            :class="{ active: isActive(item.path) }" :aria-current="isActive(item.path) ? 'page' : undefined"
            @click="emit('navigate')">
            <LearningIcon :name="item.icon" />{{ item.label }}
          </RouterLink>
        </div>
      </div>
    </div>
  </nav>
  <div class="nav-footer">
    <RouterLink :to="preferencesItem.path" class="nav-item" :class="{ active: isActive(preferencesItem.path) }" @click="emit('navigate')">
      <LearningIcon :name="preferencesItem.icon" />{{ preferencesItem.label }}
    </RouterLink>
    <button class="nav-item" type="button" @click="toggleTheme">
      <Sun v-if="theme === 'dark'" /><Moon v-else />{{ theme === 'dark' ? '浅色主题' : '深色主题' }}
    </button>
    <div v-if="!publicPreview || auth.token" class="account">
      <StudentProfile />
      <button type="button" class="logout" title="退出登录" aria-label="退出登录" @click="requestLogout"><LogOut :size="18" /></button>
    </div>
  </div>
</template>

<style scoped lang="scss">
.student-nav { flex: 1; min-height: 0; overflow: auto; display: flex; flex-direction: column; gap: 4px; padding-bottom: 10px; scrollbar-gutter: stable; }
.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  flex-shrink: 0;
  padding: 9px 11px;
  min-height: 45px;
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  font-size: 14px;
  font-weight: 600;
  text-align: left;
}
.nav-item svg { width: 18px; height: 18px; flex-shrink: 0; }
.nav-item:hover,.nav-item.active { background: var(--accent-soft); color: var(--color-primary); }
.nav-item.active { font-weight: 730; }
.nav-item.active::before { content: ''; position: absolute; inset: 11px auto 11px 0; width: 3px; border-radius: 2px; background: currentColor; }
.nav-item:focus-visible { outline-offset: -2px; }
.more { border-top: 1px solid var(--bg-divider); padding-top: 14px; margin-top: 12px; }
.more-toggle span { flex: 1; }
.more-active { color: var(--color-primary); }
.more-toggle[aria-expanded='true'] .chevron { transform: rotate(180deg); }
.more-links { padding-left: 12px; }
.more-links .nav-item { font-size: 13px; min-height: 37px; }
.nav-group + .nav-group { margin-top: 16px; }
.nav-group-label {
  margin: 3px 0 2px;
  padding: 0 11px;
  color: var(--text-tertiary);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: .08em;
}
.nav-footer { padding-top: 8px; border-top: 1px solid var(--bg-divider); }
.account { display: flex; gap: 4px; align-items: center; padding: 7px 0 0; }
.logout { flex: 0 0 35px; height: 36px; display: grid; place-items: center; border-radius: var(--radius-sm); color: var(--text-tertiary); }
.logout:hover { background: var(--accent-soft); color: var(--color-primary); }

.nav-item { transition: color var(--motion-fast), background-color var(--motion-fast); }
.student-nav .nav-item.active { isolation: isolate; background: transparent; }
.student-nav .nav-item.active::before { display: none; }
.student-nav .nav-item.active::after {
  content: ''; position: absolute; inset: 0; z-index: -1;
  border-radius: inherit; background: var(--accent-soft);
  box-shadow: inset 3px 0 var(--color-primary);
}
.nav-item svg { transition: transform var(--motion-base) var(--spring); }
.nav-item:hover svg:first-child { transform: scale(1.08); }
.more-links { animation: rise var(--motion-base) var(--out); }

</style>
