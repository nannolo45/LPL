// SPDX-License-Identifier: GPL-3.0-or-later
// Calls of server/lpl/sameness.py (kept apart from sameness.ts, whose functions are tested without a browser).
import { call } from './api'
import type { Compare, SameOverview } from './sameness'

export const samenessApi = {
  overview: () => call<SameOverview>('GET', '/api/sameness'),
  compare: (photo_id: number) => call<{ id: number; devices: string[] }>('POST', '/api/sameness/compare', { photo_id }),
  list: () => call<{ items: Compare[] }>('GET', '/api/sameness/compare'),
  copy: (from: string, what: string[]) => call<{ job: number }>('POST', '/api/sameness/copy', { from, what }),
}
