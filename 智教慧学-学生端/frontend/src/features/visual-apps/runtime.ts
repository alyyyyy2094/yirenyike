const policy = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; worker-src 'none'; font-src 'none'; media-src 'none'"

export function sandbox(html: string, channel: string) {
  if (!/^[\w-]{1,128}$/.test(channel)) throw Error('无效频道')
  return `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${policy}">
<meta name="referrer" content="no-referrer">
<style>html{color-scheme:light dark;font:15px/1.55 system-ui;overflow-wrap:anywhere}body{margin:12px}*{box-sizing:border-box}canvas,svg,img,input{max-width:100%}pre{overflow:auto}button{cursor:pointer;min-height:32px}@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}</style>
<script>
(()=>{
 const channel="${channel}", handlers=new Map()
 let seq=0
 const send=(type,payload={})=>parent.postMessage({channel,type,seq:++seq,payload},"*")
 const svgElement=(svg,name,attrs)=>{
   const el=document.createElementNS('http://www.w3.org/2000/svg',name)
   for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v)
   svg.append(el)
   return el
 }
 const clocks=new Set()
 let suspended=false
 window.LearningUI=Object.freeze({
   array(container,values,activeIndex=-1){
     const cells=values.map((value,i)=>{
       const cell=document.createElement("span")
       cell.textContent=String(value??'')
       cell.style.cssText='display:inline-grid;place-items:center;min-width:2em;min-height:2em;border:1px solid currentColor;margin:2px;border-radius:.35em'
       if(i===activeIndex)cell.style.outline='3px solid #418ade'
       return cell
     })
     container.replaceChildren(...cells)
     return cells
   },
   node(svg,x,y,label){
     const group=svgElement(svg,"g",{transform:"translate("+x+" "+y+")"})
     svgElement(group,"circle",{r:18,fill:"Canvas",stroke:"currentColor"})
     svgElement(group,"text",{"text-anchor":"middle",y:5,fill:"currentColor"}).textContent=String(label)
     return group
   },
   arrow(svg,x1,y1,x2,y2){
     const a=Math.atan2(y2-y1,x2-x1)
     const tip=t=>[x2-9*Math.cos(a+t),y2-9*Math.sin(a+t)].join(" ")
     return svgElement(svg,"path",{d:"M"+x1+" "+y1+"L"+x2+" "+y2+"M"+tip(-.45)+"L"+x2+" "+y2+"L"+tip(.45),stroke:"currentColor",fill:"none"})
   },
   clock(step,ms=600){
     let running=true,timer
     const sync=()=>{
       clearInterval(timer)
       if(!suspended&&running&&clocks.has(sync))timer=setInterval(step,Math.max(16,Number(ms)||600))
     }
     clocks.add(sync)
     sync()
     return {pause(){running=false;sync()},resume(){running=true;sync()},dispose(){clocks.delete(sync);sync()}}
   },
   on(type,fn){if(!handlers.has(type))handlers.set(type,new Set());const set=handlers.get(type);set.add(fn);return ()=>set.delete(fn)},
   stateChanged:state=>send("stateChanged",state),
   actionObserved:data=>send("actionObserved",data),
   requestHelp:data=>send("requestHelp",data),
   requestData:data=>send("requestData",data)
 })
 addEventListener("message",e=>{
   if(e.source!==parent||e.data?.channel!==channel)return
   const {type,payload}=e.data
   if(["pause","resume","dispose"].includes(type)){
     suspended=type!=="resume"
     clocks.forEach(sync=>sync())
     if(type==="dispose")clocks.clear()
   }
   if(type==="pause")document.getAnimations().forEach(a=>{if(a.playState==="running"){a.pause();a.__paused=true}})
   if(type==="resume")document.getAnimations().forEach(a=>{if(a.__paused){a.play();a.__paused=false}})
   if(type==="theme")document.documentElement.style.colorScheme=payload
   for(const fn of handlers.get(type)||[])fn(payload)
   if(type==="dispose")handlers.clear()
 })
 addEventListener("click",e=>{if(e.target.closest?.("a,area"))e.preventDefault()},true)
 addEventListener("submit",e=>e.preventDefault(),true)
 addEventListener("error",()=>send("error"))
 addEventListener("unhandledrejection",()=>send("error"))
 addEventListener("load",()=>{
   send("ready")
   new ResizeObserver(()=>send("resize",document.body.offsetHeight+28)).observe(document.body)
 })
})()
</script>${html}`
}

// 宿主和离线检查器在各自可信父窗口内使用同一计数规则。
export function messageBudget() {
  let count = 0, since = 0
  return (now: number) => {
    if (now - since > 1000) { count = 0; since = now }
    return ++count <= 120
  }
}

export function validSnapshot(value: unknown): value is Record<string, unknown> {
  function safe(x: unknown, depth: number): boolean {
    if (depth > 8) return false
    if (x === null || typeof x === 'boolean' || Number.isFinite(x)) return true
    if (typeof x === 'string') return x.length <= 1024 && !/(?:https?:|javascript:|data:|<\/?[a-z]|bearer\s)/i.test(x)
    if (typeof x !== 'object' || (!Array.isArray(x) && Object.getPrototypeOf(x) !== Object.prototype)) return false
    const keys = Object.keys(x)
    return keys.length <= 512 && keys.every(k => /^[\w\u4e00-\u9fff-]{1,64}$/.test(k) &&
      !/token|password|secret|cookie|__proto__|constructor|prototype/i.test(k) && safe((x as Record<string, unknown>)[k], depth + 1))
  }
  return !!value && typeof value === 'object' && !Array.isArray(value) && safe(value, 0)
    && new TextEncoder().encode(JSON.stringify(value)).length <= 16384
}
