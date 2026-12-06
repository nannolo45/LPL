// SPDX-License-Identifier: GPL-3.0-or-later
// Settings › The NAS as a worker (docs/nas-worker.md): darktable's engine in LPL's container. On/off, how many cores,
// automatic previews after a sync, the measured speed, and AI on the NAS (off until turned on): the models from
// darktable-ai's release, their sizes and licences, download (checked by SHA-256) and delete.
import { useEffect, useState } from 'react'
import { useStore } from '../store'
import { mb, nasApi, NasInfo, NasSettings as Sets } from '../nas'

function Seg<T extends string | boolean | number | null>({ label, help, value, options, onPick }:
  { label: string; help: string; value: T; options: [T, string][]; onPick: (v: T) => void }) {
  return (
    <div className="setrow">
      <div className="col" style={{ gap: 2, minWidth: 0, flex: '1 1 240px' }}>
        <span className="small">{label}</span>
        <span className="tiny muted">{help}</span>
      </div>
      <div className="seg" role="group" aria-label={label}>
        {options.map(([v, l]) => <button key={String(v)} className={value === v ? 'on' : ''} aria-pressed={value === v} onClick={() => onPick(v)}>{l}</button>)}
      </div>
    </div>
  )
}

export function NasSettings() {
  const s = useStore()
  const [info, setInfo] = useState<NasInfo | null>(null)
  const load = () => nasApi.info().then(setInfo).catch(e => s.toast(e.message))
  useEffect(() => {
    load()
    const t = window.setInterval(load, 3000)  // downloads and the benchmark move on their own
    return () => window.clearInterval(t)
  }, [])
  if (!info) return <span className="small muted">Asking the NAS…</span>
  const set = (b: Partial<Sets>) => nasApi.settings(b).then(load).catch(e => s.toast(e.message))
  const st = info.settings
  const cores = Array.from(new Set([1, 2, 4, Math.max(1, info.cpus - 1), info.cpus])).filter(n => n <= info.cpus).sort((a, b) => a - b)
  const b = info.bench
  return (
    <div className="col" style={{ gap: 4 }}>
      <span className="caps">The NAS as a worker</span>
      <span className="small soft" style={{ lineHeight: 1.5 }}>
        {info.engine ? <>darktable {info.engine.darktable_version || ''} engine on the NAS ({info.engine.arch}, {info.cpus} cores{info.memory.total ? `, ${mb(info.memory.total)} memory` : ''}).</>
          : <>No darktable engine in this image.</>}
        {info.reason ? <> <span className="sharedwarn">{info.reason}.</span></> : <> It renders previews, exports and (with AI on) denoises and upscales photos of the library, one job at a time.</>}
      </span>
      {info.engine && <>
        <Seg label="Work on the NAS" help="Off: the NAS takes no jobs and is not offered in the dialogs." value={st.enabled}
          options={[[true, 'On'], [false, 'Off']]} onPick={v => set({ enabled: v })} />
        <Seg label="Cores to use" help={`The NAS has ${info.cpus}. Default: all but one, so the library stays quick while a job runs.`}
          value={st.cores} options={[[null, `Default (${Math.max(1, info.cpus - 1)})`], ...cores.map(n => [n, String(n)] as [number, string])]} onPick={v => set({ cores: v })} />
        <Seg label="Previews after a sync" help="When an edit arrives without darktable's preview (a PC synced, darktable was closed): the NAS renders it. “When no PC is online” leaves it to a PC that can."
          value={st.auto_render} options={[['no_pc', 'When no PC is online'], ['always', 'Always'], ['off', 'Off']]} onPick={v => set({ auto_render: v as Sets['auto_render'] })} />
        <div className="setrow">
          <div className="col" style={{ gap: 2, minWidth: 0, flex: '1 1 240px' }}>
            <span className="small">Speed</span>
            <span className="tiny muted">
              {b ? <>Measured {new Date(b.measured * 1000).toLocaleDateString()}: {Object.entries(b.s_per_mp).map(([k, v]) => `${k} ${v < 1 ? v.toFixed(2) : Math.round(v)} s per MP`).join(' · ')}{b.raw ? ` (raw: ${b.raw})` : ''}.</>
                : <>Not measured yet: the estimates use numbers from another machine.</>}
            </span>
          </div>
          <button className="btn" disabled={!info.available} onClick={() => nasApi.bench().then(() => s.toast('Measuring the NAS: it shows on the bar at the top.')).catch(e => s.toast(e.message))}>Measure the NAS</button>
        </div>
        <span className="caps" style={{ marginTop: 10 }}>AI on the NAS</span>
        <Seg label="AI denoise and upscale" help="darktable's neural restore: raw denoise (DNG), denoise and 2× upscale (TIFF). The models are downloaded only when you ask; they need about 2 GB of free memory while they run."
          value={st.ai_enabled} options={[[true, 'On'], [false, 'Off']]} onPick={v => set({ ai_enabled: v })} />
        {st.ai_enabled && info.models.map(m => {
          const d = m.download
          return (
            <div key={m.id} className="setrow">
              <div className="col" style={{ gap: 2, minWidth: 0, flex: '1 1 240px' }}>
                <span className="small">{m.name} <span className="muted">· {m.task} · {m.license}</span></span>
                <span className="tiny muted">
                  {m.installed ? `On the NAS: ${mb(m.installed_bytes)}` : `Download ${mb(m.size)}`}
                  {d?.state === 'downloading' && d.total ? ` · downloading ${Math.round(100 * (d.done || 0) / d.total)} %` : ''}
                  {d?.state === 'installing' ? ' · installing' : ''}
                  {d?.state === 'failed' ? <span className="sharedwarn"> · failed: {d.error}</span> : null}
                </span>
              </div>
              {m.installed
                ? <button className="btn" onClick={() => window.confirm(`Delete ${m.name} from the NAS?`) && nasApi.deleteModel(m.id).then(load).catch(e => s.toast(e.message))}>Delete</button>
                : <button className="btn" disabled={d?.state === 'downloading' || d?.state === 'installing'} onClick={() => nasApi.download(m.id).then(load).catch(e => s.toast(e.message))}>Download</button>}
            </div>
          )
        })}
        {st.ai_enabled && <span className="tiny muted">From darktable-ai's release nightly-5.7.0, checked by SHA-256, kept in the data folder (ai-models). Each model's licence is on its line.</span>}
      </>}
    </div>
  )
}
