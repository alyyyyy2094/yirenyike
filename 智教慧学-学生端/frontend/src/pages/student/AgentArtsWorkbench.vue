<script setup lang="ts">
import LearningWorkspace from '@/features/learning-runs/LearningWorkspace.vue'
import { provideAgentArtsRuntime } from '@/features/learning-entry/runtimeTransport'

provideAgentArtsRuntime()
</script>

<template>
  <LearningWorkspace />
</template>
