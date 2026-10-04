<script setup lang="ts">
/**
 * 今日复习 —— SM-2 间隔重复队列（落地方案·方向四 4.2，待接入）。
 * 界面先行：到期清单两组视图 + 三档回忆自评的完整交互形态；
 * 后端 /api/review/* 就绪后把 loadDue / grade 接上即可。
 */
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import ApiPanel from '@/components/aly/ApiPanel.vue'
import { REVIEW_ENDPOINTS } from '@/api/planned'

const demoItems = ref([
  { id: 'q-201', kind: '题', title: 'AVL 树的四种旋转（左旋示例）', meta: '隔 6 天 · 第 3 轮', tag: '数据结构' },
  { id: 'q-205', kind: '题', title: 'TCP 三次握手为什么不能两次', meta: '隔 1 天 · 第 1 轮', tag: '计算机网络' },
  { id: 'n-bptree', kind: '知识点', title: 'B+ 树 · 非叶节点存储', meta: '隔 6 天 · 第 2 轮', tag: '数据库原理' },
])

function grade(item: { title: string }, rating: string) {
  void item
  ElMessage.info(`「${rating}」已记录到界面——评分接口 /review/{id}/grade 待接入，接入后此处驱动 SM-2 调度`)
}
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <header class="page-head">
        <div>
          <h1 class="page-title">今日复习 <span class="aly-badge aly-badge-orange">待接入</span></h1>
        </div>
      </header>

      <section class="section">
        <div class="aly-section-title">到期项</div>
        <ul class="review-list">
          <li v-for="it in demoItems" :key="it.id" class="review-row">
            <span class="aly-badge aly-badge-accent">{{ it.kind }}</span>
            <span class="review-meta mono">{{ it.meta }}</span>
            <span class="review-title">{{ it.title }}</span>
            <span class="review-tag">{{ it.tag }}</span>
            <span class="review-actions">
              <button class="grade-btn forget" @click="grade(it, '忘了')">忘了</button>
              <button class="grade-btn hard" @click="grade(it, '费劲')">费劲</button>
              <button class="grade-btn good" @click="grade(it, '顺利')">顺利</button>
            </span>
          </li>
        </ul>
        <p class="hint-line">评分口径：忘了 = 间隔重置明天重来 · 费劲 = 间隔微增 · 顺利 = 进入下一阶梯（EF 下限 1.3）</p>
      </section>

      <section class="section">
        <div class="aly-empty">
          <span>未来 7 天前瞻视图随接口一并接入（/review/forecast）</span>
        </div>
      </section>

      <ApiPanel :endpoints="REVIEW_ENDPOINTS" title="复习模块接口" />
    </div>
  </div>
</template>

<style scoped lang="scss">
.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;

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
  }
}

.section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.review-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.review-row {
  display: flex;
  align-items: center;
  gap: 12px;
  background: var(--bg-secondary);
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  padding: 12px 16px;
  transition: all 0.2s ease;

  &:hover {
    background: var(--bg-content);
    border-color: var(--accent-border);
  }

  .review-meta {
    font-size: 11px;
    color: var(--text-tertiary);
    flex-shrink: 0;
  }

  .review-title {
    flex: 1;
    min-width: 0;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-primary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .review-tag {
    font-size: 11px;
    color: var(--text-tertiary);
    flex-shrink: 0;
  }
}

.review-actions {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}

.grade-btn {
  padding: 5px 14px;
  border-radius: 999px;
  border: 1px solid var(--bg-divider);
  font-size: 11px;
  font-weight: 700;
  color: var(--text-secondary);
  transition: all 0.2s ease;

  &.forget:hover {
    color: var(--orange);
    border-color: var(--orange);
  }

  &.hard:hover {
    color: var(--text-primary);
    border-color: var(--text-primary);
  }

  &.good:hover {
    color: var(--green);
    border-color: var(--green);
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
