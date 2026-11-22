<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import LearningWorkspace from '@/features/learning-runs/LearningWorkspace.vue'
import { resolveLearningEntry } from './entry'

const route = useRoute()
const entry = computed(() => resolveLearningEntry(
  route.query.entry,
  import.meta.env.VITE_LEARNING_ENTRY,
))
</script>

<template>
  <LearningWorkspace
    :runtime-preview="entry === 'runtime'"
    :auto-entry="entry === 'auto'"
  />
</template>
