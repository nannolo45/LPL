// SPDX-License-Identifier: GPL-3.0-or-later
// The words for the NAS worker's jobs (docs/nas-worker.md): the bar at the top and the dialogs. No imports at run time,
// so the tests run it directly.
import type { RenderJob } from './api'

/** What a job does, for the bar: "AI raw denoise" ... */
export const KIND_LABEL: Record<string, string> = {
  render: 'Rendering previews with darktable', rawdenoise: 'AI raw denoise', denoise: 'AI denoise', upscale: 'AI upscale 2×',
  export: 'Exporting', bench: 'Measuring the NAS',
}
/** What it makes, for the dialog. */
export const KIND_MAKES: Record<string, string> = {
  rawdenoise: 'a DNG next to each RAW (<name>_raw-denoise.dng), as darktable\'s neural restore writes it',
  denoise: 'a 16-bit TIFF next to each photo (<name>_denoise.tif)',
  upscale: 'a 16-bit TIFF at twice the size next to each photo (<name>_upscale.tif)',
  export: 'a file per photo in the folder below; listed with the photo\'s exports',
}

export const secs = (x: number) => (x < 90 ? `${Math.max(1, Math.round(x))} s` : x < 5400 ? `${Math.round(x / 60)} min` : `${(x / 3600).toFixed(1)} h`)
export const mb = (b: number) => (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${Math.round(b / 1e6)} MB`)

/** The bar's line for a job of the NAS worker (kind other than a PC's render job), or null for a PC's job. */
export function nasLine(j: RenderJob, now = Date.now() / 1000): string | null {
  const kind = j.kind || 'render'
  if (j.agent_id !== 'nas') return null
  const label = KIND_LABEL[kind] || kind
  const p = j.progress
  const n = p ? p.done + p.failed : 0
  const of = p ? `${n} of ${p.total}` : `${j.total} photo${j.total === 1 ? '' : 's'}`
  if (j.status === 'queued') return `${label} on the NAS: waiting (${of})`
  if (j.status === 'stopping') return `${label} on the NAS: stopping…`
  if (j.status === 'taken') {
    if (!p) return `${label} on the NAS: starting…`
    const phase = p.phase === 'model' ? 'model' : p.phase === 'render' ? 'darktable' : p.phase === 'load' ? 'loading the model' : p.phase || ''
    const left = p.estimate_s && p.fraction && p.fraction > 0.02
      ? Math.max(0, (now - p.started) / p.fraction - (now - p.started)) : p.estimate_s && !p.fraction ? p.estimate_s : null
    return `${label} on the NAS: ${of}${p.current ? ` · ${p.current}` : ''}${phase ? ` (${phase})` : ''}${left != null ? ` · about ${secs(left)} left` : ''}`
  }
  const took = p && p.ended ? ` in ${secs(p.ended - p.started)}` : ''
  if (j.status === 'stopped') return `${label} on the NAS: stopped${p ? ` (${p.done} done)` : ''}`
  if (j.status === 'failed') return `${label} on the NAS: failed${p ? ` (${p.failed} of ${p.total})` : ''}`
  return `${label} on the NAS: done${p ? `, ${p.done} of ${p.total}` : ''}${took}`
}

/** How far the bar is for a NAS job: the worker's own fraction (inside a photo too). */
export const nasFraction = (j: RenderJob) => (j.progress?.fraction ?? (j.progress ? (j.progress.done + j.progress.failed) / Math.max(j.progress.total, 1) : 0))

/** A job that ended with photos not done can be tried again. */
export const canRetry = (j: RenderJob) => j.agent_id === 'nas' && (j.status === 'failed' || j.status === 'stopped' || (j.status === 'done' && !!j.progress?.failed))
