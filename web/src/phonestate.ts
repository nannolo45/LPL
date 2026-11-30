// SPDX-License-Identifier: GPL-3.0-or-later
// The phone's layout settings and each tab's layout state, kept in this browser (localStorage "lpl.phone.layout"
// and "lpl.phone.tabs"); components re-render when they change. Pure parts: phonelayout.ts, phonetabs.ts.
import { useEffect, useState } from 'react'
import { cleanLayoutSettings, PhoneLayoutSettings } from './phonelayout'
import { copyPhoneTabs, patchPhoneTab, pickPhoneTabs, PhoneTabs, PhoneTabState, readPhoneTabs, writePhoneTabs } from './phonetabs'

const read = (k: string) => { try { return localStorage.getItem(k) } catch { return null } }
const write = (k: string, v: string) => { try { localStorage.setItem(k, v) } catch { /* ignore */ } }

let layout: PhoneLayoutSettings = (() => { try { return cleanLayoutSettings(JSON.parse(read('lpl.phone.layout') || '{}')) } catch { return cleanLayoutSettings({}) } })()
let tabs: PhoneTabs = readPhoneTabs(read('lpl.phone.tabs'))
const listeners = new Set<() => void>()
const changed = () => listeners.forEach(f => f())

function useChanges() {
  const [, setV] = useState(0)
  useEffect(() => { const f = () => setV(x => x + 1); listeners.add(f); return () => { listeners.delete(f) } }, [])
}

export const getPhoneLayout = () => layout
export function setPhoneLayout(f: (s: PhoneLayoutSettings) => PhoneLayoutSettings) {
  layout = cleanLayoutSettings(f(layout)); write('lpl.phone.layout', JSON.stringify(layout)); changed()
}
export function usePhoneLayout(): PhoneLayoutSettings { useChanges(); return layout }

export const getPhoneTab = (key: string): PhoneTabState => tabs[key] || {}
export function setPhoneTab(key: string, p: PhoneTabState, quiet = false) {
  tabs = patchPhoneTab(tabs, key, p); write('lpl.phone.tabs', writePhoneTabs(tabs)); if (!quiet) changed()
}
export function usePhoneTab(key: string): PhoneTabState { useChanges(); return tabs[key] || {} }
export function copyPhoneTab(from: string, to: string) { tabs = copyPhoneTabs(tabs, from, to); write('lpl.phone.tabs', writePhoneTabs(tabs)); changed() }
/** Forget closed tabs. */
export function prunePhoneTabs(ids: string[]) { tabs = readPhoneTabs(writePhoneTabs(tabs), ids); write('lpl.phone.tabs', writePhoneTabs(tabs)) }
/** The phone state of tabs about to close (for Undo), and putting it back. */
export const keepPhoneTabs = (ids: string[]): PhoneTabs => pickPhoneTabs(tabs, ids)
export function restorePhoneTabs(m: PhoneTabs) { tabs = { ...tabs, ...m }; write('lpl.phone.tabs', writePhoneTabs(tabs)); changed() }
