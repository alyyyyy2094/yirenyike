<template>
  <div v-if="loading" class="ai-loading">
    <div class="spinner-ring"></div>
    <span>AI 正在深度剖析题目与知识图谱...</span>
  </div>

  <div v-else-if="visible && analysis" class="ai-content">
    <template v-if="analysis.analysis">
      <div v-if="analysis.analysis.personal" class="ai-section">
        <h4 class="ai-section-title personal-title">个性化作答剖析</h4>
        <div class="ai-block">
          <span class="ai-label">你的作答：</span>
          <span>{{ analysis.analysis.personal.stu_answer || '（未作答）' }}</span>
          <span class="verdict-tag" :class="analysis.analysis.personal.is_correct ? 'correct' : 'wrong'">
            {{ analysis.analysis.personal.is_correct ? '回答正确' : '回答错误' }}
          </span>
        </div>
        <div class="ai-block">
          <span class="ai-label">判定说明：</span>
          <span>{{ analysis.analysis.personal.verdict }}</span>
        </div>
        <div class="ai-block" v-if="!analysis.analysis.personal.is_correct">
          <span class="ai-label">你的知识误区：</span>
          <span>{{ analysis.analysis.personal.personal_misconception }}</span>
        </div>
        <div class="ai-block" v-if="!analysis.analysis.personal.is_correct">
          <span class="ai-label">针对性纠正：</span>
          <span>{{ analysis.analysis.personal.personal_correction }}</span>
        </div>
      </div>

      <div class="ai-section">
        <h4 class="ai-section-title">一、题目与答案深度剖析</h4>
        <div class="ai-block">
          <span class="ai-label">核心知识点：</span>
          <span>{{ analysis.analysis.aspect1.core_knowledge }}</span>
        </div>
        <div class="ai-block">
          <span class="ai-label">正确选项剖析：</span>
          <span>{{ analysis.analysis.aspect1.correct_analysis }}</span>
        </div>

        <div class="ai-block"
          v-if="analysis.analysis.aspect1.misconceptions && analysis.analysis.aspect1.misconceptions.length > 0">
          <span class="ai-label">错误选项误区拆解：</span>
          <div class="misconception-list">
            <div v-for="(mis, idx) in analysis.analysis.aspect1.misconceptions" :key="idx" class="misconception-item">
              <div class="mis-option">{{ mis.option }}. {{ mis.content }}</div>
              <div class="mis-line"><span class="mis-tag wrong">为什么错</span>{{ mis.why_wrong }}</div>
              <div class="mis-line"><span class="mis-tag trap">知识误区</span>{{ mis.misconception }}</div>
              <div class="mis-line"><span class="mis-tag fix">如何纠正</span>{{ mis.correction }}</div>
            </div>
          </div>
        </div>

        <div class="ai-block">
          <span class="ai-label">总结：</span>
          <span>{{ analysis.analysis.aspect1.summary }}</span>
        </div>
      </div>

      <div class="ai-section" v-if="analysis.analysis.aspect2">
        <h4 class="ai-section-title">二、知识图谱网络分析</h4>
        <div class="ai-block">
          <span class="ai-label">中心知识点：</span>
          <span>{{ analysis.analysis.aspect2.center_node.name }}</span>
          <span class="ai-type" v-if="analysis.analysis.aspect2.center_node.type">
            （{{ analysis.analysis.aspect2.center_node.type }}）
          </span>
        </div>
        <div class="ai-block" v-if="analysis.analysis.aspect2.center_node.description">
          <span class="ai-label">知识点说明：</span>
          <span>{{ analysis.analysis.aspect2.center_node.description }}</span>
        </div>
        <div class="ai-block"
          v-if="analysis.analysis.aspect2.neighbors && analysis.analysis.aspect2.neighbors.length > 0">
          <span class="ai-label">关联知识点：</span>
          <div class="neighbor-list">
            <div v-for="(nb, idx) in analysis.analysis.aspect2.neighbors" :key="idx" class="neighbor-item">
              <span class="neighbor-arrow">→</span>
              <span class="neighbor-name">{{ nb.node_name }}</span>
              <span class="neighbor-rel">（{{ nb.relationship_name }}）</span>
            </div>
          </div>
        </div>
        <div class="ai-block">
          <span class="ai-label">知识网络关联分析：</span>
          <span>{{ analysis.analysis.aspect2.knowledge_network_analysis }}</span>
        </div>
        <div class="ai-block">
          <span class="ai-label">学习建议：</span>
          <span>{{ analysis.analysis.aspect2.learning_suggestion }}</span>
        </div>
      </div>
    </template>

    <div v-else class="ai-error">
      <AlertTriangle :size="14" />
      <span>{{ analysis.error_message || 'AI 分析暂不可用' }}</span>
    </div>
  </div>

  <div v-else class="ai-cta">
    <el-button type="primary" plain :disabled="!canAnalyze || loading" @click="$emit('analyze')">
      {{ canAnalyze ? '获取 AI 分析' : '请先提交答案' }}
    </el-button>
  </div>
</template>

<script setup lang="ts">
import { AlertTriangle } from 'lucide-vue-next'
import type { QuestionAnalysisResult } from '@/api/questionAnalysis'

defineProps<{
  analysis: QuestionAnalysisResult | null
  loading: boolean
  visible: boolean
  canAnalyze: boolean
}>()

defineEmits<{ analyze: [] }>()
</script>

<style scoped lang="scss">
.ai-loading {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--text-tertiary);
  font-size: 12px;
  padding: 12px 0;
}

.spinner-ring {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: 2px solid var(--bg-divider);
  border-top-color: var(--color-primary);
  animation: spin 0.9s linear infinite;
  flex-shrink: 0;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.ai-cta {
  display: grid;
  place-items: center;
  min-height: 100%;
}

.ai-section {
  margin-bottom: 18px;
}

.ai-section-title {
  margin: 0 0 8px;
  font-size: 12px;
  font-weight: 700;
  color: var(--color-primary);
}

.personal-title {
  color: var(--color-primary);
}

.ai-block {
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-secondary);
  margin-bottom: 8px;

  .ai-label {
    color: var(--text-tertiary);
    font-weight: 600;
  }
}

.verdict-tag {
  margin-left: 8px;
  font-size: 11px;
  font-weight: 700;

  &.correct { color: var(--green); }
  &.wrong { color: var(--red); }
}

.misconception-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 6px;
}

.misconception-item {
  background: var(--bg-primary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  padding: 10px 12px;

  .mis-option {
    font-size: 12px;
    font-weight: 600;
    color: var(--text-primary);
    margin-bottom: 6px;
  }

  .mis-line {
    font-size: 11px;
    color: var(--text-secondary);
    line-height: 1.6;
    margin-bottom: 3px;
  }

  .mis-tag {
    display: inline-block;
    font-size: 10px;
    font-weight: 700;
    border-radius: 999px;
    padding: 1px 8px;
    margin-right: 8px;

    &.wrong { color: var(--red); border: 1px solid var(--red); }
    &.trap { color: var(--orange); border: 1px solid var(--orange); }
    &.fix { color: var(--green); border: 1px solid var(--green); }
  }
}

.neighbor-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 6px;
}

.neighbor-item {
  font-size: 12px;
  color: var(--text-secondary);

  .neighbor-arrow {
    color: var(--color-primary);
    margin-right: 6px;
  }

  .neighbor-name {
    color: var(--text-primary);
    font-weight: 600;
  }

  .neighbor-rel {
    color: var(--text-tertiary);
  }
}

.ai-error {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--orange);
  font-size: 12px;
}
</style>
