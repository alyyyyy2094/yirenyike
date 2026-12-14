<script setup lang="ts">
import { computed, ref } from 'vue'
import StepPlayer from '../../learning-runs/StepPlayer.vue'
import type { Partition } from './layout'

const props = defineProps<{ scene:Partition }>()
const step = ref(0)
const host = ref<HTMLElement>()
const player = ref<InstanceType<typeof StepPlayer>>()
function seek(index:number) {
  player.value?.seek(index)
  host.value?.scrollIntoView({block:'center',behavior:'instant'})
}
defineExpose({seek})
const frame = computed(()=>props.scene.frames[step.value])
const moved = computed(()=>{
  const before = props.scene.frames[step.value-1]
  if (!before || !frame.value.label.startsWith('写回')) return null
  return frame.value.slots[before.slots.indexOf(null)]
})
const n = computed(()=>props.scene.values.length)
const offset = (slot:number) => 'translateX(' + (slot * 100) + '%)'
const milestones = computed(()=> props.scene.frames.flatMap((f,i)=>
  !i || f.label.startsWith('写回') || i===props.scene.frames.length-1 ? [i] : []))
function caption(i:number) {
  const f = props.scene.frames[i]
  if (!i) return '取出 ' + props.scene.values[props.scene.pivot]
  if (i === props.scene.frames.length-1) return '枢轴归位'
  const hole = props.scene.frames[i-1].slots.indexOf(null)
  return props.scene.values[f.slots[hole]!] + ' 填入 ' + hole
}
</script>

<template>
  <figure ref="host" class="pit" aria-label="快排一趟划分">
    <figcaption><b>挖坑法 · 一趟划分</b><span>枢轴 {{ scene.values[scene.pivot] }}　下标从 0 开始</span></figcaption>
    <div class="stage" :style="{'--count':n}">
      <div v-for="(id,i) in frame.slots" :key="'slot'+i" class="slot" :style="{transform:offset(i)}">
        <span :class="{hole:id===null}">{{ id===null ? '空' : '' }}</span>
        <small>{{ i }}</small>
      </div>
      <div v-for="(value,id) in scene.values" :key="id" class="piece"
        :class="{pivot:id===scene.pivot, moving:id===moved, held:!frame.slots.includes(id)}"
        :style="{transform:offset(Math.max(0,frame.slots.indexOf(id)))}">
        <span>{{ value }}</span>
      </div>
      <div v-for="(pos,label) in {L:frame.lo,R:frame.hi}" :key="label" class="pointer"
        :style="{transform:offset(pos)}">
        {{ frame.lo===frame.hi ? label==='L'?'L=R':'' : label }}
      </div>
    </div>
    <div class="explain" aria-live="polite"><b>{{ frame.label }}</b>　{{ frame.note }}</div>
    <div class="jump" aria-label="定位关键步骤">
      <button v-for="(i,k) in milestones" :key="i" type="button"
        :aria-pressed="step>=i && (milestones[k+1] == null || step<milestones[k+1])" @click="player?.seek(i)">{{ caption(i) }}</button>
    </div>
    <StepPlayer ref="player" v-model="step" :count="scene.frames.length"/>
  </figure>
</template>

<style scoped>
.pit { margin:0; container-type:inline-size; color:var(--text-primary); font-size:15px; }
figcaption { display:flex; flex-wrap:wrap; align-items:baseline; justify-content:space-between; gap:4px; }
figcaption span { font-size:12px; color:var(--text-secondary); }
.stage { position:relative; margin:0 auto; max-width:calc(var(--count)*78px); height:157px; font-variant-numeric:tabular-nums; }
.slot,.piece,.pointer { position:absolute; top:59px; left:0; width:calc(100% / var(--count)); text-align:center; }
.slot span,.piece span { display:grid; place-items:center; margin:0 2px; border-radius:9px; box-sizing:border-box; height:40px; font-weight:650; font-size:clamp(11px,calc(43cqw / var(--count)),18px); }
.slot small { display:block; margin-top:4px; color:var(--text-tertiary); }
.piece span { background:var(--bg-content); border:1px solid var(--border-subtle); }
.piece.moving span { animation:lift 380ms var(--out); }
@keyframes lift {
  0%,100% { transform:translateY(0); }
  35%,72% { transform:translateY(-36px); background:var(--accent-soft); color:var(--color-primary); }
}
.piece.pivot span { background:var(--color-primary); color:var(--color-on-primary); }
.piece,.pointer { transition:transform 380ms var(--out),top 360ms var(--out); }
.held { top:9px; }
.held::after { content:'暂存'; position:absolute; left:calc(100% + 6px); top:10px; width:36px; color:var(--color-primary); font-size:12px; }
.slot .hole { border:1px dashed var(--color-primary); color:var(--color-primary); background:var(--accent-soft); }
.pointer { top:125px; color:var(--color-primary); font:bold 13px/1.5 var(--font-code); }
.explain { min-height:3.3em; line-height:1.65; }
.explain b { color:var(--color-primary); }
.jump { display:flex; flex-wrap:wrap; gap:6px; margin:6px 0 12px; }
.jump button { padding:5px 8px; font-size:13px; color:var(--text-secondary); background:none; border:0; border-radius:7px; cursor:pointer; }
.jump button[aria-pressed=true],.jump button:hover { color:var(--color-primary); background:var(--accent-soft); }
@media(prefers-reduced-motion:reduce){.piece,.pointer{transition:none}.piece.moving span{animation:none}}
</style>
