<script setup lang="ts">
import { onMounted,onBeforeUnmount,ref } from 'vue'
import request from '@/utils/request'
import { accountSnapshot,isCurrentAccount } from '@/utils/accountSession'
import { base,type Detail } from './api'
import { sandbox,validSnapshot } from './runtime'
const props=defineProps<{detail:Detail; motion?:string; disabled?:boolean}>()
const {app_id,version,artifact,state}=props.detail
const session=accountSnapshot()
const channel=crypto.randomUUID()
const frame=ref<HTMLIFrameElement>()
const height=ref(400), error=ref(''), paused=ref(props.motion==='manual'), destroyed=ref(false)
const src=sandbox(artifact.html,channel)
let received=0, count=0, since=0, ready=false, loaded=false
let last=state?.last_seq??0, revision=state?.revision??0
let pending:Record<string,unknown>|undefined
let saving:Promise<void>|undefined
let timer:number,observer:IntersectionObserver,theme:MutationObserver
function send(type:string,payload:unknown={}){
  if(isCurrentAccount(session)) frame.value?.contentWindow?.postMessage({channel,type,payload},'*')
}
function stop(reason:string){
  destroyed.value=true
  error.value=reason
  clearTimeout(timer)
}
async function flush():Promise<number>{
  clearTimeout(timer)
  while(saving)await saving
  if(!isCurrentAccount(session))throw Error()
  if(!pending)return revision
  const snapshot=pending
  pending=undefined
  saving=request.put(base+'/'+app_id+'/versions/'+version+'/state',{
    schema:artifact.state_schema,revision,last_seq:++last,snapshot,
  }).then(result=>{
    revision=result.revision
    send('saveAck',{revision})
    error.value=''
  }).catch(()=>{
    pending??=snapshot
    error.value='状态未同步，请重试或重新打开最新版本。'
    throw Error()
  }).finally(()=>{saving=undefined})
  await saving
  return pending ? flush() : revision
}
defineExpose({flush})

const suggestion=ref(''),question=ref(''),response=ref(''),asking=ref(false)
let active=true
async function explain(){
  const text=question.value.trim()
  if(!text||asking.value||props.disabled||destroyed.value||!isCurrentAccount(session))return
  asking.value=true
  response.value=''
  try{
    const saved=await flush()
    if(!active||props.disabled||destroyed.value||!isCurrentAccount(session))return
    const result=await request.post<{answer:string;revision:number}>(
      base+'/'+encodeURIComponent(app_id)+'/versions/'+version+'/explain',
      {question:text,revision:saved},{timeout:120000})
    if(!active||destroyed.value||!isCurrentAccount(session))return
    response.value=result.revision===saved&&revision===saved&&!pending&&!saving
      ?result.answer:'操作状态已改变，请重新提问。'
  }catch{
    if(active&&isCurrentAccount(session))response.value='未能解释当前状态，请检查同步状态后重试。'
  }finally{asking.value=false}
}
function save(){void flush().catch(()=>{})}
function syncTheme(){send('theme',getComputedStyle(document.documentElement).colorScheme==='dark'?'dark':'light')}
function playback(){send(paused.value||document.hidden?'pause':'resume')}
function visibility(){playback();if(document.hidden)save()}
function receive(e:MessageEvent){
  if(destroyed.value||!isCurrentAccount(session)||!frame.value||e.source!==frame.value.contentWindow||e.origin!=='null')return
  const d=e.data
  if(!d||d.channel!==channel||!Number.isSafeInteger(d.seq)||d.seq<=received)return
  received=d.seq
  if(performance.now()-since>1000){count=0;since=performance.now()}
  if(++count>120)return stop('消息过于频繁，已停止实验。')
  if(d.type==='ready'&&!ready){
    ready=true
    send('init',{version})
    syncTheme()
    send('motion',matchMedia('(prefers-reduced-motion: reduce)').matches?'reduced':props.motion)
    if(state){
      if(state.schema===artifact.state_schema&&validSnapshot(state.snapshot))send('restore',JSON.parse(JSON.stringify(state.snapshot)))
      else return stop('历史状态格式不兼容，请创建新版本。')
    }
    playback()
  }else if(d.type==='error')stop('实验执行异常，请重新生成。')
  else if(ready&&d.type==='resize'&&Number.isFinite(d.payload))height.value=Math.min(740,Math.max(240,d.payload))
  else if((ready||!state)&&d.type==='stateChanged'){
    if(!validSnapshot(d.payload)){error.value='异常状态已拒绝保存。';return}
    pending=d.payload
    clearTimeout(timer)
    timer=window.setTimeout(save,450)
  }else if(ready&&d.type==='requestHelp'){
    const q=typeof d.payload==='string'?d.payload:d.payload?.question
    if(typeof q==='string'&&q.length<=500&&q.trim())suggestion.value=q.trim()
    else send('requestDenied')
  }else if(d.type==='requestData'){
    const id=d.payload?.request_id
    if(!ready||typeof id!=='string'||!/^[a-zA-Z0-9_-]{1,64}$/.test(id)){
      send('requestDenied')
      return
    }
    // 只重用本版本已授权的展示投影。应用不能提供路径、账号或其他来源编号。
    const kind=d.payload.kind
    if(kind==='verification'){
      const {tested,data_policy}=props.detail.verification
      send('dataResult',{request_id:id,kind,data:{data_policy,tested:(tested??[]).slice(0,12).map(s=>s.slice(0,100))}})
    }else if(kind==='presentation'){
      send('dataResult',{request_id:id,kind,data:{version,title:props.detail.title,source:props.detail.source?.kind}})
    }else send('requestDenied',{request_id:id})
  }
}
function onLoad(){
  if(loaded)stop('实验发生导航，已关闭。')
  loaded=true
}
onMounted(()=>{
  window.addEventListener('message',receive)
  window.addEventListener('blur',save)
  document.addEventListener('visibilitychange',visibility)
  theme=new MutationObserver(syncTheme)
  theme.observe(document.documentElement,{attributes:true})
  observer=new IntersectionObserver(([entry])=>entry.isIntersecting?playback():send('pause'))
  observer.observe(frame.value!)
})
onBeforeUnmount(()=>{active=false
  save()
  send('dispose')
  observer.disconnect()
  theme.disconnect()
  window.removeEventListener('message',receive)
  window.removeEventListener('blur',save)
  document.removeEventListener('visibilitychange',visibility)
})
</script>
<template>
  <div>
    <button type="button" @click="paused=!paused;playback()">{{paused?'继续':'暂停'}}</button>
    <button type="button" @click="stop('实验已关闭')">停止运行</button>
    <span role="alert">{{error}}</span>
    <button v-if="error && !destroyed" type="button" @click="save">重试同步</button>
    <iframe v-if="!destroyed" ref="frame" sandbox="allow-scripts" referrerpolicy="no-referrer"
      :title="detail.title" :srcdoc="src" :style="{height:height+'px'}" @load="onLoad" />
    <section v-if="!destroyed" class="explanation">
      <div v-if="suggestion">
        实验建议提问「{{suggestion}}」
        <button type="button" :disabled="asking" @click="question=suggestion;suggestion=''">填入问题</button>
        <button type="button" @click="suggestion=''">忽略</button>
      </div>
      <input v-model="question" :disabled="asking||disabled" maxlength="500" aria-label="当前实验问题" placeholder="为什么这一步会得到这个结果？" @keydown.enter.stop.prevent="!$event.isComposing&&explain()" />
      <button type="button" :disabled="asking||disabled||!question.trim()" @click="explain">{{asking?'正在解释…':'询问当前状态'}}</button>
      <p v-if="response" role="status">{{response}}</p>
    </section>
  </div>
</template>
<style scoped>.explanation{overflow-wrap:anywhere}.explanation p{white-space:pre-wrap}iframe{width:100%;display:block;border:0;border-radius:10px;margin-block:8px;background:white}</style>
