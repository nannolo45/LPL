// SPDX-License-Identifier: GPL-3.0-or-later
// What a tap, a double tap and a long press do, per view and per thing touched: one map, read by the board, the
// strip, the library and the folders (Settings › Gestures). Kept per device (localStorage). Tests: tests/gestures.test.ts.

export type Gesture = 'tap' | 'double' | 'long'
export interface GestureSpec {
  key: string; view: 'Board' | 'Strip' | 'Library' | 'Folders'; target: string; gesture: Gesture
  options: [string, string][]
  /** the default on a phone and on a computer (a desktop has its own mouse ways: some settings are phone only) */
  def: { phone: string; desktop: string }
  phoneOnly?: boolean
}
const both = (v: string) => ({ phone: v, desktop: v })
export const GESTURES: GestureSpec[] = [
  { key: 'board.empty.tap', view: 'Board', target: 'Empty board', gesture: 'tap', options: [['deselect', 'Deselect'], ['nothing', 'Nothing'], ['fit', 'Fit everything']], def: both('deselect') },
  { key: 'board.empty.double', view: 'Board', target: 'Empty board', gesture: 'double',
    options: [['rect', 'Rectangle select'], ['note', 'New note'], ['fit', 'Fit everything'], ['nothing', 'Nothing']], def: { phone: 'rect', desktop: 'note' } },
  { key: 'board.photo.double', view: 'Board', target: 'A photo', gesture: 'double',
    options: [['open', 'Open (Board setting)'], ['fullscreen', 'Full screen'], ['darktable', 'Edit in darktable'], ['add', 'Add to the selection'], ['nothing', 'Nothing']], def: both('open') },
  { key: 'board.frame.tap', view: 'Board', target: 'Inside a frame', gesture: 'tap', options: [['select', 'Select the frame'], ['zoom', 'Zoom to the frame'], ['deselect', 'Deselect'], ['nothing', 'Nothing']], def: both('select') },
  { key: 'board.inside.double', view: 'Board', target: 'Inside a frame', gesture: 'double',
    options: [['rect', 'Rectangle select'], ['select', 'Select the frame'], ['zoom', 'Zoom to the frame'], ['note', 'New note'], ['nothing', 'Nothing']], def: { phone: 'rect', desktop: 'note' } },
  { key: 'board.inside.long', view: 'Board', target: 'Inside a frame', gesture: 'long',
    options: [['rect', 'Rectangle select'], ['select', 'Select the frame'], ['zoom', 'Zoom to the frame'], ['nothing', 'Nothing']], def: both('rect'), phoneOnly: true },
  { key: 'board.frame.double', view: 'Board', target: 'A frame’s name', gesture: 'double', options: [['rename', 'Rename'], ['zoom', 'Zoom to the frame'], ['nothing', 'Nothing']], def: both('rename') },
  { key: 'strip.photo.tap', view: 'Strip', target: 'A photo', gesture: 'tap', options: [['select', 'Select'], ['fullscreen', 'Full screen'], ['nothing', 'Nothing']], def: both('select'), phoneOnly: true },
  { key: 'strip.photo.double', view: 'Strip', target: 'A photo', gesture: 'double', options: [['fullscreen', 'Full screen'], ['darktable', 'Edit in darktable'], ['nothing', 'Nothing']], def: both('fullscreen'), phoneOnly: true },
  { key: 'library.photo.tap', view: 'Library', target: 'A photo', gesture: 'tap', options: [['open', 'Open the photo page'], ['select', 'Select'], ['fullscreen', 'Full screen']], def: both('open'), phoneOnly: true },
  { key: 'library.photo.long', view: 'Library', target: 'A photo', gesture: 'long',
    options: [['dragselect', 'Select (drag to select more)'], ['select', 'Select'], ['open', 'Open the photo page'], ['fullscreen', 'Full screen'], ['nothing', 'Nothing']],
    def: { phone: 'dragselect', desktop: 'select' }, phoneOnly: true },
  { key: 'folders.folder.tap', view: 'Folders', target: 'A folder', gesture: 'tap', options: [['open', 'Open'], ['select', 'Select']], def: both('open'), phoneOnly: true },
]
export const GESTURE_WORD: Record<Gesture, string> = { tap: 'Tap', double: 'Double tap', long: 'Long press' }

const KEY = 'lpl.gestures'
/** Only known gestures with one of their options: anything else falls back to the default. */
export function cleanGestures(raw: unknown): Record<string, string> {
  const out: Record<string, string> = {}
  if (!raw || typeof raw !== 'object') return out
  for (const g of GESTURES) {
    const v = (raw as Record<string, unknown>)[g.key]
    if (typeof v === 'string' && g.options.some(o => o[0] === v)) out[g.key] = v
  }
  return out
}
/** What the gesture does: the stored choice, else the default for this kind of device. */
export function gestureIn(stored: Record<string, string>, key: string, phone: boolean): string {
  const g = GESTURES.find(x => x.key === key)
  if (!g) return 'nothing'
  return stored[key] ?? (phone ? g.def.phone : g.def.desktop)
}

let cache: Record<string, string> | null = null
const listeners = new Set<() => void>()
export function readGestures(): Record<string, string> {
  if (cache) return cache
  try { cache = cleanGestures(JSON.parse(localStorage.getItem(KEY) || '{}')) } catch { cache = {} }
  return cache
}
export function setGesture(key: string, value: string | null): void {
  const n = { ...readGestures() }
  if (value == null) delete n[key]; else n[key] = value
  cache = cleanGestures(n)
  try { localStorage.setItem(KEY, JSON.stringify(cache)) } catch { /* private mode: for this visit only */ }
  listeners.forEach(f => f())
}
export function resetGestures(): void {
  cache = {}
  try { localStorage.removeItem(KEY) } catch { /* ignore */ }
  listeners.forEach(f => f())
}
export const onGestures = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f) } }
/** for event handlers: read at the moment of the gesture */
export const gesture = (key: string, phone: boolean): string => gestureIn(readGestures(), key, phone)
