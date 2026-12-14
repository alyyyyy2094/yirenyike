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
