<script setup lang="ts">
import {ref,computed,watch,nextTick,onBeforeUnmount} from 'vue'
import request from '@/utils/request'
import {accountStorageKey,accountSnapshot,isCurrentAccount} from '@/utils/accountSession'
import {base,preferences,preferenceOptions,type Preferences,type Detail,type Version,type Kind} from './api'
import AppFrame from './AppFrame.vue'
import JobProgress from './JobProgress.vue'
import VersionCenter from './VersionCenter.vue'
import {
  layoutClasses,shouldHandleLayoutEscape,escapeReturnMode,sharedLayoutCoordinator,LAYOUT_MESSAGES,
  type LabLayoutMode,type FullscreenKind,type LayoutReleaseKind,
} from './labLayout'
import {
  regressionMessage,VersionCenterStore,listRequest,detailRequest,favoriteRequest,restoreRequest,parseListPage,
  detailErrorText,errorStatus,isInvalidStatus,applyFavoriteFlags,favoriteVersionIn,
  mergeDetailSummary,mergeRestored,sameSource as sameSourceItem,versionTags,
  type ListQuery,type ListSnapshot,type VersionSummary,type RestoreIntent,
} from './versionCenter'

const props=defineProps<{kind:Kind; id:string; trigger?:{selection?:string;auto?:boolean;jobId?:string}; disabled?:boolean}>()
const labels={workspace:'互动实验',wrong:'对照纠错',diagnosis:'补救挑战',material:'资料实验'}
const defaults={workspace:'按原始问题设计互动实验',wrong:'对比我的答案与正确过程，用实验纠错，推测路径须标明',diagnosis:'针对主要薄弱点设计补救实验和可跳过的挑战',material:'提取资料结构，关联例题并制作可探索实验'}
const stages:Record<string,string>={accepted:'等待处理',planning:'设计教学目标',waiting_evidence:'核对依据',composing:'构建实验',validating:'验证交互',repairing:'修复实验',cancelling:'正在取消',cancelled:'已取消',failed:'生成未通过，原版本保留',skipped:'本次无需实验',needs_input:'请补充具体需求',degraded:'部分内容未通过，当前展示可用部分',ready:'已完成'}
const expanded=ref(false),busy=ref(false),job=ref(''),status=ref(''),error=ref('')
const sequence=ref(0)
watch(job,()=>{sequence.value=0;if(job.value)status.value='正在同步任务状态'},{flush:'sync'})
const instruction=ref(''),selection=ref(''),prefs=ref<Preferences>()
const results=ref<Detail[]>([]),selected=ref<Detail>()
const shortcuts=['换种视觉表达','增加可操作步骤','降低难度','补充细节','增加代码联动','换一个例子','核查并纠正错误']
const root=ref<HTMLElement>(),frames=new Map<string,InstanceType<typeof AppFrame>>()
const layoutMode=ref<LabLayoutMode>('inline'),fullscreenKind=ref<FullscreenKind|null>(null),layoutNotice=ref(''),layoutPending=ref(false)
const layout=sharedLayoutCoordinator()
let layoutToken:symbol|null=null
if(layout)layoutToken=layout.register({
  root:()=>root.value??null,
  onRelease:kind=>handleExternalRelease(kind),
  onFullscreenExit:reason=>handleFullscreenExit(reason),
})
type ViewSnapshot={scrollX:number;scrollY:number;rootTop:number;rootLeft:number;active:HTMLElement|null}
let savedInline:ViewSnapshot|null=null,savedOverlay:ViewSnapshot|null=null,previousMode:Exclude<LabLayoutMode,'fullscreen'>='inline'
const layoutClass=computed(()=>layoutClasses(layoutMode.value,expanded.value,fullscreenKind.value))
const favoriteBusy=ref<string[]>([])
const restoreIntent=ref<RestoreIntent|null>(null),restoring=ref('')
const detailRetry=ref<{v:{app_id:string;version:number};resuming:boolean}|null>(null)
const session=accountSnapshot()
let active=true,timer:number,detailSeq=0,layoutEpoch=0,viewSeq=0

const jobKey=computed(()=>accountStorageKey('visual-job-'+props.kind+'-'+props.id))
const resumeKey=computed(()=>jobKey.value?jobKey.value+':open':null)
const viewing=computed<Record<string,number>>(()=>{
  const map:Record<string,number>={}
  for(const d of results.value)map[d.app_id]=d.version
  return map
})

function source(){return {kind:props.kind,id:props.id}}
function sameSource(d:Pick<VersionSummary,'source'>){return sameSourceItem(d,{kind:props.kind,id:props.id})}
function isolateAccount(){
  if(!active)return
  active=false
  resetLayoutState(true)
  clearLocalState()
}
function alive(){
  if(active&&!isCurrentAccount(session))isolateAccount()
  return active&&isCurrentAccount(session)
}
function issue(message?:string){if(alive())error.value=message||'无法同步实验，请检查权限、网络或刷新最新版本。'}
function disabledWrite(){
  if(!props.disabled)return false
  error.value='当前实验已禁用，暂时不能写入或修改。'
  return true
}
function captureView():ViewSnapshot{
  const el=root.value
  return {
    scrollX:window.scrollX,scrollY:window.scrollY,
    rootTop:el?.scrollTop??0,rootLeft:el?.scrollLeft??0,
    active:document.activeElement instanceof HTMLElement?document.activeElement:null,
  }
}
function restoreFocus(view:ViewSnapshot|null,enabled:boolean){
  if(!enabled)return
  const el=root.value
  const current=document.activeElement instanceof HTMLElement?document.activeElement:null
  if(current&&current!==document.body&&current!==document.documentElement&&current!==el&&current.isConnected)return
  const target=view?.active
  if(target&&target!==el&&target.isConnected&&target!==document.body&&target!==document.documentElement){
    target.focus({preventScroll:true})
    return
  }
  if(!current||current===document.body||current===document.documentElement||current===el){
    const toggle=Array.from(el?.children??[]).find(child=>child.tagName==='BUTTON') as HTMLElement|undefined
    toggle?.focus({preventScroll:true})
  }
}
function applyView(mode:LabLayoutMode,view:ViewSnapshot|null,options:{windowScroll?:boolean;rootScroll?:boolean;focus?:boolean}={}){
  if(!view)return
  const seq=++viewSeq
  void nextTick(()=>{
    if(!active||seq!==viewSeq||!root.value)return
    if(options.windowScroll!==false)window.scrollTo(view.scrollX,view.scrollY)
    if(options.rootScroll&&(mode==='split'||(mode==='fullscreen'&&fullscreenKind.value==='fallback'))){
      root.value.scrollTop=view.rootTop
      root.value.scrollLeft=view.rootLeft
    }
    restoreFocus(view,options.focus!==false)
  })
}
function enterSplit(){
  if(!alive()||layoutMode.value==='split')return
  if(layoutMode.value==='inline'){
    savedInline=captureView()
    savedOverlay=null
    previousMode='inline'
  }
  if(layout&&layoutToken)layout.claimSplit(layoutToken)
  layoutMode.value='split'
  fullscreenKind.value=null
  layoutNotice.value=''
  if(savedInline)applyView('split',savedInline,{windowScroll:true,rootScroll:false,focus:true})
}
function returnInline(notice=''){
  if(!alive()||layoutMode.value!=='split')return
  if(layout&&layoutToken)layout.releaseSplit(layoutToken)
  const snap=savedInline
  layoutMode.value='inline'
  fullscreenKind.value=null
  layoutNotice.value=notice
  savedInline=null
  savedOverlay=null
  previousMode='inline'
  if(snap)applyView('inline',snap,{windowScroll:true,rootScroll:false,focus:true})
}
function finishLeaveFullscreen(notice=''){
  if(layoutMode.value!=='fullscreen')return
  const target=previousMode
  fullscreenKind.value=null
  layoutNotice.value=notice
  if(target==='split'&&layout&&layoutToken&&layout.claimSplit(layoutToken)){
    layoutMode.value='split'
    const snap=savedOverlay??savedInline
    savedOverlay=null
    if(snap)applyView('split',snap,{windowScroll:true,rootScroll:true,focus:true})
    return
  }
  if(layout&&layoutToken)layout.releaseSplit(layoutToken)
  layoutMode.value='inline'
  const snap=savedInline
  savedInline=null
  savedOverlay=null
  previousMode='inline'
  if(snap)applyView('inline',snap,{windowScroll:true,rootScroll:false,focus:true})
}
function handleFullscreenExit(reason:'browser'|'replaced'){
  if(layoutMode.value!=='fullscreen')return
  finishLeaveFullscreen(reason==='replaced'?LAYOUT_MESSAGES.displaced:'')
}
function handleExternalRelease(kind:LayoutReleaseKind){
  if(kind==='split'){
    if(layoutMode.value!=='split')return
  }else if(layoutMode.value!=='fullscreen'||fullscreenKind.value!=='fallback'){
    return
  }
  layoutMode.value='inline'
  fullscreenKind.value=null
  layoutNotice.value=''
  savedInline=null
  savedOverlay=null
  previousMode='inline'
  viewSeq+=1
}
async function enterFullscreen(){
  if(!alive()||layoutPending.value||layoutMode.value==='fullscreen')return
  if(!layout||!layoutToken)return
  const from=layoutMode.value
  if(from==='inline'){
    savedInline=captureView()
    savedOverlay=null
  }else{
    savedOverlay=captureView()
  }
  previousMode=from==='split'?'split':'inline'
  layoutPending.value=true
  const epoch=layoutEpoch
  try{
    const result=await layout.requestFullscreen(layoutToken)
    if(!alive())return
    if(epoch!==layoutEpoch){
      if(result.status==='native')void layout.exitFullscreen(layoutToken)
      else if(result.status==='fallback')layout.releaseFallback(layoutToken)
      return
    }
    if(result.status==='cancelled')return
    if(result.status==='blocked'){
      layoutNotice.value=result.notice
      return
    }
    fullscreenKind.value=result.status==='native'?'native':'fallback'
    layoutMode.value='fullscreen'
    layoutNotice.value=result.status==='fallback'?result.notice:''
    const snap=savedOverlay??savedInline
    applyView('fullscreen',snap,{windowScroll:true,rootScroll:false,focus:true})
  }finally{
    layoutPending.value=false
  }
}
async function leaveFullscreenByUser(){
  if(layoutMode.value!=='fullscreen'||layoutPending.value)return
  layoutPending.value=true
  try{
    if(!layout||!layoutToken){
      finishLeaveFullscreen('')
      return
    }
    const result=await layout.exitFullscreen(layoutToken)
    if(result.status==='failed'){
      layoutNotice.value=result.notice
      return
    }
    if(layoutMode.value==='fullscreen')finishLeaveFullscreen('')
  }finally{
    layoutPending.value=false
  }
}
function toggleSplit(){
  if(!alive()||layoutPending.value)return
  if(layoutMode.value==='split'){
    returnInline()
    return
  }
  if(layoutMode.value==='fullscreen'){
    previousMode='split'
    void leaveFullscreenByUser()
    return
  }
  enterSplit()
}
function collapseLayout(){
  if(layoutMode.value==='inline')return
  if(layout&&layoutToken){
    if(layoutMode.value==='fullscreen'&&fullscreenKind.value==='native')void layout.reset(layoutToken)
    else if(layoutMode.value==='split')layout.releaseSplit(layoutToken)
    else if(fullscreenKind.value==='fallback')layout.releaseFallback(layoutToken)
  }
  const snap=savedInline
  layoutMode.value='inline'
  fullscreenKind.value=null
  layoutNotice.value=''
  layoutPending.value=false
  savedInline=null
  savedOverlay=null
  previousMode='inline'
  layoutEpoch+=1
  viewSeq+=1
  if(snap)applyView('inline',snap,{windowScroll:true,rootScroll:false,focus:false})
}
function resetLayoutState(unregister:boolean){
  if(layout&&layoutToken){
    if(unregister)layout.unregister(layoutToken)
    else void layout.reset(layoutToken)
  }
  layoutMode.value='inline'
  fullscreenKind.value=null
  layoutNotice.value=''
  layoutPending.value=false
  savedInline=null
  savedOverlay=null
  previousMode='inline'
  layoutEpoch+=1
  viewSeq+=1
}
function applyPreferredLayout(){
  if(!alive())return
  const wantSplit=prefs.value?.layout==='split'
  if(wantSplit&&layoutMode.value==='inline')enterSplit()
  else if(!wantSplit&&layoutMode.value==='split')returnInline()
}
function onLayoutKeydown(e:KeyboardEvent){
  const mode=layoutMode.value
  const owned=layout&&layoutToken
    ?(mode==='split'?layout.ownsSplit(layoutToken):mode==='fullscreen'&&fullscreenKind.value==='fallback'?layout.ownsFallback(layoutToken):false)
    :false
  const el=root.value
  const focused=document.activeElement instanceof HTMLElement?document.activeElement:null
  const focusOwned=!focused||focused===document.body||focused===document.documentElement||focused===el||!!el?.contains(focused)
  const foreignNative=!!document.fullscreenElement&&document.fullscreenElement!==el
  if(!shouldHandleLayoutEscape({
    key:e.key,isComposing:e.isComposing,defaultPrevented:e.defaultPrevented,
    expanded:expanded.value,mode,fullscreen:fullscreenKind.value,owned:owned&&!foreignNative,focusOwned,
  }))return
  e.preventDefault()
  e.stopPropagation()
  if(mode==='split'){
    returnInline()
    return
  }
  previousMode=escapeReturnMode(mode,previousMode)
  void leaveFullscreenByUser()
}
function savePreferences(){
  if(!alive()||disabledWrite())return
  request.put(base+'/preferences',prefs.value).catch(()=>issue())
}

const list=ref<ListSnapshot>({query:null,items:[],cursor:null,loaded:false,loading:false,loadingMore:false,error:'',errorKind:''})
const lists=new VersionCenterStore({
  fetchPage:(query,cursor)=>{
    const {url,params}=listRequest(base,query,cursor)
    return request.get(url,{params})
  },
  isAlive:()=>alive(),
  onChange:snapshot=>{list.value=snapshot},
})
const canRetryRestore=computed(()=>!!restoreIntent.value&&!restoring.value)

function clearLocalState(){
  results.value=[]
  selected.value=undefined
  expanded.value=false
  clearTimeout(timer)
  lists.invalidate()
  restoreIntent.value=null
  restoring.value=''
  detailRetry.value=null
  favoriteBusy.value=[]
  error.value=''
  status.value=''
  job.value=''
  busy.value=false
  selection.value=''
  detailSeq+=1
  frames.clear()
}
function invalidate(){if(!isCurrentAccount(session))isolateAccount()}
window.addEventListener('storage',invalidate)
window.addEventListener('focus',invalidate)
document.addEventListener('visibilitychange',invalidate)
window.addEventListener('keydown',onLayoutKeydown)

function frameKey(appId:string,version:number){return appId+'\u0000'+version}
function frameFor(appId:string,version:number){return frames.get(frameKey(appId,version))}
function setFrame(d:Detail,el:unknown){
  const key=frameKey(d.app_id,d.version)
  if(el)frames.set(key,el as InstanceType<typeof AppFrame>)
  else frames.delete(key)
}

function remember(){
  const rk=resumeKey.value
  if(!rk||!alive())return
  const openApps=results.value.filter(sameSource).map(({app_id,version})=>({app_id,version}))
  if(expanded.value&&openApps.length)sessionStorage.setItem(rk,JSON.stringify(openApps))
  else sessionStorage.removeItem(rk)
}
async function resume(raw:string){
  busy.value=expanded.value=true
  try{
    const apps:unknown=JSON.parse(raw)
    if(!Array.isArray(apps))throw Error()
    prefs.value=await preferences()
    for(const entry of apps){
      if(!alive()||!expanded.value)return
      const v=entry as {app_id?:unknown;version?:unknown}
      if(typeof v.app_id==='string'&&Number.isSafeInteger(v.version))await open({app_id:v.app_id,version:v.version as number},true)
    }
  }catch{issue()}
  finally{busy.value=false}
}

function validDetail(d:Detail,expected:{app_id:string;version:number}){
  return !!d&&d.app_id===expected.app_id&&d.version===expected.version
    &&d.artifact?.runtime_version==='2'&&typeof d.artifact.html==='string'&&d.artifact.html.length>0
}
function syncListFromDetail(d:Detail){
  lists.updateItems(items=>mergeDetailSummary(items,d))
}
function display(d:Detail){
  if(!alive())return
  if(d.artifact?.runtime_version!=='2'||!d.artifact.html)throw Error()
  const keep=selected.value&&sameSource(selected.value)?selected.value.app_id:null
  results.value=[...results.value.filter(v=>v.app_id!==d.app_id),d]
  if(sameSource(d))selected.value=d
  else if(keep)selected.value=results.value.find(v=>v.app_id===keep)??undefined
  else selected.value=undefined
  remember()
  syncListFromDetail(d)
}

function purgeApp(appId:string){
  detailSeq+=1
  results.value=results.value.filter(d=>d.app_id!==appId)
  if(selected.value?.app_id===appId)selected.value=undefined
  lists.updateItems(items=>items.filter(item=>item.app_id!==appId))
  if(restoreIntent.value?.appId===appId)restoreIntent.value=null
  if(detailRetry.value?.v.app_id===appId)detailRetry.value=null
  for(const key of [...frames.keys()])if(key.startsWith(appId+'\u0000'))frames.delete(key)
  remember()
}
function clearInvalidResults(){
  resetLayoutState(false)
  results.value=[]
  selected.value=undefined
  restoreIntent.value=null
  detailRetry.value=null
  frames.clear()
  remember()
}
watch(()=>list.value.errorKind,kind=>{
  if(kind!=='forbidden'&&kind!=='not_found')return
  if(list.value.query?.mode==='versions')purgeApp(list.value.query.appId)
  else clearInvalidResults()
})

async function open(v:Pick<Version,'app_id'|'version'>,resuming=false){
  if(!alive()||restoring.value)return false
  const seq=++detailSeq
  const existing=results.value.find(d=>d.app_id===v.app_id)
  if(existing&&existing.version===v.version){
    if(!resuming&&sameSource(existing))selected.value=existing
    detailRetry.value=null
    return true
  }
  if(existing){
    const frame=frameFor(existing.app_id,existing.version)
    if(frame){
      try{await frame.flush()}
      catch{
        if(!alive())return false
        error.value='当前实验有未保存的修改或状态冲突，已保留当前画面。请先处理同步后再切换版本。'
        return false
      }
      if(!alive())return false
    }
  }
  error.value=''
  try{
    const detail=await request.get<Detail>(detailRequest(base,v.app_id,v.version))
    if(seq!==detailSeq||!alive())return false
    if(!validDetail(detail,v))throw Error()
    if(!resuming||(expanded.value&&sameSource(detail))){
      display(detail)
      detailRetry.value=null
    }
    return true
  }catch(err){
    if(seq!==detailSeq||!alive())return false
    const code=errorStatus(err)
    if(isInvalidStatus(code)){
      purgeApp(v.app_id)
      detailRetry.value=null
      error.value=detailErrorText(code)
    }else{
      detailRetry.value={v:{app_id:v.app_id,version:v.version},resuming}
      error.value=detailErrorText(undefined)
    }
    return false
  }
}
function retryOpen(){
  const retry=detailRetry.value
  if(!retry)return
  detailRetry.value=null
  void open(retry.v,retry.resuming)
}

async function history(v?:Pick<Version,'app_id'|'title'>,favorite=false){
  if(!alive())return
  const query:ListQuery=v?{mode:'versions',appId:v.app_id,title:v.title}:favorite?{mode:'favorites'}:{mode:'source',kind:props.kind,id:props.id}
  await lists.setQuery(query)
}
function more(){void lists.loadMore()}
function retryList(){void lists.retry()}

async function toggle(){
  if(!alive())return
  expanded.value=!expanded.value
  remember()
  if(!expanded.value){collapseLayout();return}
  await history()
  try{prefs.value=await preferences();applyPreferredLayout()}catch{issue()}
}

function currentFavoriteVersion(appId:string){
  const shown=results.value.find(d=>d.app_id===appId&&d.favorite)
  return shown?shown.version:favoriteVersionIn(list.value.items,appId)
}
function applyFavorite(appId:string,favoriteVersion:number|null){
  for(const d of results.value){
    if(d.app_id===appId)d.favorite=favoriteVersion!==null&&d.version===favoriteVersion
  }
  if(selected.value?.app_id===appId){
    selected.value.favorite=favoriteVersion!==null&&selected.value.version===favoriteVersion
  }
  lists.updateItems(items=>applyFavoriteFlags(items,appId,favoriteVersion))
}
function markFavoriteBusy(appId:string,on:boolean){
  favoriteBusy.value=on?[...new Set([...favoriteBusy.value,appId])]:favoriteBusy.value.filter(id=>id!==appId)
}
async function favorite(target:Pick<Version,'app_id'|'version'|'favorite'>){
  const appId=target.app_id,version=target.version
  if(!alive()||disabledWrite()||favoriteBusy.value.includes(appId)||restoring.value===appId)return
  const next=!target.favorite
  const previous=currentFavoriteVersion(appId)
  error.value=''
  markFavoriteBusy(appId,true)
  applyFavorite(appId,next?version:null)
  try{
    const {url,body}=favoriteRequest(base,appId,version,next)
    const data=await request.put<{version:number;favorite:boolean}>(url,body)
    if(!alive())return
    if(!data||data.version!==version||data.favorite!==next)throw Error()
    applyFavorite(appId,data.favorite?version:null)
    if(list.value.query?.mode==='favorites'&&alive())await lists.reload()
  }catch(err){
    if(!alive())return
    const code=errorStatus(err)
    if(isInvalidStatus(code)){
      purgeApp(appId)
      error.value=code===403?'收藏失败：无权访问该实验，相关结果已清理。':'收藏失败：实验或来源已失效，相关结果已清理。'
    }else{
      applyFavorite(appId,previous)
      error.value='收藏操作未保存，已恢复原状态，请重试。'
    }
  }finally{markFavoriteBusy(appId,false)}
}

async function review(d:Detail){
  if(!alive()||disabledWrite())return
  if(!d.topic||!window.confirm('确认将「'+d.topic+'」加入复习？'))return
  try{
    const data=await request.post<{result:{created:string[]}}>(base+'/'+encodeURIComponent(d.app_id)+'/actions',{action:'review',version:d.version,request_id:crypto.randomUUID(),confirmed:true})
    if(!alive())return
    status.value=data.result.created.length?'已加入复习':'本次未新增复习项'
  }catch(err){
    if(!alive())return
    const code=errorStatus(err)
    if(isInvalidStatus(code)){purgeApp(d.app_id);error.value=detailErrorText(code)}
    else issue()
  }
}

function applyRestoredSummary(restored:Detail){
  lists.updateItems(items=>mergeRestored(items,list.value.query?.mode??'source',restored))
}
function syncRestoredMeta(restored:Detail){
  const head=restored.head_version??restored.version
  for(const d of results.value)if(d.app_id===restored.app_id)d.head_version=head
  if(selected.value?.app_id===restored.app_id)selected.value.head_version=head
  applyRestoredSummary(restored)
}
async function refreshAfterConflict(appId:string){
  try{
    const data=await request.get(base+'/'+encodeURIComponent(appId)+'/versions',{params:{cursor:0}})
    if(!alive())return
    const page=parseListPage(data)
    const head=page.items.reduce((max,item)=>Math.max(max,item.head_version??item.version,item.version),0)
    if(head>0){
      for(const d of results.value)if(d.app_id===appId)d.head_version=head
      if(selected.value?.app_id===appId)selected.value.head_version=head
      lists.updateItems(items=>items.map(item=>item.app_id===appId?{...item,head_version:head}:item))
    }
    if(list.value.query&&alive())await lists.reload()
  }catch(err){
    if(!alive())return
    if(isInvalidStatus(errorStatus(err)))purgeApp(appId)
  }
}
async function requestRestore(target:{app_id:string;version:number;title:string;head_version?:number;source?:{kind:Kind;id:string}}){
  if(!alive()||restoring.value||disabledWrite())return
  const open=results.value.find(d=>d.app_id===target.app_id)
  const sourceLike=open&&open.source?open:target
  if(!sameSource(sourceLike)){error.value='该实验来自其他来源，不能在这里恢复。';return}
  const headVersion=open?.head_version??target.head_version
  if(!Number.isSafeInteger(headVersion)){error.value='无法确认当前最新版本，请刷新版本记录后再恢复。';return}
  const expectedHead=headVersion as number
  if(open){
    const frame=frameFor(open.app_id,open.version)
    if(frame){
      restoring.value=open.app_id
      try{await frame.flush()}
      catch{
        restoring.value=''
        if(!alive())return
        error.value='当前实验有未保存的修改或状态冲突，已保留当前画面。请先处理同步后再恢复。'
        return
      }
      restoring.value=''
      if(!alive())return
    }
  }
  if(!window.confirm(`确认将「${target.title}」v${target.version}恢复为新版 v${expectedHead+1}？历史版本将保留，原版本不会被删除。`))return
  restoreIntent.value={appId:target.app_id,targetVersion:target.version,expectedHead,requestId:crypto.randomUUID()}
  void doRestore()
}
async function doRestore(){
  const intent=restoreIntent.value
  if(!intent||restoring.value||!alive()||disabledWrite())return
  const openDetail=results.value.find(d=>d.app_id===intent.appId)
  if(openDetail&&!sameSource(openDetail)){restoreIntent.value=null;error.value='该实验来自其他来源，不能在这里恢复。';return}
  const frame=openDetail?frameFor(openDetail.app_id,openDetail.version):undefined
  let revisionBefore:number|undefined
  restoring.value=intent.appId
  if(frame){
    try{revisionBefore=await frame.flush()}
    catch{
      restoring.value=''
      if(!alive())return
      error.value='当前实验有未保存的修改或状态冲突，已保留当前画面。请先处理同步后再恢复。'
      return
    }
    if(!alive()){restoring.value='';return}
  }
  try{
    const {url,body}=restoreRequest(base,intent)
    const restored=await request.post<Detail>(url,body)
    if(!alive())return
    if(!restored||restored.app_id!==intent.appId||!Number.isSafeInteger(restored.version)
      ||restored.artifact?.runtime_version!=='2'||!restored.artifact.html)throw Error()
    let replace=true
    if(frame&&openDetail&&results.value.some(d=>d.app_id===openDetail.app_id&&d.version===openDetail.version)){
      try{
        const after=await frame.flush()
        if(!alive())return
        if(after!==revisionBefore)replace=false
      }catch{
        if(!alive())return
        replace=false
      }
    }
    restoreIntent.value=null
    if(replace){
      display(restored)
      applyRestoredSummary(restored)
      status.value=`已将 v${intent.targetVersion} 恢复为新版 v${restored.version}，历史版本已保留。`
      error.value=''
    }else{
      syncRestoredMeta(restored)
      status.value=`新版 v${restored.version} 已创建，历史版本已保留。`
      error.value=`恢复期间实验又有本地操作，已保留当前画面。请先处理当前实验状态，再打开新版 v${restored.version}。`
    }
  }catch(err){
    if(!alive())return
    const code=errorStatus(err)
    if(code===409){
      restoreIntent.value=null
      await refreshAfterConflict(intent.appId)
      if(!alive())return
      error.value='版本已有更新，已刷新最新版本信息，请重新确认恢复。'
      status.value=''
    }else if(isInvalidStatus(code)){
      restoreIntent.value=null
      purgeApp(intent.appId)
      error.value=code===403?'恢复失败：无权访问该实验或来源已失效，相关结果已清理。':'恢复失败：实验或来源已失效，相关结果已清理。'
    }else{
      error.value='恢复结果未确认，请重试恢复（同一请求不会重复创建版本）。'
    }
  }finally{restoring.value=''}
}

async function start(auto=false,edit?:Detail,force=false){
  if(!alive()||busy.value||props.disabled||job.value||(edit&&!sameSource(edit))||restoring.value)return
  expanded.value=true
  busy.value=true
  error.value=''
  try{
    if(!prefs.value){
      prefs.value=await preferences()
      applyPreferredLayout()
    }
    if(auto&&prefs.value.trigger==='explicit'){expanded.value=busy.value=false;return}
    let revision:number|undefined
    if(edit){
      const frame=frameFor(edit.app_id,edit.version)
      if(!frame){
        busy.value=false
        error.value='应用状态尚未加载，请打开原版本后再修改。'
        return
      }
      try{revision=await frame.flush()}
      catch{
        busy.value=false
        if(alive())error.value='当前实验有未保存的修改或状态冲突，尚未提交修改。请先处理同步后再试。'
        return
      }
      if(!alive())return
      if(revision===undefined){
        busy.value=false
        error.value='应用状态尚未加载，请打开原版本后再修改。'
        return
      }
    }
    if(!alive())return
    const data=await request.post<{job_id:string}>(base+'/jobs',{
      source:source(),request_id:auto?'auto:'+props.kind+':'+props.id:crypto.randomUUID(),
      mode:edit?'edit':auto?'auto':selection.value?'manual':'explicit',
      instruction:auto?'根据原始需求判断是否需要互动实验':instruction.value.trim()||defaults[props.kind],
      selection:selection.value||undefined,app_id:edit?.app_id,base_version:edit?.version,state_revision:revision,force_new:force,
    })
    if(!alive())return
    job.value=data.job_id
    const key=jobKey.value
    if(key)sessionStorage.setItem(key,job.value)
    instruction.value=''
    await poll()
  }catch{busy.value=false;issue()}
}

function forgetJob(){
  const key=jobKey.value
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
    const current=job.value
    const data=await request.get<{status:string;sequence?:number;code?:string;clarification?:string;slots?:{app_id?:string;version?:number}[]}>(base+'/jobs/'+encodeURIComponent(job.value))
    if(!alive()||job.value!==current)return
    sequence.value=data.sequence??0
    status.value=data.code==='evidence_changed'
      ?'回答补充了演算依据，请重新生成实验。'
      :regressionMessage(data.status,data.code)||data.clarification||stages[data.status]||'处理中'
    for(const v of data.slots??[]){
      if(v.app_id&&v.version&&!results.value.some(x=>x.app_id===v.app_id&&x.version===v.version))await open({app_id:v.app_id,version:v.version})
    }
    if(['ready','cancelled','failed','needs_input','skipped','degraded'].includes(data.status)){
      forgetJob()
    }else timer=window.setTimeout(poll,1600)
  }catch(err){
    if(!alive())return
    if(errorStatus(err)===404){
      forgetJob()
      clearInvalidResults()
      status.value='任务已失效，请重新生成。'
      return
    }
    busy.value=false
    issue()
  }
}
async function cancel(){
  if(!alive()||disabledWrite())return
  try{await request.post(base+'/jobs/'+encodeURIComponent(job.value)+'/cancel',{})}catch{issue()}
}
async function full(){
  if(!alive()||layoutPending.value)return
  if(layoutMode.value==='fullscreen'){
    await leaveFullscreenByUser()
    return
  }
  await enterFullscreen()
}
function capture(){
  if(!alive())return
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

let previousSource=[props.kind,props.id]
watch(()=>[props.kind,props.id],now=>{
  if(now[0]===previousSource[0]&&now[1]===previousSource[1])return
  previousSource=[now[0],now[1]]
  resetLayoutState(false)
  results.value=[]
  selected.value=undefined
  expanded.value=false
  clearTimeout(timer)
  lists.invalidate()
  restoreIntent.value=null
  restoring.value=''
  detailRetry.value=null
  favoriteBusy.value=[]
  error.value=''
  status.value=''
  job.value=''
  busy.value=false
  instruction.value=''
  selection.value=''
  detailSeq+=1
  frames.clear()
})

const queued:NonNullable<typeof props.trigger>[]=[]
function trigger(t:typeof props.trigger){
  if(!t||!alive()||props.kind==='diagnosis'||props.disabled)return
  if(busy.value||job.value){
    if(t.jobId!==job.value&&!queued.some(q=>q.jobId&&q.jobId===t.jobId))queued.push(t)
    return
  }
  if(t.jobId){
    expanded.value=true
    job.value=t.jobId
    const key=jobKey.value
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
const initialKey=jobKey.value,initialResume=resumeKey.value
if(initialKey&&sessionStorage.getItem(initialKey)){
  expanded.value=busy.value=true
  job.value=sessionStorage.getItem(initialKey)!
  void poll()
}
if(!busy.value&&initialResume&&!props.disabled&&sessionStorage.getItem(initialResume)){
  void resume(sessionStorage.getItem(initialResume)!)
}
if(props.kind==='diagnosis'&&props.trigger?.auto&&!busy.value){
  void preferences().then(p=>{
    prefs.value=p
    if(props.trigger?.auto&&p.trigger!=='explicit')void start(true)
  }).catch(()=>{})
}
onBeforeUnmount(()=>{
  window.removeEventListener('storage',invalidate)
  window.removeEventListener('focus',invalidate)
  document.removeEventListener('visibilitychange',invalidate)
  window.removeEventListener('keydown',onLayoutKeydown)
  resetLayoutState(true)
  active=false
  clearTimeout(timer)
  lists.invalidate()
  restoreIntent.value=null
})
</script>
<template>
<section ref="root" class="lab" :class="layoutClass" :data-layout="expanded?layoutMode:'inline'" :data-fullscreen-kind="expanded&&layoutMode==='fullscreen'?(fullscreenKind??undefined):undefined" @click.stop>
  <button type="button" @click="toggle">{{expanded?'收起':labels[kind]}}</button>
  <span v-if="!job" role="status">{{status}}</span>
  <JobProgress v-else :key="job" :job="job" :sequence="sequence" :status="status"
    :connected="busy" :stages="stages" />
  <button v-if="job" type="button" :disabled="disabled" @click="cancel">取消生成</button>
  <button v-if="job&&!busy" type="button" @click="poll">重连</button>
  <div v-show="expanded">
    <div class="layout-controls" role="group" aria-label="实验布局">
      <button type="button" @click="toggleSplit">{{layoutMode==='split'?'内嵌':'分栏'}}</button>
      <button type="button" :aria-pressed="layoutMode==='fullscreen'" @click="full">切换全屏</button>
    </div>
    <p v-if="layoutNotice" class="layout-notice" role="status">{{layoutNotice}}</p>
    <button type="button" :aria-pressed="list.query?.mode==='source'" @click="history()">本条历史</button>
    <button type="button" :aria-pressed="list.query?.mode==='favorites'" @click="history(undefined,true)">全部收藏</button>
    <button v-if="kind==='material'" type="button" @mousedown.prevent="capture">引用所选原文</button>
    <button v-if="selection" type="button" @click="selection=''">{{selection.slice(0,32)}} ×</button>
    <p v-if="error" role="alert">{{error}}</p>
    <div v-if="error && (canRetryRestore || detailRetry)" class="error-actions">
      <button v-if="canRetryRestore" type="button" :disabled="!!restoring" @click="doRestore">重试恢复</button>
      <button v-if="detailRetry" type="button" @click="retryOpen">重试打开</button>
    </div>
    <VersionCenter
      v-if="expanded"
      :state="list"
      :source="source()"
      :viewing="viewing"
      :busy="favoriteBusy"
      :restoring="restoring"
      @open="v=>open(v)"
      @favorite="favorite"
      @restore="requestRestore"
      @retry="retryList"
      @more="more"
    />
    <article v-for="d in results" :key="d.app_id+':'+d.version">
      <small v-if="d.source">{{labels[d.source.kind]}} · {{sameSource(d)?'当前来源':'其他来源的收藏，仅在此查看'}}</small>
      <strong>{{d.title}} · v{{d.version}}</strong>
      <span class="version-tags">
        <span v-for="tag in versionTags(d,viewing[d.app_id])" :key="tag" class="version-tag">{{tag}}</span>
      </span>
      <small class="version-note">{{d.version===d.head_version?'最新 v'+d.head_version:'最新 v'+d.head_version+' · 当前查看 v'+d.version+'（历史版本，恢复会保留历史）'}}</small>
      <button type="button" :disabled="disabled" @click="favorite(d)">{{d.favorite?'取消收藏':'收藏'}}</button>
      <button type="button" @click="history(d)">各版记录</button>
      <button v-if="sameSource(d)&&d.version!==d.head_version" type="button" :disabled="restoring===d.app_id||disabled" @click="requestRestore(d)">{{restoring===d.app_id?'正在恢复…':'恢复为新版'}}</button>
      <p>{{d.verification.data_policy==='illustrative'?'教学示例 · ':''}}有限验证，仅覆盖已测试的操作</p>
      <button v-if="sameSource(d) && d.topic && (kind==='wrong' || kind==='diagnosis')" type="button" :disabled="disabled" @click="review(d)">加入复习 · {{d.topic}}</button>
      <details><summary>验证范围</summary>
        <p v-for="name in d.verification.tested" :key="name">{{name}}</p>
        <p v-for="check in d.verification.checks" :key="check.id">{{check.reason}}</p>
      </details>
      <AppFrame :ref="el=>setFrame(d,el)" :detail="d" :disabled="disabled" :motion="prefs?.motion" />
      <button v-if="sameSource(d)" type="button" @click="selected=d">{{selected?.app_id===d.app_id?'✓ 当前修改对象':'选中此实验'}}</button>
    </article>
    <input v-model="instruction" maxlength="1200" aria-label="实验要求" :placeholder="defaults[kind]" />
    <button type="button" :disabled="busy||disabled" @click="start()">新建实验</button>
    <template v-if="selected && sameSource(selected)">
      <details>
        <summary>快捷修改</summary>
        <button v-for="text in shortcuts" :key="text" type="button" @click="instruction=text">{{text}}</button>
      </details>
      <button type="button" :disabled="busy||disabled||!instruction.trim()||!!restoring" @click="start(false,selected,selected.version!==selected.head_version)">{{selected.version===selected.head_version?'结合当前状态修改':'基于旧版新建分支'}}</button>
      <button type="button" :disabled="busy||disabled||!!restoring" @click="start(false,selected,true)">新建分支并重绘</button>
    </template>
    <details @toggle="async e=>{if((e.target as HTMLDetailsElement).open&&!prefs)try{prefs=await preferences()}catch{issue()}}">
      <summary>实验偏好</summary>
      <template v-if="prefs">
        <select v-for="(options,k) in preferenceOptions" :key="k" v-model="prefs[k]" :aria-label="k">
          <option v-for="(label,value) in options" :key="value" :value="value">{{label}}</option>
        </select>
        <button type="button" :disabled="disabled" @click="savePreferences">保存偏好</button>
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
.version-tags{display:inline-flex;flex-wrap:wrap;gap:4px;margin-inline:4px}
.version-tag{font-size:11px;border:1px solid var(--bg-divider,#8886);border-radius:999px;padding:1px 7px;white-space:nowrap}
.version-note{display:block;font-size:12px;color:var(--text-secondary,#666)}
.error-actions{display:flex;flex-wrap:wrap;gap:4px;align-items:center}
.layout-controls{display:flex;flex-wrap:wrap;gap:2px;align-items:center;min-width:0}
.layout-notice{margin:4px 0;padding:6px 8px;border:1px solid var(--bg-divider,#8886);border-radius:8px;color:var(--text-secondary,#666);font-size:13px;overflow-wrap:anywhere}
.split .layout-controls,.fullscreen-fallback .layout-controls,.lab:fullscreen .layout-controls{position:sticky;top:0;z-index:3;background:var(--bg-card,Canvas);padding:4px 0}
.split,.fullscreen-fallback,.lab:fullscreen{background:var(--bg-card,Canvas);color:var(--text-primary,CanvasText);padding:16px;overflow:auto;box-sizing:border-box}
.split{position:fixed;inset:0 0 0 auto;width:min(48vw,850px);z-index:2100;box-shadow:0 0 30px #0003}
.fullscreen-fallback{position:fixed;inset:0;width:100vw;max-width:100vw;height:100vh;height:100dvh;max-height:100dvh;z-index:2200}
.lab:fullscreen{width:100vw;max-width:100vw;min-height:100vh}
@media(max-width:750px){
  .split{inset:0;width:100vw;max-width:100vw;height:100dvh;max-height:100dvh;padding-bottom:calc(16px + env(safe-area-inset-bottom))}
  .lab :is(button,select,input){min-height:38px}
}
@media(prefers-reduced-motion:reduce){
  .lab,.lab *{animation:none!important;transition:none!important;scroll-behavior:auto!important}
}
</style>
