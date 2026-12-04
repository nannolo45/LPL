// SPDX-License-Identifier: GPL-3.0-or-later
// Drag to select, as in Android's gallery apps (docs/phone-drag-select.md): a long press on a photo selects it,
// and without lifting the finger, dragging over other photos selects every photo from the first one to the one
// under the finger (dragging back shrinks the range). A drag that starts on a photo that was already selected
// takes the range out of the selection instead. Pure logic, tests: tests/dragselect.test.ts.

export type DragMode = 'add' | 'remove'

/** What a drag starting on `id` does: take out, when it starts on a selected photo while selecting; else add. */
export function dragModeFor(selecting: boolean, sel: readonly number[], id: number): DragMode {
  return selecting && sel.includes(id) ? 'remove' : 'add'
}

/** The selection while dragging: `base` is the selection when the drag started; the photos from `start` to `cur`
 *  (both included, in the order shown) join it (add) or leave it (remove). Photos outside the range keep their state
 *  from `base`, so dragging back gives them back. Unknown ids: the range is just the start photo. */
export function dragRange(order: readonly number[], base: readonly number[], start: number, cur: number, mode: DragMode): number[] {
  const a = order.indexOf(start), b0 = order.indexOf(cur), b = b0 < 0 ? a : b0
  const range = a < 0 ? [start] : order.slice(Math.min(a, b), Math.max(a, b) + 1)
  const r = new Set(range)
  if (mode === 'remove') return base.filter(id => !r.has(id))
  const have = new Set(base)
  return [...base, ...range.filter(id => !have.has(id))]
}

/** Auto-scroll near the top or bottom edge of the scrolled box: pixels per frame (negative: up). `y` is the finger,
 *  `top`/`bottom` the box's edges, all in screen pixels. Faster the closer to (or the further past) the edge. */
export function edgeSpeed(y: number, top: number, bottom: number, edge = 64, max = 22): number {
  if (bottom - top < edge * 2) edge = Math.max(8, (bottom - top) / 4)
  if (y < top + edge) return -Math.round(max * Math.min(1, (top + edge - y) / edge))
  if (y > bottom - edge) return Math.round(max * Math.min(1, (y - (bottom - edge)) / edge))
  return 0
}
