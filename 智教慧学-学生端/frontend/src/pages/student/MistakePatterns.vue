<script setup lang="ts">
/**
 * 错题共性 —— 文本型状态输入（输入与消费思路·输入 4，待接入）。
 * 单题是噪声，共性才是信号：归纳"哪类知识点反复错、哪类题型反复错"。
 */
import { ElMessage } from 'element-plus'
import ApiPanel from '@/components/aly/ApiPanel.vue'
import { MISTAKE_ENDPOINTS } from '@/api/planned'

const demoPatterns = [
  { node: '动态规划', type: '选择题', count: 7, trend: '近两周持续错' },
  { node: '关系代数', type: '简答题', count: 4, trend: '上周集中错' },
  { node: '页置换算法', type: '选择题', count: 3, trend: '偶发' },
]

function practice(p: { node: string }) {
  void p
  ElMessage.info('按模式再练一组：POST /mistakes/patterns/{id}/practice 待接入')
}
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <header class="page-head">
        <div>
          <h1 class="page-title">错题共性 <span class="aly-badge aly-badge-orange">待接入</span></h1>
        </div>
      </header>

      <section class="section">
        <div class="aly-section-title">薄弱模式条目</div>
        <ul class="pattern-list">
          <li v-for="p in demoPatterns" :key="p.node + p.type" class="pattern-row">
            <span class="p-node">{{ p.node }}</span>
            <span class="aly-badge aly-badge-accent">{{ p.type }}</span>
            <span class="p-count mono">错 {{ p.count }} 次</span>
            <span class="p-trend">{{ p.trend }}</span>
            <button class="aly-btn-ghost act" @click="practice(p)">再练一组</button>
          </li>
        </ul>
        <p class="hint-line">消费方式：结构化条目拼接进提示词，由 LLM 调整讲解侧重（定"讲法"）——不进图、不改变知识内容。</p>
      </section>

      <section class="section">
        <div class="aly-empty">
          <span>原始错题记录现可在「做题记录」按学科筛选查看（已接通）</span>
        </div>
      </section>

      <ApiPanel :endpoints="MISTAKE_ENDPOINTS" title="错题共性接口" />
    </div>
  </div>
</template>

<style scoped lang="scss">
.page-head {
  .page-title {
    font-size: 20px;
    font-weight: 700;
    color: var(--text-primary);
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .page-sub {
    margin-top: 6px;
    font-size: 12px;
    color: var(--text-tertiary);
    line-height: 1.7;
    max-width: 620px;
  }
}

.section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.pattern-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.pattern-row {
  display: flex;
  align-items: center;
  gap: 12px;
  background: var(--bg-secondary);
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  padding: 13px 16px;
  transition: all 0.2s ease;

  &:hover {
    background: var(--bg-content);
    border-color: var(--accent-border);
  }

  .p-node {
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
    width: 140px;
  }

  .p-count {
    font-size: 12px;
    color: var(--orange);
    font-weight: 700;
  }

  .p-trend {
    flex: 1;
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .act {
    padding: 4px 12px;
    font-size: 11px;
  }
}

.hint-line {
  font-size: 11px;
  color: var(--text-tertiary);
}

.empty-sub {
  font-size: 11px;
  opacity: 0.7;
}
</style>
