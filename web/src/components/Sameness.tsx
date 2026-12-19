// SPDX-License-Identifier: GPL-3.0-or-later
// Devices page: "Same result on every device" (src/sameness.ts, server/lpl/sameness.py).
import { useCallback, useEffect, useState } from 'react'
import { useStore } from '../store'
import { fmtWhen } from '../edits'
import { FoldSection } from './DevicesBits'
import { Compare, copyable, diffText, fileDiffText, SameOverview, summary, verdictMark } from '../sameness'
import { samenessApi } from '../samenessApi'

function CompareCard({ c, now }: { c: Compare; now: number }) {
  const [diffOf, setDiffOf] = useState<string | null>(null)
  const ref = c.devices.find(d => d.reference)
  const refName = ref?.name || 'the first device'
  return (
    <div className="card sharedpanel">
      <span className="small"><b>{c.filename || `photo ${c.photo_id}`}</b> <span className="muted">· {fmtWhen(c.created, now)}{c.ended ? '' : ' · rendering on each device…'}</span></span>
      {c.devices.map(d => (
        <span key={d.id} className="small"><b>{verdictMark(d)} {d.name}</b> <span className={d.diff && d.diff.verdict === 'different' ? 'sharedwarn' : 'muted'}>{diffText(d, refName)}</span>
          {c.ended && d.diff && d.diff.same_size && !d.reference && <> · <button className="linkbtn small" onClick={() => setDiffOf(diffOf === d.id ? null : d.id)}>{diffOf === d.id ? 'hide' : 'show'} where</button></>}
        </span>
      ))}
      {c.ended && (
        <div className="row wrap" style={{ gap: 8 }}>
          {c.devices.filter(d => d.state === 'done').map(d => (
            <figure key={d.id} style={{ margin: 0, flex: '1 1 220px', maxWidth: 420 }}>
              <img src={`/api/sameness/compare/${c.id}/image/${encodeURIComponent(d.id)}${diffOf && diffOf === d.id ? '?diff=1' : ''}`} alt={`${d.name}'s rendering`} style={{ width: '100%', display: 'block' }} />
              <figcaption className="tiny muted">{d.name}{diffOf === d.id ? ': difference from ' + refName + ' (black = same, 8× brighter)' : ''}</figcaption>
            </figure>
          ))}
        </div>
      )}
    </div>
  )
}

export function SamenessSection({ phone, now }: { phone: boolean; now: number }) {
  const s = useStore()
  const [o, setO] = useState<SameOverview | null>(null)
  const [runs, setRuns] = useState<Compare[]>([])
  const reload = useCallback(() => {
    samenessApi.overview().then(setO).catch(() => {})
    samenessApi.list().then(r => setRuns(r.items)).catch(() => {})
  }, [])
  useEffect(() => {
    reload()
    const t = window.setInterval(reload, 10000)
    return () => window.clearInterval(t)
  }, [reload])
  if (!o) return null
  const sum = summary(o)
  const copy = (from: string, name: string, what: string[]) =>
    samenessApi.copy(from, what).then(() => { s.toast(`${name} sends its files to the NAS`); window.setTimeout(reload, 15000) }).catch(e => s.toast(e.message))
  return (
    <FoldSection id="sameness" title="Same result on every device" summary={sum.text} warn={sum.warn} phone={phone}>
      <span className="small muted">An edit looks the same everywhere only when every device has the same darktable and the same files outside the edit: LUTs, colour profiles, watermarks and the lens database. Each device is compared with {o.devices.find(d => d.id === o.reference)?.name || 'the first one'}. To check a real photo: open it and choose “Compare rendering on every device”.</span>
      {o.devices.map(d => {
        const can = copyable(o, d)
        return (
          <div key={d.id} className="card sharedpanel">
            <span className="small"><b>{d.name}</b> <span className="muted">{d.id === o.reference ? '· the reference' : d.same ? '· same as the reference' : ''}{d.at ? ` · checked ${fmtWhen(d.at, now)}` : ''}{d.online ? '' : ' · offline'}</span></span>
            {d.rows.map(r => (
              <span key={r.field} className="small"><span className="muted">{r.label}:</span> <span className={r.same === false ? 'sharedwarn' : ''}>{r.text}{r.same === false ? ' · differs' : ''}</span>
                {r.files && <span className="tiny muted"> · {fileDiffText(r.files, d.name)}</span>}</span>
            ))}
            {can.length > 0 && <div><button className="btn" onClick={() => copy(d.id, d.name, can)}>Copy {d.name}'s {can.map(f => f === 'watermarks' ? 'watermarks' : f === 'icc_in' ? 'input profiles' : 'output profiles').join(' and ')} to the NAS</button></div>}
          </div>
        )
      })}
      {runs.map(c => <CompareCard key={c.id} c={c} now={now} />)}
    </FoldSection>
  )
}
