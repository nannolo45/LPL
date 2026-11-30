// SPDX-License-Identifier: GPL-3.0-or-later
// The phone's photo page (docs/phone-photo-page.md, mockup A "photo first"): header with ‹, "n of N", full screen
// and ⋮; the photo (swipe = next/previous, tap = full screen); name and one meta line; rating and labels on one row;
// one "Edit in darktable" split button with a device picker; Series, Tags and Details folded. Phone layout only.
import { useEffect, useRef, useState } from 'react'
import { api, AutotagInfo, Photo } from '../api'
import { useStore } from '../store'
import { LABELS } from '../fields'
import { useBackLayer } from '../back'
import { fmtCount } from '../phonelayout'
import {
  defaultEditTarget, detailsSummary, editChoices, editStatus, editTargetLine, lookWord, metaLine, PHONE_TARGET, PhotoSection,
  positionLabel, readSections, rejectTap, SectionsOpen, seriesSummary, starTap, swipeStep, tagsSummary,
} from '../phonephoto'
import { HideButton, metaFor, SeriesPicker, TagPanel, WhereLine } from './Inspector'
import { AutotagLine } from './Autotag'
import { LastEdit } from './EditRecord'
import { Thumb } from './Library'
import { ExportsList } from './Exports'
import { useVersionsFor, VersionsStrip } from './Versions'
import { usePhoneEdit, useListTitle } from './PhoneEdit'
import { SeriesLine, usePhotoSeries } from './SeriesLine'
import { IC, MenuSheet, MHeader } from './PhoneLibrary'
import { updatePreviews } from './RenderProgress'

const K_TARGET = 'lpl.phone.editTarget', K_SECTIONS = 'lpl.phone.photoSections'
const store = {
  get: (k: string) => { try { return localStorage.getItem(k) } catch { return null } },
  set: (k: string, v: string) => { try { localStorage.setItem(k, v) } catch { /* ignore */ } },
}

const FS_ICON = <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" /></svg>

/** Reject ✕, five stars (the current star again = 0 stars) and the five colour labels, on one row. */
function RateRow({ p, version }: { p: Photo; version?: number }) {
  const s = useStore()
  const m = metaFor(s.meta, version)
  const r = p.rating
  return (
    <div className="pp-rate" role="group" aria-label="Rating and labels">
      <button className={'pp-rej' + (r === -1 ? ' on' : '')} aria-label={r === -1 ? 'Rejected. Tap to undo' : 'Reject'} aria-pressed={r === -1}
        onClick={() => m({ rating: rejectTap(r) }, [p.id])}>✕</button>
      <span className="pp-stars">
        {[1, 2, 3, 4, 5].map(n => (
          <button key={n} className={'starbtn' + (r >= n ? ' on' : '')} aria-label={r === n ? `${n} stars. Tap again for 0 stars` : `Rate ${n} stars`}
            onClick={() => m({ rating: starTap(r, n) }, [p.id])}>★</button>
        ))}
      </span>
      <span className="pp-dots">
        {LABELS.map(l => {
          const on = p.labels.includes(l.i)
          return <button key={l.i} className={'pp-dot' + (on ? ' on' : '')} aria-label={`Toggle ${l.name} label`} aria-pressed={on}
            onClick={() => m({ toggle_label: l.i }, [p.id])}><i style={{ background: l.c }} /></button>
        })}
      </span>
    </div>
  )
}

/** Where to edit: this phone, then each device; the explanation lives here. `send`: picking opens the photo there. */
function DeviceSheet({ current, phoneApp, send, onPick, onClose }: {
  current: string | null; phoneApp: boolean; send: boolean; onPick: (key: string) => void; onClose: () => void
}) {
  const s = useStore()
  useBackLayer(true, onClose)  // Back closes the picker first
  const ch = editChoices(s.agents, phoneApp)
  return (
    <>
      <div className="backdrop" onClick={onClose} />
      <div className="sheet" role="dialog" aria-label={send ? 'Send to device' : 'Edit in darktable on'}>
        <span className="grab" />
        <div className="row"><span className="display grow" style={{ fontSize: 19, fontWeight: 500 }}>{send ? 'Send to device' : 'Edit in darktable on'}</span>
          <button className="btn big" onClick={onClose}>Cancel</button></div>
        <div className="col pp-devs" role="radiogroup" aria-label="Device">
          {ch.map(c => (
            <button key={c.key} role="radio" aria-checked={c.key === current} className={'pp-dev' + (c.key === current ? ' on' : '')} onClick={() => onPick(c.key)}>
              <span className="pp-radio" aria-hidden="true" />
              <span className="col grow" style={{ gap: 2, minWidth: 0 }}>
                <b className="ellipsis">{c.here ? 'This phone' : c.label}</b>
                <span className="small muted">{c.here ? 'the darktable app' : c.online ? (c.phone ? 'darktable app open' : 'opens right away') : (c.phone ? 'app not open · opens when it is back' : 'offline · opens when it is back')}</span>
              </span>
              {!c.here && (c.online ? <span className="pill-ok"><i />online</span> : <span className="pill-off"><i />offline</span>)}
            </button>
          ))}
          {!ch.length && <span className="muted">No devices yet. Install the LPL agent on a PC with darktable, or the darktable app on this phone.</span>}
        </div>
        <span className="small muted">Opens on one of your devices (or as soon as it's online). Ratings, labels and tags are saved to the XMP right away.
          {!send && ' The choice is remembered on this phone.'}</span>
      </div>
    </>
  )
}

/** One "Edit in darktable" button with "on <device>" and ▾ for the device picker; a short status after a tap. */
function EditButton({ p, ids, version, sendOpen, setSendOpen }: {
  p: Photo; ids: number[]; version?: number; sendOpen: boolean; setSendOpen: (v: boolean) => void
}) {
  const s = useStore()
  const ph = usePhoneEdit()
  const list = useListTitle()
  const [chosen, setChosen] = useState<string | null>(() => store.get(K_TARGET))
  const [picker, setPicker] = useState(false)
  const [status, setStatus] = useState('')
  const timer = useRef<number>()
  useEffect(() => () => window.clearTimeout(timer.current), [])
  useEffect(() => setStatus(''), [p.id])
  const target = s.isLocal ? null : defaultEditTarget(s.agents, ph.available, chosen, store.get('lpl.editDevice'))
  const say = (t: string) => { setStatus(t); window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setStatus(''), 6000) }
  const go = (key: string | null) => {
    if (key == null || key === PHONE_TARGET) { s.editInDarktable([p.id]); return }  // local mode, or no device yet
    say(editStatus(key, s.agents))
    s.editOn([p.id], key)
  }
  const pick = (key: string) => {
    setChosen(key); store.set(K_TARGET, key); setPicker(false)
    if (sendOpen) {
      setSendOpen(false)
      if (key === PHONE_TARGET) { say(editStatus(key, s.agents)); ph.tapped(); location.href = ph.link({ ids, start: p.id, series: list.series, title: list.title, version }) }
      else go(key)
    }
  }
  const line = s.isLocal ? 'on this computer' : editTargetLine(target, s.agents)
  const body = <><b>Edit in darktable</b><span className="small">{line}</span></>
  return (
    <div className="col" style={{ gap: 6 }}>
      <div className="pp-edit">
        {target === PHONE_TARGET
          ? <a className="pp-edit-main" href={ph.link({ ids, start: p.id, series: list.series, title: list.title, version })}
              onClick={() => { say(editStatus(PHONE_TARGET, s.agents)); ph.tapped() }}>{body}</a>
          : <button className="pp-edit-main" onClick={() => go(target)}>{body}</button>}
        {!s.isLocal && <button className="pp-edit-pick" aria-label="Choose the device" aria-haspopup="dialog" onClick={() => setPicker(true)}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
        </button>}
      </div>
      {status && <span className="small pp-status" role="status">{status}</span>}
      {ph.note}
      {(picker || sendOpen) && <DeviceSheet current={target} phoneApp={ph.available} send={sendOpen && !picker}
        onPick={pick} onClose={() => { setPicker(false); setSendOpen(false) }} />}
    </div>
  )
}

function Fold({ k, title, summary, open, flip, children }: { k: PhotoSection; title: string; summary: string; open: boolean; flip: (k: PhotoSection) => void; children: React.ReactNode }) {
  return (
    <section className={'pp-fold' + (open ? ' open' : '')} data-section={k}>
      <button className="pp-fold-h" aria-expanded={open} onClick={() => flip(k)}>
        <b>{title}</b><span className="pp-sum ellipsis">{summary}</span>
        <svg className="pp-chev" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </button>
      {open && <div className="col pp-fold-b">{children}</div>}
    </section>
  )
}

export function PhonePhotoPage({ id, onBack, onNewTab, onOpenFolder, onOpenSeries }: {
  id: number; onBack: () => void; onNewTab: () => void; onOpenFolder: (folder: string) => void; onOpenSeries: (id: number) => void
}) {
  const s = useStore()
  const idx = s.items.findIndex(p => p.id === id)
  const [extra, setExtra] = useState<Photo | null>(null)
  useEffect(() => { if (idx < 0) api.photo(id).then(setExtra).catch(() => {}) }, [id, idx])
  const p = idx >= 0 ? s.items[idx] : extra
  const vv = useVersionsFor(p ?? null)  // versions (R17): rating, labels and tags are those of the version being viewed
  const series = usePhotoSeries(id)
  const [look, setLook] = useState<AutotagInfo | null>(null)
  useEffect(() => { let on = true; api.photo(id).then(x => { if (on) setLook(x.autotag ?? null) }).catch(() => {}); return () => { on = false } }, [id, p?.meta_mtime])
  const [open, setOpen] = useState<SectionsOpen>(() => readSections(store.get(K_SECTIONS)))
  const flip = (k: PhotoSection) => setOpen(o => { const n = { ...o, [k]: !o[k] }; store.set(K_SECTIONS, JSON.stringify(n)); return n })
  const [menu, setMenu] = useState(false)
  const [send, setSend] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)
  useEffect(() => { scrollRef.current?.scrollTo?.({ top: 0 }) }, [id])
  // swipe on the photo: not while pinching (two fingers at any point) or in full screen; a swipe is not a tap
  const touch = useRef<{ x: number; y: number; t: number; multi: boolean; swiped: boolean } | null>(null)
  if (!p) return null
  const view = vv.view ?? p
  const nav = (d: number) => {
    const n = s.items[idx + d]
    if (idx + d >= s.items.length - 5) s.loadMore()
    if (idx >= 0 && n) s.setSel([n.id])
  }
  const openFull = () => s.setFullscreen(idx >= 0 ? { list: s.items, index: idx } : { list: [p], index: 0 })
  const onTouchStart = (e: React.TouchEvent) => {
    const t = e.touches[0]
    if (e.touches.length > 1) { if (touch.current) touch.current.multi = true; return }
    touch.current = { x: t.clientX, y: t.clientY, t: Date.now(), multi: false, swiped: false }
  }
  const onTouchMove = (e: React.TouchEvent) => { if (e.touches.length > 1 && touch.current) touch.current.multi = true }
  const onTouchEnd = (e: React.TouchEvent) => {
    const st = touch.current
    if (!st || st.multi || s.fullscreen || e.touches.length > 0) return
    const t = e.changedTouches[0]
    const step = swipeStep(t.clientX - st.x, t.clientY - st.y, Date.now() - st.t)
    if (step) { st.swiped = true; nav(step) }
  }
  const onClick = () => { const st = touch.current; if (st && (st.swiped || st.multi)) { touch.current = null; return } openFull() }
  const reveal = (sel: string) => {
    setOpen(o => { const n = { ...o, details: true }; store.set(K_SECTIONS, JSON.stringify(n)); return n })
    window.setTimeout(() => scrollRef.current?.querySelector(sel)?.scrollIntoView?.({ block: 'start', behavior: 'smooth' }), 50)
  }
  const ids = idx >= 0 ? s.items.map(x => x.id) : [p.id]
    const menuItems: ([string, () => void] | null)[] = [
    ['Open in new tab', onNewTab],
    s.isLocal ? null : ['Send to device…', () => setSend(true)],
    ['Versions', () => reveal('[data-part="versions"]')],
    ['Edit record', () => reveal('[data-part="edits"]')],
    ['Open folder', () => onOpenFolder(p.folder)],
  ]
  const lw = lookWord(look)
  return (
    <>
      <MHeader title={positionLabel(idx, s.total, fmtCount) || p.filename} onBack={onBack} backLabel="Back to the list"
        right={<>
          <button className="iconbtn" aria-label="View full screen" onClick={openFull}>{FS_ICON}</button>
          <button className="iconbtn" aria-label="More options" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu(true)}>{IC.more}</button>
        </>} />
      <div className="scroll pp" ref={scrollRef} style={{ padding: 0 }}>
        <div className={'pp-photo' + (view.rating === -1 ? ' rejected' : '')} role="button" aria-label="View full screen. Swipe for the next or previous photo"
          onClick={onClick} onTouchStart={onTouchStart} onTouchMove={onTouchMove} onTouchEnd={onTouchEnd}>
          <Thumb p={p} size="l" style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
        </div>
        <div className="col" style={{ padding: '12px 16px 24px', gap: 14 }}>
          <div className="col pp-name">
            <b className="ellipsis">{p.filename}</b>
            {metaLine(p) && <span className="small muted ellipsis">{metaLine(p)}</span>}
            <span className="small muted ellipsis" title={p.folder}>{p.folder}</span>
          </div>
          <RateRow p={view} version={vv.mv} />
          <EditButton p={p} ids={ids} sendOpen={send} setSendOpen={setSend} />
          <WhereLine id={p.id} />
          <div className="col" style={{ gap: 8 }}>
            <Fold k="series" title="Series" summary={seriesSummary(series.map(x => x.name))} open={open.series} flip={flip}>
              <SeriesLine id={p.id} list={series} onOpen={onOpenSeries} />
              <SeriesPicker ids={[p.id]} />
            </Fold>
            <Fold k="tags" title="Tags" summary={tagsSummary(view.tags)} open={open.tags} flip={flip}>
              <TagPanel photos={[view]} version={vv.mv} />
            </Fold>
            <Fold k="details" title="Details" summary={detailsSummary({ look: lw, versions: p.versions ?? 1 })} open={open.details} flip={flip}>
              <AutotagLine id={p.id} />
              <div className="col" style={{ gap: 6 }}>
                <span className="small"><b>Preview</b> <span className="muted">· {p.preview_state < 0 ? 'none (could not be made)' : p.preview_state === 0 ? 'being made' : 'ready'} · darktable: {p.edited ? 'edited' : 'not edited'}</span></span>
                {!s.isLocal && !!p.edited && <button className="btn big" onClick={() => updatePreviews({ ids: [p.id] }, 'this photo', s.toast)}>Update preview from the edit</button>}
              </div>
              <div data-part="versions" className="col" style={{ gap: 6 }}>
                {vv.list ? <VersionsStrip p={p} list={vv.list} n={vv.n} /> : <span className="small muted">One version (the photo itself).</span>}
              </div>
              <ExportsList p={p} />
              <div data-part="edits"><LastEdit p={p} /></div>
              <HideButton photos={[p]} big />
            </Fold>
          </div>
        </div>
      </div>
      {menu && <MenuSheet items={menuItems} onClose={() => setMenu(false)} />}
    </>
  )
}
