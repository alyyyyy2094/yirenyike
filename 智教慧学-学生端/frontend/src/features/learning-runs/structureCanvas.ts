export interface CanvasNode {
  id: string
  x: number
  y: number
}

export type ChildSide = 'left' | 'right'

export interface CanvasLink {
  id: number
  source: string
  target: string
  weight: number
  side?: ChildSide
}
