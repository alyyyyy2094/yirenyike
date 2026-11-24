<script setup lang="ts">
import { ref } from 'vue'
import type { ActivityContent } from '@/api/learningRuns'
import LearningMarkdown from './LearningMarkdown.vue'
import LearningTree from './LearningTree.vue'
import LearningToolPanel from './LearningToolPanel.vue'
import LearningStudyPointCard from './LearningStudyPointCard.vue'

defineProps<{
  body: string; label: string; disabled: boolean; example?: ActivityContent['worked_example']
  guide?: ActivityContent['public_guide']; studyPoints?: ActivityContent['study_points']
}>()
const emit = defineEmits<{ acknowledge: [] }>()
const highlighted = ref('')
</script>

<template>
  <div class="reading-pane">
    <section v-if="studyPoints?.length" class="study-points" aria-label="重点与易错点">
      <h3>重点与易错点</h3>
      <div class="study-point-grid">
        <LearningStudyPointCard v-for="point in studyPoints" :key="point.id" :point="point" />
      </div>
    </section>
    <LearningMarkdown :content="body" />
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
    <LearningToolPanel v-if="example" initial-algorithm="huffman" />
    <slot />
    <div class="ws-actions">
      <button class="ws-btn primary" :disabled="disabled" @click="emit('acknowledge')">{{ label }}</button>
    </div>
  </div>
</template>

<style scoped>
.study-points { margin-bottom: 20px; }
.study-points h3 { margin: 0 0 10px; font-size: 15px; }
.study-point-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(276px, 100%), 1fr)); gap: 10px; }
</style>
