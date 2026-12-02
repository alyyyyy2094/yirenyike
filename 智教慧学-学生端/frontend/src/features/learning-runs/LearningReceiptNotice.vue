<script setup lang="ts">
import { computed } from 'vue'
import type { LearningWriteReceipt } from '@/api/learningReliability'
import { effectLabel, effectStateLabel, receiptReason, receiptTitle } from './learningReceipt'

const props = defineProps<{
  receipt: LearningWriteReceipt | null
  busy?: boolean
}>()
const emit = defineEmits<{ recover: [] }>()

const effects = computed(() => Object.entries(props.receipt?.effects ?? {}))
const blocked = computed(() => props.receipt?.status === 'blocked')
</script>

<template>
  <div v-if="receipt" class="receipt-notice" :class="{ blocked }" role="status" aria-live="polite">
    <div class="receipt-copy">
      <strong>{{ receiptTitle(receipt) }}</strong>
      <p>{{ receiptReason(receipt) }}</p>
      <div class="receipt-effects">
        <span v-for="[effect, state] in effects" :key="effect" class="receipt-effect" :class="state">
          {{ effectLabel(effect) }}：{{ effectStateLabel(state) }}
        </span>
      </div>
    </div>
    <button v-if="!blocked" class="receipt-action" type="button" :disabled="busy" @click="emit('recover')">
      {{ busy ? '恢复中…' : '恢复未同步记录' }}
    </button>
  </div>
</template>

<style scoped>
.receipt-notice {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  margin: 10px 0;
  padding: 11px 14px;
  border: 1px solid rgba(240, 173, 78, 0.42);
  border-radius: 10px;
  background: rgba(240, 173, 78, 0.08);
  overflow-wrap: anywhere;
}
.receipt-notice.blocked {
  border-color: rgba(216, 102, 77, 0.45);
  background: rgba(216, 102, 77, 0.08);
}
.receipt-copy { min-width: 0; }
.receipt-copy strong { display: block; font-size: 12px; color: var(--text-primary); }
.receipt-copy p { margin: 4px 0 0; font-size: 11px; line-height: 1.6; color: var(--text-secondary); }
.receipt-effects { display: flex; flex-wrap: wrap; gap: 5px 8px; margin-top: 6px; }
.receipt-effect { font-size: 10.5px; color: var(--text-tertiary); }
.receipt-effect.pending { color: #d59a3a; }
.receipt-effect.blocked { color: #d8664d; }
.receipt-effect.success { color: #45d09e; }
.receipt-action {
  flex: 0 0 auto;
  align-self: center;
  padding: 7px 11px;
  border: 1px solid rgba(240, 173, 78, 0.5);
  border-radius: 8px;
  background: transparent;
  color: var(--text-primary);
  font-size: 11px;
  cursor: pointer;
}
.receipt-action:disabled { cursor: default; opacity: 0.6; }
.receipt-action:hover:not(:disabled) { background: rgba(240, 173, 78, 0.12); }
@media (max-width: 560px) {
  .receipt-notice { flex-direction: column; }
  .receipt-action { align-self: flex-start; }
}
</style>
