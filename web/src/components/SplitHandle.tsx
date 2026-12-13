// SPDX-License-Identifier: GPL-3.0-or-later
// The grab handle between a photo and its panel of controls on the phone (src/phonesplit.ts,
// docs/phone-resizable-split.md). Drag it up or down; the share is remembered per screen. Two quick taps put back the
// default; ↑ ↓ Home End work when it has focus.
import { useRef, useState } from 'react'
import { clampSplit, dragSplit, keySplit, readSplit, SPLIT_MAX, SPLIT_MIN, SPLIT_TAP_PX } from '../phonesplit'

const K = (screen: string) => 'lpl.phone.split.' + screen
const load = (screen: string, def: number) => { try { return readSplit(localStorage.getItem(K(screen)), def) } catch { return clampSplit(def) } }
const save = (screen: string, f: number) => { try { localStorage.setItem(K(screen), f.toFixed(3)) } catch { /* ignore */ } }

/** The photo's share of `area`'s height for this screen, and the handle that changes it. Put the handle between the
 *  photo (style `{ flex: '0 0 ' + pct }`) and the panel (flex 1), all three in `area`, a flex column. */
export function usePhoneSplit(screen: string, def: number) {
  const area = useRef<HTMLDivElement>(null)
  const [split, setSplit] = useState(() => load(screen, def))
  const [dragging, setDragging] = useState(false)
  const drag = useRef<{ id: number; y: number; start: number; h: number; moved: boolean } | null>(null)
  const lastTap = useRef(0)
  const set = (f: number, keep = true) => { const v = clampSplit(f); setSplit(v); if (keep) save(screen, v) }

  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0 && e.pointerType === 'mouse') return
    const h = area.current?.getBoundingClientRect().height ?? 0
    drag.current = { id: e.pointerId, y: e.clientY, start: split, h, moved: false }
    try { e.currentTarget.setPointerCapture(e.pointerId) } catch { /* ignore */ }
    setDragging(true)
  }
  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    const dy = e.clientY - d.y
    if (!d.moved && Math.abs(dy) < SPLIT_TAP_PX) return
    d.moved = true
    set(dragSplit(d.start, dy, d.h), false)
  }
  const onPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    drag.current = null
    setDragging(false)
    if (d.moved) { set(dragSplit(d.start, e.clientY - d.y, d.h)); lastTap.current = 0; return }
    const now = Date.now()
    if (now - lastTap.current < 350) { set(def); lastTap.current = 0 } else lastTap.current = now
  }
  const onPointerCancel = () => {
    const d = drag.current
    drag.current = null
    setDragging(false)
    if (d?.moved) save(screen, split)
  }
  const onKeyDown = (e: React.KeyboardEvent) => {
    const n = keySplit(split, e.key)
    if (n != null) { e.preventDefault(); set(n) }
  }

  const handle = (
    <div className={'psplit' + (dragging ? ' on' : '')} role="separator" aria-orientation="horizontal" tabIndex={0}
      aria-label="Drag up or down to resize the photo and the panel. Double tap to reset"
      aria-valuemin={Math.round(SPLIT_MIN * 100)} aria-valuemax={Math.round(SPLIT_MAX * 100)} aria-valuenow={Math.round(split * 100)}
      onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerCancel}
      onKeyDown={onKeyDown}>
      <span className="psplit-grip" />
    </div>
  )
  return { area, split, pct: (split * 100).toFixed(2) + '%', handle, dragging }
}
