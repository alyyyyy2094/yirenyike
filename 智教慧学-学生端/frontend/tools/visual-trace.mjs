// 离线沙箱原型。固定轨迹按需缓存，交互轨迹从初态重放当前分支的输入。
export function playTrace(steps, render) {
  const limit = 256
  const frames = []
  const interactive = typeof steps.applyInput === 'function'
  let inputs = []
  let index = 0

  function replay(actions) {
    let state = structuredClone(steps.initial)
    for (const input of actions) {
      if (typeof input !== 'string' || input.length > 64) return
      state = steps.applyInput(state, input)
      if (!state) return
    }
    return { ...state, inputs: [...actions] }
  }

  function frame(target) {
    while (frames.length <= target) {
      const step = steps.next()
      if (step.done) break
      frames.push(structuredClone(step.value))
    }
    if (!frames.length) throw Error('缺少初态')
    return frames[target]
  }

  function show(target, saved, actions = inputs) {
    if (!Number.isSafeInteger(target) || target < 0 || target >= limit) return
    if (interactive && (!Array.isArray(actions) || actions.length !== target)) return
    const state = interactive ? replay(actions) : frame(target)
    if (!state) return
    const snapshot = { ...state, index: target }
    if (saved && (Object.keys(saved).length !== Object.keys(snapshot).length ||
        Object.keys(snapshot).some(key => JSON.stringify(saved[key]) !== JSON.stringify(snapshot[key])))) return
    index = target
    if (interactive) inputs = state.inputs
    render(structuredClone(snapshot))
    LearningUI.stateChanged(structuredClone(snapshot))
  }

  document.querySelector('#next').onclick = () =>
    show(index + 1, null, interactive ? [...inputs, steps.read()] : inputs)
  document.querySelector('#back').onclick = () => show(Math.max(0, index - 1), null, inputs.slice(0, -1))
  document.querySelector('#reset').onclick = () => show(0, null, [])
  LearningUI.on('restore', saved => {
    if (saved && (!interactive || Array.isArray(saved.inputs))) show(saved.index, saved, saved.inputs)
  })
  show(0)
}
