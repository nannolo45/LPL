// SPDX-License-Identifier: GPL-3.0-or-later
// Settings › Devices & library on a PC that hosts its own library (docs/host-from-pc.md): where it listens, the
// addresses (with QR codes) to give the phone and the other PCs, and, on that PC only, its photo folders.
import { useEffect, useState } from 'react'
import { api, call } from '../api'
import { useStore } from '../store'
import { addressLabel, bindLine, HostInfo, qrSrc, sortedAddresses } from '../hosting'
import { FolderPicker } from './Send'

type Root = { name: string; path: string; online: boolean; count: number }

export function HostSettings() {
  const s = useStore()
  const [h, setH] = useState<HostInfo | null>(null)
  const [roots, setRoots] = useState<Root[]>([])
  const [path, setPath] = useState('')
  const [picker, setPicker] = useState(false)
  const load = () => {
    call<HostInfo>('GET', '/api/host').then(i => {
      setH(i)
      if (i.on_this_pc) api.libraryFolders().then(r => setRoots(r.folders)).catch(() => {})
    }).catch(() => {})
  }
  useEffect(load, [])
  if (!h?.hosting) return null
  const copy = (u: string) => navigator.clipboard?.writeText(u).then(() => s.toast('Address copied'), () => s.toast(u))
  const add = (p: string) => api.libraryAdd(p).then(r => { s.toast(`Added ${r.name}; looking for photos…`); setPath(''); load() }).catch(e => s.toast(e.message))
  const remove = (n: string) => window.confirm(`Remove “${n}” from the library? The files stay on this PC.`)
    && api.libraryRemove(n).then(() => { load(); s.reload() }).catch(e => s.toast(e.message))
  const addrs = sortedAddresses(h)
  return (
    <div className="col" style={{ gap: 6 }}>
      <span className="caps">This PC hosts the library</span>
      <span className="small soft">{bindLine(h)}</span>
      <span className="small muted">Open one of these on the phone (browser or the LightPhotoLibrary app) and in the darktable app, with the library's password. When this PC sleeps or is off, the phone shows the library as offline; photos already in the darktable app stay editable and are sent when it is back.</span>
      {addrs.length ? addrs.map(a => (
        <div key={a.url} className="row wrap" style={{ gap: 10, alignItems: 'center' }}>
          {qrSrc(a) && <img src={qrSrc(a)!} alt={`QR code of ${a.url}`} width={96} height={96} style={{ background: '#fff', borderRadius: 4 }} />}
          <div className="col" style={{ gap: 2, minWidth: 0 }}>
            <span className="tiny muted">{addressLabel(a)}</span>
            <code className="small ellipsis">{a.url}</code>
          </div>
          <button className="btn" onClick={() => copy(a.url)}>Copy</button>
        </div>
      )) : <span className="small muted">No network address found: is this PC connected to the network?</span>}
      {h.on_this_pc && <>
        <span className="caps" style={{ marginTop: 8 }}>Photo folders on this PC</span>
        {roots.map(r => (
          <div key={r.name} className="row">
            <span className={r.online ? 'pill-ok' : 'pill-off'}><i />{r.online ? 'available' : 'not connected'}</span>
            <b>{r.name}</b><span className="small muted grow ellipsis">{r.path} · {r.count} photos</span>
            <button className="btn" onClick={() => remove(r.name)}>Remove</button>
          </div>
        ))}
        <div className="row">
          <input className="input grow" placeholder="Folder path, e.g. D:\Photos" value={path} onChange={e => setPath(e.target.value)} onKeyDown={e => e.key === 'Enter' && path && add(path)} />
          <button className="btn" onClick={() => setPicker(true)}>Browse…</button>
          <button className="btn primary" disabled={!path} onClick={() => add(path)}>Add</button>
        </div>
        <span className="tiny muted">Folders can be changed only here, on this PC, not from the phone.</span>
      </>}
      {picker && <FolderPicker onClose={() => setPicker(false)} onPick={p => add(p)} />}
    </div>
  )
}
