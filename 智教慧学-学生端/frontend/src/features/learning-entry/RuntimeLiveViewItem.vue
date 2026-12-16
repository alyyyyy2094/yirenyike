<script setup lang="ts">
import { computed } from 'vue'
import type { RuntimeLiveView } from './runtimeLive'

const props = defineProps<{ view: RuntimeLiveView; turnId?: string }>()
const scene = computed(() => props.view.scene as Record<string, unknown>)
const frames = computed<Array<{ id?: string; label?: string; note?: string }>>(() =>
  Array.isArray(scene.value.frames)
    ? scene.value.frames as Array<{ id?: string; label?: string; note?: string }>
    : [])
</script>

<template>
  <div class="runtime-chat-live-view" aria-label="已校验步骤视图">
    <ol class="runtime-chat-live-steps">
      <li v-for="(frame, index) in frames" :key="frame.id || index">{{ frame.label || frame.note }}</li>
    </ol>
  </div>
</template>

<style scoped>
.runtime-chat-live-view { margin-block-start: 10px; }
.runtime-chat-live-steps { margin: 0; padding-inline-start: 20px; display: grid; gap: 4px; font-size: 14px; line-height: 1.6; }
</style>
