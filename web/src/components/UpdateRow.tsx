// SPDX-License-Identifier: GPL-3.0-or-later
// Update LPL from the app (docs/self-update.md): at the bottom of Settings, under the version line. Check now /
// Update now; while the new version downloads, a progress bar and Stop; then LPL restarts with it and the page reloads
// by itself. If the NAS's compose file doesn't lend LPL the Docker socket yet, the one-time change it needs.
import { useEffect, useRef, useState } from 'react'
import { call } from '../api'
import { useStore } from '../store'
import { groupLines, idleText, lastFailure, pullProgress, SOCKET_LINE, UpdateInfo } from '../updateline'

const get = () => call<UpdateInfo>('GET', '/api/update')
const SLOW_RESTART = 5 * 60 * 1000

export function UpdateRow() {
  const s = useStore()
  const [u, setU] = useState<UpdateInfo | null>(null)
  const [how, setHow] = useState(false)
  const [busy, setBusy] = useState(false)
  const [restartAt, setRestartAt] = useState<number | null>(null)  // when the page saw the restart begin
  const [slow, setSlow] = useState(false)
  const fromSha = useRef<string | null>(null)

  useEffect(() => {
    get().then(n => {
      setU(n)
      // look now when the last look is old (the server also looks every 6 hours)
      if (n.available && n.phase === 'idle' && (!n.checked || Date.now() / 1000 - n.checked > 3600)) call<UpdateInfo>('POST', '/api/update/check').then(setU).catch(() => {})
    }).catch(() => setU(null))
  }, [])
  const phase = u?.phase
  // poll while something runs; while restarting the server goes away, then answers with the new build
  useEffect(() => {
    if (phase !== 'pulling' && phase !== 'checking' && phase !== 'restarting') return
    if (phase === 'restarting' && fromSha.current == null) { fromSha.current = u!.current.sha; setRestartAt(Date.now()) }
    const t = window.setInterval(async () => {
      try {
        const n = await get()
        if (fromSha.current && n.current.sha !== fromSha.current) { window.location.reload(); return }
        if (fromSha.current && n.phase !== 'restarting') {  // back on the same build: the swap failed and rolled back
          fromSha.current = null; setRestartAt(null)
        }
        setU(n)
      } catch { /* the server is restarting */ }
    }, phase === 'restarting' ? 2000 : 1000)
    return () => window.clearInterval(t)
  }, [phase])
  useEffect(() => {
    if (restartAt == null) { setSlow(false); return }
    const t = window.setTimeout(() => setSlow(true), SLOW_RESTART)
    return () => window.clearTimeout(t)
  }, [restartAt])

  if (!u || u.reason === 'off' || u.reason === 'not_docker') return null
  const act = (method: string, url: string) => {
    setBusy(true)
    call<UpdateInfo>(method, url).then(setU).catch(e => s.toast(e.message)).finally(() => setBusy(false))
  }

  if (!u.available) {
    return (
      <div className="update-row tiny muted">
        <div className="row" style={{ gap: 8 }}>
          <span className="grow">{u.reason === 'no_permission' ? 'LPL can see Docker but may not use it yet, so it can\u2019t update itself.' : 'Updating LPL from here needs a small change on the NAS, once.'}</span>
          <button className="btn" onClick={() => setHow(!how)} aria-expanded={how}>{how ? 'Hide' : 'How'}</button>
        </div>
        {how && (u.reason === 'no_permission'
          ? <div className="update-how">
              In the Docker app, edit the LightPhotoLibrary project's compose file and add these lines under <code>lightphotolibrary:</code>, next to <code>ports:</code>, then deploy again:
              <pre>{groupLines(u.gid)}</pre>
            </div>
          : <div className="update-how">
              In the Docker app, edit the LightPhotoLibrary project's compose file and add this line under <code>volumes:</code>, then deploy again:
              <pre>{SOCKET_LINE}</pre>
              Settings may then ask for one more line (the group allowed to use Docker), with its number filled in.
              This lets LPL download its new version and restart itself; it can also control the NAS's other containers, so keep LPL's password on.
            </div>)}
      </div>
    )
  }

  const failure = lastFailure(u)
  if (u.phase === 'pulling') {
    const p = pullProgress(u.progress)
    return (
      <div className="update-row tiny">
        <div className="row" style={{ gap: 8 }}>
          <div className="progress grow" style={{ maxWidth: 'none' }}>
            <span>{p.text}</span>
            <span className={'progress-track' + (p.frac == null ? ' busy' : '')}><i style={p.frac == null ? undefined : { width: `${p.frac * 100}%` }} /></span>
          </div>
          <button className="btn" disabled={busy} onClick={() => act('POST', '/api/update/stop')}>Stop</button>
        </div>
      </div>
    )
  }
  if (u.phase === 'restarting') {
    return (
      <div className="update-row tiny">
        <div className="progress" style={{ maxWidth: 'none', width: '100%' }}>
          <span>Restarting LPL with the new version{u.to?.sha ? ` ${u.to.sha}` : ''}. The page reloads by itself; if the new version doesn't start, the old one comes back.</span>
          <span className="progress-track busy"><i /></span>
        </div>
        {slow && <div className="muted" style={{ marginTop: 4 }}>This is taking longer than it should. LPL may still be starting: the Docker app on the NAS shows its container and its log. Reload this page to try again.</div>}
      </div>
    )
  }
  return (
    <div className="update-row tiny">
      {failure && <div className="sharedwarn" style={{ marginBottom: 4 }}>{failure}{u.last?.log ? <details><summary>The new version's last lines</summary><pre>{u.last.log}</pre></details> : null}</div>}
      <div className="row" style={{ gap: 8 }}>
        <span className={'grow' + (u.update ? '' : ' muted')}>{u.phase === 'checking' ? 'Looking for a new version…' : u.phase === 'failed' ? `The update stopped: ${u.error}` : idleText(u)}</span>
        {u.update
          ? <button className="btn primary" disabled={busy} onClick={() => act('POST', '/api/update/start')}>{u.phase === 'failed' ? 'Try again' : 'Update now'}</button>
          : <button className="btn" disabled={busy || u.phase === 'checking'} onClick={() => act('POST', '/api/update/check')}>Check now</button>}
      </div>
    </div>
  )
}
