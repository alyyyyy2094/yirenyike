<script setup lang="ts">
import { onMounted,onBeforeUnmount,ref,watch } from 'vue'
import request from '@/utils/request'
import { accountSnapshot,isCurrentAccount } from '@/utils/accountSession'
import { base,type Detail } from './api'
import { sandbox,validSnapshot,messageBudget } from './runtime'
import { registerFrame } from './liveFrames'
import { FrameSync } from './frameSync'
const props=defineProps<{detail:Detail; motion?:string; disabled?:boolean}>()
const {app_id,version,artifact,state}=props.detail
const session=accountSnapshot()
const channel=crypto.randomUUID()
const frame=ref<HTMLIFrameElement>()
const height=ref(400), error=ref(''), paused=ref(props.motion==='manual'), destroyed=ref(false), conflict=ref(false), recovering=ref(false)
const src=sandbox(artifact.html,channel)
const motionQuery=typeof window!=='undefined'&&typeof window.matchMedia==='function'
  ?window.matchMedia('(prefers-reduced-motion: reduce)'):undefined
const allowMessage=messageBudget()
let received=0, ready=false, loaded=false, restored=false
let restoreTimer:number|undefined
const interactive=ref(false)
let revealFrame=0, revealTimer:number|undefined

function reveal(){
  cancelAnimationFrame(revealFrame)
  clearTimeout(revealTimer)
  if(active&&!destroyed.value)interactive.value=true
}
function resizeFrame(value:number){
  height.value=Math.min(740,Math.max(240,value))
  if(interactive.value)return
  // 等宿主高度更新并完成一次绘制，避免首次点击落到正在移动的框架外壳。
  cancelAnimationFrame(revealFrame)
  revealFrame=requestAnimationFrame(()=>{revealFrame=requestAnimationFrame(reveal)})
}
let active=true
let observation=0, invalidSnapshot=false
function invalidateAnswer(){
  observation++
  response.value=''
}
let observer:IntersectionObserver,theme:MutationObserver
const sync=new FrameSync({
  appId:app_id, version, schema:artifact.state_schema, base, state,
  put:(url,payload)=>{
    if(props.disabled||destroyed.value||!active||!isCurrentAccount(session))return Promise.reject(new Error('实验已禁用或账号已切换'))
    return request.put<{revision:number}>(url,payload)
  },
  loadLatest:()=>request.get<Detail>(base+'/'+encodeURIComponent(app_id)+'/versions/'+version),
  isCurrentAccount:()=>active&&isCurrentAccount(session),
  onAck:revision=>{
    if(!active||destroyed.value||conflict.value||!isCurrentAccount(session))return
    if(!invalidSnapshot)error.value=''
    send('saveAck',{revision})
  },
  onError:(message,kind)=>{
    if(!active||destroyed.value||!isCurrentAccount(session))return
    invalidateAnswer()
    if(!conflict.value||kind==='conflict'||kind==='recovery')error.value=message
    if(kind==='conflict'||kind==='recovery')conflict.value=true
  },
  onRecovered:value=>{
    if(!active||destroyed.value)return
    invalidateAnswer()
    invalidSnapshot=false
    conflict.value=false
    error.value=''
    send('restore',JSON.parse(JSON.stringify(value.snapshot)))
  },
})
function send(type:string,payload:unknown={}){
  if(!active||destroyed.value||!isCurrentAccount(session))return
  frame.value?.contentWindow?.postMessage({channel,type,payload},'*')
}
function stop(reason:string){
  invalidateAnswer()
  destroyed.value=true
  conflict.value=false
  error.value=reason
  clearTimeout(restoreTimer)
  restoreTimer=undefined
  sync.cancelScheduled()
}
function flush():Promise<number>{
  if(invalidSnapshot||!active||!isCurrentAccount(session))return Promise.reject(new Error())
  if(props.disabled){
    if(sync.pending!==undefined||sync.saving||sync.inConflict)return Promise.reject(new Error('实验已禁用'))
    return Promise.resolve(sync.revision)
  }
  return sync.flush()
}
defineExpose({flush})

const suggestion=ref(''),question=ref(''),response=ref(''),asking=ref(false)
async function explain(){
  const text=question.value.trim()
  if(!text||asking.value||props.disabled||destroyed.value||!isCurrentAccount(session))return
  const start=observation
  asking.value=true
  response.value=''
  try{
    const saved=await flush()
    if(!active||props.disabled||destroyed.value||!isCurrentAccount(session))return
    if(start!==observation){
      response.value='操作状态已改变，请重新提问。'
      return
    }
    const result=await request.post<{answer:string;revision:number}>(
      base+'/'+encodeURIComponent(app_id)+'/versions/'+version+'/explain',
      {question:text,revision:saved},{timeout:120000})
    if(!active||props.disabled||destroyed.value||!isCurrentAccount(session))return
    response.value=start===observation&&result.revision===saved&&sync.revision===saved&&sync.pending===undefined&&!sync.saving&&!sync.inConflict
      ?result.answer:'操作状态已改变，请重新提问。'
  }catch{
    if(active&&!props.disabled&&!destroyed.value&&isCurrentAccount(session))response.value=start!==observation?'操作状态已改变，请重新提问。':'未能解释当前状态，请检查同步状态后重试。'
  }finally{asking.value=false}
}
function hasUnsaved(){
  return active&&!destroyed.value&&isCurrentAccount(session)&&
    (sync.pending!==undefined||sync.saving||sync.inConflict)
}
function guardUnsaved(event:BeforeUnloadEvent){
  if(!hasUnsaved())return
  // 浏览器不会等待异步写入，提示用户留在当前页，避免重复提交。
  event.preventDefault()
  event.returnValue=true
}
function save(){
  if(!active||destroyed.value||props.disabled||!isCurrentAccount(session))return
  void flush().catch(()=>{})
}
async function recover(){
  if(recovering.value||destroyed.value||!active||props.disabled||!isCurrentAccount(session))return
  if(!window.confirm('当前修改尚未保存，确认放弃本地修改并重新读取最新状态？'))return
  recovering.value=true
  try{await sync.reload()}catch{}
  finally{recovering.value=false}
}
function syncTheme(){
  const root=document.documentElement
  const theme=root.dataset.theme
  const dark=theme?theme==='dark':getComputedStyle(root).colorScheme==='dark'
  send('theme',dark?'dark':'light')
}
function syncMotion(){send('motion',motionQuery?.matches?'reduced':props.motion)}
function playback(){send(paused.value||document.hidden?'pause':'resume')}
function visibility(){playback();if(document.hidden)save()}
function receive(e:MessageEvent){
  if(destroyed.value||!isCurrentAccount(session)||!frame.value||e.source!==frame.value.contentWindow||e.origin!=='null')return
  const d=e.data
  if(!d||d.channel!==channel||!Number.isSafeInteger(d.seq)||d.seq<=received)return
  received=d.seq
  if(!allowMessage(performance.now()))return stop('消息过于频繁，已停止实验。')
  if(d.type==='ready'&&!ready){
    ready=true
    revealTimer=window.setTimeout(reveal,1000)
    send('init',{version})
    syncTheme()
    syncMotion()
    if(state){
      if(state.schema===artifact.state_schema&&validSnapshot(state.snapshot)){
        send('restore',JSON.parse(JSON.stringify(state.snapshot)))
        clearTimeout(restoreTimer)
        restoreTimer=window.setTimeout(()=>{
          restoreTimer=undefined
          if(active&&!destroyed.value)restored=true
        },0)
      }else return stop('历史状态格式不兼容，请创建新版本。')
    }
    playback()
  }else if(d.type==='error')stop('实验执行异常，请重新生成。')
  else if(ready&&d.type==='resize'&&Number.isFinite(d.payload))resizeFrame(d.payload)
  else if((!state||(ready&&restored))&&d.type==='stateChanged'){
    invalidateAnswer()
    const accepted=sync.enqueue(d.payload)
    invalidSnapshot=!accepted
    // 禁用期间保留待保存操作但不自动写入；重新启用后再保存。
    if(accepted&&props.disabled)sync.cancelScheduled()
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
watch(()=>props.motion,()=>{if(ready)syncMotion()})
watch(()=>props.disabled,disabled=>{
  if(!active||destroyed.value)return
  if(disabled){sync.cancelScheduled();return}
  if(isCurrentAccount(session)&&sync.pending!==undefined&&!sync.inConflict)save()
})
let unregisterFrame:(()=>void)|undefined
onMounted(()=>{
  unregisterFrame=registerFrame(app_id,version,{
    flush,hasUnsaved,
    revision:()=>sync.revision,
    settled:()=>!props.disabled&&active&&!destroyed.value&&isCurrentAccount(session)&&!invalidSnapshot&&
      sync.pending===undefined&&!sync.saving&&!sync.inConflict,
  })
  window.addEventListener('message',receive)
  window.addEventListener('blur',save)
  window.addEventListener('beforeunload',guardUnsaved)
  document.addEventListener('visibilitychange',visibility)
  motionQuery?.addEventListener?.('change',syncMotion)
  theme=new MutationObserver(syncTheme)
  theme.observe(document.documentElement,{attributes:true})
  observer=new IntersectionObserver(([entry])=>entry.isIntersecting?playback():send('pause'))
  observer.observe(frame.value!)
})
onBeforeUnmount(()=>{
  unregisterFrame?.()
  save()
  send('dispose')
  active=false
  cancelAnimationFrame(revealFrame)
  clearTimeout(revealTimer)
  clearTimeout(restoreTimer)
  restoreTimer=undefined
  sync.dispose()
  observer.disconnect()
  theme.disconnect()
  motionQuery?.removeEventListener?.('change',syncMotion)
  window.removeEventListener('message',receive)
  window.removeEventListener('blur',save)
  window.removeEventListener('beforeunload',guardUnsaved)
  document.removeEventListener('visibilitychange',visibility)
})
</script>
<template>
  <div>
    <button type="button" @click="paused=!paused;playback()">{{paused?'继续':'暂停'}}</button>
    <button type="button" @click="stop('实验已关闭')">停止运行</button>
    <div class="sync-status">
      <span role="alert">{{error}}</span>
      <button v-if="error && !conflict && !destroyed" type="button" @click="save">重试同步</button>
      <button v-if="conflict && !destroyed" type="button" :disabled="recovering" @click="recover">{{recovering?'正在读取最新状态…':'放弃本地修改并读取最新状态'}}</button>
    </div>
    <iframe v-if="!destroyed" ref="frame" sandbox="allow-scripts" referrerpolicy="no-referrer"
      :title="detail.title" :srcdoc="src" :inert="!interactive"
      :style="{height:height+'px',visibility:interactive?'visible':'hidden'}" @load="onLoad" />
    <section v-if="!destroyed" class="explanation">
      <div v-if="suggestion">
        实验建议提问「{{suggestion}}」
        <button type="button" :disabled="asking" @click="question=suggestion;suggestion=''">填入问题</button>
        <button type="button" @click="suggestion=''">忽略</button>
      </div>
      <input v-model="question" @input="response=''" :disabled="asking||disabled" maxlength="500" aria-label="当前实验问题" placeholder="为什么这一步会得到这个结果？" @keydown.enter.stop.prevent="!$event.isComposing&&explain()" />
      <button type="button" :disabled="asking||disabled||!question.trim()" @click="explain">{{asking?'正在解释…':'询问当前状态'}}</button>
      <p v-if="response" role="status">{{response}}</p>
    </section>
  </div>
</template>
<style scoped>.sync-status{display:flex;flex-wrap:wrap;gap:4px;align-items:center;max-width:100%;overflow-wrap:anywhere}.sync-status button{max-width:100%}.explanation{overflow-wrap:anywhere}.explanation p{white-space:pre-wrap}iframe{width:100%;display:block;border:0;border-radius:10px;margin-block:8px;background:white}</style>
