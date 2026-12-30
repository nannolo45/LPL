/** A photo can lie on a board (and be in a series) more than once: each extra place is an entry whose id is
 *  photo id + k * COPY (server/lpl/db.py). The server answers routes like /api/photos/<entry> for the photo. */
export const COPY = 1_000_000_000
export const pidOf = (id: number) => id % COPY

export interface Photo {
  /** the photo's id; on a board or a strip: the entry's (a copy's id is photo id + k * COPY, see `photo`) */
  id: number
  /** a copy on a board / in a series: the photo's own id */
  photo?: number
  relpath: string
  folder: string
  filename: string
  ext: string
  taken: string | null
  import_ts: number | null
  change_ts: number | null
  export_ts: number | null
  print_ts: number | null
  camera: string | null
  lens: string | null
  focal: number | null
  aperture: number | null
  iso: number | null
  exposure: number | null
  width: number | null
  height: number | null
  orientation: number
  rating: number
  title: string | null
  description: string | null
  edited: number
  /** R18: how many exports the darktable app sent for this photo */
  exports?: number
  preview_ver: number
  preview_state: number
  meta_mtime: number
  hidden?: number
  /** how many versions the photo has (1: only the photo itself) and which one the tile shows (0 = the original) */
  versions?: number
  cover?: number
  /** series and board entries only: the version pinned to the entry (null: follows the cover) and the one it shows */
  pin?: number | null
  show?: number
  labels: number[]
  tags: string[]
  dt_tags: string[]
  // board only
  x?: number
  y?: number
  ord?: number | null
  /** board and strip only: the number shown on the photo (its place among the series' visible photos) and its series */
  num?: number | null
  series_id?: number | null
  series?: { id: number; name: string; folder_id?: number | null; folder?: string | null; path?: string[]; color?: string; num?: number | null; count?: number; in_order?: boolean; hidden?: boolean }[]
  // photo detail only (GET /api/photos/{id})
  last_edit?: EditEvent | null
  version_list?: VersionInfo[]
  /** photo detail (null: auto-tagging is off) and the auto-tagging review page: what the B&W rule found and why */
  autotag?: AutotagInfo | null
}

/** One version of a photo (GET /api/photos/{id}/versions): its own rating, labels and tags, stored in its XMP. */
/** One export the app sent (GET /api/photos/{id}/exports). */
export interface ExportInfo { id: number; version: number; name: string; path: string; size: number; format: string; created: number; agent: string | null; device: string | null; has_file: boolean }

export interface VersionInfo { n: number; name: string; mtime: number | null; size: number | null; rating: number; labels: number[]; tags: string[]
  edited: number; cover: boolean; has_file: boolean; preview_ver: number }

/** A darktable module instance in an edit: operation, its English name (from module-names.json on the
 *  server, else the operation), the instance's name, on or off; label = name + instance name. */
export interface EditModule { operation: string; name: string; instance: string; priority: number; enabled: boolean; label: string
  /** in an edit's modules: darktable applied it by itself and nobody changed it (left out of the summary) */
  auto?: boolean }
export interface EditChanges { added: EditModule[]; removed: EditModule[]; switched_on: EditModule[]; switched_off: EditModule[]; changed: EditModule[] }
/** Who edited a photo and what changed (GET /api/photos/{id}/edits). source: agent = posted by a device,
 *  outside = found changed on the NAS, import = sent from a PC's local library, local = darktable on this PC.
 *  changes null: nothing earlier to compare with. */
export interface EditEvent {
  id: number; photo_id: number; time: number; source: 'agent' | 'outside' | 'import' | 'local' | string
  agent_id: string | null; device: string | null; device_os: string | null
  modules: EditModule[]; changes: EditChanges | null; summary: string
  /** saves of one device on one day are one entry: time is the last save, first_time the first */
  first_time?: number; saves?: number
}

export interface SortLevel { f: string; d: 'asc' | 'desc' }

export interface Filters {
  q?: string
  /** file names, typed or pasted (Add photos): any of them; an export's name finds the RAW */
  names?: string
  rating?: string
  ratings?: number[]
  lenses?: string[]
  cameras?: string[]
  formats?: string[]
  show_hidden?: boolean
  folders?: string[]
  labels?: number[]
  label_mode?: 'or' | 'and'
  lens?: string
  camera?: string
  edited?: '' | 'yes' | 'no'
  preview?: '' | 'stale'  // edited photos whose preview does not show the edit yet
  /** R18: only photos that have exports */
  exports?: '' | 'yes'
  folder?: string | null
  subfolders?: boolean
  month?: string | null
  /** capture dates: years, months or days ('2026', '2026-12', '2026-12-30'; 'none' = no date); any of them (dates.ts) */
  dates?: string[]
  tag?: string | null
  series?: number | null
  /** every series of a series folder, one after the other */
  series_folder?: number | null
  tags?: string[]
  tag_mode?: 'or' | 'and'
  only_hidden?: boolean
  date_from?: string | null
  date_to?: string | null
  /** exactly these photos (the Devices page's "Show in library" for a selection) */
  ids?: number[]
  /** what auto-tagging found: bnw, toned, colour, unsure, unchecked (the user's corrections count) */
  look?: string[]
}

// board notes and arrows; an arrow end sits on a photo or a note, or at a free point
export interface BoardEnd { x: number; y: number; photo?: number; note?: string }
export interface BoardNote { key: string; kind: 'note'; x: number; y: number; w: number; h: number; text: string; color: string; /** left by Import from Miro for a picture not found */ miro?: string }
export interface BoardArrow { key: string; kind: 'arrow'; a: BoardEnd; b: BoardEnd; text?: string }
export type BoardShape = BoardNote | BoardArrow

export interface AddTarget { frame?: number; series?: number; new?: boolean; per_folder?: boolean; label?: string }
export interface LastAdd { filters: Filters; target: AddTarget }
export interface MatchResult { total: number; new: number; limit: number; folders: number; sample: { id: number; v: number }[]; names_missing?: string[] }

export interface Folder { path: string; count: number; edited: number; first: string | null; last: string | null; covers: { id: number; v: number; pending?: boolean }[]; direct: number; pos: number | null; hidden?: boolean }
export interface FoldersResult { folders: Folder[]; excluded: string[]; previews_pending: number }
export interface Tag { path: string; synonyms: string; category: number; private: number; n: number }
export interface SeriesInfo { id: number; name: string; count: number; covers: { id: number; v: number }[]
  /** the series folder it is in (null: top level), its place there, its lane colour, and whether its own board gives its order */
  folder_id?: number | null; pos?: number | null; color?: string; linked?: boolean }
export interface SeriesFolder { id: number; name: string; pos: number | null; linked: boolean; count: number; series_count: number
  /** nested folders: the folder it lies in (null: top level), its colour (group frame, strip heading), how deep it lies, the
   *  top-level folder whose board it is on, and what is in it with its subfolders */
  parent_id?: number | null; color?: string; depth?: number; root_id?: number; total_count?: number; total_series?: number }
/** A subfolder as the board and the strip show it (a group frame / a group heading). */
export interface GroupInfo { id: number; name: string; color: string; parent_id: number | null; depth: number; series_count: number; count: number }
/** What is open in the Series view: one series, or a folder of series. */
export interface Target { kind: 'series' | 'folder'; id: number }
export interface Frame { id?: number; label: string; x: number; y: number; w: number; h: number; maybe: number; color?: string; border?: string
  /** on a folder's board: the series this frame is (null: only a visual group) */
  series_id?: number | null
  /** on a folder's board: the subfolder this group frame is; group: a new frame drawn as a subfolder */
  sub_id?: number | null; group?: boolean }
export interface LaneInfo { id: number; name: string; color: string; count: number; folder_id?: number | null; path?: string[] }
export interface FolderHead { id: number; name: string; linked: boolean; parent_id?: number | null }
export interface BoardData { series?: { id: number; name: string }; folder?: FolderHead | null; linked?: boolean; color?: string
  root?: { id: number; name: string }; path?: { id: number; name: string }[]; groups?: GroupInfo[]; focus?: number | null
  lanes?: LaneInfo[]; frames: Frame[]; items: Photo[]; last_add?: LastAdd | null; shapes?: BoardShape[]; warnings?: string[] }
export interface Lane { key: string; series: { id: number; name: string; color: string } | null; label: string; color: string; maybe: number; frame: boolean; photos: Photo[]
  folder_id?: number | null; depth?: number }
export interface StripData { series?: { id: number; name: string; folder_id: number | null; color: string }; folder?: FolderHead | null; linked: boolean; lanes: Lane[]
  root?: { id: number; name: string }; path?: { id: number; name: string }[]; groups?: GroupInfo[]; tree?: { folder?: number; series?: number; depth: number }[]
  /** a single series whose board has frames inside frames: what to draw, top to bottom (a heading for a frame holding frames, or a lane) */
  ftree?: { frame?: number; lane?: string; depth: number }[]; fgroups?: { id: number; label: string; color: string; count: number; frames: number }[] }
/** How far a board and its strip are apart (GET …/link): what linking them again would do. */
export interface LinkState { linked: boolean; same: boolean; frames: number; series?: number; photos?: number; in_folder?: boolean
  free_frames?: { id: number; label: string; photos: number }[]; missing_frames?: string[]; moves?: number; reordered?: number
  loose?: { id: number; filename: string }[]; off_board?: number; outside?: number; maybe?: number; differs?: number
  new_folders?: string[]; refiled?: number }
export type LinkMode = 'strip' | 'board' | 'none'
const tbase = (t: Target) => (t.kind === 'folder' ? `/api/series-folders/${t.id}` : `/api/series/${t.id}`)
/** step and progress (0..1): what a device is doing with the photo right now, if it says (R16). */
export interface WorkItem { id: number; version?: number; filename: string; status: string; local_path?: string; error?: string; checkout_ts?: number; synced_ts?: number; step?: string; progress?: number
  /** the PC agent from 23 Nov 2026: the copy from the NAS never completed (nothing of the user's in it) */
  copy_failed?: boolean }
/** A PC's render job as its agent reports it (agent/lpl_agent.py render_job): previews rendered with darktable-cli. */
export interface RenderProgress {
  job: number; total: number; done: number; failed: number; current: string | null; started: number; ended: number | null; stopped: boolean
  errors?: { photo: string; error: string }[]; download_s?: number;
  /** the NAS worker (nasworker.py): the job's kind, its phase in the photo in hand, the fraction of the whole job, the estimate */
  kind?: string; phase?: string | null; fraction?: number; estimate_s?: number | null; render_s?: number; upload_s?: number; bytes?: number; fetched?: number; rendered?: number; lacking?: number[]; lacking_modules?: string[]
}
/** A render job as the bar at the top shows it (GET /api/previews/jobs). */
export interface RenderJob { id: number; kind?: string; status: string; agent_id: string; agent_name: string; online: boolean; total: number; created: number; ended: number | null; progress: RenderProgress | null }
/** What a render request covers: these photos, every out-of-date one, or a series / series folder / library folder. */
export type RenderScope = { ids?: number[]; stale?: boolean; series?: number; series_folder?: number; folder?: string; all?: boolean }
export interface Agent { id: string; name: string; os: string; last_seen: number; online: boolean; state: { working_set?: WorkItem[]; render?: RenderProgress | null; render_unavailable?: string; darktable_running?: boolean; bridge_alive?: boolean; bridge_status?: string; version?: string; update?: { on: boolean; checked: number | null; error: string | null; waiting: string | null }; message?: string; local_url?: string; local_error?: string }
  /** what the device says it can do (batch, cancel, open); what is being sent to it; a batch that was stopped; folded on the Devices page (null: never chosen) */
  caps?: string[]; transfer?: import('./transfer').Transfer | null; stopped?: import('./transfer').StoppedRun | null; folded?: boolean | null; folded_phone?: boolean | null
  /** photos it could not copy, until Retry or "Clear from queue" (server/lpl/transfers.py failed_items) */
  failed?: import('./transfer').FailedItem[]
  /** other entries of the same computer; a name given in LPL it has not taken yet; names it was merged from (server/lpl/identity.py) */
  same_machine?: string[]; renaming?: string | null; merged_from?: string[]
  /** how it signs in (R7, server/lpl/tokens.py): its own key, the shared password, or a key that was revoked */
  access?: DeviceAccess }

export type DeviceAccess = { kind: 'password' } | { kind: 'device'; token_id: number; since: number; last_used: number | null }
  | { kind: 'revoked'; token_id: number; revoked: number; refused: number | null }

export interface SendFolder { folder: string; n: number; sent: number; changed: number; first: string | null; last: string | null; descriptor: string }
export interface SendRequest { ids?: number[]; folder?: string; parent: string; descriptor: string; split_by_day: boolean; delete_after?: boolean }
export interface SendState { running: boolean; phase: string; done: number; total: number; bytes_done: number; bytes_total: number; sent_files: number; sent_xmps: number; skipped: number; deleted: number; errors: string[]; finished: number | null; dest_folders: string[]; series?: { name: string; created: boolean; added: number }[] }

/** Auto-tagging (Settings > Auto-tagging): the B&W rule's settings, a photo's verdict, the counts of a run. */
export interface AutotagRule { enabled: boolean; tag_bnw: string; tag_toned: string; toned: 'bnw+toned' | 'bnw' | 'colour'
  use_rendered: boolean; use_history: boolean; use_camera: boolean; disagree_review: boolean; camera_over_edit: boolean; strictness: number; band: number
  folders: string[]; remove_stale: boolean; managed: string[] }
export interface AutotagSettings { auto: boolean; bnw: AutotagRule }
export type AutotagVerdict = 'bnw' | 'colour' | 'unsure' | 'none'
export interface AutotagInfo { rule?: string; enabled?: boolean; verdict: AutotagVerdict | null; toned?: number; source?: string; score?: number | null; detail?: string
  checked?: number | null; override?: { verdict: AutotagVerdict; toned: number } | null; tags?: string[] }
export interface AutotagStatus { state: 'idle' | 'running' | 'error'; done: number; rate?: number; total: number; apply: boolean; error: string; finished: number; last_apply?: { added: number; removed: number; photos: number } }
export interface AutotagCounts { bnw: number; toned: number; colour: number; unsure: number; none: number; camera: number; checked: number; corrected: number; photos: number }
export interface AutotagReview { counts: { unsure: number; bnw: number; toned: number; removals: number; adds: number }; total: number; items: Photo[]; status: AutotagStatus; settings: AutotagSettings }

export interface MiroScope { folder?: string; folders?: string[]; date_from?: string; date_to?: string }
export interface MiroRunning { state: 'running'; key: string; stage: 'board' | 'names' | 'library' | 'pictures'; done: number; total: number }
export interface MiroPreview { state: 'done'; key: string; name: string; name_taken: boolean; pictures: number; matched: number; how: Record<string, number>; duplicates: number
  unmatched: { title: string; miro_id: string }[]; frames: number; notes: number; arrows: number; skipped: Record<string, number>; sample: number[]
  check: { miro_id: string; photo: number; alts: number[]; dist: number | null; placed: boolean; kind: 'check' | 'guess' | 'sure' }[]; unreadable?: number }

export class AuthError extends Error {}

export async function call<T>(method: string, url: string, body?: unknown): Promise<T> {
  const r = await fetch(url, {
    method,
    headers: body !== undefined ? { 'content-type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    credentials: 'same-origin',
  })
  if (r.status === 401) throw new AuthError('login required')
  if (!r.ok) {
    let msg = r.statusText
    try { const j = await r.json(); msg = j.detail || j.message || msg } catch { /* ignore */ }  // message: the NAS's refusals (409)
    throw new Error(msg)
  }
  return r.json() as Promise<T>
}

export const api = {
  auth: () => call<{ required: boolean; ok: boolean }>('GET', '/api/auth'),
  login: (password: string) => call<{ ok: boolean }>('POST', '/api/login', { password }),
  status: () => call<{ photos: number; scan: any; agents: Agent[]; server_time: number; version: string; mode: 'nas' | 'local' | 'host'; nas_url: string | null; host_agent?: string | null }>('GET', '/api/status'),
  libraryFolders: () => call<{ folders: { name: string; path: string; online: boolean; count: number }[] }>('GET', '/api/library/folders'),
  libraryAdd: (path: string) => call<{ name: string }>('POST', '/api/library/folders', { path }),
  libraryRemove: (name: string) => call<{ removed: number }>('POST', '/api/library/folders/remove', { name }),
  fsList: (path: string) => call<{ path: string; parent: string | null; dirs: string[] }>('GET', '/api/fs/list?path=' + encodeURIComponent(path)),
  sendOverview: () => call<{ folders: SendFolder[]; nas: { ok: boolean; url: string; photos?: number; error?: string }; delete_after: boolean }>('GET', '/api/send/overview'),
  sendNasFolders: (year: string) => call<{ folders: string[]; suggested_parent: string }>('GET', '/api/send/nas-folders?year=' + year),
  sendPlan: (body: SendRequest) => call<{ count: number; bytes: number; already_sent: number; folders: { path: string; count: number }[] }>('POST', '/api/send/plan', body),
  sendStart: (body: SendRequest) => call<{ total: number; folders: string[] }>('POST', '/api/send/start', body),
  notices: () => call<{ items: import('./notices').Notice[]; server_time: number; cleared: number }>('GET', '/api/notices'),
  noticesClear: () => call('POST', '/api/notices/clear', {}),
  autoRender: () => call<{ device: string | null; devices: { id: string; name: string; online: boolean; can: boolean; why?: string | null }[] }>('GET', '/api/previews/auto'),
  setAutoRender: (device: string | null) => call<{ device: string | null; devices: { id: string; name: string; online: boolean; can: boolean; why?: string | null }[] }>('PUT', '/api/previews/auto', { device }),
  sendStatus: () => call<SendState>('GET', '/api/send/status'),
  /** folder: only that library folder; previews: then queue renders for edits whose preview is out of date (Refresh) */
  scan: (full = false, folder?: string, previews = false) => call<{ ok: boolean; busy?: boolean }>('POST', '/api/scan', { full, ...(folder ? { folder } : {}), ...(previews ? { previews } : {}) }),
  query: (sort: SortLevel[], filters: Filters, offset: number, limit: number, seed: number) =>
    call<{ total: number; offset: number; items: Photo[] }>('POST', '/api/photos/query', { sort, filters, offset, limit, seed }),
  ids: (sort: SortLevel[], filters: Filters, seed: number) => call<{ ids: number[] }>('POST', '/api/photos/ids', { sort, filters, seed }),
  position: (sort: SortLevel[], filters: Filters, seed: number, id: number) => call<{ index: number }>('POST', '/api/photos/position', { sort, filters, seed, id }),
  get: (ids: number[]) => call<{ items: Photo[] }>('POST', '/api/photos/get', { ids }),
  photo: (id: number) => call<Photo>('GET', `/api/photos/${id}`),
  miroMissing: (key: string) => call<{ key: string; title: string; has_picture: boolean; alts: number[] }>('GET', '/api/miro/missing/' + encodeURIComponent(key)),
  miroMissingSearch: (key: string, body: { filters?: Filters; folders?: string[]; date_from?: string; date_to?: string; names?: string }) =>
    call<{ photos: { id: number; dist: number | null }[]; total: number }>('POST', `/api/miro/missing/${encodeURIComponent(key)}/search`, body),
  miroMissingPlace: (key: string, t: Target, photo: number) => call<{ ok: boolean; warning?: string }>('POST', `/api/miro/missing/${encodeURIComponent(key)}/place`, { kind: t.kind, id: t.id, photo }),
  miroState: () => call<{ has_token: boolean }>('GET', '/api/miro'),
  miroForget: () => call<{ ok: boolean }>('DELETE', '/api/miro/token'),
  miroPreview: (url: string, token?: string, scope?: MiroScope) => call<MiroPreview | MiroRunning>('POST', '/api/miro/preview', { url, token, scope }),
  miroProgress: (key: string) => call<MiroPreview | MiroRunning>('GET', '/api/miro/preview/' + key),
  miroImport: (key: string, name: string, missing_notes: boolean, use: Record<string, number | null>) =>
    call<{ id: number; photos: number }>('POST', '/api/miro/import', { key, name, missing_notes, use }),
  autotag: () => call<{ settings: AutotagSettings; status: AutotagStatus; counts: AutotagCounts }>('GET', '/api/autotag'),
  autotagSave: (body: Partial<{ auto: boolean; bnw: Partial<AutotagRule> }>) => call<{ settings: AutotagSettings; counts: AutotagCounts }>('PUT', '/api/autotag', body),
  autotagRun: (body: { apply?: boolean; force?: boolean }) => call<{ status: AutotagStatus }>('POST', '/api/autotag/run', body),
  autotagStatus: () => call<{ status: AutotagStatus; counts: AutotagCounts }>('GET', '/api/autotag/status'),
  autotagReview: (kind: string, offset = 0, limit = 120) => call<AutotagReview>('GET', `/api/autotag/review?kind=${kind}&offset=${offset}&limit=${limit}`),
  autotagCorrect: (ids: number[], verdict: 'bnw' | 'toned' | 'colour' | 'clear', apply = true) => call<{ items: Photo[]; added?: number; removed?: number }>('POST', '/api/autotag/correct', { ids, verdict, apply }),
  autotagApply: (enable: boolean) => call<{ added: number; removed: number; photos: number; counts: AutotagCounts }>('POST', '/api/autotag/apply', { enable }),
  exportsOf: (id: number) => call<{ id: number; exports: ExportInfo[] }>('GET', `/api/photos/${id}/exports`),
  deleteExport: (id: number, eid: number) => call<{ ok: boolean; exports: ExportInfo[] }>('DELETE', `/api/photos/${id}/exports/${eid}`),
  versions: (id: number) => call<{ id: number; versions: VersionInfo[]; cover: number; next: number }>('GET', `/api/photos/${id}/versions`),
  setCover: (id: number, version: number) => call<{ cover: number; versions: VersionInfo[] }>('POST', `/api/photos/${id}/cover?version=${version}`),
  deleteVersion: (id: number, version: number) => call<{ ok: boolean; cover: number; versions: VersionInfo[] }>('DELETE', `/api/photos/${id}/xmp?version=${version}`),
  versionName: (id: number, version: number, name: string) => call<{ versions: VersionInfo[] }>('PUT', `/api/photos/${id}/version-name?version=${version}`, { name }),
  seriesPin: (sid: number, photo_id: number, version: number | null) => call('PUT', `/api/series/${sid}/pin`, { photo_id, version }),
  folderPin: (fid: number, photo_id: number, version: number | null) => call('PUT', `/api/series-folders/${fid}/pin`, { photo_id, version }),
  edits: (id: number) => call<{ edits: EditEvent[] }>('GET', `/api/photos/${id}/edits`),
  meta: (body: Record<string, unknown>) => call<{ items: Photo[]; errors: string[] }>('POST', '/api/meta', body),
  facets: () => call<{ lenses: { v: string; n: number }[]; cameras: { v: string; n: number }[]; formats: { v: string; n: number; raw?: boolean }[]; dates?: { v: string; n: number }[]; hidden_photos?: number }>('GET', '/api/facets'),
  hide: (ids: number[], hidden: boolean) => call<{ changed: number; hidden_photos: number }>('POST', '/api/photos/hide', { ids, hidden }),
  folders: () => call<FoldersResult>('GET', '/api/folders'),
  folderHide: (path: string, hidden: boolean) => call<{ hidden: string[] }>('POST', '/api/folders/hide', { path, hidden }),
  folderExclude: (path: string, excluded: boolean) => call<{ excluded: string[]; removed: number }>('POST', '/api/folders/exclude', { path, excluded }),
  folderOrder: (order: string[]) => call('POST', '/api/folders/order', { order }),
  timeline: (filters: Filters) => call<{ months: { month: string; count: number; folders: string[]; paths?: string[]; covers: { id: number; v: number }[] }[] }>('POST', '/api/timeline', { filters }),
  tags: () => call<{ tags: Tag[] }>('GET', '/api/tags'),
  tagCreate: (path: string) => call('POST', '/api/tags/create', { path }),
  tagRename: (old: string, nw: string) => call<{ photos: number; errors: string[] }>('POST', '/api/tags/rename', { old, new: nw }),
  tagDelete: (path: string) => call<{ photos: number }>('POST', '/api/tags/delete', { path }),
  tagProps: (path: string, props: Record<string, unknown>) => call('POST', '/api/tags/props', { path, ...props }),
  tagSuggest: (ids: number[]) => call<{ tags: string[] }>('POST', '/api/tags/suggest', { ids }),
  series: () => call<{ series: SeriesInfo[]; folders?: SeriesFolder[] }>('GET', '/api/series'),
  seriesCreate: (name: string, ids: number[] = [], folder_id?: number | null) => call<{ id: number }>('POST', '/api/series', { name, ids, folder_id: folder_id ?? undefined }),
  seriesRename: (id: number, name: string) => call('PATCH', `/api/series/${id}`, { name }),
  seriesColor: (id: number, color: string) => call('PATCH', `/api/series/${id}`, { color }),
  seriesDelete: (id: number) => call('DELETE', `/api/series/${id}`),
  board: (id: number) => call<{ series: { id: number; name: string }; frames: Frame[]; items: Photo[]; last_add?: LastAdd | null; shapes?: BoardShape[] }>('GET', `/api/series/${id}/board`),
  shapesSave: (id: number, shapes: BoardShape[]) => call<{ ok: boolean }>('PUT', `/api/series/${id}/shapes`, { shapes }),
  seriesMatch: (id: number, filters: Filters, sort?: SortLevel[]) => call<MatchResult>('POST', `/api/series/${id}/match`, { filters, sort }),
  seriesAddMatching: (id: number, filters: Filters, target: AddTarget, sort?: SortLevel[]) =>
    call<{ added: number }>('POST', `/api/series/${id}/add-matching`, { filters, target, sort }),
  boardSave: (id: number, items: { id: number; x: number; y: number; ord: number | null }[], frames?: Frame[]) =>
    call<{ series: { id: number; name: string }; frames: Frame[]; items: Photo[] }>('PUT', `/api/series/${id}/board`, frames ? { items, frames } : { items }),
  frameRename: (sid: number, fid: number, label: string) => call<StripData>('PATCH', `/api/series/${sid}/frames/${fid}`, { label }),
  seriesAdd: (id: number, ids: number[]) => call<{ added: number; moved?: number }>('POST', `/api/series/${id}/items`, { ids }),
  seriesRemove: (id: number, ids: number[]) => call('POST', `/api/series/${id}/remove`, { ids }),
  // series folders, the strip and the board link (a Target is one series or a folder of series)
  folderCreate: (name: string, parent_id?: number | null) => call<{ id: number }>('POST', '/api/series-folders', { name, parent_id: parent_id ?? undefined }),
  folderColor: (id: number, color: string) => call<{ ok: boolean }>('PATCH', `/api/series-folders/${id}`, { color }),
  folderMove: (id: number, parent_id: number | null, before?: number | null, before_folder?: number | null) =>
    call<{ ok: boolean; errors?: string[] }>('POST', `/api/series-folders/${id}/move`, { parent_id, before: before ?? undefined, before_folder: before_folder ?? undefined }),
  folderRename: (id: number, name: string) => call<{ ok: boolean; errors?: string[] }>('PATCH', `/api/series-folders/${id}`, { name }),
  folderDelete: (id: number) => call<{ ok: boolean; series: number[] }>('DELETE', `/api/series-folders/${id}`),
  seriesMove: (id: number, folder_id: number | null, before?: number | null, before_folder?: number | null) => call<{ ok: boolean; errors?: string[] }>('POST', `/api/series/${id}/move`, { folder_id, before: before ?? null, before_folder: before_folder ?? null }),
  seriesTopOrder: (entries: ({ folder: number } | { series: number })[], folder_id?: number | null) => call<{ ok: boolean }>('POST', '/api/series/top-order', { entries, folder_id: folder_id ?? undefined }),
  seriesOrder: (folder_id: number | null, ids: number[]) => call<{ ok: boolean }>('POST', '/api/series/order', { folder_id, ids }),
  tboard: (t: Target) => call<BoardData>('GET', `${tbase(t)}/board`),
  tboardSave: (t: Target, body: { items: { id: number; x: number; y: number }[]; frames?: Frame[]; remove?: number[]; restore?: boolean }) => call<BoardData>('PUT', `${tbase(t)}/board`, body),
  /** paste a frame copied or cut on a board (with its frames and photos); cx/cy: where its centre goes */
  boardPaste: (body: { from: Target; frame: number; to: Target; cut: boolean; cx?: number; cy?: number }) =>
    call<{ ok: boolean; moved: boolean; below: boolean; n: number; label: string; warnings?: string[] }>('POST', '/api/board/paste', body),
  tshapesSave: (t: Target, shapes: BoardShape[]) => call<{ ok: boolean }>('PUT', `${tbase(t)}/shapes`, { shapes }),
  tmatch: (t: Target, filters: Filters, sort?: SortLevel[]) => call<MatchResult>('POST', `${tbase(t)}/match`, { filters, sort }),
  taddMatching: (t: Target, filters: Filters, target: AddTarget, sort?: SortLevel[]) => call<{ added: number }>('POST', `${tbase(t)}/add-matching`, { filters, target, sort }),
  seriesLanes: (id: number, lane: string, before: string | null) => call<StripData>('POST', `/api/series/${id}/strip/lanes`, { lane, before }),
  tstrip: (t: Target) => call<StripData>('GET', `${tbase(t)}/strip`),
  /** photos (in the order they should stand) into a lane, in front of `before` (null: at its end) */
  tstripMove: (t: Target, ids: number[], lane: Lane, before: number | null) =>
    call<StripData>('POST', `${tbase(t)}/strip/move`, t.kind === 'folder' ? { ids, series: lane.series?.id, before } : { ids, lane: lane.key, before }),
  tlink: (t: Target) => call<LinkState>('GET', `${tbase(t)}/link`),
  tlinkSet: (t: Target, linked: boolean, mode?: LinkMode) =>
    call<{ linked: boolean; removed_frames?: string[]; created?: string[]; created_folders?: string[]; loose?: { id: number; filename: string }[]; undo?: number }>('POST', `${tbase(t)}/link`, { linked, mode }),
  /** the strip's undo: a snapshot of what a strip edit can change; restore answers the token that brings it back (redo) */
  tsnapshot: (t: Target) => call<{ undo: number }>('POST', `${tbase(t)}/snapshot`),
  /** a strip dropped on another strip (drag: "s<id>" or "f<id>"): into a folder made of / around it; undo: a snapshot token */
  stripNest: (fid: number, drag: string, onto: number) => call<{ undo: number; folder: number; name: string }>('POST', `/api/series-folders/${fid}/strip/nest`, { drag, onto }),
  /** a linked series' strip: a new frame (op "new": label, into, ids) or a frame into another (op "nest": frame, into; null: out) */
  /** photos of a series with no place in its order (a "maybe" pile) get one at the end (outside every frame) */
  seriesPlace: (sid: number, ids: number[]) => call<{ ok: boolean; placed: number }>('POST', `/api/series/${sid}/place`, { ids }),
  stripFrames: (sid: number, body: { op: 'new' | 'nest' | 'move' | 'delete'; label?: string; frame?: number; into: number | null; before?: number | null; ids?: number[]; first?: boolean }) =>
    call<StripData & { undo: number }>('POST', `/api/series/${sid}/strip/frames`, body),
  snapshotRestore: (token: number) => call<{ ok: boolean; redo: number }>('POST', '/api/snapshots/restore', { token }),
  tlinkRestore: (t: Target, token: number) => call<{ ok: boolean }>('POST', `${tbase(t)}/link/restore`, { token }),
  folderBoardRemove: (id: number, ids: number[]) => call<BoardData>('POST', `/api/series-folders/${id}/remove`, { ids }),
  prefGet: (key: string) => call<{ value: unknown }>('GET', `/api/prefs/${key}`),
  prefSet: (key: string, value: unknown) => call<{ ok: boolean }>('PUT', `/api/prefs/${key}`, { value }),
  agents: () => call<{ agents: Agent[]; server_time: number }>('GET', '/api/agents'),
  job: (kind: string, payload: Record<string, unknown>, agent_id?: string) => call<{ id: number; agent_id: string | null; message?: string }>('POST', '/api/jobs', { kind, payload, agent_id }),
  // previews that show darktable's edit, rendered by a PC with darktable-cli
  previewsStale: () => call<{ count: number; agents: { id: string; name: string; darktable?: string | null }[]; why?: string }>('GET', '/api/previews/stale'),
  previewsJobs: () => call<{ jobs: RenderJob[] }>('GET', '/api/previews/jobs'),
  previewsClear: (job: number) => call<unknown>('POST', `/api/previews/render/${job}/clear`),
  previewsCount: (body: RenderScope) => call<{ count: number }>('POST', '/api/previews/count', body),
  previewsStop: (job: number) => call<unknown>('POST', `/api/previews/render/${job}/stop`),
  previewsRender: (body: RenderScope & { agent_id?: string; agent_ids?: string[] }) => call<{ id: number | null; count: number; agent_id: string | null; agent_name?: string }>('POST', '/api/previews/render', body),
  jobs: () => call<{ jobs: { id: number; agent_id: string | null; kind: string; payload: any; created: number; status: string }[] }>('GET', '/api/jobs'),
}

export const thumbUrl = (p: { id: number; preview_ver?: number; pin?: number | null; show?: number; cover?: number }, size: 't' | 'l' = 't') =>
  // an entry that shows another version than the photo's cover (a pinned version in a series or on a board)
  p.show != null && p.show !== (p.cover ?? 0) ? `/api/preview/${p.id}?s=${size}&version=${p.show}&v=${p.preview_ver ?? 0}` : `/api/preview/${p.id}?s=${size}&v=${p.preview_ver ?? 0}`
/** The preview of one version of a photo; ver (its preview_ver) tells the browser when it changed. */
export const exportUrl = (id: number, eid: number) => `/api/photos/${id}/exports/${eid}/file`
export const versionUrl = (id: number, n: number, ver = 0, size: 't' | 'l' = 't') => `/api/preview/${id}?s=${size}&version=${n}&v=${ver}`
export const coverUrl = (c: { id: number; v: number }) => `/api/preview/${c.id}?s=t&v=${c.v}`
