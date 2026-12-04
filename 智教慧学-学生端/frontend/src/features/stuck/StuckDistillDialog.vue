<script setup lang="ts">
/** 同点卡点归并确认：AI 只给建议，勾选后旧的转已解决、新建归并条目。 */
import type { StuckDistillPreview } from '@/api/consolidation'

const props = defineProps<{
  open: boolean
  loading: boolean
  previews: StuckDistillPreview[]
  checks: Record<string, boolean>
  confirming: boolean
}>()

const emit = defineEmits<{
  close: []
  toggle: [nodeName: string, checked: boolean]
  confirm: []
}>()

function onToggle(nodeName: string, event: Event) {
  emit('toggle', nodeName, (event.target as HTMLInputElement).checked)
}

function anyChecked() {
  return props.previews.some(preview => props.checks[preview.kg_node_name])
}
</script>

<template>
  <el-dialog :model-value="open" title="归并同点卡点" width="560px" @close="emit('close')">
    <p class="distill-hint">同一知识点下 ≥2 条的卡点已由 AI 归并为一条建议——勾选确认后旧卡点转为已解决、新建归并条目（可追溯，不删除）。</p>
    <p v-if="loading" class="distill-hint">正在生成归并建议…</p>
    <div v-for="preview in previews" :key="preview.kg_node_name" class="distill-item">
      <label class="distill-head">
        <input type="checkbox" :checked="checks[preview.kg_node_name]" @change="onToggle(preview.kg_node_name, $event)" />
        <span class="d-node">{{ preview.kg_node_name }}</span>
        <span class="d-count mono">{{ preview.card_count }} 条 → 1 条</span>
      </label>
      <p class="d-desc">{{ preview.merged_description }}</p>
      <p v-if="preview.merged_evidence" class="d-evi">{{ preview.merged_evidence }}</p>
    </div>
    <template #footer>
      <button class="aly-btn-ghost" type="button" @click="emit('close')">取消</button>
      <button class="aly-btn" type="button" :disabled="loading || confirming || !anyChecked()" @click="emit('confirm')">
        {{ confirming ? '归并中…' : '确认归并' }}
      </button>
    </template>
  </el-dialog>
</template>

<style scoped lang="scss">
.distill-hint {
  margin: 0 0 12px;
  color: var(--text-tertiary);
  font-size: 11.5px;
  line-height: 1.6;
}

.distill-item {
  padding: 10px 0;
  border-top: 1px solid var(--bg-divider);
}

.distill-head {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.d-node {
  color: var(--text-primary);
  font-size: 12px;
  font-weight: 700;
}

.d-count {
  margin-left: auto;
  color: var(--text-tertiary);
  font-size: 10px;
}

.d-desc {
  margin: 6px 0 0;
  color: var(--text-secondary);
  font-size: 11.5px;
  line-height: 1.6;
}

.d-evi {
  margin: 3px 0 0;
  color: var(--text-tertiary);
  font-size: 10.5px;
  line-height: 1.5;
}
</style>
