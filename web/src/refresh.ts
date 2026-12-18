// "Refresh": look on disk for ratings, labels, tags and edits changed outside LPL (darktable on a PC, another app)
// (a rotation, a frame) and for new or gone photos, and has the previews of changed edits rendered again, without waiting for the scan that runs by itself every few minutes. With a folder
// open only that folder (and its subfolders) is looked at, which takes seconds; otherwise the whole library.
import { api } from './api'
import { refreshSummary, type ScanResult } from './refreshtext.ts'

const sleep = (ms: number) => new Promise(r => window.setTimeout(r, ms))

/** Start the scan, wait for it to end, reload the grid. Resolves when done (or after 10 minutes of waiting). */
export async function refreshFromDisk(folder: string | undefined, toast: (m: string) => void, reload: () => void): Promise<void> {
  const f = (folder || '').replace(/^\/+|\/+$/g, '')
  // the server's own clock: wait for a scan that ends after the last one known now
  const before = (await api.status()).scan?.last_result?.ended || 0
  const r = await api.scan(false, f || undefined, true) as { busy?: boolean }
  if (r?.busy) toast('A scan of the whole library is running: the photos refresh when it ends')
  const until = Date.now() + 10 * 60 * 1000
  let wait = 400
  while (Date.now() < until) {
    await sleep(wait)
    wait = Math.min(2000, wait + 300)
    const sc = (await api.status()).scan || {}
    const last: ScanResult | undefined = sc.last_result
    if (sc.state !== 'scanning' && last && last.ended > before) {
      reload()
      // a busy answer means another scan (maybe of the whole library) did the work: say what it found
      toast(r?.busy ? refreshSummary(last, last.folder) : refreshSummary(last, f))
      return
    }
    if (sc.state === 'error') { toast(sc.error || 'The scan failed'); return }
  }
  toast('Still scanning: the photos refresh at the next look')
}
