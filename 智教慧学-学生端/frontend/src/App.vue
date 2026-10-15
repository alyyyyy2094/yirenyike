<template>
  <router-view :key="auth.sessionVersion" />
</template>

<script setup lang="ts">
import { useAuthStore } from '@/stores/auth'
const auth = useAuthStore()
</script>
