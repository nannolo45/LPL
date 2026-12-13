// SPDX-License-Identifier: GPL-3.0-or-later
// The phone's photo + panel split (docs/phone-resizable-split.md): on a phone screen that shows a photo above a panel
// of controls (the photo page, the Devices full view), a grab handle between the two drags up or down to give the
// photo or the panel more room, as the darktable phone app's darkroom does (photo 15–75 % of the height). The share
// is remembered per screen in this browser: localStorage "lpl.phone.split.<screen>". Pure parts, tested in
// tests/phonesplit.test.ts.

export const SPLIT_MIN = 0.15
export const SPLIT_MAX = 0.75
/** A move shorter than this (px) on the handle is a tap, not a drag. */
export const SPLIT_TAP_PX = 6

/** The photo's share of the height, kept between 15 % and 75 %. */
export function clampSplit(f: number): number {
  if (!Number.isFinite(f)) return SPLIT_MIN
  return Math.min(SPLIT_MAX, Math.max(SPLIT_MIN, f))
}

/** The stored share, or `fallback` when there is none or it is not a number. */
export function readSplit(raw: string | null, fallback: number): number {
  const n = raw == null || raw === '' ? NaN : Number(raw)
  return Number.isFinite(n) ? clampSplit(n) : clampSplit(fallback)
}

/** The share after dragging the handle `dy` px (down = more photo) from `start`, in an area `height` px tall. */
export function dragSplit(start: number, dy: number, height: number): number {
  if (!(height > 0)) return clampSplit(start)
  return clampSplit(start + dy / height)
}

/** A keyboard step on the handle (↑ less photo, ↓ more photo, Home smallest, End largest); null for other keys. */
export function keySplit(f: number, key: string): number | null {
  if (key === 'ArrowUp') return clampSplit(f - 0.05)
  if (key === 'ArrowDown') return clampSplit(f + 0.05)
  if (key === 'Home') return SPLIT_MIN
  if (key === 'End') return SPLIT_MAX
  return null
}
