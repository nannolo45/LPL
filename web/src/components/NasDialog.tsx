// SPDX-License-Identifier: GPL-3.0-or-later
// "Process on NAS…" for a selection (docs/nas-worker.md): AI raw denoise, AI denoise, AI upscale 2×, export. Shows
// what it makes, "about N min" from the NAS's own measurement, and the NAS's refusal (AI off, model missing, too
// little memory) before anything starts. The job then shows on the bar at the top.
import { useEffect, useState } from 'react'
import { useStore } from '../store'
import { useBackLayer } from '../back'
import { KIND_LABEL, KIND_MAKES, nasApi, NasEstimate, NasJobOptions, NasKind } from '../nas'

const ASK = 'lpl-nas-ask'
const REFRESH = 'lpl-render-refresh'  // the bar at the top (RenderProgress) reloads

/** Open the dialog for these photos. */
export function processOnNas(ids: number[]) {
  window.dispatchEvent(new CustomEvent(ASK, { detail: { ids } }))
}

const KINDS: NasKind[] = ['rawdenoise', 'denoise', 'upscale', 'export']

export function NasDialog() {
  const s = useStore()
  const [ids, setIds] = useState<number[] | null>(null)
  const [kind, setKind] = useState<NasKind>(() => (localStorage.getItem('lpl.naskind') as NasKind) || 'rawdenoise')
  const [fmt, setFmt] = useState('jpeg')
  const [size, setSize] = useState(0)
  const [quality, setQuality] = useState(92)
  const [folder, setFolder] = useState('')
  const [est, setEst] = useState<NasEstimate | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const h = (e: Event) => { setIds((e as CustomEvent).detail.ids); setBusy(false) }
    window.addEventListener(ASK, h)
    return () => window.removeEventListener(ASK, h)
  }, [])
  const options: NasJobOptions = kind === 'export' ? { format: fmt, ...(size ? { size } : {}), ...(fmt === 'jpeg' ? { quality } : {}) } : {}
  const key = JSON.stringify([ids, kind, options])
  useEffect(() => {
    if (!ids) return
    setEst(null); setErr('')
    nasApi.estimate(kind, ids, options).then(setEst).catch(e => setErr(e.message))
  }, [key])
  const close = () => setIds(null)
  useBackLayer(ids != null, close)
  if (!ids) return null
  const go = () => {
    setBusy(true)
    try { localStorage.setItem('lpl.naskind', kind) } catch { /* ignore */ }
    nasApi.start(kind, ids, options, kind === 'export' ? folder.trim() : undefined)
      .then(r => { s.toast(`${KIND_LABEL[kind]} on the NAS: ${ids.length} photo${ids.length === 1 ? '' : 's'}, ${r.estimate.text}.`); window.dispatchEvent(new Event(REFRESH)); close() })
      .catch(e => { setErr(e.message); setBusy(false) })
  }
  const big = s.isMobile ? ' big' : ''
  return (
    <>
      <div className="backdrop" onClick={close} />
      <div className={(s.isMobile ? 'sheet' : 'dialog') + ' renderdlg'} role="dialog" aria-label="Process on the NAS">
        {s.isMobile && <span className="grab" />}
        <span className={'display' + (s.isMobile ? ' sheet-t' : '')} style={s.isMobile ? undefined : { fontSize: 19, fontWeight: 500 }}>
          Process {ids.length} photo{ids.length === 1 ? '' : 's'} on the NAS
        </span>
        <div className="seg" role="group" aria-label="What to do">
          {KINDS.map(k => <button key={k} className={kind === k ? 'on' : ''} aria-pressed={kind === k} onClick={() => setKind(k)}>{KIND_LABEL[k].replace('Exporting', 'Export')}</button>)}
        </div>
        <span className="small soft" style={{ lineHeight: 1.5 }}>Makes {KIND_MAKES[kind]}.</span>
        {kind === 'export' && (
          <div className="col" style={{ gap: 6 }}>
            <label className="row small" style={{ gap: 8 }}>Format
              <select value={fmt} onChange={e => setFmt(e.target.value)}>
                <option value="jpeg">JPEG</option><option value="tiff">TIFF</option><option value="png">PNG</option><option value="webp">WebP</option>
              </select>
            </label>
            <label className="row small" style={{ gap: 8 }}>Long edge
              <select value={size} onChange={e => setSize(Number(e.target.value))}>
                <option value={0}>full size</option><option value={1080}>1080 px</option><option value={2048}>2048 px</option><option value={3840}>3840 px</option>
              </select>
            </label>
            {fmt === 'jpeg' && <label className="row small" style={{ gap: 8 }}>Quality
              <input type="number" min={50} max={100} value={quality} onChange={e => setQuality(Math.max(1, Math.min(100, Number(e.target.value) || 92)))} style={{ width: 70 }} />
            </label>}
            <label className="col small" style={{ gap: 4 }}>Folder
              <input type="text" value={folder} placeholder="exports/nas-<job> in the data folder" onChange={e => setFolder(e.target.value)} />
              <span className="tiny muted">Inside the data folder (relative to its exports folder) or the library (absolute path). Downloads: the photo's exports.</span>
            </label>
          </div>
        )}
        {err ? <span className="small sharedwarn">{err}</span>
          : !est ? <span className="small muted">Asking the NAS…</span>
          : est.refuse ? <span className="small sharedwarn">{est.refuse}</span>
          : <span className="small">{est.text[0].toUpperCase() + est.text.slice(1)} on the NAS{est.measured ? '' : ' (not measured yet: Settings › The NAS as a worker › Measure)'}.</span>}
        <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
          <button type="button" className={'btn' + big} onClick={close}>Cancel</button>
          <button type="button" className={'btn primary' + big} disabled={busy || !est || !!est.refuse || !!err} onClick={go}>Start</button>
        </div>
      </div>
    </>
  )
}

type Made = { photo_id: number; task: string; filename: string }
const TASK_WORD: Record<string, string> = { rawdenoise: 'AI raw denoise', denoise: 'AI denoise', upscale: 'AI upscale' }

/** The photo panel: the files the NAS made from this photo (DNG, TIFF: photos of their own, next to it), or the
 *  photo this one was made from. Nothing when neither. */
export function NasMade({ id }: { id: number }) {
  const [d, setD] = useState<{ derived: Made[]; derived_from: Made | null } | null>(null)
  useEffect(() => {
    let live = true
    fetch(`/api/photos/${id}/versions`, { credentials: 'same-origin' }).then(r => r.ok ? r.json() : null)
      .then(r => { if (live && r) setD({ derived: r.derived || [], derived_from: r.derived_from || null }) }).catch(() => {})
    return () => { live = false }
  }, [id])
  if (!d || (!d.derived.length && !d.derived_from)) return null
  return (
    <div className="col" style={{ gap: 2 }}>
      {d.derived_from && <span className="tiny muted">Made on the NAS ({TASK_WORD[d.derived_from.task] || d.derived_from.task}) from <a href={`?photo=${d.derived_from.photo_id}`}>{d.derived_from.filename}</a></span>}
      {d.derived.length > 0 && <span className="tiny muted">Made from it on the NAS: {d.derived.map((m, i) => <span key={m.photo_id}>{i ? ', ' : ''}<a href={`?photo=${m.photo_id}`}>{m.filename}</a> ({TASK_WORD[m.task] || m.task})</span>)}</span>}
    </div>
  )
}
