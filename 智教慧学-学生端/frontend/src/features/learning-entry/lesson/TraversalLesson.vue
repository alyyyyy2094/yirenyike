<script setup lang="ts">
import { computed, ref } from 'vue'
import StepPlayer from '../../learning-runs/StepPlayer.vue'
import type { Traversal } from './layout'
const props = defineProps<{ scene:Traversal }>()
const step = ref(0)
const host = ref<HTMLElement>()
const player = ref<InstanceType<typeof StepPlayer>>()
function seek(index:number) {
  player.value?.seek(index)
  host.value?.scrollIntoView({block:'center',behavior:'instant'})
}
defineExpose({seek})
const modes = ['bfs','dfs'] as const
const points = computed(()=>Object.fromEntries(props.scene.nodes.map((node,i)=>{
  const angle = i*2*Math.PI/props.scene.nodes.length - Math.PI/2
  return [node,{x:105+78*Math.cos(angle),y:91+66*Math.sin(angle)}]
})))
const unreachable = computed(()=>props.scene.nodes.filter(id=>!props.scene.bfs.includes(id)))
function activeEdge(mode:'bfs'|'dfs',a:string,b:string) {
  const path = props.scene.frames[step.value].path
  const head = props.scene[mode][step.value]
  if (mode==='dfs') return path.includes(a) && path.includes(b) && Math.abs(path.indexOf(a)-path.indexOf(b))===1
  return (a===head || b===head) && props.scene.frames[step.value].queue.includes(a===head ? b : a)
}
</script>

<template>
  <figure ref="host" class="compare" aria-label="同图遍历对照">
    <figcaption>从 <b>{{ scene.bfs[0] }}</b> 出发，按邻点自然顺序访问 · 无向图</figcaption>
    <div class="pair">
      <section v-for="mode in modes" :key="mode">
        <b>{{ mode==='bfs'?'广度优先':'深度优先' }}</b>
        <svg viewBox="0 0 210 182" :aria-label="'第 '+(step+1)+' 次访问 '+scene[mode][step]" role="img">
          <line v-for="([a,b],i) in scene.edges" :key="i" :x1="points[a].x" :y1="points[a].y"
            :x2="points[b].x" :y2="points[b].y" :class="{accent:activeEdge(mode,a,b)}"/>
          <g v-for="node in scene.nodes" :key="node" :transform="'translate('+points[node].x+','+points[node].y+')'"
            :class="{seen:scene[mode].slice(0,step).includes(node),active:scene[mode][step]===node}">
            <circle r="18"/><text text-anchor="middle" y="6">{{ node }}</text>
          </g>
        </svg>
        <div class="order">
          <button v-for="(id,i) in scene[mode].slice(0,step+1)" :key="id" type="button"
            :aria-label="'回看 '+mode+' 访问 '+id" :aria-pressed="i===step" @click="player?.seek(i)">{{ id }}</button>
        </div>
        <small>{{ mode==='bfs'?'队首 → 队尾':'当前递归路径' }}</small>
        <div>{{ (mode==='bfs'?scene.frames[step].queue:scene.frames[step].path).join(' · ') || '空' }}</div>
      </section>
    </div>
    <p aria-live="polite">第 {{ step+1 }} 次访问，{{ scene.bfs[step]===scene.dfs[step]?'两者都到达 '+scene.bfs[step]:'广度优先取出 '+scene.bfs[step]+'，深度优先访问 '+scene.dfs[step] }}。</p>
    <p v-if="unreachable.length">从起点不可达：{{ unreachable.join('、') }}</p>
    <StepPlayer ref="player" v-model="step" :count="scene.frames.length"/>
  </figure>
</template>

<style scoped>
.compare { margin:0; font-size:15px; line-height:1.6; color:var(--text-primary); }
.pair { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); margin:14px 0; text-align:center; }
section { padding:0 3px; }
section+section { border-left:1px solid var(--border-subtle); }
svg { width:100%; max-width:245px; display:block; margin:auto; }
circle { stroke:var(--border-strong); fill:var(--bg-secondary); transition:fill var(--motion-base); }
text { fill:currentColor; font:bold 18px var(--font-code); }
.seen circle { fill:var(--accent-soft); stroke:var(--color-primary); }
.active circle { fill:var(--color-primary); stroke:var(--color-primary); }
.active text { fill:var(--color-on-primary); }
line { stroke:var(--border-strong); stroke-width:1.6; }
line.accent { stroke:var(--color-primary); stroke-width:3; }
.order { display:flex; justify-content:center; flex-wrap:wrap; gap:2px; margin:6px 0; }
button { border:none; background:none; color:inherit; border-radius:6px; padding:4px 6px; cursor:pointer; }
button[aria-pressed=true],button:hover { color:var(--color-primary); background:var(--accent-soft); }
small { color:var(--text-secondary); }
p { margin:6px 0; }
</style>
