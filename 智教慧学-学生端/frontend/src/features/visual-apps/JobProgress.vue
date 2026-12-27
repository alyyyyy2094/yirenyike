<script setup lang="ts">
import {computed,onUnmounted,ref,watch} from 'vue'
import request from '@/utils/request'
import {base} from './api'

const props=defineProps<{job:string;sequence:number;status:string;connected:boolean;stages:Record<string,string>}>()
const history=ref<{stage:string;seconds:number}[]>([])
const started=performance.now()
const elapsed=ref(0)
const timer=window.setInterval(()=>{elapsed.value=Math.floor((performance.now()-started)/1000)},1000)
onUnmounted(()=>clearInterval(timer))
const duration=computed(()=>elapsed.value<60?elapsed.value+' 秒':Math.floor(elapsed.value/60)+' 分 '+elapsed.value%60+' 秒')
let cursor=0
// 任务轮询给出序号。只在序号变化时补取公开事件，跳过同阶段的用量记录。
watch(()=>props.sequence,async (seq,_,cleanup)=>{
  if(!Number.isSafeInteger(seq)||seq<=cursor)return
  const controller=new AbortController()
  cleanup(()=>controller.abort())
  try{
    const text=await request.get<string>(base+'/jobs/'+encodeURIComponent(props.job)+'/events',{
      params:{cursor},responseType:'text',signal:controller.signal,timeout:5000,
    })
    if(controller.signal.aborted)return
    for(const line of text.split(/\r?\n/)){
      if(!line.startsWith('data:'))continue
      const e=JSON.parse(line.slice(5))
      if(e.seq!==cursor+1||e.seq>seq)break
      cursor=e.seq
      if(!Object.prototype.hasOwnProperty.call(props.stages,e.stage)||!Number.isSafeInteger(e.elapsed_ms)||e.elapsed_ms<0)continue
      if(history.value[history.value.length-1]?.stage!==e.stage)history.value.push({stage:e.stage,seconds:Math.floor(e.elapsed_ms/1000)})
    }
  }catch{
    // 阶段详情不可用时继续显示主轮询状态，不中断任务。
  }
},{immediate:true})
</script>

<template>
  <section class="job-progress" :class="{offline:!connected}" aria-label="实验生成进度">
    <div class="summary">
      <strong role="status">{{ connected ? status : '状态同步中断，请重连' }}</strong>
      <span>本次等待 {{duration}}</span>
    </div>
    <p v-if="history.length">任务记录 · 从提交时起计时</p>
    <ol v-if="history.length" aria-label="已记录的阶段">
      <li v-for="(item,i) in history" :key="i">
        <time>+{{item.seconds}} 秒</time>{{stages[item.stage]}}
      </li>
    </ol>
    <small v-if="!connected">上次状态 · {{status}}</small>
  </section>
</template>

<style scoped>
.job-progress{margin:10px 0;padding:12px 14px;border:1px solid color-mix(in srgb,currentColor 18%,transparent);border-radius:12px;background:color-mix(in srgb,currentColor 4%,transparent)}
.summary,ol,li{display:flex;align-items:center;gap:6px 12px;flex-wrap:wrap}
.summary{justify-content:space-between}
span,time,small{font-variant-numeric:tabular-nums;font-size:12px;opacity:.8}
.summary strong{display:flex;align-items:center;gap:9px;font-size:15px}
.job-progress:not(.offline) strong::before{content:'';width:11px;height:11px;border:2px solid #219e9970;border-top-color:#169990;border-radius:50%}
@media (prefers-reduced-motion:no-preference){.job-progress:not(.offline) strong::before{animation:turn 1.1s linear infinite}}
@keyframes turn{to{transform:rotate(360deg)}}
p{font-size:12px;opacity:.75;margin:9px 0 0;padding-top:8px;border-top:1px solid color-mix(in srgb,currentColor 12%,transparent)}
ol{list-style:none;margin:8px 0 0;padding:0;font-size:13px}
li{gap:5px;flex-wrap:nowrap}
li::before{content:'';width:6px;height:6px;border-radius:50%;background:currentColor;opacity:.5}
.job-progress:not(.offline) li:last-child::before{background:#10b981;opacity:1}
</style>
