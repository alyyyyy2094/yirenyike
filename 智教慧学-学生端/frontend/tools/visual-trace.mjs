// 离线沙箱原型。固定轨迹按需缓存，交互轨迹从初态重放当前分支的输入。
export function playTrace(steps, render) {
  const limit = 256
  const frames = []
  const interactive = typeof steps.applyInput === 'function'
  // 固定序列按原字符串重放，避免页面另存游标或把步号当成算法指令。
  let fixed
  if (Object.hasOwn(steps, 'fixedInputs')) {
    if (!interactive || 'read' in steps || !Array.isArray(steps.fixedInputs) ||
        !steps.fixedInputs.length || steps.fixedInputs.length >= limit) throw Error('固定输入序列无效')
    fixed = [...steps.fixedInputs]
    if (fixed.some(v => typeof v !== 'string' || v.length > 64)) throw Error('固定操作无效')
  }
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
    if (fixed) {
      if (target > fixed.length) return
      actions = fixed.slice(0, target)
    }
    if (interactive && (!Array.isArray(actions) || actions.length !== target)) return
    const state = interactive ? replay(actions) : frame(target)
    if (!state) return
    const snapshot = { ...state, index: target }
    if (fixed) snapshot.done = target === fixed.length
    if (saved && (Object.keys(saved).length !== Object.keys(snapshot).length ||
        Object.keys(snapshot).some(key => JSON.stringify(saved[key]) !== JSON.stringify(snapshot[key])))) return
    index = target
    if (interactive) inputs = state.inputs
    render(structuredClone(snapshot))
    if (fixed) document.querySelector('#next').disabled = snapshot.done
    LearningUI.stateChanged(structuredClone(snapshot))
  }

  document.querySelector('#next').onclick = () =>
    show(index + 1, null, interactive && !fixed ? [...inputs, steps.read()] : inputs)
  document.querySelector('#back').onclick = () => show(Math.max(0, index - 1), null, inputs.slice(0, -1))
  document.querySelector('#reset').onclick = () => show(0, null, [])
  if (fixed) {
    const runAll = document.querySelector('#runAll')
    if (runAll) runAll.onclick = () => show(fixed.length)
  }
  LearningUI.on('restore', saved => {
    if (saved && (!interactive || Array.isArray(saved.inputs))) show(saved.index, saved, saved.inputs)
  })
  show(0)
}
