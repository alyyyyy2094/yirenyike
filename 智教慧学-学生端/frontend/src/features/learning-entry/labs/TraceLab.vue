<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { factorialFrames, searchFrames } from './models'
import StepPlayer from '../../learning-runs/StepPlayer.vue'

defineProps<{ topic: 'code' | 'recursion' | 'compare' }>()
const step = ref(0)
const values = [3, 7, 12, 18, 23, 31, 45]
const target = ref(23)
const depth = ref(4)
watch([target, depth], () => { step.value = 0 })
const search = computed(() => searchFrames(values, target.value))
const frame = computed(() => search.value[step.value])
const lines = ['while lo <= hi:', '  m = (lo + hi) // 2', '  if a[m] == x: return m', '  if a[m] < x: lo = m + 1', '  else: hi = m - 1', 'return -1']
const calls = computed(() => factorialFrames(depth.value))
const tree = [[100,20],[54,69],[146,69],[25,118],[79,118],[121,118],[175,118]]
const nodes = 'ABCDEFG'
const visits = [
  { name: '广度优先', order: 'ABCDEFG', label: '队列', states: ['BC','CDE','DEFG','EFG','FG','G',''] },
  { name: '深度优先', order: 'ABDECFG', label: '访问路径', states: ['A','AB','ABD','ABE','AC','ACF','ACG'] },
]
</script>

<template>
  <template v-if="topic === 'code'">
    <label>查找目标 x
      <select v-model.number="target"><option v-for="n in [...values, 20]" :key="n" :value="n">{{ n }}{{ n === 20 ? '（不存在）' : '' }}</option></select>
    </label>
    <div class="code-lines"><code v-for="(line,i) in lines" :key="line" :class="{ lit: i === frame.line }">{{ line }}</code></div>
    <div class="tiles">
      <span v-for="(n,i) in values" :key="n" :class="{ lit: i === frame.mid, faded: i < frame.lo || i > frame.hi }">{{ n }}<small>{{ i }}</small></span>
    </div>
    <div class="metrics">lo = {{ frame.lo }}　m = {{ frame.mid < 0 ? '–' : frame.mid }}　hi = {{ frame.hi }}</div>
    <output>{{ frame.note }}</output>
    <StepPlayer :key="target" v-model="step" :count="search.length" />
  </template>
  <template v-else-if="topic === 'recursion'">
    <label>阶乘 n! <input v-model.number="depth" type="range" min="2" max="6"> n = {{ depth }}</label>
    <div class="split">
      <div><b>调用顺序</b>
        <div v-for="i in depth" :key="i" :style="{ paddingLeft: (i-1)*10+'px' }" :class="{ faded: !calls[step].stack.includes(depth-i+1) }">
          {{ i > 1 ? '↳' : '' }} f({{ depth-i+1 }})
        </div>
      </div>
      <div><b>栈顶 ↑</b>
        <div class="stack" :style="{ minHeight: depth*32+'px' }">
          <div v-for="n in calls[step].stack" :key="n" class="cell" :class="{lit: n === calls[step].stack.slice(-1)[0]}">f({{ n }})</div>
          <small v-if="!calls[step].stack.length">空栈</small>
        </div>
      </div>
    </div>
    <output>{{ calls[step].note }}</output>
    <StepPlayer :key="depth" v-model="step" :count="calls.length" />
  </template>
  <template v-else>
    <div class="split">
      <div v-for="mode in visits" :key="mode.name">
        <b>{{ mode.name }}</b>
        <svg viewBox="0 0 200 140" role="img" :aria-label="mode.name + '当前访问' + mode.order[step]">
          <line v-for="(point,i) in tree.slice(1)" :key="i" :x1="tree[Math.floor(i/2)][0]" :y1="tree[Math.floor(i/2)][1]" :x2="point[0]" :y2="point[1]" stroke="currentColor" opacity=".4"/>
          <g v-for="([x,y],i) in tree" :key="i" :transform="'translate('+x+','+y+')'">
            <circle r="17" stroke="currentColor" :fill="mode.order[step] === nodes[i] ? 'var(--accent)' : mode.order.indexOf(nodes[i]) < step ? 'var(--accent-soft)' : 'var(--lab-bg)'"/>
            <text text-anchor="middle" y="5" :fill="mode.order[step] === nodes[i] ? 'var(--color-on-primary)' : 'currentColor'">{{ nodes[i] }}</text>
          </g>
        </svg>
        <div class="metrics">{{ mode.order.slice(0,step+1).split('').join(' ') }}</div>
        <small>{{ mode.label }} · {{ mode.states[step].split('').join(' ') || '空' }}</small>
      </div>
    </div>
    <output>从 A 出发，先左后右。第 {{ step+1 }} 次访问{{ visits[0].order[step] === visits[1].order[step] ? '的节点相同' : '的节点不同' }}。</output>
    <StepPlayer v-model="step" :count="7" />
  </template>
</template>

<style scoped>
.code-lines { background: var(--lab-bg); border-radius: 10px; padding: 8px 4px; overflow-x: auto; }
.code-lines code { display: block; white-space: pre; padding: 2px 7px; border-radius: 5px; font: 13px/1.55 monospace; }
.stack { display:flex; flex-direction:column-reverse; align-items:stretch; }
.stack .cell { height:32px; box-sizing:border-box; }
</style>
