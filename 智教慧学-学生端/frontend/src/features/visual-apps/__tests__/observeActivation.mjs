// 仅供 Playwright 联调使用。只保留计数，不读取输入、快照正文或频道值。
export async function observeActivation(page, button, iframe, statePath) {
  const key = 'visualProbe_' + crypto.randomUUID()
  const handle = await button.evaluateHandle(node => {
    const counts = { down: 0, up: 0, click: 0 }
    const abort = new AbortController()
    for (const [type, name] of [['pointerdown','down'], ['pointerup','up'], ['click','click']]) {
      node.addEventListener(type, event => {
        if (event.isTrusted) counts[name]++
      }, { capture: true, signal: abort.signal })
    }
    const hit = { down: 0, up: 0, click: 0 }
    for (const [type, name] of [['pointerdown','down'], ['pointerup','up'], ['click','click']]) {
      document.addEventListener(type, event => {
        if (!event.isTrusted) return
        hit[name]++
        const rect = node.getBoundingClientRect()
        hit.inside = node.contains(event.target)
        hit.offset = [Math.round(event.clientX-rect.left), Math.round(event.clientY-rect.top)]
        hit.connected = node.isConnected
      }, { capture: true, signal: abort.signal })
    }
    return { counts, abort, hit }
  })
  await iframe.evaluate((node, key) => {
    const abort = new AbortController()
    const counter = { messages: 0, abort }
    window[key] = counter
    window.addEventListener('message', event => {
      if (event.source === node.contentWindow && event.data?.type === 'stateChanged') counter.messages++
    }, { signal: abort.signal })
  }, key)
  let puts = 0
  const request = req => {
    if (req.method() === 'PUT' && new URL(req.url()).pathname.endsWith(statePath)) puts++
  }
  page.on('request', request)
  return async () => {
    page.off('request', request)
    const result = await handle.evaluate(({ counts, abort, hit }) => {
      abort.abort()
      return { buttons: counts, hit }
    }).catch(() => null)
    await handle.dispose().catch(() => {})
    const messages = await page.evaluate(key => {
      const counter = window[key]
      if (!counter) return null
      counter.abort.abort()
      delete window[key]
      return counter.messages
    }, key).catch(() => null)
    return { ...result, messages, puts }
  }
}

// 在顶层视口核对跨帧坐标，连续三帧稳定后仅发出一次真实鼠标点击。
export async function clickStable(page, target, record = () => {}) {
  await target.click({trial:true})
  let previous, stable = 0
  for (let i=0; i<90; i++) {
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => resolve())))
    const box = await target.boundingBox()
    if (!box) throw Error('按钮已离开视口')
    const key = JSON.stringify(box)
    stable = key === previous ? stable+1 : 0
    previous = key
    if (stable < 2) continue
    const x = box.x + box.width/2, y = box.y + box.height/2
    record({x,y,frames:i+1})
    await page.mouse.click(x,y)
    return
  }
  throw Error('按钮位置持续变化')
}
