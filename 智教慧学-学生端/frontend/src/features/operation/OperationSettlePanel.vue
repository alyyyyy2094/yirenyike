<script setup lang="ts">
/** 操作题结算：后端复算结果、逐步对错、错步卡点候选与下一步动作。 */
import type { LearningWriteReceipt } from '@/api/learningReliability'
import type { OperationSubmitResult } from '@/api/operation'
import LearningReceiptNotice from '@/features/learning-runs/LearningReceiptNotice.vue'
import ShaderAmbient from '@/components/ShaderAmbient.vue'

defineProps<{
  result: OperationSubmitResult | null
  submitFailed: boolean
  submitting: boolean
  receiptNotice: LearningWriteReceipt | null
  receiptBusy: boolean
  pickedRecorded: boolean
  nodeName: string | null
  perfectFlash: boolean
}>()

const emit = defineEmits<{
  'retry-submit': []
  recover: []
  'record-stuck': []
  'start-task': []
  retry: []
  next: []
}>()
</script>

<template>
  <div class="settle">
    <!-- 一次通过星芒（WebGPU；不支持时安静降级为纯文字） -->
    <ShaderAmbient v-if="perfectFlash" variant="sparkle" />
    <template v-if="result">
      <p v-if="result.perfect" class="settle-title pass">一次通过 🎉</p>
      <p v-else-if="result.is_correct" class="settle-title pass-with-wrong">
        完成——第 {{ (result.first_wrong_idx ?? 0) + 1 }} 步曾出错
      </p>
      <p v-else class="settle-title mismatch">与服务器判定不一致，以服务器为准</p>
      <p v-if="result.mastery_recorded" class="mastery-line">✓ 已计入「{{ nodeName }}」掌握度</p>
      <LearningReceiptNotice :receipt="receiptNotice" :busy="receiptBusy" @recover="emit('recover')" />
      <div class="step-chips">
        <span
          v-for="step in result.steps"
          :key="step.step_idx"
          class="step-chip"
          :class="{ ok: step.ok, bad: !step.ok }"
          :title="step.error ?? `${step.expected.op} · 尝试 ${step.attempts} 次`"
        >第 {{ step.step_idx + 1 }} 步{{ step.attempts > 1 ? ` ·${step.attempts}次` : '' }}</span>
      </div>
      <ul v-if="result.steps.some(step => step.error)" class="error-list">
        <li v-for="step in result.steps.filter(item => item.error)" :key="step.step_idx">
          第 {{ step.step_idx + 1 }} 步：{{ step.error }}
        </li>
      </ul>
      <!-- 错步卡点候选（确认制）：点「记入」才落 stuck_points -->
      <div v-for="(candidate, index) in result.stuck_candidates" :key="index" class="stuck-card">
        <div class="stuck-body">
          <span class="stuck-node">{{ candidate.kg_node_name }}</span>
          <span class="stuck-desc">{{ candidate.description }}</span>
        </div>
        <button v-if="!pickedRecorded" class="aly-btn" @click="emit('record-stuck')">记入卡点</button>
        <span v-else class="stuck-done">已记入</span>
      </div>
    </template>
    <template v-else-if="submitFailed">
      <p class="settle-title mismatch">提交失败</p>
      <button class="aly-btn" :disabled="submitting" @click="emit('retry-submit')">重试提交</button>
    </template>
    <p v-else class="settle-title">正在提交判分…</p>
    <div v-if="result || submitFailed" class="settle-actions">
      <button v-if="result?.record_id" class="aly-btn-ghost" @click="emit('start-task')">用本题发起学习任务</button>
      <button class="aly-btn-ghost" @click="emit('retry')">重做本题</button>
      <button class="aly-btn" @click="emit('next')">下一题 →</button>
    </div>
  </div>
</template>

<style scoped lang="scss">
.settle {
  position: relative; /* shader 星芒层的定位基准 */
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px dashed var(--bg-divider);

  .settle-title {
    position: relative; /* 星芒层之上（shader 层 z-index:0） */
    margin: 0 0 10px;
    font-size: 14px;
    font-weight: 700;

    &.pass { color: var(--green); }
    &.pass-with-wrong { color: var(--color-primary); }
    &.mismatch { color: var(--red); }
  }

  .mastery-line {
    margin: 0 0 10px;
    font-size: 12px;
    color: var(--green);
  }

  .step-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 10px;
  }

  .step-chip {
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 11px;

    &.ok { color: var(--green); background: rgba(82, 196, 26, 0.12); }
    &.bad { color: var(--red); background: rgba(245, 108, 108, 0.12); }
  }

  .error-list {
    margin: 0 0 10px;
    padding-left: 18px;
    font-size: 12px;
    color: var(--text-tertiary);

    li { margin-bottom: 4px; }
  }

  .settle-actions {
    display: flex;
    gap: 10px;
    margin-top: 12px;
  }
}

.stuck-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  margin-bottom: 10px;
  border: 1px dashed var(--accent-border);
  border-radius: var(--radius-sm);
  background: var(--accent-soft);

  .stuck-body {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .stuck-node {
    font-size: 11px;
    font-weight: 700;
    color: var(--color-primary);
  }

  .stuck-desc {
    font-size: 12px;
    color: var(--text-primary);
  }

  .stuck-done {
    font-size: 12px;
    color: var(--text-tertiary);
  }
}
</style>
