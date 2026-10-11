<script setup lang="ts">
/**
 * 卡点候选卡 —— 确认制的用户裁决入口（2026-10-08）。
 * 换题时后台提炼出的候选卡点在这里展示：困惑提炼 + 对话证据摘录，
 * 用户点「记入」才落库（POST /stuck-points，source='chat'），忽略即丢弃。
 * fixed 右下角浮层，不遮挡答题区；条目记完后自动关闭。
 */
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { createStuckPoint, type StuckCandidate } from '@/api/consolidation'

const props = defineProps<{
  candidates: StuckCandidate[]
  nodeName: string
  kgId?: number
}>()

const emit = defineEmits<{ (e: 'close'): void }>()

// 本地副本：记入一条移除一条（props 本身不可变），外部换新候选时同步
const localList = ref<StuckCandidate[]>([...props.candidates])
watch(() => props.candidates, (v) => { localList.value = [...v] })

const savingIdx = ref<number | null>(null)

async function saveOne(idx: number) {
  const item = localList.value[idx]
  if (!item || savingIdx.value !== null) return
  savingIdx.value = idx
  try {
    await createStuckPoint({
      kg_id: props.kgId,
      kg_node_name: props.nodeName || undefined,
      description: item.description,
      evidence: item.evidence || undefined,
      source: 'chat',
    })
    ElMessage.success('已记入卡点本')
    localList.value.splice(idx, 1)
    if (localList.value.length === 0) emit('close')
  } catch (e: any) {
    const detail = e?.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '记入失败，请稍后重试')
  } finally {
    savingIdx.value = null
  }
}
</script>

<template>
  <div class="stuck-candidate-card">
    <div class="sc-head">
      <span class="sc-title">发现可能的卡点</span>
      <span v-if="nodeName" class="sc-node">{{ nodeName }}</span>
      <button class="sc-close" type="button" aria-label="忽略" @click="emit('close')">✕</button>
    </div>
    <p class="sc-hint">来自刚结束的题目问答——确认是当时的困惑才记入卡点本</p>
    <div v-for="(item, idx) in localList" :key="idx" class="sc-item">
      <p class="sc-desc">{{ item.description }}</p>
      <p v-if="item.evidence" class="sc-evidence">{{ item.evidence }}</p>
      <el-button size="small" type="primary" plain :loading="savingIdx === idx" @click="saveOne(idx)">
        记入卡点本
      </el-button>
    </div>
  </div>
</template>

<style scoped>
.stuck-candidate-card {
  position: fixed;
  right: 24px;
  bottom: 24px;
  width: 320px;
  max-width: calc(100vw - 48px);
  padding: 14px 16px;
  border-radius: 10px;
  background: var(--el-bg-color-overlay);
  border: 1px solid var(--el-border-color);
  box-shadow: var(--el-box-shadow-light);
  z-index: 2000;
}
.sc-head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.sc-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.sc-node {
  font-size: 12px;
  padding: 1px 8px;
  border-radius: 999px;
  color: var(--el-color-primary);
  border: 1px solid var(--el-color-primary);
  opacity: 0.85;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sc-close {
  margin-left: auto;
  border: none;
  background: none;
  color: var(--el-text-color-secondary);
  cursor: pointer;
  font-size: 14px;
  line-height: 1;
  padding: 2px;
}
.sc-close:hover {
  color: var(--el-text-color-primary);
}
.sc-hint {
  margin: 6px 0 10px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.sc-item {
  padding: 10px 0;
  border-top: 1px solid var(--el-border-color-lighter);
}
.sc-desc {
  margin: 0 0 4px;
  font-size: 13px;
  color: var(--el-text-color-primary);
  line-height: 1.5;
}
.sc-evidence {
  margin: 0 0 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
</style>
