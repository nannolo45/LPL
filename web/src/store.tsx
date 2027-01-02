import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { editPayload, inSeries, nestedName, openPlaceOf } from './stripedit'
import { Agent, api, COPY, Filters, Photo, pidOf, SeriesFolder, SeriesInfo, SortLevel, Tag } from './api'
import { keysOf } from './shortcuts'
import { agentLabel, lastEditDevice, needsDeviceChoice } from './devices'
import { closeTabsIn, reopenTabsIn, type ClosedTabs } from './phonetabs'
import { metaWhat, undoMetaCalls } from './metaundo'

export interface ToastAct { label: string; run: () => void }
/** One step of the library's history: undo puts the photos back as they were, redo does the change again. */
interface LibStep { what: string; undo: () => Promise<void>; redo: () => Promise<void> }

export type View = 'grid' | 'list' | 'folders' | 'timeline' | 'board' | 'work' | 'send'
export type Gran = 'day' | 'month' | 'year'

/** A tab: its own view, filters, sort and board, so several ways into the library can stay open side by side. */
export interface TabState { view: View; sort: SortLevel[]; group: boolean; gran: Gran; filters: Filters; boardSeries: number | null }
export interface WTab { id: string; title?: string; st: TabState }
/** Closed tabs as Undo brings them back: the tabs with their state, plus what each kept beside it in this browser. */
export type ClosedTabSet = ClosedTabs<WTab> & { folder: Record<string, string>; scroll: [string, { q: string; lay: string; top: number; n: number }][] }
const newTabId = () => 't' + Math.random().toString(36).slice(2, 9)

interface Saved { view: View; sort: SortLevel[]; group: boolean; gran: Gran; filters: Filters; thumb: number }
export const DEFAULTS: Saved = {
  view: 'grid',
  sort: [{ f: 'taken', d: 'asc' }, { f: 'name', d: 'asc' }],
  group: true, gran: 'day', filters: { ratings: [], labels: [], label_mode: 'or', lenses: [], cameras: [], formats: [], subfolders: true }, thumb: 170,
}

function loadSaved(): Saved {
  try {
    const s = { ...DEFAULTS, ...JSON.parse(localStorage.getItem('lpl.v1') || '{}') }
    // older versions stored single-choice filters; drop them in favour of the multi-choice ones
    const { rating, lens, camera, ...f } = s.filters || {}
    s.filters = { ...DEFAULTS.filters, ...f }
    return s
  } catch { return DEFAULTS }
}

export interface Store {
  isMobile: boolean
  tabs: WTab[]; activeTab: string
  switchTab: (id: string) => void
  newTab: (st?: Partial<TabState>, title?: string) => string
  closeTab: (id: string) => void
  /** close several tabs at once (the last tab stays); returns what reopenTabs needs for Undo */
  closeTabs: (ids: string[]) => ClosedTabSet | null
  reopenTabs: (c: ClosedTabSet) => void
  renameTab: (id: string, title: string) => void
  moveTab: (id: string, toIndex: number) => void
  liveTab: () => TabState
  view: View; setView: (v: View) => void
  sort: SortLevel[]; setSort: (s: SortLevel[]) => void
  group: boolean; setGroup: (g: boolean) => void
  gran: Gran; setGran: (g: Gran) => void
  filters: Filters; patchFilters: (p: Partial<Filters>) => void; clearFilters: () => void
  thumb: number; setThumb: (n: number) => void
  seed: number; reshuffle: () => void
  items: Photo[]; total: number; loading: boolean; loadMore: () => void; reload: () => void
  /** Which sort and filters `items` were loaded for (queryKey); '' while another tab's are on their way. */
  itemsKey: string
  sel: number[]; setSel: (ids: number[]) => void; clickSelect: (id: number, e?: { ctrlKey?: boolean; metaKey?: boolean; shiftKey?: boolean }) => void
  selPhotos: Photo[]; selectAll: () => void
  mergePhotos: (ps: Photo[]) => void
  meta: (body: Record<string, unknown>, ids?: number[]) => Promise<void>
  tags: Tag[]; reloadTags: () => void
  facets: { lenses: { v: string; n: number }[]; cameras: { v: string; n: number }[]; formats: { v: string; n: number; raw?: boolean }[]; dates?: { v: string; n: number }[]; hidden_photos?: number }
  /** Hide photos from the library views (or show them again); LPL only, files untouched. */
  hidePhotos: (ids: number[], hidden: boolean) => Promise<void>
  series: SeriesInfo[]; reloadSeries: () => void
  /** Folders of series (a series says which one it is in with folder_id). */
  seriesFolders: SeriesFolder[]
  agents: Agent[]; status: any; isLocal: boolean
  sendIds: number[] | null; setSendIds: (ids: number[] | null) => void
  /** version (R17): open that version of the photo (the job carries it); absent = the cover */
  editInDarktable: (ids: number[], version?: number, title?: string | null) => Promise<void>
  /** "Edit in darktable" with several devices: the photos waiting for the user to pick a device, and sending them to one. */
  devicePick: number[] | null; closeDevicePick: () => void
  /** One click: straight to the device used last on this browser; asks only when there is none yet. */
  editNow: (ids: number[], title: string | null) => Promise<void>
  editOn: (ids: number[], agentId: string, version?: number, title?: string | null, place?: string | null) => Promise<void>
  /** act: a button in the toast (e.g. Undo); the toast then stays a little longer */
  toast: (m: string, act?: ToastAct) => void; toastMsg: string; toastAct: ToastAct | null
  /** Undo / Redo of rating, colour labels, tags and hide in the library (Strip and the board have their own) */
  libUndo: () => void; libRedo: () => void; libCanUndo: boolean; libCanRedo: boolean
  viewer: number | null; setViewer: (id: number | null) => void
  boardSeries: number | null; setBoardSeries: (id: number | null) => void
  /** Open the Library on a photo's folder, scrolled to it and selected. */
  reveal: (id: number) => void
  /** the Library showing exactly these photos, in the place of the current tab's view (as reveal does) */
  showPhotos: (ids: number[]) => void
  revealId: number | null; clearReveal: () => void
  /** Full screen photo view: the photos to page through and where to start. */
  fullscreen: { list: Photo[]; index: number } | null; setFullscreen: (f: { list: Photo[]; index: number } | null) => void
}

const Ctx = createContext<Store | null>(null)
export const useStore = () => useContext(Ctx) as Store
/** The same store with some of it replaced: the filter and sort panels work on a series with it (SeriesFilter.tsx). */
export function StoreScope({ over, children }: { over: Partial<Store>; children: React.ReactNode }) {
  return <Ctx.Provider value={{ ...useStore(), ...over }}>{children}</Ctx.Provider>
}

function useMedia(q: string) {
  const [m, setM] = useState(() => window.matchMedia(q).matches)
  useEffect(() => {
    const mq = window.matchMedia(q)
    const h = () => setM(mq.matches)
    mq.addEventListener('change', h)
    return () => mq.removeEventListener('change', h)
  }, [q])
  return m
}

const PAGE = 300

/** The photos a grid or list shows, as one text: same sort, filters and shuffle, same photos in the same order. */
export const queryKey = (sort: SortLevel[], filters: Filters, seed: number) => JSON.stringify([sort, filters, seed])
/** Where each tab's grid and list were scrolled (see useScrollResume in Library.tsx): for which photos (q) and
 *  layout, how far down, and how many photos were loaded by then, so coming back loads as far again. */
export const libScroll = new Map<string, { q: string; lay: string; top: number; n: number }>()

export function StoreProvider({ children }: { children: React.ReactNode }) {
  const saved = useMemo(loadSaved, [])
  const isMobile = useMedia('(max-width: 760px)')
  const [view, setView] = useState<View>(saved.view)
  const [sort, setSort] = useState<SortLevel[]>(saved.sort)
  const [group, setGroup] = useState(saved.group)
  const [gran, setGran] = useState<Gran>(saved.gran)
  const [filters, setFilters] = useState<Filters>(saved.filters)
  const [thumb, setThumb] = useState(saved.thumb)
  const [seed, setSeed] = useState(1)
  const [items, setItems] = useState<Photo[]>([])
  const [total, setTotal] = useState(0)
  const [itemsKey, setItemsKey] = useState('')
  const [loading, setLoading] = useState(false)
  const [sel, setSel] = useState<number[]>([])
  const [cache, setCache] = useState<Map<number, Photo>>(new Map())
  const [tags, setTags] = useState<Tag[]>([])
  const [facets, setFacets] = useState<Store['facets']>({ lenses: [], cameras: [], formats: [] })
  const [series, setSeries] = useState<SeriesInfo[]>([])
  const [seriesFolders, setSeriesFolders] = useState<SeriesFolder[]>([])
  const [agents, setAgents] = useState<Agent[]>([])
  const [status, setStatus] = useState<any>(null)
  const [toastMsg, setToastMsg] = useState('')
  const [viewer, setViewer] = useState<number | null>(null)
  const [boardSeries, setBoardSeries] = useState<number | null>(null)
  const [sendIds, setSendIds] = useState<number[] | null>(null)
  const [devicePick, setDevicePick] = useState<number[] | null>(null)
  const pickVer = useRef<number | undefined>(undefined)  // the version to open, kept while the device is being chosen
  const pickTitle = useRef<string | undefined>(undefined)  // ... and the nested name of what is sent (docs/strip-edit-nest.md)
  const [revealId, setRevealId] = useState<number | null>(null)
  const [fullscreen, setFullscreen] = useState<Store['fullscreen']>(null)
  const [revealTick, setRevealTick] = useState(0)
  const revealRef = useRef<number | null>(null)
  const reqId = useRef(0)
  const anchor = useRef<number | null>(null)
  const toastTimer = useRef<number>()

  useEffect(() => {
    localStorage.setItem('lpl.v1', JSON.stringify({ view, sort, group, gran, filters, thumb }))
  }, [view, sort, group, gran, filters, thumb])

  const [toastAct, setToastAct] = useState<ToastAct | null>(null)
  const toast = useCallback((m: string, act?: ToastAct) => {
    setToastMsg(m); setToastAct(act || null)
    window.clearTimeout(toastTimer.current)
    toastTimer.current = window.setTimeout(() => { setToastMsg(''); setToastAct(null) }, act ? 6000 : 3200)
  }, [])
  // a message from code outside React (download.ts: a download link that could not be made)
  useEffect(() => {
    const on = (e: Event) => {  // detail: the message, or { msg, act } (a zip being prepared: its Stop button)
      const d = (e as CustomEvent).detail
      if (d && typeof d === 'object') toast(String(d.msg || ''), d.act || undefined)
      else toast(String(d || ''))
    }
    window.addEventListener('lpl-toast', on)
    return () => window.removeEventListener('lpl-toast', on)
  }, [toast])

  const reload = useCallback(() => {
    const id = ++reqId.current
    setLoading(true)
    const want = revealRef.current
    const key = queryKey(sort, filters, seed)
    ;(async () => {
      let need = PAGE
      for (const k of libScroll.values()) if (k.q === key) need = Math.max(need, k.n)  // as far as it was scrolled
      if (want != null) {  // load far enough to include the photo we're going to
        const r = await api.position(sort, filters, seed, want)
        if (r.index >= 0) need = Math.max(need, r.index + 60)
        else toast("That photo isn't in this view")
      }
      let got: Photo[] = [], total = 0
      while (got.length < need) {
        const r = await api.query(sort, filters, got.length, Math.min(2000, need - got.length), seed)
        if (id !== reqId.current) return
        got = got.concat(r.items); total = r.total
        if (!r.items.length || got.length >= total) break
      }
      setItems(got); setTotal(total); setItemsKey(key)
      if (want != null && revealRef.current === want) { revealRef.current = null; setRevealId(want) }
    })().catch(e => toast(String(e.message || e))).finally(() => { if (id === reqId.current) setLoading(false) })
  }, [sort, filters, seed, toast, revealTick])

  useEffect(() => { const t = window.setTimeout(reload, 120); return () => window.clearTimeout(t) }, [reload])

  const loadMore = useCallback(() => {
    if (loading || items.length >= total) return
    const id = reqId.current
    setLoading(true)
    api.query(sort, filters, items.length, PAGE, seed).then(r => {
      if (id !== reqId.current) return
      setItems(prev => { const have = new Set(prev.map(p => p.id)); return [...prev, ...r.items.filter(p => !have.has(p.id))] })
      setTotal(r.total)
    }).finally(() => setLoading(false))
  }, [loading, items.length, total, sort, filters, seed])

  const reloadTags = useCallback(() => { api.tags().then(r => setTags(r.tags)).catch(() => {}) }, [])
  const reloadSeries = useCallback(() => { api.series().then(r => { setSeries(r.series); setSeriesFolders(r.folders || []) }).catch(() => {}) }, [])
  useEffect(() => {
    reloadTags(); reloadSeries()
  }, [reloadTags, reloadSeries])
  // again after a scan that found photos, so a new day, lens or camera can be picked without reloading the page
  const scanned = status?.scan?.last_result
  const scanKey = scanned && scanned.new_or_changed ? scanned.ended : 0
  useEffect(() => { api.facets().then(setFacets).catch(() => {}) }, [scanKey])

  useEffect(() => {
    let alive = true
    // received_at: when the answer arrived, so the server's clock can be followed between answers (serverNow)
    const tick = () => api.status().then(s => { if (alive) { setStatus({ ...s, received_at: Date.now() / 1000 }); setAgents(s.agents) } }).catch(() => {})
    tick()
    const t = window.setInterval(tick, 4000)
    window.addEventListener('lpl-refresh-status', tick)  // now, not at the next round (devicesApi.refreshStatus)
    return () => { alive = false; window.clearInterval(t); window.removeEventListener('lpl-refresh-status', tick) }
  }, [])

  const mergePhotos = useCallback((ps: Photo[]) => {
    if (!ps.length) return
    const by = new Map(ps.map(p => [p.id, p]))
    setItems(prev => prev.map(p => (by.has(p.id) ? { ...p, ...by.get(p.id)! } : p)))
    setCache(prev => {
      const n = new Map(prev); ps.forEach(p => n.set(p.id, { ...(n.get(p.id) || {}), ...p }))
      for (const [k, v] of n) if (k >= COPY && by.has(pidOf(k))) n.set(k, { ...v, ...by.get(pidOf(k))!, id: k, photo: pidOf(k) })  // copies on a board show the same photo
      return n
    })
  }, [])

  // keep the selection's photo data available even when they scroll out / are filtered away
  useEffect(() => {
    const known = new Set([...items.map(p => p.id), ...cache.keys()])
    const missing = sel.filter(id => !known.has(id))
    if (missing.length) api.get(missing.slice(0, 2000)).then(r => mergePhotos(r.items)).catch(() => {})
  }, [sel, items, cache, mergePhotos])

  const selPhotos = useMemo(() => {
    const by = new Map(items.map(p => [p.id, p]))
    return sel.map(id => by.get(id) || cache.get(id)).filter(Boolean) as Photo[]
  }, [sel, items, cache])

  const clickSelect = useCallback((id: number, e?: { ctrlKey?: boolean; metaKey?: boolean; shiftKey?: boolean }) => {
    if (e?.shiftKey && anchor.current != null) {
      const a = items.findIndex(p => p.id === anchor.current)
      const b = items.findIndex(p => p.id === id)
      if (a >= 0 && b >= 0) {
        const range = items.slice(Math.min(a, b), Math.max(a, b) + 1).map(p => p.id)
        setSel(prev => Array.from(new Set([...prev, ...range])))
        return
      }
    }
    anchor.current = id
    if (e?.ctrlKey || e?.metaKey) setSel(prev => (prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]))
    else setSel([id])
  }, [items])

  const selectAll = useCallback(() => {
    api.ids(sort, filters, seed).then(r => setSel(r.ids)).catch(() => {})
  }, [sort, filters, seed])

  // ---- the library's Undo / Redo (rating, labels, tags, hide): the values before each change are remembered here
  const itemsRef = useRef(items); itemsRef.current = items
  const cacheRef = useRef(cache); cacheRef.current = cache
  const photoOf = (id: number) => cacheRef.current.get(id) || itemsRef.current.find(p => p.id === id)
  const libHist = useRef<{ undo: LibStep[]; redo: LibStep[] }>({ undo: [], redo: [] })
  const [libRev, setLibRev] = useState(0)
  const libChain = useRef<Promise<void>>(Promise.resolve())
  const libRecord = (st: LibStep) => {
    const h = libHist.current
    h.undo.push(st); if (h.undo.length > 50) h.undo.shift()
    h.redo = []; setLibRev(r => r + 1)
  }
  const libStep = (dir: 'undo' | 'redo') => {
    libChain.current = libChain.current.then(async () => {
      const h = libHist.current, st = (dir === 'undo' ? h.undo : h.redo).pop()
      if (!st) { toast(`Nothing to ${dir}`); return }
      ;(dir === 'undo' ? h.redo : h.undo).push(st); setLibRev(r => r + 1)
      try { await st[dir](); toast(`${dir === 'undo' ? 'Undone' : 'Redone'}: ${st.what.toLowerCase()}`) } catch (e: any) { toast(e.message || String(e)) }
    })
  }
  const metaRaw = useRef<(body: Record<string, unknown>, ids: number[]) => Promise<void>>()
  const meta = useCallback(async (body: Record<string, unknown>, ids?: number[]) => {
    const target = ids || sel
    if (!target.length) return
    const before = target.map(photoOf).filter((p): p is Photo => !!p).map(p => ({ id: p.id, rating: p.rating, labels: p.labels || [], tags: p.tags || [] }))
    const back = undoMetaCalls(before, body)
    try {
      await metaRaw.current!(body, target)
      if (back.length && !('title' in body) && !('description' in body)) {
        const what = metaWhat(body)
        libRecord({ what, undo: async () => { for (const c of back) await metaRaw.current!(c.body, c.ids) }, redo: () => metaRaw.current!(body, target) })
        toast(`${what}${target.length > 1 ? ` on ${target.length} photos` : ''}`, { label: 'Undo', run: () => libStep('undo') })
      }
    } catch (e: any) { toast(e.message || String(e)) }
  }, [sel, toast])
  metaRaw.current = async (body: Record<string, unknown>, target: number[]) => {
    {
      const r = await api.meta({ ids: target, ...body })
      mergePhotos(r.items)
      if (r.errors.length) toast(`Saved, but ${r.errors.length} XMP file(s) could not be written: ${r.errors[0]}`)
      if ('attach' in body || 'detach' in body) reloadTags()
    }
  }

  const contextPlace = (ids: number[]): string | null => {
    if (view === 'board') return openPlaceOf(ids)  // the Series view: not the filters, which are the Library's
    const f = filters
    if (f.series != null) return nestedName({ kind: 'series', id: f.series }, series, seriesFolders) || null
    if (f.series_folder != null) return nestedName({ kind: 'folder', id: f.series_folder }, series, seriesFolders) || null
    if (f.folder) return f.folder.split('/').filter(Boolean).join('/') || null
    return null
  }

  const seriesPayload = (...a: Parameters<typeof editPayload>) => {
    const p = editPayload(...a)
    return inSeries(p.place, series, seriesFolders) ? { ...p, in_series: true } : p
  }

  const editInDarktable = useCallback(async (ids: number[], version?: number, title?: string | null) => {
    if (!ids.length) return
    // R21: sent from the open series, strip, folder or library folder when the button did not say where from
    title = title ?? contextPlace(ids)
    const payload = seriesPayload(ids, version, title)
    try {
      if (status?.mode === 'local') {
        const r = await api.job('edit', payload)
        toast(r.message || 'Opening in darktable…')
        return
      }
      if (needsDeviceChoice(agents)) { pickVer.current = version; pickTitle.current = title ?? undefined; setDevicePick(ids); return }  // which device: DevicePicker, then editOn
      const online = agents.filter(a => a.online)
      const r = await api.job('edit', payload, online.length === 1 ? online[0].id : undefined)
      const ag = agents.find(a => a.id === r.agent_id)
      toast(ag && ag.online ? `Sending ${ids.length} photo${ids.length > 1 ? 's' : ''} to darktable on ${agentLabel(ag, agents)}…`
        : 'Queued. It opens in darktable as soon as your PC agent is online.')
    } catch (e: any) { toast(e.message || String(e)) }
  }, [agents, toast, status, view, filters, series, seriesFolders])

  const editOn = useCallback(async (ids: number[], agentId: string, version: number | undefined = pickVer.current, title: string | null | undefined = pickTitle.current, place?: string | null) => {
    setDevicePick(null)
    pickVer.current = undefined
    pickTitle.current = undefined
    try {
      localStorage.setItem('lpl.editDevice', agentId)
      // R21: a button that named no place sends from where the list is (as editInDarktable does); `place` null = none (a tag list)
      if (title == null && place === undefined) title = contextPlace(ids)
      await api.job('edit', seriesPayload(ids, version, title, place), agentId)
      const ag = agents.find(a => a.id === agentId)
      const name = ag ? agentLabel(ag, agents) : agentId
      toast(ag && ag.online ? `Sending ${ids.length} photo${ids.length > 1 ? 's' : ''} to darktable on ${name}…`
        : `Queued. It opens in darktable as soon as ${name} is online.`)
    } catch (e: any) { toast(e.message || String(e)) }
  }, [agents, toast, view, filters, series, seriesFolders])

  const editNow = useCallback(async (ids: number[], title: string | null) => {
    if (!ids.length) return
    const last = status?.mode === 'local' ? null : lastEditDevice(agents)
    await (last ? editOn(ids, last.id, undefined, title) : editInDarktable(ids, undefined, title))
  }, [agents, status, editOn, editInDarktable])

  const reveal = useCallback((pid: number) => {
    api.photo(pid).then(p => {
      revealRef.current = pid
      setFilters(f => ({ ...DEFAULTS.filters, show_hidden: f.show_hidden, folder: p.folder }))
      setSel([pid])
      setView(v => (v === 'list' ? 'list' : 'grid'))
      setRevealTick(t => t + 1)
      toast(`Showing ${p.filename} in ${p.folder || 'its folder'}`)
    }).catch(e => toast(e.message))
  }, [toast])

  const showPhotos = useCallback((ids: number[]) => {
    if (ids.length === 1) { reveal(ids[0]); return }
    setFilters(f => ({ ...DEFAULTS.filters, show_hidden: f.show_hidden, ids }))
    setSel(ids)
    setView(v => (v === 'list' ? 'list' : 'grid'))
    toast(`Showing ${ids.length} photos from your devices`)
  }, [reveal, toast])

  const patchFilters = useCallback((p: Partial<Filters>) => setFilters(f => ({ ...f, ...p })), [])
  const clearFilters = useCallback(() => setFilters(DEFAULTS.filters), [])

  // ---- tabs
  const liveTab = (): TabState => ({ view, sort, group, gran, filters, boardSeries })
  const [tabs, setTabs] = useState<WTab[]>(() => {
    try {
      const t = JSON.parse(localStorage.getItem('lpl.tabs') || 'null')
      if (t && Array.isArray(t.tabs) && t.tabs.length) return t.tabs
    } catch { /* ignore */ }
    return [{ id: newTabId(), st: { view: saved.view, sort: saved.sort, group: saved.group, gran: saved.gran, filters: saved.filters, boardSeries: null } }]
  })
  const [activeTab, setActiveTab] = useState<string>(() => {
    try { const t = JSON.parse(localStorage.getItem('lpl.tabs') || 'null'); if (t?.active && t.tabs?.some((x: WTab) => x.id === t.active)) return t.active } catch { /* ignore */ }
    return tabs[0].id
  })
  // the open tab's state lives in the normal variables; keep its copy in the list current and remembered
  useEffect(() => {
    const live = liveTab()
    const all = tabs.map(t => (t.id === activeTab ? { ...t, st: live } : t))
    try { localStorage.setItem('lpl.tabs', JSON.stringify({ tabs: all, active: activeTab })) } catch { /* ignore */ }
  }, [tabs, activeTab, view, sort, group, gran, filters, boardSeries])
  const applyTab = (st: TabState) => {
    setView(st.view); setSort(st.sort); setGroup(st.group); setGran(st.gran)
    setFilters({ ...DEFAULTS.filters, ...st.filters }); setBoardSeries(st.boardSeries ?? null); setSel([])
    setItemsKey('')  // the photos on screen are the other tab's until this one's arrive
  }
  const switchTab = (id: string) => {
    if (id === activeTab) return
    const target = tabs.find(t => t.id === id)
    if (!target) return
    const live = liveTab()
    setTabs(ts => ts.map(t => (t.id === activeTab ? { ...t, st: live } : t)))
    setActiveTab(id); applyTab(target.st)
  }
  const newTab = (st: Partial<TabState> = {}, title?: string) => {
    const live = liveTab()
    const tab: WTab = { id: newTabId(), title, st: { view: 'grid', sort: DEFAULTS.sort, group: true, gran: 'day', filters: DEFAULTS.filters, boardSeries: null, ...st } }
    setTabs(ts => { const i = ts.findIndex(t => t.id === activeTab); const n = ts.map(t => (t.id === activeTab ? { ...t, st: live } : t)); n.splice(i + 1, 0, tab); return n })
    setActiveTab(tab.id); applyTab(tab.st)
    return tab.id
  }
  const closeTabs = (ids: string[]): ClosedTabSet | null => {
    const live = liveTab()
    const cur = tabs.map(t => (t.id === activeTab ? { ...t, st: live } : t))
    const r = closeTabsIn(cur, activeTab, ids)
    if (!r) return null
    const folder: Record<string, string> = {}
    const scroll: ClosedTabSet['scroll'] = []
    for (const t of r.closed.tabs) {
      try { const v = localStorage.getItem('lpl.folder.' + t.id); if (v != null) folder[t.id] = v; localStorage.removeItem('lpl.folder.' + t.id) } catch { /* ignore */ }
      for (const [k, v] of [...libScroll.entries()]) if (k.startsWith(t.id + ' ')) { scroll.push([k, v]); libScroll.delete(k) }
    }
    setTabs(r.rest)
    if (r.active !== activeTab) { setActiveTab(r.active); applyTab(r.rest.find(t => t.id === r.active)!.st) }
    return { ...r.closed, folder, scroll }
  }
  const closeTab = (id: string) => { closeTabs([id]) }
  const reopenTabs = (c: ClosedTabSet) => {
    for (const [id, v] of Object.entries(c.folder)) try { localStorage.setItem('lpl.folder.' + id, v) } catch { /* ignore */ }
    for (const [k, v] of c.scroll) libScroll.set(k, v)
    const live = liveTab()
    setTabs(ts => reopenTabsIn(ts.map(t => (t.id === activeTab ? { ...t, st: live } : t)), c))
    const back = c.tabs.find(t => t.id === c.active)
    if (back && back.id !== activeTab) { setActiveTab(back.id); applyTab(back.st) }
  }
  const renameTab = (id: string, title: string) => setTabs(ts => ts.map(t => (t.id === id ? { ...t, title: title.trim() || undefined } : t)))
  const moveTab = (id: string, to: number) => setTabs(ts => { const n = ts.filter(t => t.id !== id); const t = ts.find(x => x.id === id)!; n.splice(Math.max(0, Math.min(to, n.length)), 0, t); return n })
  useEffect(() => { const t = tabs.find(x => x.id === activeTab); if (t) applyTab(t.st) }, [])  // reopen where you were

  const hideRaw = async (ids: number[], hidden: boolean) => {
    const r = await api.hide(ids, hidden)
    setFacets(f => ({ ...f, hidden_photos: r.hidden_photos }))
    setCache(prev => { const n = new Map(prev); ids.forEach(id => { const p = n.get(id) || itemsRef.current.find(x => x.id === id); if (p) n.set(id, { ...p, hidden: hidden ? 1 : 0 }) }); return n })
    reload()
  }
  const hidePhotos = async (ids: number[], hidden: boolean) => {
    if (!ids.length) return
    // only the photos that change are put back by Undo (unknown ones: as if they changed)
    const changed = ids.filter(id => { const p = photoOf(id); return !p || !!p.hidden !== hidden })
    try {
      await hideRaw(ids, hidden)
      const undo: ToastAct = { label: 'Undo', run: () => libStep('undo') }
      if (changed.length) libRecord({ what: hidden ? 'Hidden' : 'Shown again', undo: () => hideRaw(changed, !hidden), redo: () => hideRaw(changed, hidden) })
      const k = keysOf('hide')[0]
      if (hidden) toast(`${ids.length} photo${ids.length > 1 ? 's' : ''} hidden${filters.show_hidden ? '' : ' from the library'}. ${k ? k + ' again brings them back; ' : ''}${view === 'board' ? '“show hidden” next to the board name' : '“Show hidden” in Filters'} shows them.`, changed.length ? undo : undefined)
      else toast(`${ids.length} photo${ids.length > 1 ? 's' : ''} shown again`, changed.length ? undo : undefined)
    } catch (e: any) { toast(e.message || String(e)) }
  }

  const value: Store = {
    isMobile, showPhotos, tabs, activeTab, switchTab, newTab, closeTab, closeTabs, reopenTabs, renameTab, moveTab, liveTab, view, setView, sort, setSort, group, setGroup, gran, setGran, filters, patchFilters, clearFilters,
    thumb, setThumb, seed, reshuffle: () => setSeed(s => s + 1), items, total, loading, loadMore, reload, itemsKey,
    sel, setSel, clickSelect, selPhotos, selectAll, mergePhotos, meta, tags, reloadTags, facets, hidePhotos, series, reloadSeries, seriesFolders,
    agents, status, isLocal: status?.mode === 'local', sendIds, setSendIds, editInDarktable, editNow, devicePick, closeDevicePick: () => setDevicePick(null), editOn, toast, toastMsg, toastAct,
    libUndo: () => libStep('undo'), libRedo: () => libStep('redo'), libCanUndo: libRev >= 0 && libHist.current.undo.length > 0, libCanRedo: libHist.current.redo.length > 0, viewer, setViewer, boardSeries, setBoardSeries,
    reveal, revealId, clearReveal: () => setRevealId(null), fullscreen, setFullscreen,
  }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}
