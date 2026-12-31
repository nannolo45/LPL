// SPDX-License-Identifier: GPL-3.0-or-later
// What can be done to series and their folders (new, rename, move, delete), shared by the tree, the Series
// view's header and the strip's lanes; and a small popup menu.
import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react'
import { api, SeriesFolder, SeriesInfo, Target } from './api'
import { DEFAULTS, useStore } from './store'
import { DownloadKind, downloadSeries, FullDevice, fullBlocked, fullDevices, seriesDownloadLabel } from './download'
import { useAsk } from './components/Ask'
import { keyOf } from './seriesnav'
import { nestedName } from './stripedit'
import { agentLabel, editTargets, isPhoneAgent, lastEditDevice } from './devices'
import { EditIcon } from './components/EditIcon'
import { DeviceSheet, Handoff, useEditTarget } from './components/DeviceSheet'
import { MiroImport } from './components/MiroImport'

// lane and frame colours (the board's frame colours, in the order new series get them)
export const SERIES_COLORS: [string, string][] = [['#5b9be6', 'Blue'], ['#e5c547', 'Yellow'], ['#f0a35a', 'Orange'], ['#5cc08a', 'Green'], ['#e07bb0', 'Pink'], ['#a07be0', 'Purple'], ['#e5636a', 'Red'], ['#8a8a92', 'Grey']]

// something about the series changed (from the tree, a menu, another part of the page): the open board or strip loads again
let rev = 0
const subs = new Set<() => void>()
export function bumpSeries() { rev++; subs.forEach(f => f()) }
export const seriesRev = () => rev
/** The server's undo token of the last "Take the order from the board": the board, when it loads again, makes it one undo step. */
let pendingUndo: { key: string; token: number } | null = null
export const setPendingUndo = (t: { kind: string; id: number }, token: number) => { pendingUndo = { key: t.kind + t.id, token } }
/** "Open as board" on a frame's lane: the board shows that frame when it is there (SeriesView switches to the board). */
let pendingFrame: { key: string; frame: FrameRef } | null = null
/** a frame by its id, or (on a folder's board) the frame that is a series, or the group frame that is a subfolder */
export type FrameRef = number | { series: number } | { sub: number }
export const showFrameOnBoard = (t: { kind: string; id: number }, frame: FrameRef) => {
  pendingFrame = { key: t.kind + t.id, frame }
  window.dispatchEvent(new CustomEvent('lpl-series-board', { detail: t.kind + t.id }))
}
export const takePendingFrame = (t: { kind: string; id: number }) => { const p = pendingFrame && pendingFrame.key === t.kind + t.id ? pendingFrame.frame : undefined; if (p != null) pendingFrame = null; return p }
export const takePendingUndo = (t: { kind: string; id: number }) => { const p = pendingUndo && pendingUndo.key === t.kind + t.id ? pendingUndo.token : undefined; pendingUndo = null; return p }
export const useSeriesRev = () => useSyncExternalStore(cb => { subs.add(cb); return () => { subs.delete(cb) } }, () => rev)

export function useSeriesOps() {
  const s = useStore()
  const [askNode, ask] = useAsk()
  const [miro, setMiro] = useState(false)
  const done = () => { s.reloadSeries(); s.reloadTags(); bumpSeries() }
  const fail = (e: any) => { s.toast(e?.message || String(e)) }
  const open = (t: Target) => { s.setBoardSeries(keyOf(t)); if (s.view !== 'board') s.setView('board') }
  const folderOf = (x: SeriesInfo) => s.seriesFolders.find(f => f.id === x.folder_id)

  const newSeries = async (folder: SeriesFolder | null, ids: number[] = [], show = true) => {
    const name = await ask({ title: folder ? `New series in ${folder.name}` : 'New series', field: 'Name of the new series', ok: 'Create series',
      text: ids.length ? `It starts with the ${ids.length} selected photo${ids.length > 1 ? 's' : ''}.` : undefined })
    if (!name) return null
    try {
      const r = await api.seriesCreate(name, ids, folder?.id)
      done()
      if (show && !folder) open({ kind: 'series', id: r.id })
      return r.id
    } catch (e) { fail(e); return null }
  }
  const newFolder = async (parent?: SeriesFolder | null) => {
    const name = await ask({ title: parent ? `New folder in ${parent.name}` : 'New folder', field: 'Name of the folder', ok: 'Create folder',
      text: parent ? `A folder inside ${parent.name}: on the board it is a frame around the frames of its series.` : 'A folder holds several series and has one board for all of them.' })
    if (!name) return null
    try { const r = await api.folderCreate(name, parent?.id); done(); if (!parent) open({ kind: 'folder', id: r.id }); return r.id } catch (e) { fail(e); return null }
  }
  /** Put a folder into another one (null: the top level), in front of a series or a folder there (else last). */
  const moveFolder = async (f: SeriesFolder, parentId: number | null, before?: number | null, beforeFolder?: number | null) => {
    try { await api.folderMove(f.id, parentId, before, beforeFolder); done() } catch (e) { fail(e) }
  }
  const renameSeries = async (x: SeriesInfo) => {
    const name = await ask({ title: `Rename “${x.name}”`, field: 'Name of the series', initial: x.name, ok: 'Rename', text: 'Its tag on the photos is renamed too.' })
    if (!name || name === x.name) return
    try { await api.seriesRename(x.id, name); done() } catch (e) { fail(e) }
  }
  const renameFolder = async (f: SeriesFolder) => {
    const name = await ask({ title: `Rename “${f.name}”`, field: 'Name of the folder', initial: f.name, ok: 'Rename',
      text: `The tags of its ${f.total_count ?? f.count} photo${(f.total_count ?? f.count) === 1 ? '' : 's'} are renamed too (series|${f.name}|… becomes series|new name|…).` })
    if (!name || name === f.name) return
    try { await api.folderRename(f.id, name); done() } catch (e) { fail(e) }
  }
  const deleteSeries = async (x: SeriesInfo) => {
    const f = folderOf(x)
    const yes = await ask({ title: `Delete the series “${x.name}”?`, ok: 'Delete series', danger: true,
      text: `Its ${x.count} photo${x.count === 1 ? ' is' : 's are'} not deleted: ${x.count === 1 ? 'it loses' : 'they lose'} the series tag${f ? ` and leave${x.count === 1 ? 's' : ''} the board of ${f.name}` : ''}.` })
    if (!yes) return false
    try {
      await api.seriesDelete(x.id)
      if (s.boardSeries === x.id) s.setBoardSeries(f ? -f.id : null)
      done(); return true
    } catch (e) { fail(e); return false }
  }
  const deleteFolder = async (f: SeriesFolder) => {
    const up = s.seriesFolders.find(x => x.id === f.parent_id)
    const yes = await ask({ title: `Delete the folder “${f.name}”?`, ok: 'Delete folder', danger: true,
      text: up
        ? `What is in it (${f.series_count} series${(f.total_series ?? 0) > f.series_count ? ' and its folders' : ''}) moves up into ${up.name} with photos, order and frames; no series and no photo is deleted. On the board only its group frame goes.`
        : `Its ${f.series_count} series move to the top level with their photos and their order; no series and no photo is deleted. The folder's shared board (its layout and notes) goes away with it${(f.total_series ?? 0) > f.series_count ? '; its folders become top-level folders and keep their part of the board' : ''}.` })
    if (!yes) return
    try { await api.folderDelete(f.id); if (s.boardSeries === -f.id) s.setBoardSeries(up ? -up.id : null); done() } catch (e) { fail(e) }
  }
  const moveSeries = async (x: SeriesInfo, folderId: number | null, before?: number | null) => {
    try {
      if ((x.folder_id ?? null) === folderId && before === undefined) return
      await api.seriesMove(x.id, folderId, before)
      done()
    } catch (e) { fail(e) }
  }
  const colorSeries = async (x: SeriesInfo, color: string) => {
    try { await api.seriesColor(x.id, color); done() } catch (e) { fail(e) }
  }
  /** "Download" for a whole series or folder (19 Dec 2026): every photo in the series' order (hidden ones left out,
   *  as in the library), one zip named after it. Full-size JPEGs carry the latest edits (the NAS renders what is
   *  stale first); preview-size ones are what LPL shows; originals come with their .xmp edits. */
  const seriesIds = async (t: Target) => {
    const filters = { ...DEFAULTS.filters, ...(t.kind === 'folder' ? { series_folder: t.id } : { series: t.id }) }
    return (await api.ids([{ f: 'custom', d: 'asc' }], filters, 1)).ids
  }
  const download = async (getIds: () => number[] | Promise<number[]>, name: string, kind: DownloadKind, device?: FullDevice) => {
    try {
      const ids = await getIds()
      if (kind !== 'full' && ids.length > 1) s.toast(`Downloading ${ids.length} photos of “${name}”…`)
      await downloadSeries(ids, name, kind, s.toast, device)
    } catch (e) { fail(e) }
  }
  /** the three ways to download a set of photos in order (a series, a folder, a strip or frame); the entry that
   *  opens them says what is downloaded (19 Dec 2026: Tom could not tell a series' download from a strip's) */
  const downloadKinds = (getIds: () => number[] | Promise<number[]>, name: string, n: number): MenuItem[] => {
    // full size: rendered by the NAS or a PC; with more than one, a list to pick from, like "Edit in" (19 Dec 2026)
    // a PC that is online but cannot render is listed too, greyed, with the reason
    const devs = s.isLocal ? [] : fullDevices(s.agents)
    const blocked = s.isLocal ? [] : fullBlocked(s.agents)
    const fullItem: MenuItem = !devs.length && !blocked.length
      ? { label: seriesDownloadLabel('full') + ' (no device can render them: turn the NAS engine on in Settings › NAS, or open LPL’s agent on a PC with darktable)', disabled: true }
      : devs.length === 1 && !blocked.length
        ? { label: `${seriesDownloadLabel('full')}, rendered on ${devs[0].nas ? 'the NAS' : devs[0].name}`, disabled: !n, onClick: () => { download(getIds, name, 'full', devs[0]) } }
        : { label: seriesDownloadLabel('full') + '…', disabled: !n, sub: [
            ...devs.map(d => ({ label: d.nas ? 'Render on the NAS' : `Render on ${d.name} (PC, usually faster)`, onClick: () => { download(getIds, name, 'full', d) } })),
            ...blocked.map(b => ({ label: `${b.name}: ${b.why}`, disabled: true })),
          ] }
    return [
      ...(!s.isLocal ? [fullItem] : []),
      { label: seriesDownloadLabel('jpeg'), disabled: !n, onClick: () => { download(getIds, name, 'jpeg') } },
      { label: seriesDownloadLabel('original'), disabled: !n, onClick: () => { download(getIds, name, 'original') } },
    ]
  }
  /** "Edit whole series in darktable" (docs/edit-series.md): every photo of the series or folder in its order, filed on
   *  the device in a folder with its name. On the phone the device sheet comes first, as for a strip. */
  const [editReq, setEditReq] = useState<Handoff | null>(null)
  const et = useEditTarget(true)
  const editWhole = async (t: Target, agentId?: string) => {
    try {
      const ids = await seriesIds(t), title = nestedName(t, s.series, s.seriesFolders)
      if (!ids.length) { s.toast('No photos to edit'); return }
      if (s.isMobile && !s.isLocal) setEditReq({ ids, start: ids[0], series: t.kind === 'series' ? t.id : null, title })
      else if (agentId) await s.editOn(ids, agentId, undefined, title)
      else await s.editNow(ids, title)
    } catch (e) { fail(e) }
  }
  const editItem = (t: Target, n: number): MenuItem =>
    ({ label: `Edit the whole ${t.kind === 'folder' ? 'folder' : 'series'} in darktable (${photosN(n)})`, disabled: !n, onClick: () => { editWhole(t) } })
  /** the header's button: one click to the device used last, ▾ for another one */
  const editButton = (t: Target, n: number) => {
    const devs = s.isLocal ? [] : editTargets(s.agents), last = lastEditDevice(devs)
    const what = `Edit the whole ${t.kind === 'folder' ? 'folder' : 'series'} in darktable`
    return (
      <span className="sv-edit">
        <button type="button" className="btn" disabled={!n} onClick={() => { editWhole(t) }}
          title={`${what}${last ? ` on ${agentLabel(last, s.agents)}` : ''}: its ${photosN(n)} together in one folder`}>
          <EditIcon /><span>Edit {t.kind === 'folder' ? 'folder' : 'series'}</span>
        </button>
        {devs.length > 1 && n > 0 && <MenuButton label={`${what} on another device`} className="btn sv-edit-pick" items={devs.map(a => (
          { label: `On ${agentLabel(a, s.agents)}${a.online ? '' : isPhoneAgent(a) ? ' (app not open)' : ' (offline)'}`, onClick: () => { editWhole(t, a.id) } }))}>
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
        </MenuButton>}
      </span>
    )
  }
  const photosN = (n: number) => `${n} photo${n === 1 ? '' : 's'}`
  /** "Download the whole series (31 photos)…" for a series or a folder of series */
  const downloadItem = (t: Target, name: string, n: number): MenuItem =>
    ({ label: `Download the whole ${t.kind === 'folder' ? 'folder' : 'series'} (${photosN(n)})…`, disabled: !n, sub: downloadKinds(() => seriesIds(t), name, n) })
  /** the phone's series card: its own button, so the first line says what it downloads */
  const downloadCardItems = (t: Target, name: string, n: number): MenuItem[] =>
    [{ label: `All of “${name}”, ${photosN(n)}, in order:`, disabled: true }, ...downloadKinds(() => seriesIds(t), name, n)]
  /** photos already known in order: a strip or frame, a frame holding frames, a subfolder. `what`: the entry's words,
   *  e.g. 'frame “01” only' */
  const downloadIdsItem = (ids: number[], name: string, what: string): MenuItem =>
    ({ label: `Download ${what} (${photosN(ids.length)})…`, disabled: !ids.length, sub: downloadKinds(() => ids, name.split('/').filter(Boolean).join(' - '), ids.length) })
  const importMiro = () => setMiro(true)
  const node = <>{askNode}{miro && <MiroImport onClose={() => setMiro(false)} onDone={id => {
    setMiro(false); done(); open({ kind: 'series', id }); s.toast('Made the series from the Miro board')
  }} />}{et.status}{editReq && <DeviceSheet current={et.target} send={false} onClose={() => setEditReq(null)}
    onPick={key => { et.choose(key); et.edit(key, editReq); setEditReq(null) }} />}</>
  return { node, editItem, editButton, ask, open, download, downloadItem, downloadCardItems, downloadIdsItem, importMiro, newSeries, newFolder, moveFolder, renameSeries, renameFolder, deleteSeries, deleteFolder, moveSeries, colorSeries, done, fail }
}
export type SeriesOps = ReturnType<typeof useSeriesOps>

export interface MenuItem { label: string; onClick?: () => void; danger?: boolean; sub?: MenuItem[]; swatches?: { value: string; pick: (c: string) => void }; disabled?: boolean }

/** A "⋯" button with a small menu under it. An entry with `sub` opens a second list in place. */
export function MenuButton({ label, items, className = 'smore', children }: { label: string; items: MenuItem[]; className?: string; children?: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  const [sub, setSub] = useState<MenuItem | null>(null)
  const btn = useRef<HTMLButtonElement>(null)
  const box = useRef<HTMLDivElement>(null)
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null)
  useLayoutEffect(() => {
    if (!open || !btn.current || !box.current) return
    const r = btn.current.getBoundingClientRect(), m = box.current.getBoundingClientRect()
    setPos({ left: Math.max(8, Math.min(window.innerWidth - m.width - 8, r.right - m.width)), top: r.bottom + m.height + 6 > window.innerHeight ? Math.max(8, r.top - m.height - 4) : r.bottom + 4 })
  }, [open, sub])
  useEffect(() => {
    if (!open) return
    const down = (e: Event) => { if (!box.current?.contains(e.target as Node) && !btn.current?.contains(e.target as Node)) setOpen(false) }
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('pointerdown', down, true); window.addEventListener('keydown', key)
    return () => { window.removeEventListener('pointerdown', down, true); window.removeEventListener('keydown', key) }
  }, [open])
  const list = sub?.sub || items
  return (
    <>
      <button ref={btn} type="button" className={className} aria-label={label} title={label} aria-haspopup="menu" aria-expanded={open}
        onPointerDown={e => e.stopPropagation()} onClick={e => { e.stopPropagation(); setSub(null); setOpen(o => !o) }}>
        {children || <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.7" /><circle cx="12" cy="12" r="1.7" /><circle cx="19" cy="12" r="1.7" /></svg>}
      </button>
      {open && (
        <div ref={box} className="smenu" role="menu" style={{ left: pos?.left ?? -9999, top: pos?.top ?? 0 }} onPointerDown={e => e.stopPropagation()} onClick={e => e.stopPropagation()}>
          {sub && <button type="button" className="smenu-back" onClick={() => setSub(null)}>‹ {sub.label.replace('…', '')}</button>}
          {list.map(it => it.swatches
            ? <div key={it.label} className="smenu-sw" role="group" aria-label={it.label}>
                <span className="small muted">{it.label}</span>
                {SERIES_COLORS.map(([c, n]) => <button key={c} type="button" className={'swatch' + (it.swatches!.value === c ? ' on' : '')} style={{ background: c }} title={n} aria-label={`${it.label}: ${n}`} onClick={() => { setOpen(false); it.swatches!.pick(c) }} />)}
              </div>
            : <button key={it.label} type="button" role="menuitem" className={it.danger ? 'danger' : ''} disabled={it.disabled}
                onClick={() => { if (it.sub) { setSub(it); return } setOpen(false); it.onClick?.() }}>{it.label}{it.sub ? ' ›' : ''}</button>)}
        </div>
      )}
    </>
  )
}
