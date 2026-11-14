<script setup lang="ts">
import type { ActivityContent, LearningActivity } from '@/api/learningRuns'
import PracticePane from './PracticePane.vue'

defineProps<{ activity: LearningActivity; content: ActivityContent; disabled: boolean; conversation?: boolean }>()
</script>

<template>
  <div class="verification-pane">
    <p v-if="!conversation" class="ws-note">独立验证：本题不计帮助，答错或使用提示会自动换新变式；通过后仍需完成所需题数。</p>
    <PracticePane :activity="activity" :content="content" :disabled="disabled" :conversation="conversation" :verification="!conversation" />
  </div>
</template>
