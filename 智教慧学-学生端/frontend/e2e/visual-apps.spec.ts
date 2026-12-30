import { test, expect, type Route } from '@playwright/test'
import { mockApi } from './mockApi'

const root = '/visual-apps'
const runtime = '/learning/workspace/runtime'
const prefs = { trigger:'smart', complexity:'standard', layout:'inline', code:'auto', motion:'normal' }
const slot = {app_id:'a1',version:1,status:'ready'}
const detail = {
  ...slot,head_version:2,title:'操作实验',favorite:false,
  verification:{scope:'limited',tested:['增加']},
  artifact:{runtime_version:'2',state_schema:'counter.v1',html:`
    <button id="up">增加</button><output id="n">0</output>
    <script>
    LearningUI.on('restore',s=>n.value=s.count)
    LearningUI.on('dataResult',r=>{document.body.dataset.title=r.data.title})
    LearningUI.on('requestDenied',r=>{document.body.dataset.blocked=r.request_id})
    LearningUI.on('init',()=>{
      LearningUI.requestData({request_id:'a',kind:'presentation'})
      LearningUI.requestData({request_id:'b',kind:'secret'})
    })
    up.onclick=()=>{n.value=Number(n.value)+1;LearningUI.stateChanged({count:Number(n.value)});LearningUI.requestHelp({question:'为什么增加？'})}
    </script>`},
  state:{revision:1,last_seq:1,schema:'counter.v1',snapshot:{count:3}},
}

for (const width of [390,1366]) test('实验宿主实际交互、历史恢复、同步与回退 '+width, async ({page})=>{
  await page.setViewportSize({width,height:840})
  let saved, body, favorite, explanation
  await mockApi(page,{
    [runtime+'/conversations/chat-gen']:{id:'chat-gen',title:'互动图',revision:1,course_id:1},
    [runtime+'/turns']:[{message:'解释计数',revision:1,snapshot:{
      turn_id:'t-gen',conversation_id:'chat-gen',course_id:1,status:'finished',revision:1,artifacts:[],
      result:{response_text:'解释计数',text:'解释计数',render_hints:{generated_visual_enabled:true}},
    }}],
    [root+'/preferences']:prefs,
    [root]:{items:[]},
    [root+'/jobs']:async (route:Route)=>{
      body=route.request().postDataJSON()
      await route.fulfill({status:202,json:{job_id:'j'}})
    },
    [root+'/jobs/j']:{status:'ready',slots:[slot]},
    [root+'/a1/versions/1']:detail,
    [root+'/a1/versions/1/state']:async (route:Route)=>{
      saved=route.request().postDataJSON()
      await route.fulfill({json:{revision:2}})
    },
    [root+'/a1/versions/1/explain']:async (route:Route)=>{
      explanation=route.request().postDataJSON()
      await route.fulfill({json:{answer:'计数器加了一。',revision:2}})
    },
    [root+'/a1/favorite']:async (route:Route)=>{
      favorite=route.request().postDataJSON()
      await route.fulfill({json:{}})
    },
    [root+'/a1/restore']:{...detail,version:3,head_version:3},
  })
  await page.goto('/student/plan?conversation_id=chat-gen')
  const lab=page.locator('.lab')
  await lab.getByText('互动实验').click()
  await lab.getByText('新建实验').click()
  const frame=lab.frameLocator('iframe')
  await expect(frame.locator('output')).toHaveText('3')
  await expect(frame.locator('body')).toHaveAttribute('data-title','操作实验')
  await expect(frame.locator('body')).toHaveAttribute('data-blocked','b')
  expect(body).toMatchObject({source:{kind:'workspace',id:'t-gen'}})
  await frame.getByText('增加').click()
  await expect(frame.locator('output')).toHaveText('4')
  await lab.getByText('填入问题').click()
  expect(explanation).toBeUndefined()
  await lab.getByText('询问当前状态').click()
  await expect(lab.getByText('计数器加了一。')).toBeVisible()
  expect(explanation).toEqual({question:'为什么增加？',revision:2})
  await expect.poll(()=>saved).toMatchObject({revision:1,last_seq:2,snapshot:{count:4}})
  await lab.getByRole('button',{name:'分栏',exact:true}).click()
  await expect(frame.locator('output')).toHaveText('4')
  await lab.getByText('收藏',{exact:true}).click()
  await expect.poll(()=>favorite).toEqual({version:1,favorite:true})
  page.once('dialog',dialog=>dialog.accept())
  await lab.getByText('恢复为新版').click()
  await expect(lab.getByText('操作实验 · v3',{exact:true})).toBeVisible()
})

for(const [kind,path,label,id] of [
  ['wrong','/student/practice?tab=records','对照纠错','35'],
  ['material','/student/library','资料实验','47'],
])test(label+'使用本页来源并可取消',async({page})=>{
  const material={id:47,filename:'我的树结构.md',has_content:true,content:'树形结构'}
  let body, cancelled=false
  await mockApi(page,{
    '/materials':{items:[material],total:1},
    '/materials/47':material,
    '/practice/wrong-records/grouped':{1:{course_name:'数据结构',records:[{do_id:35,question_id:15,question_description:'何为树'}]}},
    [root+'/preferences']:prefs,
    [root]:{items:[]},
    [root+'/jobs']:async (route:Route)=>{
      body=route.request().postDataJSON()
      await route.fulfill({status:202,json:{job_id:'j'}})
    },
    [root+'/jobs/j']:async (route:Route)=>route.fulfill({json:{status:cancelled?'cancelled':'planning',slots:[]}}),
    [root+'/jobs/j/cancel']:async (route:Route)=>{
      cancelled=true
      await route.fulfill({json:{status:'cancelled'}})
    },
  })
  await page.goto(path)
  if(kind==='material')await page.getByText('查看原文',{exact:true}).click({timeout:5000})
  const lab=page.locator('.lab')
  await lab.getByText(label).click({timeout:5000})
  await lab.getByText('新建实验').click()
  await expect(lab.getByText('设计教学目标')).toBeVisible()
  expect(body).toMatchObject({source:{kind,id}})
  await lab.getByText('取消生成').click()
  await expect(lab.getByText('已取消')).toBeVisible()
  expect(new URL(page.url()).pathname).toBe(path.split('?')[0])
})

test('诊断只针对最新证据发起一次补救实验',async({page})=>{
  const id='12345678-1234-1234-1234-123456789012'
  const attempt={id:'attempt',answer_saved:true,correct:false}
  const run={id,version:1,status:'completed',course_id:1,goal:'练习二叉树',current_activity_id:null,
    scope:'tree',minutes:15,phase:'completed',gaps:[],completion_policy:{require_unassisted:true},independent_passed:1,planning_requests:1,
    activities:[{id:'a',mode:'practice',title:'二叉树遍历',status:'completed',attempt}],
    diagnoses:['old','current'].map(id=>({id,status:'completed',attempt_id:attempt.id,
      result:{summary:'二叉树遍历',observations:[],hypotheses:[],verification_needs:[]}})),
  }
  const sources:unknown[]=[]
  await mockApi(page,{
    ['/learning/runs/'+id]:run,
    [root+'/preferences']:prefs,
    [root+'/jobs']:async (route:Route)=>{
      sources.push(route.request().postDataJSON().source)
      await route.fulfill({status:202,json:{job_id:'j'}})
    },
    [root+'/jobs/j']:{status:'ready',slots:[slot]},
    [root+'/a1/versions/1']:detail,
  })
  await page.goto('/student/plan?task='+id)
  await page.getByRole('button',{name:'普通模式'}).click()
  await page.locator('.conversation-route-toggle').click({timeout:5000})
  await page.locator('.conversation-history summary').click({timeout:5000})
  await page.locator('.conversation-history').getByText(/诊断/).click({timeout:5000})
  await expect(page.locator('.lab iframe')).toHaveCount(1)
  expect(sources).toEqual([{id:'current',kind:'diagnosis'}])
})

test('过期任务解除锁定后可以重新发起实验',async({page})=>{
  let count=0
  await mockApi(page,{
    '/practice/wrong-records/grouped':{1:{course_name:'数据结构',records:[{do_id:35,question_id:15,question_description:'何为树'}]}},
    [root+'/preferences']:prefs,
    [root]:{items:[]},
    [root+'/jobs']:async (route:Route)=>route.fulfill({status:202,json:{job_id:String(++count)}}),
    [root+'/jobs/1']:async (route:Route)=>route.fulfill({status:404,json:{detail:'任务不可用'}}),
    [root+'/jobs/2']:{status:'ready',slots:[slot]},
    [root+'/a1/versions/1']:detail,
  })
  await page.goto('/student/practice?tab=records')
  const lab=page.locator('.lab')
  await lab.getByText('对照纠错').click()
  await lab.getByText('新建实验').click()
  await expect(lab.getByText(/任务已失效/)).toBeVisible()
  await lab.getByText('新建实验').click()
  await expect(lab.frameLocator('iframe').locator('output')).toHaveText('3')
  expect(count).toBe(2)
})

test('明确要求流程图时文字未返回就发起实验且不重复提交',async({page})=>{
  let release!:()=>void
  const untilReady=new Promise<void>(resolve=>{ release=resolve })
  let jobs=0
  await mockApi(page,{
    [runtime+'/conversations/chat-gen']:{id:'chat-gen',title:'互动图',revision:1,course_id:1},
    ['GET '+runtime+'/turns']:[],
    ['POST '+runtime+'/turns']:{turn_id:'t-gen',revision:2},
    [runtime+'/turns/t-gen']:async(route:Route)=>{
      await untilReady
      await route.fulfill({json:{
        turn_id:'t-gen',conversation_id:'chat-gen',course_id:1,status:'finished',revision:2,artifacts:[],
        result:{response_text:'实验说明',text:'实验说明',render_hints:{generated_visual_enabled:true}},
      }})
    },
    [root+'/preferences']:prefs,
    [root+'/jobs']:async(route:Route)=>{
      jobs++
      await route.fulfill({status:202,json:{job_id:'j'}})
    },
    [root+'/jobs/j']:{status:'ready',slots:[slot]},
    [root+'/a1/versions/1']:detail,
  })
  await page.goto('/student/plan?conversation_id=chat-gen')
  await page.getByRole('textbox',{name:'学习助手输入'}).fill('请画共享栈入栈流程图')
  await page.getByRole('button',{name:'发送',exact:true}).click()
  try{await expect.poll(()=>jobs).toBe(1)}finally{release()}
  await expect(page.locator('.lab iframe')).toHaveCount(1)
  expect(jobs).toBe(1)
})

test('未保存的实验在刷新前提示，保存成功后解除',async({page})=>{
  let release!:()=>void
  const hold=new Promise<void>(resolve=>{release=resolve})
  let writing=false
  await mockApi(page,{
    '/practice/wrong-records/grouped':{1:{course_name:'数据结构',records:[{do_id:35,question_id:15,question_description:'何为树'}]}},
    [root+'/preferences']:prefs,
    [root]:{items:[]},
    [root+'/jobs']:{job_id:'j'},
    [root+'/jobs/j']:{status:'ready',slots:[slot]},
    [root+'/a1/versions/1']:detail,
    [root+'/a1/versions/1/state']:async(route:Route)=>{
      writing=true
      await hold
      await route.fulfill({json:{revision:2}})
    },
  })
  await page.goto('/student/practice?tab=records')
  const lab=page.locator('.lab')
  await lab.getByText('对照纠错').click()
  await lab.getByText('新建实验').click()
  const frame=lab.frameLocator('iframe')
  await expect(frame.locator('output')).toHaveText('3')
  const blocked=()=>page.evaluate(()=>!window.dispatchEvent(new Event('beforeunload',{cancelable:true})))
  expect(await blocked()).toBe(false)
  await page.evaluate(()=>{
    window.addEventListener('message',e=>{
      if(e.data?.type==='stateChanged'){
        document.body.dataset.leaveGuard=String(!window.dispatchEvent(new Event('beforeunload',{cancelable:true})))
      }
    })
  })
  try{
    await frame.getByText('增加').click()
    await expect.poll(()=>writing).toBe(true)
    expect(await page.locator('body').getAttribute('data-leave-guard')).toBe('true')
    expect(await blocked()).toBe(true)
    const dialog=page.waitForEvent('dialog',{timeout:3000})
    await page.evaluate(()=>{setTimeout(()=>location.reload(),0)})
    const warning=await dialog
    await warning.dismiss()
    expect(warning.type()).toBe('beforeunload')
    const confirmation=page.waitForEvent('dialog',{timeout:5000})
    const leaving=page.locator('a.brand:visible').first().click()
    const prompt=await confirmation
    const message=prompt.message()
    await prompt.dismiss()
    await leaving
    expect(message).toContain('实验进度尚未保存')
    await expect(page).toHaveURL(/practice\?tab=records/)
    await expect(frame.locator('output')).toHaveText('4')
  }finally{release()}
  await expect.poll(blocked).toBe(false)
  await page.locator('a.brand:visible').first().click()
  await expect(page).toHaveURL(/student\/home/)
})

test('手机实验首次增高后可直接点击底部按钮',async({page})=>{
  await page.setViewportSize({width:390,height:840})
  const html=`<div style="height:475px">从栈顶取出一本书</div>
    <button id="take">取出</button><output id="answer">等待操作</output>
    <script>document.getElementById('take').onclick=()=>{
      document.getElementById('answer').textContent='已取出 C'
      LearningUI.stateChanged({count:1})
    }</script>`
  let saved
  await mockApi(page,{
    '/practice/wrong-records/grouped':{1:{course_name:'数据结构',records:[{do_id:35,question_id:15,question_description:'何为栈'}]}},
    [root+'/preferences']:prefs,
    [root]:{items:[]},
    [root+'/jobs']:{job_id:'j'},
    [root+'/jobs/j']:{status:'ready',slots:[slot]},
    [root+'/a1/versions/1']:{...detail,state:null,artifact:{...detail.artifact,html}},
    [root+'/a1/versions/1/state']:async(route:Route)=>{
      saved=route.request().postDataJSON().snapshot
      await route.fulfill({json:{revision:1}})
    },
  })
  await page.goto('/student/practice?tab=records')
  const lab=page.locator('.lab')
  await lab.getByText('对照纠错').click()
  await lab.getByText('新建实验').click()
  const frame=lab.frameLocator('iframe')
  await frame.locator('#take').click()
  await expect(frame.locator('output')).toHaveText('已取出 C')
  await expect.poll(()=>saved).toEqual({count:1})
  expect(await lab.locator('iframe').evaluate(el=>el.clientHeight)).toBeGreaterThan(475)
})
