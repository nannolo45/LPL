// SPDX-License-Identifier: GPL-3.0-or-later
// The phone's Undo / Redo pair: proper buttons, bright when there is something to undo or redo (board, Strip, library).
import React from 'react'

const UNDO = <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M9 14L4 9l5-5" /><path d="M4 9h10.5a5.5 5.5 0 010 11H11" /></svg>
const REDO = <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M15 14l5-5-5-5" /><path d="M20 9H9.5a5.5 5.5 0 000 11H13" /></svg>

export function UndoBar({ canUndo, canRedo, onUndo, onRedo, className = '', style }: {
  canUndo: boolean; canRedo: boolean; onUndo: () => void; onRedo: () => void; className?: string; style?: React.CSSProperties
}) {
  return (
    <div className={'bundo ' + className} role="group" aria-label="Undo and redo" style={style}>
      <button disabled={!canUndo} aria-label="Undo" onClick={onUndo}>{UNDO}<span>Undo</span></button>
      <button disabled={!canRedo} aria-label="Redo" onClick={onRedo}>{REDO}</button>
    </div>
  )
}
