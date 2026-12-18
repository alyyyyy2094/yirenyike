<template>
  <router-view :key="auth.sessionVersion" />
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { loadProcessRecordingPreference } from '@/utils/processRecording'
const auth = useAuthStore()
onMounted(() => { void loadProcessRecordingPreference() })
</script>
