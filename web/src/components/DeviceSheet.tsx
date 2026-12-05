// SPDX-License-Identifier: GPL-3.0-or-later
// The phone's device picker for "Edit in darktable" (docs/phone-fixes-1.md fix 1): the devices LPL knows, by name, online
// or offline; the last one used is preselected (localStorage "lpl.phone.editTarget", else "lpl.editDevice"). Used by the
// photo page's button, the selection bar and the Versions panel on the phone.
import { useEffect, useRef, useState } from 'react'
import { useStore } from '../store'
import { useBackLayer } from '../back'
import { isPhoneAgent } from '../devices'
import { defaultEditTarget, editChoices, editJobIds, editStatus } from '../phonephoto'
import { usePhoneEdit } from './PhoneEdit'

export const K_TARGET = 'lpl.phone.editTarget'
const store = {
  get: (k: string) => { try { return localStorage.getItem(k) } catch { return null } },
  set: (k: string, v: string) => { try { localStorage.setItem(k, v) } catch { /* ignore */ } },
}
export type Handoff = { ids: number[]; start: number; series?: number | null; title?: string | null; version?: number | null
  /** R21: where the photos are sent from (undefined = the title; null = none, a tag list) */
  place?: string | null
  /** the photos the job checks out on the device; default ids. The photo page sends only its photo: ids is the list,
   *  which only the app link carries (as the filmstrip, fetched when opened) */
  jobIds?: number[] }

/** The chosen device, editing there, and the short status after it. A job is queued for the chosen agent. When that
 *  agent is a phone and this is a browser on Android, the status also offers the hand-off link to open the darktable
 *  app now (the user taps it if that phone is this one: LPL doesn't guess). */
export function useEditTarget(floating = false) {
  const s = useStore()
  const ph = usePhoneEdit()
  const [chosen, setChosen] = useState<string | null>(() => store.get(K_TARGET))
  const [st, setSt] = useState<{ text: string; app: Handoff | null } | null>(null)
  const timer = useRef<number>()
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const target = s.isLocal ? null : defaultEditTarget(s.agents, chosen, store.get('lpl.editDevice'))
  const choose = (key: string) => { setChosen(key); store.set(K_TARGET, key) }
  const edit = (key: string, h: Handoff) => {
    const a = s.agents.find(x => x.id === key)
    const app = !!a && isPhoneAgent(a) && ph.available ? h : null
    setSt({ text: editStatus(key, s.agents), app })
    window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setSt(null), app ? 12000 : 6000)
    s.editOn(editJobIds(h), key, h.version ?? undefined, h.title ?? null, h.place)
  }
  const status = <>
    {st && (!floating || st.app) && <span className={floating ? 'toast row' : 'small pp-status'} role="status"
      style={floating ? { gap: 6, top: 'calc(70px + env(safe-area-inset-top))', bottom: 'auto' } : undefined}>{st.text}
      {st.app && <> · <a href={ph.link(st.app)} onClick={ph.tapped} style={{ color: 'inherit', fontWeight: 600 }}>Open the darktable app</a></>}</span>}
    {ph.note}
  </>
  return { target, choose, edit, status, clear: () => setSt(null) }
}

export /** Where to edit: the devices LPL knows, by name, online or offline (docs/phone-fixes-1.md fix 1). `send`: picking
 *  opens the photo there. */
function DeviceSheet({ current, send, onPick, onClose }: {
  current: string | null; send: boolean; onPick: (key: string) => void; onClose: () => void
}) {
  const s = useStore()
  useBackLayer(true, onClose)  // Back closes the picker first
  const ch = editChoices(s.agents)
  return (
    <>
      <div className="backdrop" onClick={onClose} />
      <div className="sheet" role="dialog" aria-label={send ? 'Send to device' : 'Edit in darktable on'}>
        <span className="grab" />
        <div className="row sheet-h"><span className="display grow sheet-t">{send ? 'Send to device' : 'Edit in darktable on'}</span>
          <button className="btn big sheet-x" onClick={onClose}>Cancel</button></div>
        <div className="col pp-devs" role="radiogroup" aria-label="Device">
          {ch.map(c => (
            <button key={c.key} role="radio" aria-checked={c.key === current} className={'pp-dev' + (c.key === current ? ' on' : '')} onClick={() => onPick(c.key)}>
              <span className="pp-radio" aria-hidden="true" />
              <b className="ellipsis grow">{c.label}</b>
              {c.online ? <span className="pill-ok"><i />online</span> : <span className="pill-off"><i />offline</span>}
            </button>
          ))}
          {!ch.length && <span className="muted">No devices yet. Install the LPL agent on a PC with darktable, or the darktable app on a phone.</span>}
        </div>
        <span className="small muted">Opens on that device right away, or as soon as it's online. Ratings, labels and tags are saved to the XMP right away.</span>
      </div>
    </>
  )
}

/** "Edit in darktable" for some photos (the selection bar, a version): the picker first, then the job goes to the
 *  device picked. Phone layout only, not in local mode. */
export function EditOnDevice({ ids, start, version, series, title, place, label, className = 'btn big' }: Handoff & { label: string; className?: string }) {
  const s = useStore()
  const t = useEditTarget(true)  // the store's toast says where it went; this only adds the app link
  const [open, setOpen] = useState(false)
  if (!s.isMobile || s.isLocal || !ids.length) return null
  return (
    <>
      <button className={className} aria-haspopup="dialog" onClick={() => setOpen(true)}>{label}</button>
      {t.status}
      {open && <DeviceSheet current={t.target} send={false} onPick={key => { t.choose(key); setOpen(false); t.edit(key, { ids, start, version, series, title, place }) }}
        onClose={() => setOpen(false)} />}
    </>
  )
}
