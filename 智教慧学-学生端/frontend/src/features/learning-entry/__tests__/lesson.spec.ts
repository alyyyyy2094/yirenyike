import { expect, it } from 'vitest'
import samples from '../../../../../tests/fixtures/teaching_visuals/v1/samples.json'
import { matchFrame } from '../lesson/anchor'
import { layout } from '../lesson/layout'

const {response_text:text,artifacts,render_hints:hints} = samples.partition.result
const tools = artifacts.map(a=>({id:a.artifact_id,label:'演算',type:a.type,algorithm:a.data.algorithm,raw:a.data}))

it('共用后端样本只消费一次产物，标题和正文完整',()=>{
  const blocks = layout(text,tools,hints)
  expect(blocks.map(b=>b.text).join('')).toEqual(text)
  expect(blocks.map(b=>b.diagram?.kind)).toEqual([undefined,'partition',undefined])
  expect(blocks.flatMap(b=>b.tools)).toEqual(tools)
})

it('跨语言偏移按码点计算',()=>{
  const input = '🌳'+text
  const lesson = {...hints.lesson, length:hints.lesson.length+1,after:hints.lesson.after+1}
  expect(layout(input,tools,{lesson})[1].diagram?.kind).toBe('partition')
})

it('未知版本、过期 ID 或损坏帧均可回退且不丢文字',()=>{
  const scene = hints.lesson.visuals[0]
  for (const patch of [{version:2},{after:-1},{visuals:[{...scene,artifact_id:'missing'}]},
    {visuals:[{...scene,frames:[{slots:[]}]}]},{visuals:[null]}]) {
    const blocks=layout(text,tools,{lesson:{...hints.lesson,...patch}})
    expect(blocks.some(b=>b.diagram)).toBe(false)
    expect(blocks.flatMap(b=>b.tools)).toEqual(tools)
    expect(blocks.map(b=>b.text).join('')).toBe(text)
  }
})

it('纯文字偏好保留来源并隐藏演示',()=>{
  const link={id:'ref',label:'材料',type:'find_reference'}
  expect(layout(text,[...tools,link],{text_only:true})[0].tools).toEqual([link])
})

it('只回看与当前数据一致且唯一的填坑动作',()=>{
  const scene = layout(text,tools,hints)[1].diagram!
  expect(matchFrame(scene,'找到 1，填入左坑 0')).toBe(2)
  expect(matchFrame(scene,'找到 11，填入左坑 0')).toBeUndefined()
  expect(matchFrame(scene,'1 填入左坑，8 填入右坑')).toBeUndefined()
})

it('v2 多段布局连续覆盖正文并把文本块指回视图',()=>{
  const trav = samples.traversal.result
  const two = [{id:'trav-1',label:'遍历',type:'simulate_example',algorithm:'bfs',raw:trav.artifacts[0].data}]
  const travScene = {...trav.render_hints.lesson.visuals[0],artifact_id:'trav-1'}
  const text2 = '先取出枢轴 6。\n\n把 1 填入左边。\n\n从 K 访问 L。'
  const chars = Array.from(text2)
  const view = {
    version:2, length:chars.length, after:chars.indexOf('把'),
    visuals:[hints.lesson.visuals[0], travScene],
    blocks:[
      {id:'p0',kind:'text',start:0,end:chars.indexOf('把')},
      {id:'v0',kind:'visual',visual:0},
      {id:'p1',kind:'text',start:chars.indexOf('把'),end:chars.indexOf('从')},
      {id:'v1',kind:'visual',visual:1},
      {id:'p2',kind:'text',start:chars.indexOf('从'),end:chars.length},
    ],
    links:[
      {block_id:'p0',visual_id:'v0',frame_id:'p0',entities:[]},
      {block_id:'p1',visual_id:'v1',frame_id:'t0',entities:[]},
    ],
  }
  const blocks = layout(text2,[...tools,...two],{lesson:view})
  expect(blocks.map(b=>b.text).join('')).toBe(text2)
  expect(blocks.filter(b=>b.diagram).map(b=>b.diagram?.kind)).toEqual(['partition','traversal'])
  expect(blocks.find(b=>b.key==='p0')?.visualId).toBe(blocks.find(b=>b.diagram)?.key)
  expect(blocks.find(b=>b.key==='p1')?.visualId).toBe(blocks.filter(b=>b.diagram)[1]?.key)
})

it('v2 缺口、错序或越界范围整体回退',()=>{
  const view = {
    version:2, length:Array.from(text).length, visuals:[hints.lesson.visuals[0]],
    blocks:[{id:'p0',kind:'text',start:1,end:Array.from(text).length}],
  }
  expect(layout(text,tools,{lesson:view}).map(b=>b.text).join('')).toBe(text)
  expect(layout(text,tools,{lesson:view}).some(b=>b.diagram)).toBe(false)
})

it('最短路径与完整快排视图可渲染并校验帧',()=>{
  const pathText='从 A 出发。'
  const pathScene={
    kind:'path',artifact_id:'path-1',method:'dijkstra',directed:true,
    nodes:['A','B','D'],edges:[{source:'A',target:'B',weight:6},{source:'B',target:'D',weight:2}],
    start:'A',target:'D',routes:{D:['A','B','D']},distance:8,distances:{A:0,B:6,D:8},
    ties:{D:[{via:'B',route:['A','B','D'],distance:8,primary:true}]},
    frames:[{id:'p0',selected:null,distances:{A:0,B:null,D:null},predecessors:{},changed:[],label:'初始化',line:0}],
    code:{template:'dijkstra',version:'1',label:'Dijkstra',lines:['dist[start] = 0']},
  }
  const pathTool={id:'path-1',label:'路径',type:'simulate_example',algorithm:'shortest_path',raw:{steps:[{}],parameters:{}}}
  const pathBlocks=layout(pathText,[pathTool],{lesson:{version:1,after:Array.from(pathText).length,length:Array.from(pathText).length,visuals:[pathScene]}})
  expect(pathBlocks.some(b=>b.diagram?.kind==='path')).toBe(true)

  const sortText='开始排序。'
  const sortScene={
    kind:'quicksort',artifact_id:'sort-1',values:[3,1,2],
    frames:[{id:'q0',slots:[0,1,2],array:[3,1,2],lo:0,hi:2,label:'开始',note:'开始',sorting:[[0,2]],done:[],phase:'partition',line:0}],
    code:{template:'quick_sort.pit',version:'1',label:'快排',lines:['quick_sort(A)']},
  }
  const sortTool={id:'sort-1',label:'排序',type:'simulate_example',algorithm:'quick_sort',raw:{steps:[{}],parameters:{}}}
  const sortBlocks=layout(sortText,[sortTool],{lesson:{version:1,after:Array.from(sortText).length,length:Array.from(sortText).length,visuals:[sortScene]}})
  expect(sortBlocks.some(b=>b.diagram?.kind==='quicksort')).toBe(true)
})

it('steps 视图携带已审核代码与帧行号',()=>{
  const result = samples.search.result
  const tools = result.artifacts.map(a=>({id:a.artifact_id,label:'演算',type:a.type,
    algorithm:(a.data as Record<string,unknown>).algorithm as string,raw:a.data}))
  const scene = layout(result.response_text,tools,result.render_hints)
    .find(block=>block.diagram?.kind==='steps')?.diagram
  expect(scene?.kind).toBe('steps')
  if (scene?.kind!=='steps') return
  expect(scene.code?.template).toBe('binary_search')
  expect(scene.frames.some(frame=>typeof frame.line==='number')).toBe(true)
})

it('steps 代码或行号损坏时整体回退且不丢正文',()=>{
  const result = samples.search.result
  const tools = result.artifacts.map(a=>({id:a.artifact_id,label:'演算',type:a.type,
    algorithm:(a.data as Record<string,unknown>).algorithm as string,raw:a.data}))
  const visual = {...result.render_hints.lesson.visuals[0],
    code:{...result.render_hints.lesson.visuals[0].code,lines:[]}}
  const blocks = layout(result.response_text,tools,{lesson:{...result.render_hints.lesson,visuals:[visual]}})
  expect(blocks.some(block=>block.diagram)).toBe(false)
  expect(blocks.map(block=>block.text).join('')).toBe(result.response_text)
})

it('未知版本、缺字段、未知视觉类型和 steps 坏帧整体回退',()=>{
  const result = samples.search.result
  const tools = result.artifacts.map(a=>({id:a.artifact_id,label:'演算',type:a.type,
    algorithm:(a.data as Record<string,unknown>).algorithm as string,raw:a.data}))
  const scene = result.render_hints.lesson.visuals[0]
  const patches = [
    {lesson:{...result.render_hints.lesson,version:99}},
    {lesson:{version:2,after:0,visuals:[scene]}},
    {lesson:{version:1,length:result.render_hints.lesson.length,visuals:[{...scene,kind:'unknown'}]}},
    {lesson:{version:1,length:result.render_hints.lesson.length,
      visuals:[{...scene,frames:scene.frames.map(frame=>({...frame,note:undefined}))}]}},
  ]
  for (const hints of patches) {
    const blocks = layout(result.response_text,tools,hints)
    expect(blocks.some(block=>block.diagram)).toBe(false)
    expect(blocks.map(block=>block.text).join('')).toBe(result.response_text)
  }
})

it('没有 render_hints 时继续按旧版正文和工具展示',()=>{
  const result = samples.legacy.result
  const blocks = layout(result.response_text,[],undefined)
  expect(blocks.map(block=>block.text).join('')).toBe(result.response_text)
  expect(blocks.some(block=>block.diagram)).toBe(false)
})

it('generated 视觉按 v2 锚点投影并校验 HTML',()=>{
  const text='前面一段。\n\n看 i=4：ababa 的前缀 aba 和后缀 aba 相等。\n\n最后一段。'
  const tools=[{ id:'gv-1', type:'generated_visual', label:'互动图示', raw:{
    schema_version:'generated-visual.v1', title:'动手试试：推 next 数组',
    html:'<div>ababa</div><script>window.x=1</script>', height:320,
    default_open:true, illustrative:false, anchor_quote:'看 i=4：ababa 的前缀 aba 和后缀 aba 相等。',
  } }]
  const chars=Array.from(text)
  const boundary=text.indexOf('最后一段。')
  const hints={lesson:{
    version:2, after:boundary, length:chars.length,
    visuals:[{kind:'generated', artifact_id:'gv-1', title:'动手试试：推 next 数组',
      height:320, default_open:true, illustrative:false,
      anchor_quote:'看 i=4：ababa 的前缀 aba 和后缀 aba 相等。'}],
    blocks:[
      {id:'p0',kind:'text',start:0,end:boundary},
      {id:'v0',kind:'visual',visual:0},
      {id:'p1',kind:'text',start:boundary,end:chars.length},
    ],
    links:[],
  }}
  const blocks=layout(text,tools,hints)
  expect(blocks.map(b=>b.text).join('')).toBe(text)
  const generated=blocks.find(b=>b.generated)
  expect(generated?.generated?.title).toBe('动手试试：推 next 数组')
  expect(generated?.generated?.defaultOpen).toBe(true)
  expect(generated?.tools).toEqual([])
})

it('generated HTML 损坏时回退正文不丢内容',()=>{
  const text='前面一段。\n\n看 i=4：ababa。\n\n最后一段。'
  const tools=[{ id:'gv-1', type:'generated_visual', label:'互动图示', raw:{
    schema_version:'generated-visual.v1', title:'坏图', html:'<html><body>bad</body></html>',
    height:320, default_open:true, illustrative:false,
  } }]
  const chars=Array.from(text)
  const boundary=text.indexOf('最后一段。')
  const blocks=layout(text,tools,{lesson:{
    version:2, after:boundary, length:chars.length,
    visuals:[{kind:'generated', artifact_id:'gv-1', title:'坏图', height:320, default_open:true}],
    blocks:[
      {id:'p0',kind:'text',start:0,end:boundary},
      {id:'v0',kind:'visual',visual:0},
      {id:'p1',kind:'text',start:boundary,end:chars.length},
    ],
  }})
  expect(blocks.some(b=>b.generated)).toBe(false)
  expect(blocks.map(b=>b.text).join('')).toBe(text)
})
