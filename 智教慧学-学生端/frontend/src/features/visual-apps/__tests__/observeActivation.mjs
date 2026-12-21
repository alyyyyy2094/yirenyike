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
    return { counts, abort }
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
    const buttons = await handle.evaluate(({ counts, abort }) => {
      abort.abort()
      return counts
    }).catch(() => null)
    await handle.dispose().catch(() => {})
    const messages = await page.evaluate(key => {
      const counter = window[key]
      if (!counter) return null
      counter.abort.abort()
      delete window[key]
      return counter.messages
    }, key).catch(() => null)
    return { buttons, messages, puts }
  }
}
