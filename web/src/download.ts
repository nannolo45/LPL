// SPDX-License-Identifier: GPL-3.0-or-later
// Download photos to this device (8 Dec 2026): one photo as its file, several as a zip the server streams
// (server/lpl/download.py). "original": the file on the NAS (in a zip, with its darktable sidecars); "jpeg": the photo
// as LPL shows it, with its edits, at preview size.
export type DownloadKind = 'original' | 'jpeg'

export const originalUrl = (id: number) => `/api/photos/${id}/original`
export const jpegUrl = (id: number) => `/api/photos/${id}/jpeg`

/** The label of the action: "Download original", "Download 12 originals (zip)", "Download JPEG", ... */
export function downloadLabel(kind: DownloadKind, n: number): string {
  if (kind === 'jpeg') return n > 1 ? `Download ${n} JPEGs (zip)` : 'Download JPEG'
  return n > 1 ? `Download ${n} originals (zip)` : 'Download original'
}

export const downloadHint = (kind: DownloadKind) => kind === 'jpeg'
  ? 'As LPL shows it, with the edits, at preview size'
  : 'The file as it is on the NAS; a zip also has the darktable edits (.xmp)'

export function downloadPhotos(ids: number[], kind: DownloadKind): void {
  if (!ids.length) return
  if (ids.length === 1) {  // one photo: its own file, no zip
    const a = document.createElement('a')
    a.href = kind === 'jpeg' ? jpegUrl(ids[0]) : originalUrl(ids[0])
    a.download = ''
    document.body.appendChild(a); a.click(); a.remove()
    return
  }
  // several: a plain form post, so the browser saves the streamed zip itself (and the ids need not fit in a URL)
  const f = document.createElement('form')
  f.method = 'POST'; f.action = '/api/download'; f.style.display = 'none'
  for (const [k, v] of [['ids', ids.join(',')], ['kind', kind]]) {
    const i = document.createElement('input'); i.type = 'hidden'; i.name = k; i.value = v; f.appendChild(i)
  }
  document.body.appendChild(f); f.submit(); f.remove()
}
