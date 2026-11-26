<script setup lang="ts">
import type { ActivityContent, LearningActivity } from '@/api/learningRuns'
import PracticePane from './PracticePane.vue'

defineProps<{ activity: LearningActivity; content: ActivityContent; disabled: boolean; conversation?: boolean }>()
</script>

<template>
  <div class="verification-pane">
    <p v-if="!conversation" class="ws-note">独立验证：本题是两项证据之一；答错或使用提示会替换这一项，已通过的另一项保留。</p>
    <PracticePane :activity="activity" :content="content" :disabled="disabled" :conversation="conversation" :verification="!conversation" />
  </div>
</template>
