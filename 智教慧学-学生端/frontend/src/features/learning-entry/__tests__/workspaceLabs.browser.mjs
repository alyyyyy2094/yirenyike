import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { tmpdir } from 'node:os'
import { createServer } from 'vite'
import vue from '@vitejs/plugin-vue'
import { chromium } from 'playwright'

// 真实消息与实验组件，使用本地合成回合及模拟 API，不访问学生环境。
const fixture = `<div id="root"></div><script>localStorage.token='x.eyJzdWIiOiIxIn0.x'</script>
<script type="module">
import {createApp, h, ref} from 'vue'
import {createPinia} from 'pinia'
import {useWorkspaceLabs} from '/src/features/learning-entry/useWorkspaceLabs.ts'
import Message from '/src/features/learning-entry/RuntimeMessageItem.vue'
const app = createApp({
  setup(){
    const legacy = () => { throw Error('不应调用旧图示接口') }
    const labs = useWorkspaceLabs({auto:legacy,manual:legacy,retry:legacy,clearFallback(){},reset(){}},()=>0,()=>true)
    const key = ref(0)
    const item = {id:'m', scenarioTurn:'t', role:'assistant', text:'展示栈顶元素', tools:[]}
    return () => [
      h('button',{onClick:()=>labs.onManualVisual('t',{anchor_quote:'原文',selected_text:'栈顶元素'})},'划词实验'),
      h('button',{onClick:()=>key.value++},'重挂消息'),
      h('button',{onClick:()=>labs.startEarly('t')({turn_id:'t',status:'finished'})},'并行生成'),
      h(Message,{key:key.value,item,courseId:1,waitId:'',busy:false,historyBusy:false,archived:false,
        taskMode:false,canStartGoal:false,canActivateWait:()=>false,
        labTrigger:labs.labTriggers.value.t,visualError:labs.visualErrors.value.t,
        onRetryVisual:labs.retryManualVisual})
    ]
  }
})
app.use(createPinia())
app.mount('#root')
</script>`
const server = await createServer({
  configFile:false, cacheDir:resolve(tmpdir(),'workspace-labs-vite-'+process.pid),
  resolve:{alias:{'@':resolve('src')}}, server:{host:'127.0.0.1', port:0},
  plugins:[vue(), {name:'workspace-lab-fixture',configureServer(s){
    s.middlewares.use('/fixture',async (_,res)=>{
      res.setHeader('Content-Type','text/html; charset=utf-8')
      res.end(await s.transformIndexHtml('/fixture',fixture))
    })
  }}],
})
let browser
try {
  await server.listen()
  browser = await chromium.launch({channel:'chrome',chromiumSandbox:true})
  const origin = server.resolvedUrls.local[0]
  for (const width of [390,768,1366]) {
    const page = await browser.newPage({viewport:{width,height:850}})
    page.setDefaultTimeout(10000)
    const jobs = [], errors = [], polls = []
    let first = true
    page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)})
    await page.route('**/*',route=>{
      const url = route.request().url()
      if (!url.startsWith(origin)) return route.abort()
      if (!url.startsWith(origin+'api/')) return route.continue()
      if (url.endsWith('/preferences')) {
        if (first) {
          first = false
          return route.fulfill({status:503,json:{detail:'模拟暂时不可用'}})
        }
        return route.fulfill({json:{trigger:'smart',layout:'inline'}})
      }
      if (url.endsWith('/jobs')) {
        jobs.push(route.request().postDataJSON())
        return route.fulfill({json:{job_id:'job'+jobs.length}})
      }
      if (url.includes('/jobs/')) {
        polls.push(url.split('/').pop())
        return route.fulfill({json:{status:'needs_input',slots:[],clarification:'收到任务'+polls.length}})
      }
      errors.push(new URL(url).pathname)
      return route.abort()
    })
    await page.goto(origin+'fixture')
    const click = name => page.getByRole('button',{name,exact:true}).click()
    await click('划词实验')
    await click('重试生成')
    await page.getByText('收到任务1',{exact:true}).waitFor()
    assert.equal(jobs.length,1)
    assert.equal(jobs[0].mode,'manual')
    assert.equal(jobs[0].selection,'栈顶元素')
    assert.deepEqual(jobs[0].source,{kind:'workspace',id:'t'})
    await click('重挂消息')
    await page.getByText('收到任务1',{exact:true}).waitFor({state:'detached'})
    await click('并行生成')
    await page.getByText('收到任务2',{exact:true}).waitFor()
    assert.deepEqual(polls,['job1','job2'])
    assert.equal(jobs.length,2)
    assert.equal(jobs[1].request_id,'auto:workspace:t')
    assert.deepEqual(errors,[])
    console.log(width,'划词重试、重挂和任务接续通过')
    await page.close()
  }
} finally {
  await browser?.close()
  await server.close()
}
