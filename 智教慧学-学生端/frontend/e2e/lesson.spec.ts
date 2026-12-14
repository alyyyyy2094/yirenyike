import { test, expect, type Page } from '@playwright/test'
import { mockApi } from './mockApi'
import samples from '../../tests/fixtures/teaching_visuals/v1/samples.json' with { type: 'json' }

async function openTurn(page:Page, key:'partition'|'duplicates'|'traversal'|'knowledge') {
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
    await page.reload()
    await expect(fig.locator('.held')).toHaveText('6')
  })
  test('同图对照使用原始节点 '+width,async({page},info)=>{
    await page.setViewportSize({width,height:844})
    const answer=await openTurn(page,'traversal')
    const fig=answer.getByLabel('同图遍历对照')
    await fig.getByLabel('下一步').click()
    await fig.getByLabel('下一步').click()
    await expect(fig.locator('p')).toContainText('广度优先取出 N，深度优先访问 M')
    await fig.screenshot({path:info.outputPath('traversal.png')})
    await fig.getByRole('button',{name:'回看 bfs 访问 K'}).click()
    await expect(fig.locator('p')).toContainText('第 1 次')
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
