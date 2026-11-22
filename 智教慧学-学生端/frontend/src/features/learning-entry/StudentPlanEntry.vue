<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import LearningWorkspace from '@/features/learning-runs/LearningWorkspace.vue'
import TeachingRuntimeP3 from '@/features/teaching-runtime/TeachingRuntimeP3.vue'
import { resolveLearningEntry } from './entry'

const route = useRoute()
const entry = computed(() => resolveLearningEntry(
  route.query.entry,
  import.meta.env.VITE_LEARNING_ENTRY,
))
</script>

<template>
  <TeachingRuntimeP3 v-if="entry === 'runtime'" preview />
  <LearningWorkspace v-else />
</template>
