<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import type { ActivityContent } from '@/api/learningRuns'
import LearningMarkdown from './LearningMarkdown.vue'
import LearningTree from './LearningTree.vue'
import LearningToolPanel from './LearningToolPanel.vue'
import LearningStudyPointCard from './LearningStudyPointCard.vue'
import ExampleVisual from './ExampleVisual.vue'
import MethodVisual from './MethodVisual.vue'
import LearningPrediction from './LearningPrediction.vue'

const props = defineProps<{
  body: string; label: string; disabled: boolean; example?: ActivityContent['worked_example']
  guide?: ActivityContent['public_guide']; studyPoints?: ActivityContent['study_points']
  reading?: ActivityContent['reading_guide']; check?: ActivityContent['reading_check']; review?: boolean; focusId?: string
}>()
const emit = defineEmits<{
  acknowledge: []; askReading: [id: string, label: string]; findReferences: [topic: string, section: string]
}>()
const highlighted = ref('')
const stepIndex = ref(Math.max(0, props.reading?.steps.findIndex(item => item.id === props.focusId) ?? -1))
const step = computed(() => props.reading?.steps[stepIndex.value])
const guideElement = ref<HTMLElement>()
const paragraphElement = ref<HTMLElement>()
const focusParagraph = computed(() => props.reading?.paragraphs.find(item => item.id === props.focusId))
const exampleSteps = props.reading?.example?.data.steps as { focus_id?: string }[] | undefined
const exampleIndex = props.focusId ? exampleSteps?.findIndex(item => item.focus_id === props.focusId) ?? -1 : -1
const methodIndex = props.focusId ? props.reading?.method_focus_ids?.indexOf(props.focusId) ?? -1 : -1

onMounted(async () => {
  if (!props.focusId) return
  await nextTick()
  const target = paragraphElement.value ?? guideElement.value
  target?.scrollIntoView({ block: 'start' })
  target?.focus({ preventScroll: true })
})

function paragraphPreview(body: string) {
  const text = body.replace(/[#*`]/g, '').replace(/\s+/g, ' ').trim()
  return text.length > 24 ? text.slice(0, 24) + '…' : text
}
</script>

<template>
  <div class="reading-pane">
    <section v-if="studyPoints?.length" class="study-points" aria-label="重点与易错点">
      <h3>重点与易错点</h3>
      <div class="study-point-grid">
        <LearningStudyPointCard v-for="point in studyPoints" :key="point.id" :point="point" />
      </div>
    </section>
    <section v-if="focusParagraph" ref="paragraphElement" tabindex="-1" class="reading-step" aria-label="对应教材段落">
      <LearningMarkdown :content="focusParagraph.body" />
    </section>
    <section v-if="reading?.reference_query" class="reading-references" aria-label="外部资料">
      <h3>外部资料</h3>
      <ul v-if="reading.references?.length">
        <li v-for="source in reading.references" :key="source.url">
          <a :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }}</a>
          <span> · {{ source.publisher }}</span>
          <span v-if="source.alternate_url"> · <a :href="source.alternate_url" target="_blank" rel="noopener noreferrer">备用入口</a></span>
          <p>{{ source.guide }}</p>
        </li>
      </ul>
      <div v-if="!review" class="ws-actions">
        <button type="button" :disabled="disabled"
          @click="emit('findReferences', reading.reference_query.topic, reading.reference_query.section)">在线找更多资料</button>
      </div>
    </section>
    <section v-if="reading?.title" ref="guideElement" tabindex="-1" class="reading-guide">
      <h3 v-if="!reading.example">{{ reading.title }}</h3>
      <p v-if="reading.intro">{{ reading.intro }}</p>
      <ExampleVisual v-if="reading.example" :algorithm="reading.example.algorithm"
        :data="reading.example.data" :title="reading.title" :initial-step="Math.max(0, exampleIndex)" compact>
        <template #step-actions="{ step: frame }">
          <button v-if="!review && frame?.focus_id" type="button" :disabled="disabled"
            @click="emit('askReading', frame.focus_id, frame.label)">问这一步</button>
        </template>
      </ExampleVisual>
      <MethodVisual v-else-if="reading.method_visual" :detail="reading.method_visual" :initial-step="Math.max(0, methodIndex)" compact>
        <template #step-actions="{ index }">
          <div v-if="!review && reading.method_focus_ids?.[index]" class="ws-actions">
            <button type="button" :disabled="disabled"
              @click="emit('askReading', reading.method_focus_ids[index], `${reading.title} · 第 ${index + 1} 步`)">问这一步</button>
          </div>
        </template>
      </MethodVisual>
      <template v-else-if="step">
        <p class="reading-step" aria-live="polite">{{ step.body }}</p>
        <div class="ws-actions" aria-label="推导步骤">
          <button type="button" :disabled="stepIndex === 0" @click="stepIndex--">上一步</button>
          <span>第 {{ stepIndex + 1 }} / {{ reading.steps.length }} 步</span>
          <button type="button" :disabled="stepIndex + 1 >= reading.steps.length" @click="stepIndex++">下一步</button>
          <button v-if="!review" type="button" :disabled="disabled"
            @click="emit('askReading', step.id, `${reading.title} · 第 ${stepIndex + 1} 步`)">问这一步</button>
        </div>
      </template>
      <LearningPrediction v-if="reading.prediction" :check="reading.prediction" label="先预测一步" />
    </section>
    <details v-if="reading?.paragraphs.length" class="reading-textbook" :open="!reading.title">
      <summary>教材原文</summary>
      <LearningMarkdown :content="body" />
      <div v-if="!review" class="ws-actions" aria-label="按教材段落提问">
        <button v-for="(paragraph, index) in reading.paragraphs" :key="paragraph.id" type="button" :disabled="disabled"
          @click="emit('askReading', paragraph.id, `教材第 ${index + 1} 段`)">问「{{ paragraphPreview(paragraph.body) }}」</button>
      </div>
    </details>
    <LearningMarkdown v-else :content="body" />
    <div v-if="guide" class="diagnosis-block">
      <h3>{{ guide.title }}</h3>
      <p>{{ guide.body }}</p>
      <a v-if="guide.url" :href="guide.url" target="_blank" rel="noopener noreferrer">{{ guide.source_title }}</a>
    </div>
    <div v-if="example" class="diagnosis-block">
      <h3>看一个例子：沿边写编码</h3>
      <p>从根出发，走左边记 0，走右边记 1。点选一个字符，看看从根到它的路线。</p>
      <div class="ws-actions">
        <button v-for="(_, char) in example.paths" :key="char" :aria-pressed="highlighted === char"
          @click="highlighted = char">{{ char }}</button>
      </div>
      <LearningTree :diagram="example.diagram" :paths="[example.paths[highlighted] || '']" label="哈夫曼编码示例树" />
      <p v-if="highlighted" aria-live="polite">{{ highlighted }}：{{ example.paths[highlighted].split('').join(' → ') }}，编码是 {{ example.paths[highlighted] }}。</p>
    </div>
    <LearningToolPanel v-if="example && !review" initial-algorithm="huffman" />
    <LearningPrediction v-if="check && !review" :check="check" label="读完自检" />
    <slot />
    <div v-if="!review" class="ws-actions">
      <button class="ws-btn primary" :disabled="disabled" @click="emit('acknowledge')">{{ label }}</button>
    </div>
  </div>
</template>

<style scoped>
.study-points { margin-bottom: 20px; }
.study-points h3 { margin: 0 0 10px; font-size: 15px; }
.study-point-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(276px, 100%), 1fr)); gap: 10px; }
.reading-guide h3 { margin: 0; }
.reading-guide, .reading-textbook { margin-bottom: 16px; }
.reading-step { padding: 12px; border-radius: 8px; background: var(--bg-content); }
.reading-textbook summary { cursor: pointer; margin-bottom: 8px; }
.reading-references { margin-bottom: 16px; }
.reading-references h3 { margin: 0 0 8px; }
.reading-references li { margin-bottom: 8px; overflow-wrap: anywhere; }
.reading-references p { margin: 3px 0 0; color: var(--text-secondary); }
</style>
