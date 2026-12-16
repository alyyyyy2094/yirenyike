export interface AnchorRect {
  left: number
  right: number
  top: number
  bottom: number
}

export interface PopoverSize {
  width: number
  height: number
}

export interface PopoverPlacement {
  left: number
  top: number
  placement: 'below' | 'above'
}

function clamp(value: number, min: number, max: number) {
  if (max < min) return min
  return Math.min(Math.max(value, min), max)
}

export function placeSelectionPopover(
  anchor: AnchorRect,
  size: PopoverSize,
  viewport: { width: number; height: number },
  gap = 10,
): PopoverPlacement {
  const margin = 8
  const width = Math.max(0, size.width)
  const height = Math.max(0, size.height)
  const center = (anchor.left + anchor.right) / 2
  const left = clamp(center - width / 2, margin, Math.max(margin, viewport.width - width - margin))
  const belowTop = anchor.bottom + gap
  const aboveTop = anchor.top - gap - height
  const fitsBelow = belowTop + height <= viewport.height - margin
  const fitsAbove = aboveTop >= margin
  if (fitsBelow) {
    return { left, top: belowTop, placement: 'below' }
  }
  if (fitsAbove) {
    return { left, top: aboveTop, placement: 'above' }
  }
  const spaceAbove = anchor.top - margin
  const spaceBelow = viewport.height - margin - anchor.bottom
  if (spaceAbove > spaceBelow) {
    return {
      left,
      top: clamp(aboveTop, margin, Math.max(margin, viewport.height - height - margin)),
      placement: 'above',
    }
  }
  return {
    left,
    top: clamp(belowTop, margin, Math.max(margin, viewport.height - height - margin)),
    placement: 'below',
  }
}
