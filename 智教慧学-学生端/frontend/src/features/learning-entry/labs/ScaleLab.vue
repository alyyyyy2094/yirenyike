<script setup lang="ts">
import { computed, ref } from 'vue'
import { growth, buckets } from './models'

defineProps<{ topic: 'hash' | 'growth' | 'memory' }>()
const n = ref(100)
const visible = ref([true,true,true,true])
const width = ref(7)
const rows = computed(() => buckets(width.value))
const inserted = ref(false)
const address: Record<string,number> = { A:1000, B:2048, C:1432, X:3056 }
const letters = computed(() => inserted.value ? ['A','X','B','C'] : ['A','B','C'])
const x = (v: number) => 42 + Math.log10(v / 10) * 102
const y = (v: number) => 184 - Math.log10(v) * 21
const points = growth.map(g => Array.from({ length: 121 }, (_,i) => {
  const value = 10 ** (1 + i/40)
  return x(value)+','+y(g.fn(value))
}).join(' '))
</script>

<template>
  <template v-if="topic === 'growth'">
    <label>输入规模 <input v-model.number="n" type="range" min="10" max="10000" step="10"> {{ n }}</label>
    <svg viewBox="0 0 374 211" role="img" aria-label="输入规模和理论增长量的双对数曲线">
      <g v-for="power in [0,2,4,6,8]" :key="power">
        <line x1="42" x2="348" :y1="y(10**power)" :y2="y(10**power)" stroke="currentColor" opacity=".16"/>
        <text x="33" :y="y(10**power)+4" text-anchor="end" fill="currentColor">{{ ['1','100','1万','100万','1亿'][power/2] }}</text>
      </g>
      <text v-for="v in [10,100,1000,10000]" :key="v" :x="x(v)" y="204" text-anchor="middle" fill="currentColor">{{ v }}</text>
      <line :x1="x(n)" :x2="x(n)" y1="15" y2="184" stroke="currentColor" stroke-dasharray="3 4"/>
      <g v-for="(g,i) in growth" v-show="visible[i]" :key="g.name">
        <polyline :points="points[i]" fill="none" :stroke="g.color" stroke-width="2.5"/>
        <circle :cx="x(n)" :cy="y(g.fn(n))" r="4" :fill="g.color" />
      </g>
    </svg>
    <div class="legend">
      <label v-for="(g,i) in growth" :key="g.name">
        <input v-model="visible[i]" type="checkbox" :style="{ accentColor:g.color }" :disabled="visible[i] && visible.filter(Boolean).length === 1">
        {{ g.name }} <b>{{ g.fn(n).toLocaleString('zh-CN',{maximumFractionDigits:1}) }}</b>
      </label>
    </div>
    <small>横轴为 n，纵轴为理论增长量。两轴均用对数刻度，数值不代表耗时。</small>
  </template>
  <template v-else-if="topic === 'hash'">
    <label>表长 <input v-model.number="width" type="range" min="3" max="11"> {{ width }}</label>
    <div class="metrics">H(key) = key mod {{ width }}</div>
    <div class="bucket-list">
      <div v-for="(row,i) in rows" :key="i" class="bucket">
        <small>{{ i }}</small>
        <span v-for="(key,j) in row" :key="key" :class="{ lit:j>0 }">{{ j ? '→ ' : '' }}{{ key }}</span>
        <span v-if="!row.length" class="faded">空</span>
      </div>
    </div>
    <output>冲突 {{ 5 - rows.filter(r => r.length).length }} 次 · 插入时槽位已被占用，就接到链尾。</output>
  </template>
  <template v-else>
    <b>顺序表 · 每个元素占 4 字节</b>
    <div class="tiles">
      <span v-for="(v,i) in letters" :key="v" :class="{lit:inserted && i>0}">{{ v }}<small>{{ 1000+i*4 }}</small></span>
    </div>
    <b>单链表 · 节点地址 / 后继地址</b>
    <div class="tiles">
      <span v-for="(v,i) in letters" :key="v" :class="{lit:inserted && i<2}">{{ v }}<small>{{ address[v] }}</small><small>→ {{ address[letters[i+1]] ?? '空' }}</small></span>
    </div>
    <output>{{ inserted ? 'B、C 在顺序表中后移一格。在链表中，两者的地址都没有改变。' : '观察 B、C 的示意地址，再在 A 后插入 X。' }}</output>
    <button type="button" @click="inserted = !inserted">{{ inserted ? '撤销插入' : '在 A 后插入 X' }}</button>
  </template>
</template>

<style scoped>
svg text { font-size: 11px; }
.legend { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,max(44%,176px)),1fr)); gap:8px 24px; }
.legend b { margin-left:auto; }
.bucket-list { display:grid; gap:3px; }
.bucket { display:flex; align-items:center; gap:4px; flex-wrap:wrap; background:var(--lab-bg); border-radius:6px; }
.bucket small { width:28px; text-align:center; border-right:1px solid var(--border-subtle); }
.bucket span { padding:1px 4px; border-radius:4px; }
</style>
