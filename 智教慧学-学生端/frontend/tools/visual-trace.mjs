// 离线沙箱原型。只消费本页可信生成器，按需缓存已访问的步骤。
export function playTrace(steps, render) {
  const limit = 256
  const frames = []
  let index = 0

  function show(target, saved) {
    if (target >= limit) return
    while (frames.length <= target) {
      const step = steps.next()
      if (step.done) break
      frames.push(structuredClone(step.value))
    }
    if (!frames.length) throw Error('缺少初态')
    const next = Math.min(target, frames.length - 1)
    const snapshot = { ...frames[next], index: next }
    if (saved && (next !== target || Object.keys(saved).length !== Object.keys(snapshot).length ||
        Object.keys(snapshot).some(key => JSON.stringify(saved[key]) !== JSON.stringify(snapshot[key])))) return
    index = next
    render(structuredClone(snapshot))
    LearningUI.stateChanged(snapshot)
  }

  document.querySelector('#next').onclick = () => show(index + 1)
  document.querySelector('#back').onclick = () => show(Math.max(0, index - 1))
  document.querySelector('#reset').onclick = () => show(0)
  LearningUI.on('restore', saved => {
    if (Number.isSafeInteger(saved?.index) && saved.index >= 0) show(saved.index, saved)
  })
  show(0)
}
