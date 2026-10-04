<script setup lang="ts">
/**
 * 偏好设置 —— user_preferences 档位（落地方案·输入端，待接入）。
 * 全部字段可选：缺失时走默认档（直答优先、解释风格中性），个性化安静降级。
 */
import { reactive } from 'vue'
import { ElMessage } from 'element-plus'
import ApiPanel from '@/components/aly/ApiPanel.vue'
import { PREFERENCE_ENDPOINTS } from '@/api/planned'

const form = reactive({
  examDate: '',
  goal: '',
  style: 'neutral',
  strictness: 'direct',
  personalization: true,
})

const styleOptions = [
  { value: 'neutral', label: '中性', desc: '不刻意举例，按教材口径讲' },
  { value: 'example', label: '多例子', desc: '抽象概念尽量配具体例子' },
  { value: 'exam', label: '考点导向', desc: '偏考点、陷阱与变体对比' },
]

const strictnessOptions = [
  { value: 'direct', label: '直答优先', desc: '先给答案与结论，需要再展开' },
  { value: 'socratic', label: '引导优先', desc: '先提问引导思考，逐步给提示' },
]

function save() {
  ElMessage.info('偏好保存 PUT /preferences 待接入——接入前一切走默认档，不影响使用')
}

/** 外部依赖就绪情况（静态展示：在 .env 中配置；后续可换成探测接口） */
const configItems: { name: string; ok: boolean; note: string }[] = [
  { name: 'AI 模型（REMOTE_MODEL_*）', ok: true, note: 'DeepSeek 兼容接口，.env 配置' },
  { name: '图数据库（Apache AGE + pgvector）', ok: true, note: 'local-run/docker-compose.yml 提供' },
  { name: '向量 / 重排服务（BGE_M3_URL / BGE_RERANKER_URL）', ok: false, note: '.env 当前为空，RAG 语义检索受限' },
  { name: 'OCR VLM（OCR_VLM_URL）', ok: false, note: 'MinerU 服务未启动，OCR 与 PDF 建图不可用' },
]
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <header class="page-head">
        <div>
          <h1 class="page-title">偏好设置 <span class="aly-badge aly-badge-orange">待接入</span></h1>
        </div>
        <button class="aly-btn" @click="save">保存</button>
      </header>

      <section class="section">
        <div class="form-card">
          <div class="form-row">
            <label class="form-label">备考日期</label>
            <div class="form-body">
              <input v-model="form.examDate" type="date" class="form-input" />
              <span class="form-hint">用于倒计时与节奏提示（暂缓项，先存不用）</span>
            </div>
          </div>

          <div class="form-row">
            <label class="form-label">目标</label>
            <div class="form-body">
              <input v-model="form.goal" type="text" class="form-input" placeholder="如：408 目标 120 分 / 数据结构 Chapter 1-8 精通" />
              <span class="form-hint">学习规划 Agent 的输入之一（方向五落地后结构化生效）</span>
            </div>
          </div>

          <div class="form-row">
            <label class="form-label">解释风格</label>
            <div class="form-body option-list">
              <button v-for="o in styleOptions" :key="o.value" class="option" :class="{ on: form.style === o.value }" @click="form.style = o.value">
                <span class="opt-label">{{ o.label }}</span>
                <span class="opt-desc">{{ o.desc }}</span>
              </button>
            </div>
          </div>

          <div class="form-row">
            <label class="form-label">回答严格度</label>
            <div class="form-body option-list">
              <button v-for="o in strictnessOptions" :key="o.value" class="option" :class="{ on: form.strictness === o.value }" @click="form.strictness = o.value">
                <span class="opt-label">{{ o.label }}</span>
                <span class="opt-desc">{{ o.desc }}</span>
              </button>
              <span class="form-hint">按掌握度自动切档（薄弱自动转引导）属 P2 规划</span>
            </div>
          </div>

          <div class="form-row">
            <label class="form-label">个性化总开关</label>
            <div class="form-body">
              <button class="switch" :class="{ on: form.personalization }" @click="form.personalization = !form.personalization">
                <span class="switch-knob" />
              </button>
              <span class="form-hint">关闭后所有个性化通道停用，行为与原始版本一致</span>
            </div>
          </div>
        </div>
      </section>

      <section class="section">
        <div class="aly-section-title">配置状态</div>
        <div class="config-card">
          <div v-for="c in configItems" :key="c.name" class="config-row">
            <span class="config-dot" :class="c.ok ? 'ok' : 'bad'" />
            <span class="config-name">{{ c.name }}</span>
            <span class="config-note">{{ c.note }}</span>
          </div>
        </div>
      </section>

      <ApiPanel :endpoints="PREFERENCE_ENDPOINTS" title="偏好设置接口" />
    </div>
  </div>
</template>

<style scoped lang="scss">
.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;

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

.form-card {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 8px 22px;
}

.form-row {
  display: flex;
  gap: 20px;
  padding: 16px 0;
  border-bottom: 1px solid var(--bg-divider);

  &:last-child {
    border-bottom: none;
  }

  .form-label {
    width: 100px;
    flex-shrink: 0;
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
    padding-top: 6px;
  }

  .form-body {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
}

.form-input {
  max-width: 360px;
  background: var(--bg-primary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  padding: 8px 12px;
  font-size: 13px;
  color: var(--text-primary);
  outline: none;
  transition: border-color 0.2s ease;

  &:focus {
    border-color: var(--accent-border);
  }
}

.form-hint {
  font-size: 11px;
  color: var(--text-tertiary);
}

.option-list {
  flex-direction: row !important;
  flex-wrap: wrap;
  gap: 10px;
}

.option {
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  padding: 10px 14px;
  display: flex;
  flex-direction: column;
  gap: 3px;
  text-align: left;
  min-width: 170px;
  transition: all 0.2s ease;

  &:hover {
    border-color: var(--accent-border);
  }

  &.on {
    border-color: var(--accent-border);
    background: var(--accent-soft);

    .opt-label {
      color: var(--color-primary);
    }
  }

  .opt-label {
    font-size: 12px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .opt-desc {
    font-size: 11px;
    color: var(--text-tertiary);
  }
}

.switch {
  width: 40px;
  height: 22px;
  border-radius: 999px;
  background: var(--bg-content);
  border: 1px solid var(--bg-divider);
  position: relative;
  transition: all 0.2s ease;

  &.on {
    background: var(--color-primary);
    border-color: var(--color-primary);

    .switch-knob {
      transform: translateX(18px);
      background: #fff;
    }
  }

  .switch-knob {
    position: absolute;
    top: 2px;
    left: 2px;
    width: 16px;
    height: 16px;
    border-radius: 50%;
    background: var(--text-tertiary);
    transition: all 0.2s ease;
  }
}

/* 配置状态 */
.config-card {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 8px 20px;
}

.config-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 0;
  border-top: 1px solid var(--bg-divider);
  font-size: 12px;

  &:first-child {
    border-top: none;
  }

  .config-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;

    &.ok {
      background: var(--green);
    }

    &.bad {
      background: var(--orange);
    }
  }

  .config-name {
    color: var(--text-primary);
    font-weight: 600;
  }

  .config-note {
    margin-left: auto;
    color: var(--text-tertiary);
    text-align: right;
  }
}
</style>
