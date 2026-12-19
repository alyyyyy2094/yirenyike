<script setup lang="ts">
import { motionChoices, motionMode, quietMode, systemMotion } from '@/motion'
/**
 * 偏好设置 —— user_preferences 档位（已接真实接口 2026-10-08）。
 * 全部字段可选：缺失时走默认档（直答优先、解释风格中性），个性化安静降级。
 */
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchPreferences, updatePreferences } from '@/api/consolidation'
import { setProcessRecordingEnabled } from '@/utils/processRecording'

const saving = ref(false)
const loaded = ref(false)

const form = reactive({
  examDate: '',
  goal: '',
  style: 'neutral',
  strictness: 'direct',
  answerPolicy: 'full' as 'full' | 'hints_only',
  examplesFirst: false,
  pace: 'normal' as 'slow' | 'normal' | 'fast',
  personalization: true,
  processRecording: true,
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

const answerPolicyOptions = [
  { value: 'full', label: '可以完整讲解', desc: '需要时给完整步骤和答案' },
  { value: 'hints_only', label: '只给提示', desc: '优先让学生自己完成，不给完整解' },
]

const paceOptions = [
  { value: 'slow', label: '慢一点', desc: '每步多确认，提示更细' },
  { value: 'normal', label: '正常', desc: '按默认节奏推进' },
  { value: 'fast', label: '快一点', desc: '减少重复解释，直入重点' },
]

onMounted(async () => {
  try {
    const pref = await fetchPreferences()
    form.examDate = pref.exam_date ? pref.exam_date.slice(0, 10) : ''
    form.goal = pref.goal || ''
    form.style = pref.explanation_style
    form.strictness = pref.strictness
    form.answerPolicy = pref.answer_policy || 'full'
    form.examplesFirst = Boolean(pref.examples_first)
    form.pace = pref.pace || 'normal'
    form.personalization = pref.personalization
    form.processRecording = pref.process_recording_enabled !== false
    setProcessRecordingEnabled(form.processRecording)
    loaded.value = true
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '偏好读取失败（走默认档）')
  }
})

async function save() {
  if (saving.value) return
  saving.value = true
  try {
    const pref = await updatePreferences({
      exam_date: form.examDate || null,
      goal: form.goal || null,
      explanation_style: form.style as 'neutral' | 'example' | 'exam',
      strictness: form.strictness as 'direct' | 'socratic',
      answer_policy: form.answerPolicy,
      examples_first: form.examplesFirst,
      pace: form.pace,
      personalization: form.personalization,
      process_recording_enabled: form.processRecording,
    })
    form.examDate = pref.exam_date ? pref.exam_date.slice(0, 10) : ''
    form.goal = pref.goal || ''
    form.processRecording = pref.process_recording_enabled !== false
    setProcessRecordingEnabled(form.processRecording)
    ElMessage.success(pref.personalization
      ? '偏好已保存，后续对话和新生成的规划会参考设置'
      : '偏好已保存，AI个性化已关闭')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}

/** 功能依赖说明（诚实降级：前端无法探测各服务真实可用性，不放假状态灯——
 *  哪个功能不可用时其页面会给出明确报错，这里只说明各能力依赖什么） */
const capabilityNotes: { name: string; note: string }[] = [
  { name: 'AI 对话 / 简答评分 / 学习分析', note: '依赖模型服务，未配置 Key 时对应功能明确报错' },
  { name: '深度解答的教材引用 / 笔记合并挂载', note: '依赖 BGE 向量服务（local-run 的 bge-embed 容器），未启动时安静降级' },
  { name: 'PDF / 图片解析（建图、试卷、拍照作答）', note: '本地 OCR 解析（首次使用自动下载模型），无需额外服务' },
  { name: '复习队列 / 卡点本 / 错题共性', note: '纯本地功能，登录即可用，不依赖外部服务' },
]
</script>

<template>
  <div class="aly-page">
    <div class="aly-container">
      <header class="page-head course-heading">
        <div>
          <h1 class="page-title">偏好设置</h1>
        </div>
        <button class="aly-btn" :disabled="saving" @click="save">{{ saving ? '保存中…' : '保存' }}</button>
      </header>

      <section class="motion-settings" aria-label="动态效果">
        <div class="motion-title">
          <h2>动态效果</h2>
          <span aria-hidden="true" :key="motionMode" class="motion-sample"><i></i><i></i><i></i></span>
        </div>
        <div class="motion-options" role="radiogroup" aria-label="动态效果模式">
          <label v-for="item in motionChoices" :key="item.value">
            <input type="radio" v-model="motionMode" name="motion" :value="item.value" />
            <span>{{ item.label }}</span>
          </label>
        </div>
        <p class="form-hint" role="status">
          {{ motionMode === 'auto' ? (systemMotion === 'reduce' ? '系统已要求减少动态效果，当前动效已关闭。' : '系统允许动画，当前动效已开启。')
            : quietMode ? '已关闭页面转场和装饰动画。' : '已开启页面转场和交互动画。' }}
          仅在此浏览器生效，自动保存。
        </p>
      </section>

      <section class="section">
        <div class="form-card">
          <div class="form-row">
            <label class="form-label" for="preference-exam-date">备考日期</label>
            <div class="form-body">
              <input id="preference-exam-date" v-model="form.examDate" type="date" class="form-input" />
              <span class="form-hint">开启AI个性化后，新规划按剩余备考时间安排周期；日期已过时按普通周计划处理</span>
            </div>
          </div>

          <div class="form-row">
            <label class="form-label" for="preference-goal">目标</label>
            <div class="form-body">
              <input id="preference-goal" v-model="form.goal" type="text" maxlength="255" class="form-input" placeholder="如：期末数据结构 90 分以上 / 吃透第 1-8 章核心考点" />
              <span class="form-hint">开启AI个性化后，对话会参考目标，不改写现有学习路线</span>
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
            <label class="form-label">回答方式</label>
            <div class="form-body option-list">
              <button v-for="o in strictnessOptions" :key="o.value" class="option" :class="{ on: form.strictness === o.value }" @click="form.strictness = o.value">
                <span class="opt-label">{{ o.label }}</span>
                <span class="opt-desc">{{ o.desc }}</span>
              </button>
              <span class="form-hint">用于后续对话和练习页引导默认态；题目提示级别、讲解及不剧透规则优先</span>
            </div>
          </div>

          <div class="form-row">
            <label class="form-label">答案策略</label>
            <div class="form-body option-list">
              <button v-for="o in answerPolicyOptions" :key="o.value" class="option" :class="{ on: form.answerPolicy === o.value }" @click="form.answerPolicy = o.value as 'full' | 'hints_only'">
                <span class="opt-label">{{ o.label }}</span>
                <span class="opt-desc">{{ o.desc }}</span>
              </button>
              <span class="form-hint">只影响教学建议；独立验证、判分和答案保护仍按原规则</span>
            </div>
          </div>

          <div class="form-row">
            <label class="form-label">例子与节奏</label>
            <div class="form-body option-list">
              <button class="option" :class="{ on: form.examplesFirst }" @click="form.examplesFirst = !form.examplesFirst">
                <span class="opt-label">例子优先</span>
                <span class="opt-desc">抽象概念先给具体例子，再回到定义</span>
              </button>
              <button v-for="o in paceOptions" :key="o.value" class="option" :class="{ on: form.pace === o.value }" @click="form.pace = o.value as 'slow' | 'normal' | 'fast'">
                <span class="opt-label">{{ o.label }}</span>
                <span class="opt-desc">{{ o.desc }}</span>
              </button>
            </div>
          </div>

          <div class="form-row">
            <label class="form-label">AI个性化开关</label>
            <div class="form-body">
              <button class="switch" type="button" role="switch" aria-label="AI 个性化" :aria-checked="form.personalization" :class="{ on: form.personalization }" @click="form.personalization = !form.personalization">
                <span class="switch-knob" />
              </button>
              <span class="form-hint">关闭后，AI对话使用普通讲法，不注入掌握度与历史卡点；备考日期和目标也不用于新规划</span>
            </div>
          </div>

          <div class="form-row">
            <label class="form-label">学习过程记录</label>
            <div class="form-body">
              <button class="switch" type="button" role="switch" aria-label="学习过程记录" :aria-checked="form.processRecording" :class="{ on: form.processRecording }" @click="form.processRecording = !form.processRecording">
                <span class="switch-knob" />
              </button>
              <span class="form-hint">关闭后不再上报过程事件与有效思考时间；原有判分、错题、复习与掌握度照常记录。不记录鼠标轨迹、按键内容或剪贴板。</span>
            </div>
          </div>
        </div>
      </section>

      <p class="form-hint">解释风格与直答/引导是讲法建议，模型表达可能有偏差。设置不改变评分、掌握度或路径达标条件，也不改写已有规划。</p>

      <section class="section">
        <div class="aly-section-title">功能依赖说明</div>
        <div class="config-card">
          <div v-for="c in capabilityNotes" :key="c.name" class="config-row">
            <span class="config-name">{{ c.name }}</span>
            <span class="config-note">{{ c.note }}</span>
          </div>
        </div>
      </section>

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
    font-size: var(--page-heading-size);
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
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
}

.form-input {
  max-width: 360px;
  min-width: 0;
  width: 100%;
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
  font-size: 13px;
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
  flex: 1 1 150px;
  min-width: 0;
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

  .config-name {
    color: var(--text-primary);
    font-weight: 600;
    flex-shrink: 0;
  }

  .config-note {
    flex: 1;
    min-width: 0;
    text-align: right;
    color: var(--text-tertiary);
    text-align: right;
  }
}

@media (max-width: 600px) {
  .form-card,.config-card { padding-inline: 13px; }
  .form-row { flex-direction: column; gap: 7px; }
  .form-row .form-label { width: auto; }
  .form-row .form-body { width: 100%; }
  .config-row { align-items: flex-start; flex-wrap: wrap; }
  .config-row .config-note { min-width: 120px; text-align: start; }
}
.aly-container { max-width: 860px; }
.switch .switch-knob { transition: transform 280ms var(--spring); }
.option { transition: background-color var(--motion-fast), border-color var(--motion-fast); }

.motion-settings { display: grid; gap: 14px; }
.motion-title { display: flex; align-items: center; gap: 14px; }
.motion-title h2 { color: var(--text-primary); font-size: 18px; }
.motion-options { display: flex; padding: 4px; background: var(--bg-content); border-radius: 12px; width: min(100%, 440px); }
.motion-options label { position: relative; flex: 1; cursor: pointer; }
.motion-options input { position: absolute; opacity: 0; }
.motion-options span {
  display: grid; place-items: center; min-height: 40px; border-radius: 9px; font-size: 14px;
  transition: color var(--motion-base), background-color var(--motion-base);
}
.motion-options input:checked + span { background: var(--bg-secondary); color: var(--color-primary); font-weight: 700; box-shadow: 0 2px 6px #0001; }
.motion-options input:focus-visible + span { outline: 2px solid var(--color-primary); }
.motion-sample { display: flex; gap: 4px; }
.motion-sample i { width: 7px; height: 7px; border-radius: 50%; background: var(--color-primary); animation: sample 540ms var(--out); }
.motion-sample i:nth-child(2) { animation-delay: 90ms; opacity: .7; }
.motion-sample i:nth-child(3) { animation-delay: 180ms; opacity: .4; }
@keyframes sample { 40% { translate: 0 -7px; } }
</style>
