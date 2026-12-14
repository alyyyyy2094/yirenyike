<script setup lang="ts">
import { defineAsyncComponent, ref } from 'vue'
import { FlaskConical, X } from 'lucide-vue-next'
import { ids, topics, type Topic } from './models'
import RuntimeMarkdown from '../RuntimeMarkdown.vue'

const StudyLab = defineAsyncComponent(() => import('./StudyLab.vue'))
defineProps<{ canAsk: boolean }>()
const emit = defineEmits<{ ask: [question:string] }>()
const dialog = ref<HTMLDialogElement>()
const open = ref(false)
const active = ref<Topic|'reading'>('growth')
function ask(value:string) {
  dialog.value?.close()
  emit('ask',value)
}
</script>

<template>
  <button type="button" class="ws-btn small" aria-haspopup="dialog" @click="open=true; dialog?.showModal()">
    <FlaskConical :size="14" aria-hidden="true"/>实验室
  </button>
  <dialog ref="dialog" class="lab-library" aria-label="算法实验室" @click.self="dialog?.close()" @close="open=false">
    <div v-if="open">
      <header>
        <div><strong>算法实验室</strong><small>独立示例 · 不计入学习记录</small></div>
        <button type="button" class="read-guide" :aria-pressed="active==='reading'" @click="active='reading'">划词追问</button>
        <button type="button" aria-label="关闭实验室" @click="dialog?.close()"><X :size="18"/></button>
      </header>
      <div class="library-body">
        <nav aria-label="选择实验">
          <button v-for="id in ids" :key="id" type="button" :aria-pressed="active===id" @click="active=id">{{ topics[id][0] }}</button>
        </nav>
        <main v-if="active==='reading'">
          <h3>点术语，选文字</h3>
          <p>点虚线术语查看解释。{{ canAsk ? '选中一句话即可把问题带到输入框，由你确认发送。' : '当前对话暂不可追问。' }}</p>
          <RuntimeMarkdown :can-ask="canAsk" @ask="ask" :text="'二分查找每次比较中间元素，再排除一部分候选区间。\n\n当查找范围为空时，说明目标不在原数组里。'"/>
        </main>
        <main v-else>
          <h3>{{ topics[active][0] }}</h3>
          <RuntimeMarkdown :key="active" preview :text="topics[active][1]" :can-ask="canAsk" @ask="ask"/>
          <StudyLab :topic="active"/>
        </main>
      </div>
    </div>
  </dialog>
</template>

<style scoped>
.lab-library { width:min(820px,94vw); max-width:none; max-height:90dvh; background:var(--bg-modal); color:var(--text-primary); border:0; border-radius:18px; padding:0; margin:auto; box-shadow:0 24px 100px #190b282b; overscroll-behavior:contain; }
.lab-library::backdrop { background:var(--page-scrim); }
header { display:flex; justify-content:space-between; align-items:center; padding:16px 22px; border-bottom:1px solid var(--border-subtle); position:sticky; top:0; z-index:6; background:var(--bg-modal); }
header strong { font-size:18px; }
header small { display:block; color:var(--text-tertiary); margin-top:3px; }
.library-body { display:grid; grid-template-columns:140px minmax(0,1fr); padding:22px; gap:26px; align-items:start; }
nav { display:grid; gap:4px; }
nav button,header button { display:flex; align-items:center; justify-content:center; color:var(--text-secondary); border:0; background:none; padding:9px; border-radius:9px; font:500 14px/1.45 var(--font-sans); cursor:pointer; }
nav button:hover,header button:hover { background:var(--bg-container); }
.read-guide { margin-left:auto; margin-right:6px; font-size:13px; }
nav button[aria-pressed=true],.read-guide[aria-pressed=true] { color:var(--color-primary); background:var(--accent-soft); font-weight:700; }
main { min-width:0; min-height:320px; text-align:left; }
h3 { margin:0 0 6px; font-size:21px; }
p { color:var(--text-secondary); line-height:1.7; }
@media(max-width:640px) {
  .library-body { grid-template-columns:minmax(0,1fr); padding:14px; gap:18px; }
  nav { grid-template-columns:repeat(3,minmax(0,1fr)); }
  nav button { font-size:13px; padding:7px 1px; }
  header { padding:12px; }
  .read-guide { padding:6px; margin-right:0; }
}
</style>
