// SPDX-License-Identifier: GPL-3.0-or-later
// Board geometry without React: zoom limits and steps, resizing a frame from any side, fitting a frame to what's in it.
// Tests: tests/boardgeom.test.ts.

export interface Box { x: number; y: number; w: number; h: number }

export const MIN_ZOOM = .05  // a big board fits on a phone screen
export const MAX_ZOOM = 8
// zoom buttons and keys: 10% steps from 20% to 200%, then 25% of the current zoom (10% steps would crawl at 800%);
// below 20% the steps are multiplicative too (20, 16, 12.8, ...), so the way down to 5% takes a few taps, not one
export const stepZoom = (z: number, dir: 1 | -1): number => {
  let n: number
  if (dir > 0) n = z < .2 - 1e-6 ? Math.min(.2, z * 1.25) : z < 2 - 1e-6 ? z + .1 : z * 1.25
  else n = z <= .2 + 1e-6 ? z / 1.25 : z <= 2 + 1e-6 ? Math.max(.2, z - .1) : Math.max(2, z / 1.25)
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, +n.toFixed(3)))
}

export const FRAME_MIN = { w: 160, h: 120 }
/** A frame dragged by one of its handles: edge lists the sides that move ('n', 's', 'e', 'w', or two of them for a
 *  corner). The opposite sides stay put; a frame never gets smaller than FRAME_MIN. snap rounds to the grid. */
export function resizeRect(of: Box, edge: string, dx: number, dy: number, snap: (v: number) => number = v => v): Box {
  let { x, y, w, h } = of
  const r = of.x + of.w, b = of.y + of.h
  if (edge.includes('e')) w = Math.max(FRAME_MIN.w, snap(of.w + dx))
  if (edge.includes('s')) h = Math.max(FRAME_MIN.h, snap(of.h + dy))
  if (edge.includes('w')) { x = Math.min(r - FRAME_MIN.w, snap(of.x + dx)); w = r - x }
  if (edge.includes('n')) { y = Math.min(b - FRAME_MIN.h, snap(of.y + dy)); h = b - y }
  return { x: Math.round(x), y: Math.round(y), w: Math.round(w), h: Math.round(h) }
}

/** "Fit to photos": the frame around what's in it (photos, notes, inner frames), with room for the name bar on top.
 *  null when there's nothing inside. */
export function fitFrame(contents: Box[], pad = 30, top = 44): Box | null {
  if (!contents.length) return null
  const x0 = Math.min(...contents.map(c => c.x)), y0 = Math.min(...contents.map(c => c.y))
  const x1 = Math.max(...contents.map(c => c.x + c.w)), y1 = Math.max(...contents.map(c => c.y + c.h))
  const x = Math.round(x0 - pad), y = Math.round(y0 - top)
  return { x, y, w: Math.max(FRAME_MIN.w, Math.round(x1 + pad - x)), h: Math.max(FRAME_MIN.h, Math.round(y1 + pad - y)) }
}
