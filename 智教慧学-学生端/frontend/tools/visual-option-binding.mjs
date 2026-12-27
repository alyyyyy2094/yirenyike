// 离线试验。调用方给出明确的可见名称，不猜测操作语义。
export async function selectUniqueLabel(control, label) {
  if (!label || await control.count() !== 1 || !await control.isVisible()) return false
  const match = await control.evaluate((el, label) => {
    if (el.tagName !== 'SELECT' || el.multiple || el.matches(':disabled')) return null
    const options = Array.from(el.options)
    const found = options.filter(o => o.label === label)
    if (found.length !== 1) return null
    const [option] = found
    if (option.matches(':disabled') || option.closest('[hidden]') ||
        options.some(o => o !== option && o.value === option.value)) return null
    return { label, value: option.value }
  }, label)
  if (!match) return false
  // 结构化匹配避免字符串同时命中另一个选项的 value。变更事件可能重建选项。
  await control.selectOption(match)
  return control.evaluate((el, target) => {
    const selected = el.selectedOptions[0]
    return !el.multiple && !el.matches(':disabled') && selected?.label === target.label &&
      selected.value === target.value && !selected.matches(':disabled') && !selected.closest('[hidden]') &&
      Array.from(el.options).every(o => o === selected ||
        (o.label !== target.label && o.value !== target.value))
  }, match)
}
