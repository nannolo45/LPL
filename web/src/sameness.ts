// SPDX-License-Identifier: GPL-3.0-or-later
// "Same result on every device" (server/lpl/sameness.py, 19 Dec 2026): what decides a rendering on each device, side by
// side with the NAS's, and one photo rendered on every device and compared pixel by pixel. Plain functions, testable.

export interface FileDiff { missing: string[]; extra: string[]; different: string[] }
export interface SameRow { field: string; label: string; text: string; same: boolean | null; files?: FileDiff }
export interface SameDevice { id: string; name: string; online: boolean; nas: boolean; at: number | null; rows: SameRow[]; same: boolean; opencl: string | null }
export interface SameOverview { reference: string | null; devices: SameDevice[] }
export interface Diff { same_size: boolean; size?: number[]; size_a?: number[]; size_b?: number[]; mean?: number; p999?: number; max?: number; over?: number; verdict: 'identical' | 'same' | 'different' | 'error'; error?: string }
export interface CompareDevice { id: string; name: string; state: string; error: string | null; diff?: Diff | null; reference?: boolean }
export interface Compare { id: number; photo_id: number; filename: string | null; created: number; ended: boolean; reference: string | null; devices: CompareDevice[] }

/** The section's line: "all devices render alike" or what differs where. */
export function summary(o: SameOverview | null): { text: string; warn: boolean } {
  if (!o || o.devices.length === 0) return { text: 'no device has reported yet', warn: false }
  if (o.devices.length === 1) return { text: `only ${o.devices[0].name} has reported (PCs need LPL agent 0.3.2)`, warn: false }
  const off = o.devices.filter(d => !d.same)
  if (!off.length) return { text: 'every device has the same darktable and files', warn: false }
  return { text: off.map(d => `${d.name}: ${d.rows.filter(r => r.same === false).map(r => r.label.replace(/ \(ICC\)/, '')).join(', ')} differ`).join(' · '), warn: true }
}

/** "missing on the PC: a.icc · only on the PC: b.icc · not the same file: c.icc" */
export function fileDiffText(f: FileDiff | undefined, name: string): string {
  if (!f) return ''
  const parts = []
  if (f.missing.length) parts.push(`missing on ${name}: ${f.missing.join(', ')}`)
  if (f.extra.length) parts.push(`only on ${name}: ${f.extra.join(', ')}`)
  if (f.different.length) parts.push(`not the same file: ${f.different.join(', ')}`)
  return parts.join(' · ')
}

/** Which of the reference's profile and watermark folders a PC could send to the NAS: those where the NAS lacks or
 *  differs from it (only when the NAS is the reference). */
export function copyable(o: SameOverview, d: SameDevice): string[] {
  if (d.nas || o.reference !== 'nas') return []
  return d.rows.filter(r => r.same === false && ['icc_in', 'icc_out', 'watermarks'].includes(r.field)
    && r.files && (r.files.extra.length || r.files.different.length)).map(r => r.field)
}

/** One device's result against the reference, in words. */
export function diffText(d: CompareDevice, refName: string): string {
  if (d.reference) return 'the reference'
  if (d.state === 'failed') return `not rendered: ${d.error || 'failed'}`
  if (d.state !== 'done') return d.state === 'rendering' ? 'rendering…' : 'waiting for the device…'
  const x = d.diff
  if (!x) return 'no reference picture to compare with'
  if (x.verdict === 'error') return `could not be compared: ${x.error}`
  if (!x.same_size) return `different size: ${x.size_b?.join('×')} here, ${x.size_a?.join('×')} on ${refName} (a crop, lens correction or scaling step differs)`
  const nums = `mean difference ${x.mean?.toFixed(2)} of 255, ${x.over}% of pixels differ by more than 6`
  if (x.verdict === 'identical') return `identical to ${refName}`
  if (x.verdict === 'same') return `the same as ${refName} (JPEG noise only: ${nums})`
  return `different from ${refName}: ${nums}`
}

export const verdictMark = (d: CompareDevice) => d.reference ? '●' : d.diff?.verdict === 'identical' || d.diff?.verdict === 'same' ? '✓' : d.diff ? '!' : '…'
