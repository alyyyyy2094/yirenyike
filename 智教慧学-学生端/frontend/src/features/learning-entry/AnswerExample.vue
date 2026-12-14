<script setup lang="ts">
import { ref } from 'vue'
import { Network, X } from 'lucide-vue-next'
import RuntimeMarkdown from './RuntimeMarkdown.vue'
import ExampleVisual from '../learning-runs/ExampleVisual.vue'

const dialog = ref<HTMLDialogElement>()
const visible = ref(false)
const example = {
  graph: { vertices: ['A', 'B', 'D', 'E', 'C'], edges: [['A', 'B'], ['A', 'C'], ['B', 'D'], ['C', 'E']] },
  steps: [
    { active: 'A', queue: ['A'], order: ['A'], text: '从 A 开始。标记 A 已访问，再让它入队。' },
    { active: 'A', queue: ['B', 'C'], order: ['A', 'B', 'C'], text: '取出 A，按字母顺序访问它的邻居 B、C，让它们依次入队。' },
    { active: 'B', queue: ['C', 'D'], order: ['A', 'B', 'C', 'D'], text: '取出 B，发现 D。D 排在 C 后面，所以先处理 C。' },
    { active: 'C', queue: ['D', 'E'], order: ['A', 'B', 'C', 'D', 'E'], text: '取出 C，发现 E。现在队列中只剩下第二层的 D 和 E。' },
    { active: 'D', queue: ['E'], order: ['A', 'B', 'C', 'D', 'E'], text: '取出 D。它唯一的邻居 B 已访问，不再入队。' },
    { active: 'E', queue: [], order: ['A', 'B', 'C', 'D', 'E'], text: '取出 E，没有新邻居。队列为空，遍历结束。' },
  ],
}
const explanation = `**关键点：** 队列遵循 **先进先出**。先发现的顶点排在前面，下一层的新顶点只能排到队尾。

从 A 出发，按字母顺序考察相邻顶点，访问顺序如下。

A → B → C → D → E`
function open() {
  visible.value = true
  dialog.value?.showModal()
}
</script>

<template>
  <button type="button" class="sample-link" aria-haspopup="dialog" @click="open">
    <Network :size="16" /> 看图解示例
  </button>
  <Teleport to="body">
    <dialog ref="dialog" aria-label="图解回答示例" @close="visible = false">
      <header>
        <span>图解示例 · 图的遍历</span>
        <button type="button" aria-label="关闭图解示例" @click="dialog?.close()"><X :size="20" /></button>
      </header>
      <div v-if="visible" class="sample-body">
        <h2>为什么广度优先搜索会一层一层地访问？</h2>
        <RuntimeMarkdown :text="explanation" />
        <ExampleVisual title="广度优先搜索（BFS）" algorithm="bfs" :data="example" compact />
        <RuntimeMarkdown text="**易错点：** 发现顶点时就要标记已访问。等到出队才标记，可能让同一个顶点重复入队。" />
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.sample-link { display: inline-flex; align-items: center; gap: 6px; margin-top: 12px; padding: 6px 10px; color: var(--color-primary); font-size: 14px; border-radius: 8px; }
.sample-link:hover { background: var(--accent-soft); }
dialog { position: fixed; inset: 0; margin: auto; padding: 0; width: min(840px, 94vw); max-height: 90dvh; border: 1px solid var(--bg-divider); background: var(--bg-primary); color: var(--text-primary); border-radius: 20px; overscroll-behavior: contain; }
dialog[open] { animation: settle 240ms var(--out); }
dialog::backdrop { background: var(--page-scrim); }
header { position: sticky; top: 0; z-index: 2; display: flex; align-items: center; justify-content: space-between; background: var(--bg-primary); padding: 10px 20px; color: var(--color-primary); font-size: 14px; border-bottom: 1px solid var(--bg-divider); }
header button { display: grid; place-items: center; width: 36px; height: 36px; border-radius: 50%; color: var(--text-secondary); }
header button:hover { background: var(--bg-content); }
.sample-body { padding: clamp(14px, 3vw, 30px); display: grid; grid-template-columns: minmax(0,1fr); gap: 18px; }
h2 { margin: 0; font-size: clamp(20px, 2vw, 25px); line-height: 1.45; }
</style>
