<script setup lang="ts">
import { computed, ref } from 'vue'
import { connections, terms, violations } from './models'
const props = defineProps<{ topic: 'map' | 'predict' | 'heap'; start?: string }>()
const center = ref(props.start && Object.hasOwnProperty.call(connections,props.start) ? props.start : '数据结构')
const queue = ['K','M','T','R']
const turn = ref(0)
const feedback = ref('')
function choose(value: string) {
  if (value !== queue[turn.value]) {
    feedback.value = value + ' 还在后面。先看左侧队首，最早入队的先离开。'
    return
  }
  turn.value++
  feedback.value = value + ' 已出队。' + (turn.value === queue.length ? '队列已空。' : '再试一次。')
}
const heap = ref([8,15,6,3,9,5,2])
const selected = ref(-1)
const dragging = ref(-1)
const wrong = computed(() => violations(heap.value))
function swap(i:number, j:number) {
  if (i >= 0 && j >= 0 && i !== j) {
    const a = heap.value
    ;[a[i],a[j]] = [a[j],a[i]]
  }
  selected.value = -1
  dragging.value = -1
}
function reset() {
  heap.value = [8,15,6,3,9,5,2]
  selected.value = -1
  turn.value = 0
  feedback.value = ''
}
const positions = [[50,14],[27,50],[73,50],[14,86],[39,86],[61,86],[86,86]]
</script>

<template>
  <template v-if="topic === 'predict'">
    <div class="tiles">
      <small>队首</small>
      <span v-for="v in queue.slice(turn)" :key="v">{{ v }}</span>
      <small>队尾</small>
    </div>
    <b v-if="turn < queue.length">如果执行一次出队，谁会离开？</b>
    <div class="choices">
      <button v-for="v in ['R','M','K','T'].filter(v=>queue.slice(turn).includes(v))" :key="v" type="button" @click="choose(v)">{{ v }}</button>
      <button type="button" @click="reset">重置</button>
    </div>
    <output>{{ feedback || '选择一个元素，看看队列如何变化。' }}</output>
  </template>
  <template v-else-if="topic === 'heap'">
    <small>拖拽或依次点选两个节点交换。虚线标出比父节点大的子节点。</small>
    <div class="heap">
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <line v-for="([x,y],i) in positions.slice(1)" :key="i" :x1="positions[Math.floor(i/2)][0]" :y1="positions[Math.floor(i/2)][1]" :x2="x" :y2="y" stroke="currentColor" opacity=".4" stroke-width=".45"/>
      </svg>
      <button v-for="([x,y],i) in positions" :key="i" type="button" draggable="true"
        :style="{left:x+'%',top:y+'%'}" :aria-pressed="selected===i" :class="{invalid:wrong.includes(i)}"
        @dragstart="dragging=i" @dragend="dragging=-1" @dragover.prevent @drop.prevent="swap(dragging,i)"
        @click="selected < 0 ? selected=i : swap(selected,i)">{{ heap[i] }}</button>
    </div>
    <output>{{ wrong.length ? '还有 '+wrong.length+' 处不满足条件。比较 '+heap[wrong[0]]+' 和它的父节点 '+heap[Math.floor((wrong[0]-1)/2)]+'。' : '建堆成功！所有父节点都不小于子节点。' }}</output>
    <button type="button" @click="reset">重置</button>
  </template>
  <template v-else>
    <small>点击相邻概念切换中心，连线表示知识关联。</small>
    <div class="map">
      <b>{{ center }}</b>
      <div>
        <button v-for="next in connections[center]" :key="next" type="button" @click="center=next">{{ next }}</button>
      </div>
    </div>
    <output>{{ terms[center] }}</output>
    <button type="button" @click="center='数据结构'">回到数据结构</button>
  </template>
</template>

<style scoped>
.choices { display:flex; gap:6px; flex-wrap:wrap; }
.heap { position:relative; width:min(100%,390px); height:188px; margin:auto; }
.heap svg { width:100%; height:100%; }
.heap button { position:absolute; transform:translate(-50%,-50%); width:42px; height:42px; border-radius:50%; padding:0; cursor:grab; }
.heap button.invalid { border:2px dashed var(--orange); }
.map { display:flex; align-items:center; justify-content:center; gap:36px; }
.map b { background:var(--accent-soft); padding:10px; border-radius:12px; position:relative; }
.map div { display:grid; gap:8px; position:relative; }
.map div::before { content:''; position:absolute; left:-18px; top:18px; bottom:18px; border-left:1px solid var(--border-strong); }
.map button { position:relative; }
.map button::before,.map b::after { content:''; position:absolute; right:100%; top:50%; width:18px; border-top:1px solid var(--border-strong); }
.map b::after { left:100%; }
</style>
