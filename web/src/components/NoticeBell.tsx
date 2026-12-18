// SPDX-License-Identifier: GPL-3.0-or-later
// The bell: the notification center (docs/notifications.md). Previews being rendered on a PC or the NAS (with how far
// they are), what ended in the last day, scans that found new ratings or edits. The render bar under the top bar can
// be put away into it and brought back from it.
import { useEffect, useState } from 'react'
import { api } from '../api'
import { useStore } from '../store'
import { useBackLayer } from '../back'
import { ago } from '../transfer'
import { Bar } from './DevicesBits'
import { awayJobs, barNever, bringBack, markSeen, Notice, NOTICES_CHANGED, progressText, seenAt, setBarNever, unseen } from '../notices'

const BELL = (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M6 8a6 6 0 1112 0c0 7 3 8 3 8H3s3-1 3-8" /><path d="M10.3 20a1.9 1.9 0 003.4 0" />
  </svg>
)

/** The items, polled: every 4 s while something is going or the panel is open, else every 20 s. */
function useNotices(open: boolean) {
  const [items, setItems] = useState<Notice[]>([])
  const [now, setNow] = useState(Date.now() / 1000)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let alive = true
    const load = () => api.notices().then(r => { if (alive) { setItems(r.items); setNow(r.server_time) } }).catch(() => {})
    load()
    const busy = open || items.some(i => i.active)
    const t = window.setInterval(load, busy ? 4000 : 20000)
    const h = () => setTick(x => x + 1)
    window.addEventListener(NOTICES_CHANGED, h)
    window.addEventListener('lpl-render-refresh', load)
    return () => { alive = false; window.clearInterval(t); window.removeEventListener(NOTICES_CHANGED, h); window.removeEventListener('lpl-render-refresh', load) }
  }, [open, items.some(i => i.active)])
  return { items, now, tick, reload: () => api.notices().then(r => { setItems(r.items); setNow(r.server_time) }).catch(() => {}) }
}

export function NoticeBell({ phone }: { phone?: boolean }) {
  const s = useStore()
  const [open, setOpen] = useState(false)
  const { items, now, reload } = useNotices(open)
  const [seen, setSeen] = useState(seenAt())
  useEffect(() => { const h = () => setSeen(seenAt()); window.addEventListener(NOTICES_CHANGED, h); return () => window.removeEventListener(NOTICES_CHANGED, h) }, [])
  const close = () => { setOpen(false); markSeen(now) }
  useBackLayer(open, close)
  const n = unseen(items, seen)
  const running = items.filter(i => i.active)
  const awayN = running.filter(i => i.job != null && awayJobs().includes(i.job)).length
  const label = `Notifications${running.length ? `: ${running.length} going on` : ''}${n ? `, ${n} new` : ''}`
  return (
    <>
      <button className={(phone ? 'iconbtn' : 'btn ghost') + ' bell' + (open ? ' on' : '')} aria-label={label} title={label} aria-expanded={open}
        onClick={() => (open ? close() : setOpen(true))}>
        {BELL}
        {running.length > 0 && <i className="bell-busy" aria-hidden="true" />}
        {n > 0 && <b className="bell-n" aria-hidden="true">{n > 9 ? '9+' : n}</b>}
      </button>
      {open && <>
        <div className="backdrop bell-backdrop" onClick={close} />
        <div className={(phone ? 'sheet' : 'bellpanel') + ' noticepanel'} role="dialog" aria-label="Notifications">
          {phone && <span className="grab" />}
          <div className="row" style={{ gap: 8 }}>
            <span className="display grow" style={{ fontSize: 18, fontWeight: 500 }}>Notifications</span>
            {items.some(i => !i.active) && <button className="btn tiny" onClick={() => api.noticesClear().then(reload).catch(e => s.toast(e.message))}>Clear</button>}
            {phone ? null : <button className="btn tiny ghost" aria-label="Close" onClick={close}>×</button>}
          </div>
          {running.length > 0 && <span className="caps">Going on now</span>}
          {running.map(i => <Item key={i.id} i={i} now={now} />)}
          {running.length > 0 && (awayN > 0
            ? <button className="btn tiny" style={{ alignSelf: 'flex-start' }} onClick={() => bringBack()}>Show the progress bar again</button>
            : <span className="tiny muted">The bar under the top bar shows these too. Put it away with its ⌄ button; it stays here.</span>)}
          <span className="caps" style={{ marginTop: running.length ? 8 : 0 }}>Last 24 hours</span>
          {items.filter(i => !i.active).map(i => <Item key={i.id} i={i} now={now} fresh={(i.ts || 0) > seen} />)}
          {!items.some(i => !i.active) && <span className="small muted">Nothing yet.</span>}
          <label className="row small" style={{ gap: 8, marginTop: 6 }}>
            <input type="checkbox" checked={!barNever()} onChange={e => setBarNever(!e.target.checked)} />
            Show a progress bar under the top bar while previews render
          </label>
        </div>
      </>}
    </>
  )
}

function Item({ i, now, fresh }: { i: Notice; now: number; fresh?: boolean }) {
  return (
    <div className={'notice ' + i.level + (fresh ? ' fresh' : '')}>
      <span className="small">{i.text}{i.why ? <span className="muted"> · for {i.why}</span> : null}</span>
      {i.active && i.total ? <Bar fraction={(i.done || 0) / i.total} label={i.text} still={i.online === false} /> : null}
      <span className="tiny muted">{i.active ? progressText(i) || 'waiting' : i.ts ? ago(i.ts, now) : ''}</span>
    </div>
  )
}
