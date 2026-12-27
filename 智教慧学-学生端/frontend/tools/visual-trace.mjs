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
  const batch = steps.batch === true
  if (batch && (fixed || !interactive || typeof steps.read !== 'function' ||
      steps.initial?.done !== false)) throw Error('批量入口无效')
  let inputs = []
  let index = 0
  let notice
  const encoder = new TextEncoder()

  function advance(state, input) {
    if (typeof input !== 'string' || input.length > 64 || (batch && state.done)) return
    const next = steps.applyInput(state, input)
    if (next && (!batch || typeof next.done === 'boolean')) return next
  }

  function replay(actions) {
    let state = structuredClone(steps.initial)
    for (const input of actions) {
      state = advance(state, input)
      if (!state) return
    }
    return state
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
    commit(state, target, actions, saved)
  }

  function commit(state, target, actions, saved) {
    const snapshot = { ...state, index: target }
    if (interactive) snapshot.inputs = [...actions]
    if (fixed) snapshot.done = target === fixed.length
    if (saved && (Object.keys(saved).length !== Object.keys(snapshot).length ||
        Object.keys(snapshot).some(key => JSON.stringify(saved[key]) !== JSON.stringify(snapshot[key])))) return
    // 与宿主 validSnapshot 的 UTF-8 限额一致。拒绝整次提交，不截断恢复历史。
    if (encoder.encode(JSON.stringify(snapshot)).length > 16384) {
      if (!notice) {
        notice = document.createElement('p')
        notice.setAttribute('role', 'alert')
        notice.textContent = '状态超过 16 KiB，本次操作未生效。请缩短输入或减少步骤。'
        document.body.append(notice)
      }
      return
    }
    notice?.remove()
    notice = undefined
    index = target
    if (interactive) inputs = snapshot.inputs
    render(structuredClone(snapshot))
    if (fixed || batch) document.querySelector('#next').disabled = snapshot.done
    LearningUI.stateChanged(structuredClone(snapshot))
  }

  // 在局部副本中一次重放前缀，批量失败时不提交半途状态。
  function progress(all) {
    const actions = [...inputs]
    let state = replay(actions)
    if (!state || state.done) return
    do {
      if (actions.length >= limit - 1) return
      const input = steps.read(structuredClone(state))
      state = advance(state, input)
      if (!state) return
      actions.push(input)
    } while (all && !state.done)
    commit(state, actions.length, actions)
  }

  const next = document.querySelector('#next')
  if (interactive && !fixed && !batch) {
    // 旧入口保持无参调用。并列操作只在提交时读取控件，恢复时仅重放历史字符串。
    const submit = input => show(index + 1, null, [...inputs, input])
    if (next) next.onclick = () => submit(steps.read())
    else {
      const actions = [...document.querySelectorAll('button[data-trace]')]
      if (!actions.length) throw Error('缺少操作按钮')
      if (actions.some(b => !b.dataset.trace.trim() || ['back', 'reset'].includes(b.id))) {
        throw Error('操作按钮无效')
      }
      for (const button of actions) {
        const action = button.dataset.trace
        button.onclick = () => submit(steps.read(action))
      }
    }
  } else {
    next.onclick = batch ? () => progress(false) : () => show(index + 1, null, inputs)
  }
  document.querySelector('#back').onclick = () => show(Math.max(0, index - 1), null, inputs.slice(0, -1))
  document.querySelector('#reset').onclick = () => show(0, null, [])
  if (fixed || batch) {
    const runAll = document.querySelector('#runAll')
    if (runAll) runAll.onclick = batch ? () => progress(true) : () => show(fixed.length)
  }
  LearningUI.on('restore', saved => {
    if (saved && (!interactive || Array.isArray(saved.inputs))) show(saved.index, saved, saved.inputs)
  })
  show(0)
}
