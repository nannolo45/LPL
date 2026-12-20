// The board clipboard: one frame copied or cut (with the frames and photos in it), to paste on any board (a photo
// that is there already gets a second place: a copy, see COPY in api.ts); cut and pasted on its own board it moves. Kept in localStorage so it survives a reload and is shared by every tab of
// this browser; the paste itself happens on the server (POST /api/board/paste, server/lpl/series.py).
import { useEffect, useState } from 'react'
import type { Target } from './api'

export interface BoardClip { from: Target; frame: number; label: string; board: string; n: number; cut: boolean }

const KEY = 'lpl.boardclip'
const EVT = 'lpl-boardclip'

export function getClip(): BoardClip | null {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || 'null')
    return v && v.from && typeof v.frame === 'number' ? v : null
  } catch { return null }
}

export function setClip(c: BoardClip | null) {
  try { if (c) localStorage.setItem(KEY, JSON.stringify(c)); else localStorage.removeItem(KEY) } catch { /* ignore */ }
  window.dispatchEvent(new Event(EVT))
}

/** Is this frame the one waiting to be moved (cut, not pasted yet)? */
export const isCutFrame = (c: BoardClip | null, t: Target, frameId?: number) =>
  !!c && c.cut && frameId != null && c.frame === frameId && c.from.kind === t.kind && c.from.id === t.id

/** The words for a paste result. */
export function pasteText(r: { n: number; label: string; moved: boolean; below: boolean }, cut: boolean, board: string): string {
  const photos = `${r.n} photo${r.n === 1 ? '' : 's'}`
  if (r.moved) return `Moved “${r.label}” with its ${photos}${r.below ? ' (that spot was taken: it went below everything)' : ''}`
  return `Pasted “${r.label}” with its ${photos}${cut ? ` (taken off ${board})` : ''}${r.below ? '; that spot was taken, so it went below everything' : ''}`
}

export function useBoardClip(): BoardClip | null {
  const [c, set] = useState(getClip)
  useEffect(() => {
    const on = () => set(getClip())
    const st = (e: StorageEvent) => { if (e.key === KEY) on() }
    window.addEventListener(EVT, on); window.addEventListener('storage', st)
    return () => { window.removeEventListener(EVT, on); window.removeEventListener('storage', st) }
  }, [])
  return c
}
