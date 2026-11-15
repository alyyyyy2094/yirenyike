<script setup lang="ts">
import { ref } from 'vue'
import type { ActivityContent } from '@/api/learningRuns'
import LearningMarkdown from './LearningMarkdown.vue'
import LearningTree from './LearningTree.vue'
import LearningToolPanel from './LearningToolPanel.vue'

defineProps<{ body: string; label: string; disabled: boolean; example?: ActivityContent['worked_example']; guide?: ActivityContent['public_guide'] }>()
const emit = defineEmits<{ acknowledge: [] }>()
const highlighted = ref('')
</script>

<template>
  <div class="reading-pane">
    <LearningMarkdown :content="body" />
    <div v-if="guide" class="diagnosis-block">
      <h3>{{ guide.title }}</h3>
      <p>{{ guide.body }}</p>
      <a :href="guide.url" target="_blank" rel="noopener noreferrer">{{ guide.source_title }}</a>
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
