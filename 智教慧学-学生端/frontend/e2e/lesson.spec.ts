import { test, expect, type Page } from '@playwright/test'
import { mockApi } from './mockApi'
import samples from '../../tests/fixtures/teaching_visuals/v1/samples.json' with { type: 'json' }

async function openTurn(page:Page, key:'partition'|'duplicates'|'traversal'|'knowledge'|'path_visual'|'quicksort'|'sequential'|'sequential_changed'|'complexity'|'bubble'|'method_space'|'kruskal'|'bst'|'search'|'search_changed'|'stack'|'tree'|'kmp',
  extra:Record<string,unknown> = {}) {
  const url = '/learning/workspace/runtime'
  const {message,result} = samples[key]
  const center = {id:'a',name:'Dijkstra',type:'Concept',mastery:0,mastery_confidence:'low'}
  const next = {id:'b',name:'图的存储',type:'Concept',mastery:null}
  await mockApi(page,{
    [url+'/conversations/chat-test']: {id:'chat-test',title:'演示',revision:1,course_id:1},
    [url+'/turns']: [{message,revision:1,snapshot:{
      turn_id:'t1',conversation_id:'chat-test',revision:1,status:'finished',artifacts:result.artifacts,result,
    }}],
    '/knowledge/graphs': [{id:8,status:'completed',graph_name:'other'},{id:1,status:'completed',graph_name:'course'}],
    '/kg/graph/search': {results:[center,{...center,id:'c',name:'Dijkstra 算法'}]},
    '/kg/graph/neighbors': async (route:import('@playwright/test').Route)=>{
      const params = new URL(route.request().url()).searchParams
      expect(params.get('graph_name')).toBe('course')
      expect(params.get('course_id')).toBe('1')
      await route.fulfill({json:{center_id:params.get('node_id'),nodes:[center,next],total_neighbors:1,
        edges:[{source:'b',target:'a',relationship_name:'关联'}]}})
    },
    ...extra,
  })
  await page.goto('/student/plan?conversation_id=chat-test')
  const answer = page.locator('.runtime-chat-message.assistant')
  await expect(answer).toHaveCount(1)
  await expect(answer.locator('[data-topic]')).toHaveCount(0)
  return answer
}

for (const width of [390,1366]) {
  test('一趟划分与段落位置 '+width,async({page},info)=>{
    await page.setViewportSize({width,height:844})
    const answer=await openTurn(page,'partition')
    const fig=answer.getByLabel('快排一趟划分')
    await expect(fig).toBeVisible()
    const order=await answer.locator('.runtime-markdown,figure').evaluateAll(items=>items.map(n=>n.tagName))
    expect(order).toEqual(['DIV','FIGURE','DIV'])
    await fig.getByRole('button',{name:'1 填入 0'}).click()
    await expect(fig.locator('.explain')).toContainText('原来的下标 5')
    await fig.evaluate(el=>el.scrollIntoView({block:'center'}))
    await fig.evaluate(el=>Promise.all(el.getAnimations({subtree:true}).map(a=>a.finished)))
    await fig.screenshot({path:info.outputPath('partition.png')})
    await answer.getByRole('button',{name:/回看这步/}).click()
    await expect(fig.locator('.explain')).toContainText('下标 3')
    await expect(fig.locator('.held')).toHaveCount(0)
    await expect(fig.locator('.hole')).toHaveCount(0)
    expect(await answer.evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1)
    const chosen=await fig.locator('output').innerText()
    await page.reload()
    await page.waitForSelector('[aria-label="快排一趟划分"]')
    await expect(fig.locator('.explain')).toContainText('下标 3')
    await expect(fig.locator('.held')).toHaveCount(0)
    await expect(fig.locator('output')).toHaveText(chosen)
  })
  test('同图对照使用原始节点 '+width,async({page},info)=>{
    await page.setViewportSize({width,height:844})
    const answer=await openTurn(page,'traversal')
    const fig=answer.getByLabel('同图遍历对照')
    await fig.getByLabel('下一步').click()
    await fig.getByLabel('下一步').click()
    await expect(fig.locator('p[aria-live="polite"]')).toContainText('广度优先取出 N，深度优先访问 M')
    await fig.screenshot({path:info.outputPath('traversal.png')})
    await fig.getByRole('button',{name:'回看 bfs 访问 K'}).click()
    await expect(fig.locator('p[aria-live="polite"]')).toContainText('第 1 次')
  })
}

test('课程图谱同名选择、零分、无记录、换中心与追问',async({page},info)=>{
  await page.setViewportSize({width:390,height:844})
  const answer=await openTurn(page,'knowledge')
  const graph=answer.getByLabel('课程知识关联')
  await graph.getByRole('button',{name:/Dijkstra · Concept/}).click()
  await expect(graph.locator('.origin')).toContainText('掌握 0%')
  await expect(graph.locator('.links')).toContainText('暂无记录')
  await expect(graph.locator('.links')).toContainText('← 关联')
  await graph.screenshot({path:info.outputPath('course.png')})
  await graph.locator('.links button').click()
  await expect(graph.locator('.origin')).toContainText('图的存储')
  await expect(graph.locator('.links')).toContainText('关联 →')
  await graph.getByText('追问这个节点').click()
  await expect(page.locator('.runtime-chat-row textarea')).toHaveValue(/图的存储/)
  await graph.getByText('← Dijkstra').click()
  await expect(graph.locator('.origin')).toContainText('Dijkstra')
})

for (const width of [390,1366]) {
  test('最短路径并列与顶点追问 '+width,async({page},info)=>{
    await page.setViewportSize({width,height:844})
    const answer=await openTurn(page,'path_visual')
    const fig=answer.getByLabel('最短路径演示')
    await expect(fig).toBeVisible()
    await expect(fig.locator('.outcome')).toContainText('A → C → D')
    await expect(fig.locator('.tie')).toContainText('A → B → D')
    await fig.getByLabel('下一步').click()
    await expect(fig.locator('tbody tr.active')).toContainText('A')
    await expect(fig.locator('.lesson-code li.active')).toContainText('dist[u] + w')
    await fig.getByLabel(/节点 D/).click()
    await fig.getByText('问这个顶点').click()
    await expect(page.locator('.runtime-chat-row textarea')).toHaveValue(/顶点 D/)
    await fig.screenshot({path:info.outputPath('path.png')})
  })
}

test('完整快排展示递归区间并最终有序',async({page},info)=>{
  await page.setViewportSize({width:1366,height:844})
  const answer=await openTurn(page,'quicksort')
  const fig=answer.getByLabel('完整快速排序')
  await expect(fig).toBeVisible()
  const total=samples.quicksort.result.render_hints.lesson.visuals[0].frames.length
  await fig.getByLabel('演示进度').evaluate((el:HTMLInputElement)=>{
    el.value=String(Number(el.max))
    el.dispatchEvent(new Event('input',{bubbles:true}))
  })
  await expect(fig.locator('figcaption')).toContainText('全部就位')
  await expect(fig.locator('.ranges')).toContainText('已排序 6 / 6')
  await expect(fig.locator('.slot')).toHaveCount(6)
  await fig.screenshot({path:info.outputPath('quicksort-'+total+'.png')})
})

test('图内自测和元素追问携带当前帧',async({page})=>{
  await page.setViewportSize({width:390,height:844})
  const answer=await openTurn(page,'partition')
  const fig=answer.getByLabel('快排一趟划分')
  await fig.getByLabel('下一步').click()
  const check=fig.getByLabel('局部自测')
  await expect(check).toContainText('不计分')
  await check.getByRole('button',{name:'1'}).click()
  await expect(check).toContainText('判断正确')
  await fig.getByLabel('元素 8，原下标 2').click()
  await fig.getByText('问这个元素').click()
  await expect(page.locator('.runtime-chat-row textarea')).toHaveValue(/元素 8/)
})

test('课程图谱列表模式可用键盘逐项移动',async({page})=>{
  await page.setViewportSize({width:390,height:844})
  const answer=await openTurn(page,'knowledge')
  const graph=answer.getByLabel('课程知识关联')
  await graph.getByRole('button',{name:/Dijkstra · Concept/}).click()
  await expect(graph.locator('.origin')).toContainText('Dijkstra')
  await graph.getByRole('button',{name:'列表'}).click()
  const list=graph.getByLabel('相邻知识点列表')
  await expect(list).toBeVisible()
  await expect(list).toContainText('← 关联')
  const first=list.locator('button[data-node]').first()
  await first.focus()
  await first.press('ArrowDown')
  await expect(page.locator(':focus')).toContainText('关联')
})

test('本地预演改边权不发请求，应用后才由后端复算',async({page})=>{
  const posts:{body:any}[]=[]
  page.on('request',request=>{
    if(request.method()==='POST'&&request.url().includes('/learning/workspace/runtime/turns')){
      posts.push({body:request.postDataJSON()})
    }
  })
  const answer=await openTurn(page,'path_visual',{
    'POST /learning/workspace/runtime/turns': {conversation_id:'chat-test',turn_id:'t2',status:'accepted',
      revision:2,last_event_seq:0,idempotent:false,capability:'tutor'},
    'GET /learning/workspace/runtime/turns/t2': {turn_id:'t2',conversation_id:'chat-test',revision:2,
      status:'finished',capability:'tutor',artifacts:samples.path_changed.result.artifacts,
      result:samples.path_changed.result,created_at:'2026-12-14T08:00:00.000Z'},
  })
  await answer.getByRole('button',{name:'从此版本改一个条件'}).click()
  await answer.getByLabel('带权边').fill('[["A","B",10],["B","D",2],["A","C",5],["C","D",3]]')
  await expect(answer.getByText('本地预演（未提交）')).toBeVisible()
  await expect(answer.locator('.outcome')).toContainText('A → C → D')
  expect(posts.length).toBe(0)
  await answer.getByRole('button',{name:'应用并生成新版本'}).click()
  await expect.poll(()=>posts.length).toBe(1)
  expect(posts[0].body.command.kind).toBe('edit_example')
  expect(posts[0].body.command.arguments.apply).toBe(true)
  expect(posts[0].body.visual_focus?.frame_id).toBeUndefined()
})

test('刷新后保留用户选择的合法帧且不自动播放',async({page})=>{
  const answer=await openTurn(page,'partition')
  const lesson=answer.locator('[aria-label="快排一趟划分"]')
  await lesson.scrollIntoViewIfNeeded()
  await lesson.getByRole('button',{name:'下一步'}).click()
  await lesson.getByRole('button',{name:'下一步'}).click()
  const chosen=await lesson.locator('output').innerText()
  expect(chosen).not.toMatch(/^1 \//)
  await page.reload()
  await page.waitForSelector('[aria-label="快排一趟划分"]')
  const reloaded=page.locator('[aria-label="快排一趟划分"]').last()
  await expect(reloaded.locator('output')).toHaveText(chosen)
  await expect(reloaded.getByRole('button',{name:'播放'})).toBeVisible()
})

test('顺序表点选操作本地复算并可应用',async({page})=>{
  const posts:{body:any}[]=[]
  page.on('request',request=>{
    if(request.method()==='POST'&&request.url().includes('/learning/workspace/runtime/turns')){
      posts.push({body:request.postDataJSON()})
    }
  })
  const answer=await openTurn(page,'sequential',{
    'POST /learning/workspace/runtime/turns': {conversation_id:'chat-test',turn_id:'t2',status:'accepted',
      revision:2,last_event_seq:0,idempotent:false,capability:'tutor'},
    'GET /learning/workspace/runtime/turns/t2': {turn_id:'t2',conversation_id:'chat-test',revision:2,
      status:'finished',capability:'tutor',artifacts:samples.sequential_changed.result.artifacts,
      result:samples.sequential_changed.result,created_at:'2026-12-14T08:00:00.000Z'},
  })
  const fig=answer.getByLabel('顺序表演算')
  await expect(fig).toBeVisible()
  await expect(fig.locator('.cell')).toHaveCount(4)
  await fig.getByLabel('位置（从 1 起）').fill('1')
  await fig.getByLabel('插入或追加的数值').fill('99')
  await fig.getByRole('button',{name:'添加操作'}).click()
  await expect(fig.locator('figcaption')).toContainText('本地预览（未提交）')
  await expect(fig.locator('.cell').first()).toContainText('99')
  await fig.getByRole('button',{name:'应用这组操作'}).click()
  await expect.poll(()=>posts.length).toBe(1)
  expect(posts[0].body.command.kind).toBe('edit_example')
  expect(posts[0].body.command.arguments.apply).toBe(true)
  expect(posts[0].body.command.arguments.changes.list_operations)
    .toEqual(['insert:2:25','delete:3','insert:1:99'])
})

test('复杂度增长按输入规模比较四种增长阶',async({page})=>{
  await page.setViewportSize({width:1366,height:844})
  const answer=await openTurn(page,'complexity')
  const fig=answer.getByLabel('确定性演算图示')
  await expect(fig).toBeVisible()
  await expect(fig).toContainText('O(log n)')
  await expect(fig).toContainText('O(n²)')
  await expect(fig).toContainText('n=8')
  await fig.getByLabel('下一步').click()
  await expect(fig).toContainText('n=16')
})

test('W3 冒泡排序 steps 视图可逐步播放',async({page})=>{
  await page.setViewportSize({width:1366,height:844})
  const answer=await openTurn(page,'bubble')
  const fig=answer.getByLabel('确定性演算图示')
  await expect(fig).toBeVisible()
  await expect(fig).toContainText('冒泡排序')
  await expect(fig.locator('.array-cell')).toContainText(['3','1','2'])
  await fig.getByLabel('下一步').click()
  await expect(fig.locator('.array-cell')).toContainText(['1','2','3'])
})

test('方法演示 steps 在正文锚点内联渲染',async({page})=>{
  await page.setViewportSize({width:1366,height:844})
  const answer=await openTurn(page,'method_space')
  const fig=answer.getByLabel('方法演示')
  await expect(fig).toBeVisible()
  await expect(fig).toContainText('遍历算法空间复杂度')
  await expect(fig).toContainText('O(h)')
})

test('Kruskal steps 视图展示选边与跳过',async({page})=>{
  await page.setViewportSize({width:1366,height:844})
  const answer=await openTurn(page,'kruskal')
  const fig=answer.getByLabel('确定性演算图示')
  await expect(fig).toBeVisible()
  await expect(fig).toContainText('Kruskal 最小生成树')
  await expect(fig.locator('.example-state')).toContainText('选入生成树')
})

test('BST steps 视图展示插入与查找',async({page})=>{
  await page.setViewportSize({width:1366,height:844})
  const answer=await openTurn(page,'bst')
  const fig=answer.getByLabel('确定性演算图示')
  await expect(fig).toBeVisible()
  await expect(fig).toContainText('二叉排序树')
  await expect(fig.locator('.example-state')).toContainText('插入 50')
})

test('待答快排只展示题设，没有未来帧',async({page})=>{
  const url='/learning/workspace/runtime'
  const artifact={...samples.partition.result.artifacts[0],
    data:{algorithm:'quick_partition',initial:{values:[6,3,8,2,7,1],pivot:0}}}
  await mockApi(page,{
    [url+'/conversations/chat-wait']:{id:'chat-wait',course_id:1,title:'待答',revision:1},
    [url+'/turns']:[{revision:1,message:'让我猜一猜',snapshot:{
      turn_id:'tw',conversation_id:'chat-wait',course_id:1,status:'waiting',revision:1,
      wait:{wait_id:'w1',kind:'learner_answer',status:'open',prompt:'枢轴最后在哪？',options:[],allow_free_text:true,binding:{}},
      result:{artifacts:[artifact]},artifacts:[artifact],
    }}],
  })
  await page.goto('/student/plan?conversation_id=chat-wait')
  await expect(page.getByLabel('快排待答初态')).toHaveText(/6枢轴/)
  await expect(page.getByLabel('演示进度')).toHaveCount(0)
  await expect(page.getByText('枢轴归位')).toHaveCount(0)
})

function appliedTurn(result: { artifacts: unknown[]; [key: string]: unknown }) {
  return {turn_id:'t2',conversation_id:'chat-test',revision:2,status:'finished',capability:'tutor',
    artifacts:result.artifacts,result,created_at:'2026-12-14T08:00:00.000Z'}
}

test('折半查找改目标值本地复算并可应用',async({page})=>{
  const posts:{body:any}[]=[]
  page.on('request',request=>{
    if(request.method()==='POST'&&request.url().includes('/learning/workspace/runtime/turns')){
      posts.push({body:request.postDataJSON()})
    }
  })
  const answer=await openTurn(page,'search',{
    'POST /learning/workspace/runtime/turns': {conversation_id:'chat-test',turn_id:'t2',status:'accepted',
      revision:2,last_event_seq:0,idempotent:false,capability:'tutor'},
    'GET /learning/workspace/runtime/turns/t2': appliedTurn(samples.search_changed.result),
  })
  const fig=answer.locator('figure.steps-lesson')
  await expect(fig).toBeVisible()
  await expect(fig.locator('.lesson-code li.active')).toContainText('mid')
  await fig.getByLabel('折半查找目标值').fill('3')
  await expect(fig.getByText('本地预览（未提交）')).toBeVisible()
  await expect(fig.locator('.example-state')).toContainText('比较 5')
  await fig.getByRole('button',{name:'应用并生成新版本'}).click()
  await expect.poll(()=>posts.length).toBe(1)
  expect(posts[0].body.command.kind).toBe('edit_example')
  expect(posts[0].body.command.arguments.apply).toBe(true)
  expect(posts[0].body.command.arguments.changes).toEqual({target:3})
})

test('栈操作可追加、本地复算并应用',async({page})=>{
  const posts:{body:any}[]=[]
  page.on('request',request=>{
    if(request.method()==='POST'&&request.url().includes('/learning/workspace/runtime/turns')){
      posts.push({body:request.postDataJSON()})
    }
  })
  const answer=await openTurn(page,'stack',{
    'POST /learning/workspace/runtime/turns': {conversation_id:'chat-test',turn_id:'t2',status:'accepted',
      revision:2,last_event_seq:0,idempotent:false,capability:'tutor'},
    'GET /learning/workspace/runtime/turns/t2': appliedTurn(samples.stack.result),
  })
  const fig=answer.locator('figure.steps-lesson')
  await expect(fig.getByLabel('栈操作序列').locator('li')).toHaveCount(3)
  await fig.getByLabel('入栈标签').fill('C')
  await fig.getByRole('button',{name:'添加操作'}).click()
  await expect(fig.getByLabel('栈操作序列').locator('li')).toHaveCount(4)
  await expect(fig.getByText('本地预览（未提交）')).toBeVisible()
  await fig.getByRole('button',{name:'应用并生成新版本'}).click()
  await expect.poll(()=>posts.length).toBe(1)
  expect(posts[0].body.command.arguments.changes.stack_operations)
    .toEqual(['push:A','push:B','pop','push:C'])
})

test('排序视图用键盘调整顺序并本地复算',async({page})=>{
  const posts:{body:any}[]=[]
  page.on('request',request=>{
    if(request.method()==='POST'&&request.url().includes('/learning/workspace/runtime/turns')){
      posts.push({body:request.postDataJSON()})
    }
  })
  const answer=await openTurn(page,'bubble',{
    'POST /learning/workspace/runtime/turns': {conversation_id:'chat-test',turn_id:'t2',status:'accepted',
      revision:2,last_event_seq:0,idempotent:false,capability:'tutor'},
    'GET /learning/workspace/runtime/turns/t2': appliedTurn(samples.bubble.result),
  })
  const fig=answer.locator('figure.steps-lesson')
  await fig.getByRole('button',{name:'后移第 1 项'}).click()
  await expect(fig.getByText('本地预览（未提交）')).toBeVisible()
  await fig.getByRole('button',{name:'应用并生成新版本'}).click()
  await expect.poll(()=>posts.length).toBe(1)
  expect(posts[0].body.command.arguments.changes.values).toEqual([1,3,2])
})

test('跟随讲解、自由探索与悬停预览',async({page})=>{
  const answer=await openTurn(page,'partition')
  const fig=answer.getByLabel('快排一趟划分')
  await expect(fig.getByRole('button',{name:'跟随讲解'})).toBeVisible()
  await fig.getByRole('button',{name:'跟随讲解'}).click()
  await expect(fig.getByRole('button',{name:'自由探索'})).toBeVisible()
  await fig.getByLabel('下一步').click()
  await expect(fig.getByRole('button',{name:'回到讲解',exact:true})).toBeVisible()
  await fig.getByRole('button',{name:'回到讲解',exact:true}).click()
  await expect(fig.getByRole('button',{name:'跟随讲解'})).toBeVisible()
  await expect(fig.locator('output')).toHaveText(/^1 \//)

  const replay=answer.getByRole('button',{name:/回看这步/}).first()
  await replay.hover()
  await expect(fig.locator('.lesson-mode .preview')).toContainText('预览：')
  await page.mouse.move(0,0)
  await expect(fig.locator('.lesson-mode .preview')).toHaveCount(0)
})

test('树视图可点选节点追问',async({page})=>{
  const answer=await openTurn(page,'tree')
  const fig=answer.locator('figure.steps-lesson')
  await fig.getByRole('button',{name:'B',exact:true}).click()
  await fig.getByRole('button',{name:'问节点 B'}).click()
  await expect(page.locator('.runtime-chat-row textarea')).toHaveValue(/节点 B/)
})

test('KMP next 表随帧联动',async({page})=>{
  const answer=await openTurn(page,'kmp')
  const fig=answer.locator('figure.steps-lesson')
  const next=fig.getByLabel('next 数组')
  await expect(next).toContainText('next[0]=-1')
  await expect(next.locator('span.active')).toHaveCount(1)
  await fig.getByLabel('下一步').click()
  await expect(next.locator('span.active')).toHaveCount(1)
})
