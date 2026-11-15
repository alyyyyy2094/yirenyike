<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { useRoute } from 'vue-router'
import LearningWorkspace from '@/features/learning-runs/LearningWorkspace.vue'

const route = useRoute()
const showExistingPlans = computed(() => route.query.view === 'plans')
const showConversation = computed(() => route.query.view === 'conversation')
const taskQuery = computed(() => typeof route.query.task === 'string' ? { task: route.query.task } : {})
// 仅用户打开已有计划时挂载，避免进入目标页就触发旧页的自动生成。
const ExistingPlans = defineAsyncComponent(() => import('./LearningPlan.vue'))
</script>

<template>
  <div class="plan-workspace">
    <nav class="plan-tabs" aria-label="学习计划视图">
      <router-link :to="{ path: '/student/plan', query: taskQuery }" :class="{ active: !showExistingPlans && !showConversation }"
        :aria-current="!showExistingPlans && !showConversation ? 'page' : undefined">学习目标</router-link>
      <router-link :to="{ path: '/student/plan', query: { ...taskQuery, view: 'conversation' } }" :class="{ active: showConversation }"
        :aria-current="showConversation ? 'page' : undefined">对话工作台</router-link>
      <router-link :to="{ path: '/student/plan', query: { view: 'plans' } }" :class="{ active: showExistingPlans }"
        :aria-current="showExistingPlans ? 'page' : undefined">已有计划</router-link>
    </nav>
    <div class="plan-content">
      <ExistingPlans v-if="showExistingPlans" />
      <LearningWorkspace v-else />
    </div>
  </div>
</template>

<style scoped>
.plan-workspace { height: 100%; display: flex; flex-direction: column; min-height: 0; }
.plan-tabs { display: flex; flex-shrink: 0; gap: 25px; padding: 0 40px; border-bottom: 1px solid var(--bg-divider); background: var(--bg-primary); }
.plan-tabs a { padding: 17px 1px 13px; border-bottom: 2px solid transparent; font-size: 13px; color: var(--text-tertiary); }
.plan-tabs a:hover { color: var(--text-primary); }
.plan-tabs a.active { color: var(--color-primary); border-bottom-color: var(--color-primary); }
.plan-content { flex: 1; min-height: 0; overflow: hidden; }
@media (max-width: 620px) { .plan-tabs { padding: 0 18px; } }
</style>
