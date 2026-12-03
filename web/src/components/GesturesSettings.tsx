// SPDX-License-Identifier: GPL-3.0-or-later
// Settings › Gestures: what a tap, a double tap and a long press do, per view (src/gestures.ts). On this device only.
import { useEffect, useState } from 'react'
import { useStore } from '../store'
import { GESTURES, GESTURE_WORD, gestureIn, onGestures, readGestures, resetGestures, setGesture } from '../gestures'

export function GesturesSettings() {
  const s = useStore()
  const [, bump] = useState(0)
  useEffect(() => onGestures(() => bump(n => n + 1)), [])
  const stored = readGestures()
  const list = GESTURES.filter(g => s.isMobile || !g.phoneOnly)
  const views = Array.from(new Set(list.map(g => g.view)))
  return (
    <div className="col gest" style={{ gap: 14 }}>
      <span className="small muted">What your finger (or the mouse) does, per view. Saved on this device. Board, double tap → Rectangle select: tap twice and drag, or tap twice and then drag.</span>
      {views.map(v => (
        <div key={v} className="col" style={{ gap: 6 }}>
          <span className="caps">{v}</span>
          {list.filter(g => g.view === v).map(g => (
            <label key={g.key} className="row gest-row">
              <span className="grow small">{g.target} · <b>{GESTURE_WORD[g.gesture]}</b></span>
              <select className="input" value={gestureIn(stored, g.key, s.isMobile)} aria-label={`${v}, ${g.target}, ${GESTURE_WORD[g.gesture]}`}
                onChange={e => setGesture(g.key, e.target.value)}>
                {g.options.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </label>
          ))}
        </div>
      ))}
      <div className="row"><div className="grow" /><button className="btn" onClick={() => resetGestures()}>Reset to defaults</button></div>
    </div>
  )
}
