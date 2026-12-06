// SPDX-License-Identifier: GPL-3.0-or-later
// The NAS as a worker (docs/nas-worker.md): its jobs, settings and AI models (server/lpl/nasworker.py), and the
// words the bar at the top and the dialogs use for them.
import { call } from './api'

export type NasKind = 'render' | 'rawdenoise' | 'denoise' | 'upscale' | 'export'
export interface NasModel { id: string; name: string; task: string; license: string; size: number; installed: boolean; installed_bytes: number
  download?: { state: 'downloading' | 'installing' | 'failed'; done?: number; total?: number; error?: string } }
export interface NasSettings { enabled: boolean; cores: number | null; auto_render: 'off' | 'no_pc' | 'always'; ai_enabled: boolean }
export interface NasInfo { available: boolean; reason: string | null; engine: { tag?: string; darktable_version?: string; arch?: string } | null
  caps: string[]; settings: NasSettings; cpus: number; threads: number; memory: { total: number | null; available: number | null; limit: number | null }
  bench: { measured: number; seconds: number; s_per_mp: Record<string, number>; peak_mb: Record<string, number>; raw?: string | null } | null
  rates: Record<string, number>; models: NasModel[] }
export interface NasEstimate { kind: string; photos: number; seconds: number; text: string; measured: boolean; need_mb: number; available_mb: number | null; refuse?: string }
export interface NasJobOptions { strength?: number; scale?: number; format?: string; size?: number; quality?: number; bit_depth?: number }

export const nasApi = {
  info: () => call<NasInfo>('GET', '/api/nas'),
  settings: (b: Partial<NasSettings>) => call<{ settings: NasSettings }>('PUT', '/api/nas/settings', b),
  download: (id: string) => call<unknown>('POST', `/api/nas/models/${id}/download`),
  deleteModel: (id: string) => call<unknown>('DELETE', `/api/nas/models/${id}`),
  bench: () => call<{ id: number }>('POST', '/api/nas/bench'),
  estimate: (kind: NasKind, ids: number[], options: NasJobOptions) => call<NasEstimate>('POST', '/api/nas/estimate', { kind, ids, options }),
  start: (kind: NasKind, ids: number[], options: NasJobOptions, folder?: string) =>
    call<{ id: number; estimate: NasEstimate }>('POST', '/api/nas/jobs', { kind, ids, options, ...(folder ? { folder } : {}) }),
  retry: (id: number) => call<{ id: number | null }>('POST', `/api/nas/jobs/${id}/retry`),
}

export { KIND_LABEL, KIND_MAKES, secs, mb, nasLine, nasFraction, canRetry } from './nasline'
