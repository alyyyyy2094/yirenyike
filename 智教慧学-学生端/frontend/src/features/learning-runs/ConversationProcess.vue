<script setup lang="ts">
import type { ProcessStep } from './conversationProcess'

const props = defineProps<{ steps: ProcessStep[]; open?: boolean }>()
</script>

<template>
  <details class="conversation-process" :open="props.open">
    <summary>
      <span class="process-spark" aria-hidden="true">✦</span>
      <span>思考过程</span>
      <span class="process-count">{{ steps.length }} 步</span>
    </summary>
    <ol aria-label="学习助手处理步骤">
      <li v-for="(item, index) in steps" :key="index" :class="item.state || 'done'">
        <span class="process-dot" aria-hidden="true"></span>
        <div>
          <strong>{{ item.label }}</strong>
          <small v-if="item.detail">{{ item.detail }}</small>
        </div>
      </li>
    </ol>
  </details>
</template>
