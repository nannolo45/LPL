// SPDX-License-Identifier: GPL-3.0-or-later
// Download photos to this device (8 Dec 2026): one photo as its file, several as a zip the server streams
// (server/lpl/download.py). "original": the file on the NAS (in a zip, with its darktable sidecars); "jpeg": the photo
// as LPL shows it, with its edits, at preview size; "full": the edit at full resolution, exported by the NAS worker
// (rendered first when there is no up-to-date one: the download starts when that job ends).
import { call } from './api'
import { gb, Prep, prepText } from './downloadtext'

export type DownloadKind = 'original' | 'jpeg' | 'full'

export const originalUrl = (id: number) => `/api/photos/${id}/original`
export const jpegUrl = (id: number) => `/api/photos/${id}/jpeg`

/** The label of the action: "Download original", "Download 12 originals (zip)", "Download JPEG", ... */
export function downloadLabel(kind: DownloadKind, n: number): string {
  if (kind === 'full') return n > 1 ? `Download ${n} full-size JPEGs (zip)` : 'Download full-size JPEG'
  if (kind === 'jpeg') return n > 1 ? `Download ${n} JPEGs (zip)` : 'Download JPEG'
  return n > 1 ? `Download ${n} originals (zip)` : 'Download original'
}

export const downloadHint = (kind: DownloadKind) => kind === 'jpeg'
  ? 'As LPL shows it, with the edits, at preview size'
  : kind === 'full' ? 'The edit at full resolution: the NAS renders it with darktable first if needed'
  : 'The file as it is on the NAS; a zip also has the darktable edits (.xmp)'

/** Full-size JPEGs need darktable's engine on the NAS (the device "NAS" with the export cap). */
export const nasCanExport = (agents: { id: string; caps?: string[] }[]) => nasExports(agents)

/** A zip's own name and numbered file names ("01 IMG_1234.jpg"), for a series: its order survives in any file manager. */
export interface ZipOpts { name?: string; numbered?: boolean }

export function downloadPhotos(ids: number[], kind: DownloadKind, opts: ZipOpts = {}): void {
  if (!ids.length) return
  if (ids.length === 1) {  // one photo: its own file, no zip
    const a = document.createElement('a')
    a.href = kind === 'jpeg' ? jpegUrl(ids[0]) : kind === 'full' ? `/api/download?kind=full&ids=${ids[0]}` : originalUrl(ids[0])
    a.download = ''
    document.body.appendChild(a); a.click(); a.remove()
    return
  }
  // several: ask for a GET link to the zip, then download that. (A form post failed on Android: Firefox's download
  // manager fetches the URL again as a GET, without the form.) Opened by a link click, so no page is left behind.
  // 2 Jan 2027: the server first reads every file once (the zip's size and checksums), with progress shown here;
  // the download then has an exact size, so the phone's download manager shows progress and resumes a dropped
  // connection instead of keeping half a zip.
  call<{ url: string; token: string; prep: Prep }>('POST', '/api/download/link', { ids, kind, name: opts.name, numbered: !!opts.numbered })
    .then(async r => {
      const title = opts.name || `${ids.length} photos`
      let st = r.prep, stopped = false
      const stop = { label: 'Stop', run: () => { stopped = true; call('POST', `/api/download/prep/${r.token}/stop`).catch(() => {}) } }
      while (st.state === 'preparing' && !stopped) {
        say(prepText(title, st), stop)
        await new Promise(res => setTimeout(res, 800))
        try { st = await call<Prep>('GET', `/api/download/prep/${r.token}`) } catch (e: any) { say('Download failed: ' + (e?.message || e)); return }
      }
      if (stopped || st.state === 'stopped') { say(`Download of “${title}” stopped`); return }
      if (st.state === 'failed') { say(`Download failed: ${st.error || 'the zip could not be made'}`); return }
      say(`Downloading “${title}”${st.size ? ` (${gb(st.size)})` : ''}: the browser or the phone's notification shows how far it is`)
      const a = document.createElement('a')
      a.href = r.url; a.download = ''
      document.body.appendChild(a); a.click(); a.remove()
    })
    .catch((e: any) => { say('Download failed: ' + (e?.message || e)) })
}

const say = (msg: string, act?: { label: string; run: () => void }) =>
  window.dispatchEvent(new CustomEvent('lpl-toast', { detail: act ? { msg, act } : msg }))

type FullPrep = { ready: number[]; jobs: number[]; job: { id: number; estimate: { text?: string } } | null }
const DONE = ['done', 'failed', 'stopped']

/** Who can render full-size JPEGs: the NAS (its engine on) and each online PC whose agent announces `full`
 *  (19 Dec 2026), PCs first: they are usually much faster. */
export interface FullDevice { id: string; name: string; nas: boolean }
export function fullDevices(agents: { id: string; name: string; online: boolean; caps?: string[] }[]): FullDevice[] {
  const pcs = agents.filter(a => a.id !== 'nas' && a.online && (a.caps || []).includes('full')).map(a => ({ id: a.id, name: a.name || a.id, nas: false }))
  const nas = agents.filter(a => a.id === 'nas' && (a.caps || []).includes('export')).map(a => ({ id: a.id, name: a.name || 'NAS', nas: true }))
  return [...pcs, ...nas]
}

/** Online PCs that cannot render full-size JPEGs, and why (19 Dec 2026: Tom updated his agent and his desktop still
 *  did not show, with no word why). An agent from before 19 Dec does not announce `full`. */
export function fullBlocked(agents: { id: string; name: string; os: string; online: boolean; caps?: string[]; state?: { render_unavailable?: string; version?: string } }[]): { name: string; why: string }[] {
  return agents.filter(a => a.id !== 'nas' && a.online && ['windows', 'linux', 'darwin'].includes(a.os) && !(a.caps || []).includes('full'))
    .map(a => ({ name: a.name || a.id,
      why: a.state?.render_unavailable ? `can't render: ${a.state.render_unavailable}`
        : `its LPL agent${a.state?.version ? ` (${a.state.version})` : ''} is too old: update it` }))
}

/** "Download 3 full-size JPEGs (zip) · render on Desktop": one entry per device that can render them (19 Dec 2026). */
export const fullOnLabel = (n: number, d: FullDevice) => `${downloadLabel('full', n)} · render on ${d.nas ? 'the NAS' : d.name}`

/** Full-size JPEGs: the NAS, or the PC named by `device`, renders the photos that have none of their current edit,
 *  then the download starts. The renders also stay in each photo's Exports, so closing the page loses nothing. */
export async function downloadFull(ids: number[], toast: (m: string) => void, opts: ZipOpts = {}, device?: FullDevice): Promise<void> {
  if (!ids.length) return
  let r: FullPrep
  try { r = await call<FullPrep>('POST', '/api/download/full', { ids, device: device?.id }) } catch (e: any) { toast(e.message); return }
  if (r.job) {
    const n = ids.length - r.ready.length, about = r.job.estimate?.text
    const who = device && !device.nas ? device.name : 'The NAS'
    toast(`${who} is rendering ${n} full-size JPEG${n > 1 ? 's' : ''}${about && about !== `on ${device?.name}` ? ` (${about})` : ''}. The download starts when ${n > 1 ? 'they are' : 'it is'} ready.`)
    let failed = 0, stopped = false
    for (const jid of r.jobs) {
      for (;;) {
        await new Promise(res => setTimeout(res, 3000))
        let st: { status: string; failed: number }
        try { st = await call('GET', `/api/download/jobs/${jid}`) } catch { continue }
        if (DONE.includes(st.status)) { failed += st.failed || (st.status === 'done' ? 0 : 1); stopped ||= st.status === 'stopped'; break }
      }
    }
    // 2 Jan 2027: Tom stopped a slow render and still got a zip of what was done by then. Stopped means no download.
    if (stopped) { toast(`Rendering stopped: nothing was downloaded`); return }
    if (failed && failed >= n && !r.ready.length) { toast(`${who} could not render the full-size JPEG` + (n > 1 ? 's' : '') + ': see the Devices page.'); return }
  }
  downloadPhotos(ids, 'full', opts)
}

/** The zip's name for a series or folder: "Grecia (full-size JPEGs)". */
export function seriesZipName(name: string, kind: DownloadKind): string {
  return `${name} (${kind === 'full' ? 'full-size JPEGs' : kind === 'jpeg' ? 'JPEGs' : 'originals'})`
}

/** The sub-menu entries after "Download …": what is downloaded is named by the entry that opens them. */
export function seriesDownloadLabel(kind: DownloadKind): string {
  return kind === 'full' ? 'Full-size JPEGs with the latest edits'
    : kind === 'jpeg' ? 'Preview-size JPEGs (quick)'
    : 'Originals with their edits (.xmp)'
}

/** The NAS can make full-size JPEGs (it has the engine and the worker is on). It runs inside the server, so whether
 *  it is "online" does not matter: a job waits for it (19 Dec 2026: the online test greyed it out during renders). */
export const nasExports = (agents: { id: string; caps?: string[] }[]) =>
  agents.some(a => a.id === 'nas' && (a.caps || []).includes('export'))

/** Download every photo of a series (or a series folder) in the series' order, as one zip named after it with
 *  numbered files. `ids` come from the caller (the series' photos in custom order). */
export async function downloadSeries(ids: number[], name: string, kind: DownloadKind, toast: (m: string) => void, device?: FullDevice): Promise<void> {
  if (!ids.length) { toast('No photos in it to download'); return }
  const opts = { name: seriesZipName(name, kind), numbered: true }
  if (kind === 'full') { await downloadFull(ids, toast, opts, device); return }
  if (ids.length === 1) { downloadPhotos(ids, kind); return }
  downloadPhotos(ids, kind, opts)
}
