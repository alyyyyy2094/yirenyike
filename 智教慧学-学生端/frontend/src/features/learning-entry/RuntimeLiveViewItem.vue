<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, ref, watch } from 'vue'
import type { RuntimeLiveView } from './runtimeLive'
import { frameIndex, recallFrame, rememberFrame } from './runtimeFrameFocus'

const PartitionLesson = defineAsyncComponent(() => import('./lesson/PartitionLesson.vue'))
const TraversalLesson = defineAsyncComponent(() => import('./lesson/TraversalLesson.vue'))
const PathLesson = defineAsyncComponent(() => import('./lesson/PathLesson.vue'))
const QuickSortLesson = defineAsyncComponent(() => import('./lesson/QuickSortLesson.vue'))

const props = defineProps<{ view: RuntimeLiveView; turnId?: string }>()
const host = ref<{ seek?: (index: number) => void; frameId?: () => string } | null>(null)
const scene = computed(() => props.view.scene as any)
const artifactId = computed(() =>
  typeof props.view.scene.artifact_id === 'string' ? props.view.scene.artifact_id : '')
const frames = computed<Array<{ id: string; label?: string; note?: string }>>(() =>
  Array.isArray(scene.value.frames)
    ? scene.value.frames as Array<{ id: string; label?: string; note?: string }>
    : [])
const lesson = computed(() => {
  if (props.view.kind === 'partition') return PartitionLesson
  if (props.view.kind === 'traversal') return TraversalLesson
  if (props.view.kind === 'path') return PathLesson
  if (props.view.kind === 'quicksort') return QuickSortLesson
  return null
})
function remember(frameId: string) {
  if (props.turnId && artifactId.value && frameId) rememberFrame(props.turnId, artifactId.value, frameId)
}
function restore() {
  const instance = host.value
  if (!instance || !props.turnId || !artifactId.value) return
  const saved = recallFrame(props.turnId, artifactId.value)
  const index = frameIndex(frames.value, saved)
  if (index < 0 || instance.frameId?.() === saved) return
  void nextTick(() => instance.seek?.(index))
}
onMounted(() => void nextTick(restore))
watch(() => [props.view.scene.artifact_id, props.turnId], () => void nextTick(restore))
</script>

<template>
  <div class="runtime-chat-live-view" aria-label="已校验教学视图">
    <component v-if="lesson" :is="lesson" ref="host" :scene="scene" :can-act="false" @frame="remember" />
    <ol v-else class="runtime-chat-live-steps" aria-label="已校验步骤视图">
      <li v-for="(frame, index) in frames" :key="frame.id || index">{{ frame.label || frame.note }}</li>
    </ol>
  </div>
</template>

<style scoped>
.runtime-chat-live-view { margin-block-start: 10px; }
.runtime-chat-live-steps { margin: 0; padding-inline-start: 20px; display: grid; gap: 4px; font-size: 14px; line-height: 1.6; }
</style>
