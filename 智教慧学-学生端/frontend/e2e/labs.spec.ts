import { test, expect, type Locator, type Page } from '@playwright/test'
import { mockApi } from './mockApi'

async function dragSentence(page:Page, sentence: Locator) {
  await sentence.scrollIntoViewIfNeeded()
  const bounds = await sentence.evaluate(el=>{
    const range = document.createRange()
    range.selectNodeContents(el)
    const list = range.getClientRects()
    const first = list[0], last = list[list.length-1]
    return [first.left+1, first.top+first.height/2, last.right-1, last.top+last.height/2]
  })
  await page.mouse.move(bounds[0],bounds[1])
  await page.mouse.down()
  await page.mouse.move(bounds[2],bounds[3],{steps:12})
  await page.mouse.up()
}

for (const width of [390,1366]) {
  test('工作台实验室完整交互 '+width, async ({page}, info) => {
    await page.setViewportSize({width,height:844})
    await mockApi(page)
    await page.goto('/student/plan')
    await page.locator('.runtime-chat-row textarea').fill('保留草稿')
    await page.getByRole('button',{name:'实验室',exact:true}).click()
    const dialog = page.getByRole('dialog',{name:'算法实验室'})
    const click = (name:string) => dialog.getByRole('button',{name,exact:true}).click()
    const check = async (id:string) => {
      await expect(dialog.locator('[data-lab='+id+']')).toBeVisible()
      expect(await dialog.evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1)
    }
    await check('growth')
    const legendRows = await dialog.locator('.legend label').evaluateAll(labels=>new Set(labels.map(l=>l.getBoundingClientRect().top)).size)
    expect(legendRows).toBe(width > 640 ? 2 : 4)
    await page.screenshot({path:info.outputPath('growth.png')})
    await dialog.locator('input[type=range]').press('End')
    await expect(dialog.getByText('100,000,000')).toBeVisible()
    await dialog.getByRole('checkbox').first().uncheck()
    await click('猜下一步')
    await check('predict')
    await click('R')
    await expect(dialog.locator('.study-lab > output')).toContainText('还在后面')
    for (const letter of 'KMTR') await click(letter)
    await expect(dialog.locator('.study-lab > output')).toContainText('队列已空')
    await click('遍历对照')
    await check('compare')
    await click('下一步')
    await click('下一步')
    await expect(dialog.locator('.study-lab > output')).toContainText('不同')
    await page.screenshot({path:info.outputPath('compare.png')})
    await click('内存布局')
    await check('memory')
    await click('在 A 后插入 X')
    await expect(dialog.locator('.study-lab > output')).toContainText('后移')
    await click('递归栈')
    await check('recursion')
    await dialog.getByLabel('演示进度').press('End')
    await expect(dialog.locator('.study-lab > output')).toContainText('24')
    await click('代码跟踪')
    await check('code')
    await dialog.locator('select').selectOption('20')
    await dialog.getByLabel('演示进度').press('End')
    await expect(dialog.locator('.study-lab > output')).toContainText('没有找到')
    await click('哈希实验')
    await check('hash')
    await expect(dialog.locator('.study-lab > output')).toContainText('冲突 4')
    await dialog.locator('input[type=range]').press('End')
    await expect(dialog.locator('.study-lab > output')).toContainText('冲突 0')
    await click('拖拽建堆')
    await check('heap')
    if (width > 640) await dialog.locator('.heap button').first().dragTo(dialog.locator('.heap button').nth(1))
    else { await click('8'); await click('15') }
    await click('8')
    await click('9')
    await expect(dialog.locator('.study-lab > output')).toContainText('建堆成功')
    await click('知识关联')
    await check('map')
    await dialog.locator('.map').getByText('栈',{exact:true}).click()
    await expect(dialog.locator('.study-lab > output')).toContainText('后进先出')
    await click('划词追问')
    await dialog.getByRole('button',{name:/动手试试 · 代码跟踪/}).click()
    await check('code')
    await click('下一步')
    await click('收起实验')
    await click('二分查找')
    await expect(dialog.locator('.reading-pop')).toContainText('有序序列')
    await dialog.locator('.reading-pop').getByText('知识关联').click()
    await expect(dialog.locator('.reading-pop .map b')).toHaveText('二分查找')
    await click('关闭浮窗')
    const sentence = dialog.getByText('当查找范围为空时',{exact:false})
    await dragSentence(page,sentence)
    await expect(dialog.locator('.reading-pop')).toContainText('当查找范围为空时')
    await click('举个例子')
    await expect(dialog).not.toBeVisible()
    await expect(page.locator('.runtime-chat-row textarea')).toHaveValue(/保留草稿\s+关于.*查找范围为空.*举一个具体例子/)
  })
}

test('恢复真实消息结构时在段落间插入实验并保留代码和草稿', async ({page}) => {
  const url = '/learning/workspace/runtime'
  await mockApi(page,{
    [url+'/conversations/chat-lab']: {id:'chat-lab',title:'查找',revision:1,course_id:1},
    [url+'/turns']: [{message:'怎样查找？',revision:1,snapshot:{
      turn_id:'t-lab',conversation_id:'chat-lab',revision:1,status:'finished',artifacts:[],
      result:{response_text:'二分查找依赖有序区间。\n\n每次比较后排除一部分候选值。\n\n~~~\n递归\n~~~'},
    }}],
  })
  await page.goto('/student/plan?conversation_id=chat-lab')
  const answer = page.locator('.runtime-chat-message.assistant')
  await expect(answer.getByRole('button',{name:/动手试试/})).toHaveCount(1)
  await answer.getByRole('button',{name:/动手试试/}).click()
  await expect(answer.locator('[data-lab=code]')).toBeVisible()
  await expect(answer.locator('pre')).toHaveText(/递归/)
  await expect(answer.locator('pre button')).toHaveCount(0)
  await dragSentence(page,answer.getByText('每次比较后排除一部分候选值。'))
  await answer.getByRole('button',{name:'画图说明'}).click()
  await expect(page.locator('.runtime-chat-row textarea')).toHaveValue(/每次比较后排除一部分候选值。.*画图说明/)
})
