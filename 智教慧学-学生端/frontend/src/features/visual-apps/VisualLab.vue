<script setup lang="ts">
import {ref,onBeforeUnmount,watch} from 'vue'
import request from '@/utils/request'
import {accountStorageKey,accountSnapshot,isCurrentAccount} from '@/utils/accountSession'
import {base,preferences,preferenceOptions,type Preferences,type Detail,type Version,type Kind} from './api'
import AppFrame from './AppFrame.vue'

const props=defineProps<{kind:Kind; id:string; trigger?:{selection?:string;auto?:boolean;jobId?:string}; disabled?:boolean}>()
const labels={workspace:'互动实验',wrong:'对照纠错',diagnosis:'补救挑战',material:'资料实验'}
const defaults={workspace:'按原始问题设计互动实验',wrong:'对比我的答案与正确过程，用实验纠错，推测路径须标明',diagnosis:'针对主要薄弱点设计补救实验和可跳过的挑战',material:'提取资料结构，关联例题并制作可探索实验'}
const stages:Record<string,string>={accepted:'等待处理',planning:'设计教学目标',waiting_evidence:'核对依据',composing:'构建实验',validating:'验证交互',repairing:'修复实验',cancelling:'正在取消',cancelled:'已取消',failed:'生成未通过，原版本保留',skipped:'本次无需实验',needs_input:'请补充具体需求',degraded:'部分内容未通过，当前展示可用部分',ready:'已完成'}
const expanded=ref(false),busy=ref(false),job=ref(''),status=ref(''),error=ref('')
const instruction=ref(''),selection=ref(''),prefs=ref<Preferences>()
const versions=ref<Version[]>([]),results=ref<Detail[]>([]),selected=ref<Detail>()
const shortcuts=['换种视觉表达','增加可操作步骤','降低难度','补充细节','增加代码联动','换一个例子','核查并纠正错误']
const cursor=ref<number|null>(null)
const listOptions=ref<{version?:Version;favorite:boolean}>({favorite:false})
const split=ref(false),root=ref<HTMLElement>(),frames=new Map<string,InstanceType<typeof AppFrame>>()
const session=accountSnapshot()
function invalidate(){
  if(!isCurrentAccount(session)){
    active=false
    results.value=[]
    versions.value=[]
    selected.value=undefined
    expanded.value=false
    clearTimeout(timer)
  }
}
window.addEventListener('storage',invalidate)
const source={kind:props.kind,id:props.id}
const key=accountStorageKey('visual-job-'+props.kind+'-'+props.id)
const resumeKey=key && key+':open'
const queued:NonNullable<typeof props.trigger>[]=[]
function remember(){
  if(!resumeKey||!alive())return
  const openApps=results.value.filter(sameSource).map(({app_id,version})=>({app_id,version}))
  if(expanded.value&&openApps.length)sessionStorage.setItem(resumeKey,JSON.stringify(openApps))
  else sessionStorage.removeItem(resumeKey)
}
async function resume(raw:string){
  busy.value=expanded.value=true
  try{
    const apps:Pick<Version,'app_id'|'version'>[]=JSON.parse(raw)
    prefs.value=await preferences()
    for(const v of apps){
      if(!alive()||!expanded.value)return
      if(typeof v.app_id==='string'&&Number.isSafeInteger(v.version))await open(v,true)
    }
  }catch{issue()}
  finally{busy.value=false}
}
let active=true,timer:number
function alive(){return active&&isCurrentAccount(session)}
function endpoint(v:Pick<Version,'app_id'>){return base+'/'+encodeURIComponent(v.app_id)}
function issue(){if(alive())error.value='无法同步实验，请检查权限、网络或刷新最新版本。'}
function display(d:Detail){
  if(!alive())return
  if(d.artifact?.runtime_version!=='2'||!d.artifact.html)throw Error()
  results.value=[...results.value.filter(v=>v.app_id!==d.app_id),d]
  selected.value=d
  remember()
}
async function open(v:Pick<Version,'app_id'|'version'>,resuming=false){
  try{
    const detail=await request.get<Detail>(endpoint(v)+'/versions/'+v.version)
    if(!resuming||(expanded.value&&sameSource(detail)))display(detail)
  }
  catch{issue()}
}
function sameSource(d:Version){
  return !d.source||(d.source.kind===props.kind&&d.source.id===props.id)
}
async function history(v?:Version,favorite=false,offset=0){
  try{
    const url=v?endpoint(v)+'/versions':base
    const params=v?{cursor:offset}:favorite?{favorite,cursor:offset}:{kind:props.kind,source_id:props.id,cursor:offset}
    const data=await request.get(url,{params})
    listOptions.value={version:v,favorite}
    cursor.value=data.cursor
    if(alive())versions.value=offset?[...versions.value,...data.items]:data.items
  }catch{issue()}
}
async function toggle(){
  expanded.value=!expanded.value
  remember()
  if(!expanded.value)return
  await history()
  try{prefs.value=await preferences(); split.value=prefs.value.layout==='split'}catch{issue()}
}
async function favorite(v:Detail){
  try{
    await request.put(endpoint(v)+'/favorite',{version:v.version,favorite:!v.favorite})
    v.favorite=!v.favorite
  }catch{issue()}
}
async function review(d:Detail){
  if(!d.topic||!window.confirm('确认将「'+d.topic+'」加入复习？'))return
  try{
    const data=await request.post(endpoint(d)+'/actions',{action:'review',version:d.version,request_id:crypto.randomUUID(),confirmed:true})
    status.value=data.result.created.length?'已加入复习':'本次未新增复习项'
  }catch{issue()}
}
async function restore(v:Detail){
  try{
    display(await request.post<Detail>(endpoint(v)+'/restore',{target_version:v.version,expected_head:v.head_version,request_id:crypto.randomUUID()}))
  }catch{issue()}
}
function forgetJob(){
  if(key)sessionStorage.removeItem(key)
  job.value=''
  busy.value=false
}
async function poll(){
  if(!alive()||!job.value)return
  clearTimeout(timer)
  busy.value=true
  error.value=''
  try{
    const data=await request.get(base+'/jobs/'+encodeURIComponent(job.value))
    if(!alive())return
    status.value=data.code==='evidence_changed'
      ? '回答补充了演算依据，请重新生成实验。'
      : data.clarification||stages[data.status]||'处理中'
    for(const v of data.slots??[]){
      if(v.app_id&&v.version&&!results.value.some(x=>x.app_id===v.app_id&&x.version===v.version))await open(v)
    }
    if(['ready','cancelled','failed','needs_input','skipped','degraded'].includes(data.status)){
      forgetJob()
    }else timer=window.setTimeout(poll,1600)
  }catch(err){
    if(!alive())return
    if((err as {response?:{status:number}})?.response?.status===404){
      forgetJob()
      results.value=[]
      selected.value=undefined
      status.value='任务已失效，请重新生成。'
      return
    }
    busy.value=false
    issue()
  }
}
async function start(auto=false,edit?:Detail,force=false){
  if(!alive()||busy.value||props.disabled||job.value||(edit&&!sameSource(edit)))return
  expanded.value=true
  busy.value=true
  error.value=''
  try{
    if(!prefs.value){
      prefs.value=await preferences()
      split.value=prefs.value.layout==='split'
    }
    if(auto&&prefs.value.trigger==='explicit'){expanded.value=busy.value=false;return}
    const revision=edit?await frames.get(edit.app_id)?.flush():undefined
    if(!alive())return
    if(edit && revision===undefined){
      busy.value=false
      error.value='应用状态尚未加载，请打开原版本后再修改。'
      return
    }
    const data=await request.post(base+'/jobs',{
      source,request_id:auto?'auto:'+props.kind+':'+props.id:crypto.randomUUID(),
      mode:edit?'edit':auto?'auto':selection.value?'manual':'explicit',
      instruction:auto?'根据原始需求判断是否需要互动实验':instruction.value.trim()||defaults[props.kind],
      selection:selection.value||undefined,app_id:edit?.app_id,base_version:edit?.version,state_revision:revision,force_new:force,
    })
    if(!alive())return
    job.value=data.job_id
    if(key)sessionStorage.setItem(key,job.value)
    instruction.value=''
    await poll()
  }catch{busy.value=false;issue()}
}
async function cancel(){
  try{await request.post(base+'/jobs/'+encodeURIComponent(job.value)+'/cancel',{})}catch{issue()}
}
function capture(){
  const s=window.getSelection()
  const preview=root.value?.previousElementSibling
  selection.value=''
  if(!s?.rangeCount||!preview?.matches('.md-card')||!preview.contains(s.getRangeAt(0).commonAncestorContainer)){
    error.value='请仅在当前资料原文中选择文字。'
    return
  }
  selection.value=s.getRangeAt(0).toString().trim().slice(0,2000)
  error.value=selection.value?'':'请先选择原文。'
}
function full(){
  if(document.fullscreenElement)void document.exitFullscreen()
  else if(root.value?.requestFullscreen)void root.value.requestFullscreen()
  else split.value=!split.value
}
if(key&&sessionStorage.getItem(key)){
  expanded.value=busy.value=true
  job.value=sessionStorage.getItem(key)!
  void poll()
}
if(!busy.value&&resumeKey&&!props.disabled&&sessionStorage.getItem(resumeKey)){
  void resume(sessionStorage.getItem(resumeKey)!)
}
if(props.kind==='diagnosis'&&props.trigger?.auto&&!busy.value){
  void preferences().then(p=>{
    prefs.value=p
    if(props.trigger?.auto&&p.trigger!=='explicit')void start(true)
  }).catch(()=>{})
}
function trigger(t:typeof props.trigger){
  if(!t||!alive()||props.kind==='diagnosis'||props.disabled)return
  if(busy.value||job.value){
    if(t.jobId!==job.value&&!queued.some(q=>q.jobId&&q.jobId===t.jobId))queued.push(t)
    return
  }
  if(t.jobId){
    expanded.value=true
    job.value=t.jobId
    if(key)sessionStorage.setItem(key,t.jobId)
    void poll()
    return
  }
  selection.value=t.selection??''
  void start(!!t.auto)
}
watch(()=>props.trigger,trigger,{immediate:true})
watch([busy,job],()=>{
  if(!busy.value&&!job.value)trigger(queued.shift())
})
onBeforeUnmount(()=>{window.removeEventListener('storage',invalidate);active=false;clearTimeout(timer)})
</script>
<template>
<section ref="root" class="lab" :class="{split:split&&expanded}" @click.stop>
  <button type="button" @click="toggle">{{expanded?'收起':labels[kind]}}</button>
  <span role="status">{{status}}</span>
  <button v-if="job" type="button" @click="cancel">取消生成</button>
  <button v-if="job&&!busy" type="button" @click="poll">重连</button>
  <div v-show="expanded">
    <button type="button" @click="split=!split">{{split?'内嵌':'分栏'}}</button>
    <button type="button" @click="full">切换全屏</button>
    <button type="button" @click="history()">本条历史</button>
    <button type="button" @click="history(undefined,true)">全部收藏</button>
    <button v-if="kind==='material'" type="button" @mousedown.prevent="capture">引用所选原文</button>
    <button v-if="selection" type="button" @click="selection=''">{{selection.slice(0,32)}} ×</button>
    <p v-if="error" role="alert">{{error}}</p>
    <div v-if="versions.length">
      <button v-for="v in versions" :key="v.app_id+':'+v.version" type="button" @click="open(v)">{{v.favorite?'★ ':''}}{{v.title}} · v{{v.version}} {{v.instruction?.slice(0,46)}}</button>
      <button v-if="cursor" type="button" @click="history(listOptions.version,listOptions.favorite,cursor)">更多</button>
    </div>
    <article v-for="d in results" :key="d.app_id+':'+d.version">
      <small v-if="d.source">{{labels[d.source.kind]}} · {{sameSource(d)?'当前来源':'其他来源的收藏，仅在此查看'}}</small>
      <strong>{{d.title}} · v{{d.version}}</strong>
      <button type="button" @click="favorite(d)">{{d.favorite?'取消收藏':'收藏'}}</button>
      <button type="button" @click="history(d)">各版记录</button>
      <button v-if="sameSource(d)&&d.version!==d.head_version" type="button" @click="restore(d)">恢复为新版</button>
      <p>{{d.verification.data_policy==='illustrative'?'教学示例 · ':''}}有限验证，仅覆盖已测试的操作</p>
      <button v-if="sameSource(d) && d.topic && (kind==='wrong' || kind==='diagnosis')" type="button" @click="review(d)">加入复习 · {{d.topic}}</button>
      <details><summary>验证范围</summary>
        <p v-for="name in d.verification.tested" :key="name">{{name}}</p>
        <p v-for="check in d.verification.checks" :key="check.id">{{check.reason}}</p>
      </details>
      <AppFrame :ref="el=>el?frames.set(d.app_id,el as InstanceType<typeof AppFrame>):frames.delete(d.app_id)" :detail="d" :disabled="disabled" :motion="prefs?.motion" />
      <button v-if="sameSource(d)" type="button" @click="selected=d">{{selected?.app_id===d.app_id?'✓ 当前修改对象':'选中此实验'}}</button>
    </article>
    <input v-model="instruction" maxlength="1200" aria-label="实验要求" :placeholder="defaults[kind]" />
    <button type="button" :disabled="busy||disabled" @click="start()">新建实验</button>
    <template v-if="selected && sameSource(selected)">
      <details>
        <summary>快捷修改</summary>
        <button v-for="text in shortcuts" :key="text" type="button" @click="instruction=text">{{text}}</button>
      </details>
      <button type="button" :disabled="busy||disabled||!instruction.trim()" @click="start(false,selected,selected.version!==selected.head_version)">{{selected.version===selected.head_version?'结合当前状态修改':'基于旧版新建分支'}}</button>
      <button type="button" :disabled="busy||disabled" @click="start(false,selected,true)">新建分支并重绘</button>
    </template>
    <details @toggle="async e=>{if((e.target as HTMLDetailsElement).open&&!prefs)try{prefs=await preferences()}catch{issue()}}">
      <summary>实验偏好</summary>
      <template v-if="prefs">
        <select v-for="(options,k) in preferenceOptions" :key="k" v-model="prefs[k]" :aria-label="k">
          <option v-for="(label,value) in options" :key="value" :value="value">{{label}}</option>
        </select>
        <button type="button" @click="request.put(base+'/preferences',prefs).catch(issue)">保存偏好</button>
      </template>
    </details>
  </div>
</section>
</template>
<style scoped>
.lab{color:var(--text-primary,CanvasText);font:14px/1.6 system-ui;min-width:0;box-sizing:border-box;overflow-wrap:anywhere;max-width:100%;text-align:left;cursor:auto;white-space:normal}
.lab :is(button,select,input){box-sizing:border-box;background:var(--bg-card,Canvas);color:inherit;border:1px solid var(--bg-divider,#8886);border-radius:8px;padding:5px 10px;margin:3px;max-width:100%}
.lab button{cursor:pointer}.lab button:hover{border-color:currentColor}.lab button:disabled{opacity:.5}
input{width:95%}pre{overflow:auto;max-height:180px}
article{border-block-start:1px solid #8885;padding-block:10px;margin-top:8px}
.split,.lab:fullscreen{background:var(--bg-card,Canvas);padding:16px;overflow:auto}
.split{position:fixed;inset:0 0 0 auto;width:min(48vw,850px);z-index:2100;box-shadow:0 0 30px #0003}
.lab:fullscreen{width:100vw}
@media(max-width:750px){.split{width:100vw}}
</style>
