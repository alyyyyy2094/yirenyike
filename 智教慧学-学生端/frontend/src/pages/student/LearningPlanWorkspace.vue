<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { useRoute } from 'vue-router'
import LearningWorkspace from '@/features/learning-runs/LearningWorkspace.vue'

const route = useRoute()
const showExistingPlans = computed(() => route.query.view === 'plans')
// 仅用户打开已有计划时挂载，避免进入对话页就触发旧页的自动生成。
const ExistingPlans = defineAsyncComponent(() => import('./LearningPlan.vue'))
</script>

<template>
  <div class="plan-workspace">
    <div v-if="showExistingPlans" class="plan-existing">
      <router-link class="ws-btn" to="/student/plan">← 返回对话工作台</router-link>
      <ExistingPlans />
    </div>
    <LearningWorkspace v-else />
  </div>
</template>

<style scoped>
.plan-workspace { height: 100%; display: flex; flex-direction: column; min-height: 0; }
.plan-existing { flex: 1; min-height: 0; overflow: auto; padding: 20px 40px 40px; }
.plan-existing > .ws-btn { margin-bottom: 16px; }
@media (max-width: 620px) { .plan-existing { padding: 14px 16px 32px; } }
</style>
