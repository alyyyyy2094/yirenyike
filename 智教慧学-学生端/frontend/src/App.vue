<template>
  <router-view :key="auth.sessionVersion" />
</template>

<script setup lang="ts">
import { watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { loadProcessRecordingPreference } from '@/utils/processRecording'
const auth = useAuthStore()
watch(() => auth.token, token => { void loadProcessRecordingPreference(token ?? null) }, { immediate: true })
</script>
