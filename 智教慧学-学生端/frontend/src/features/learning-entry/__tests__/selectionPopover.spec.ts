import { describe, expect, it } from 'vitest'
import { placeSelectionPopover } from '../selectionPopover'

describe('placeSelectionPopover', () => {
  it('places below the selection when there is room', () => {
    const result = placeSelectionPopover(
      { left: 100, right: 200, top: 80, bottom: 100 },
      { width: 240, height: 80 },
      { width: 800, height: 600 },
    )
    expect(result.placement).toBe('below')
    expect(result.top).toBe(110)
    expect(result.left).toBe(30)
  })

  it('flips above when the selection is near the bottom edge', () => {
    const result = placeSelectionPopover(
      { left: 100, right: 200, top: 560, bottom: 580 },
      { width: 240, height: 80 },
      { width: 800, height: 600 },
    )
    expect(result.placement).toBe('above')
    expect(result.top).toBe(470)
    expect(result.top + 80).toBeLessThanOrEqual(560)
  })

  it('clamps horizontally inside the viewport', () => {
    const leftEdge = placeSelectionPopover(
      { left: 0, right: 30, top: 100, bottom: 120 },
      { width: 240, height: 80 },
      { width: 800, height: 600 },
    )
    expect(leftEdge.left).toBe(8)
    const rightEdge = placeSelectionPopover(
      { left: 770, right: 800, top: 100, bottom: 120 },
      { width: 240, height: 80 },
      { width: 800, height: 600 },
    )
    expect(rightEdge.left + 240).toBeLessThanOrEqual(792)
  })

  it('keeps the popover clear of the selected text vertically', () => {
    const anchor = { left: 100, right: 220, top: 240, bottom: 270 }
    const result = placeSelectionPopover(
      anchor, { width: 260, height: 120 }, { width: 800, height: 600 },
    )
    expect(result.top >= anchor.bottom || result.top + 120 <= anchor.top).toBe(true)
  })
})
