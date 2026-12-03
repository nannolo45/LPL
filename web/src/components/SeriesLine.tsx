// SPDX-License-Identifier: GPL-3.0-or-later
import { useEffect, useState } from 'react'
import { api, Photo } from '../api'
import { useStore } from '../store'
import { num2 } from '../seriesnav'
import { bumpSeries, useSeriesRev } from '../seriesops'

/** The series a photo is in, each with its folder and the photo's place: "Grecia / Cicladi · Naxos  position 06 of 14". */
export function SeriesLine({ id, list: given, onOpen }: { id: number; list?: NonNullable<Photo['series']>; onOpen?: (id: number) => void }) {
  const s = useStore()
  const fetched = usePhotoSeries(given ? null : id)
  const list = given ?? fetched
  if (!list.length) return null
  return (
    <div className="col" style={{ gap: 3 }}>
      {list.map(x => (
        <div key={x.id} className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
          <button className="linkbtn sline grow" title="Open this series" onClick={() => { if (onOpen) onOpen(x.id); else { s.setBoardSeries(x.id); s.setView('board') } }}>
            <i className="st-chip" style={x.color ? { background: x.color } : undefined} />
            <span className="ellipsis">{x.path?.length ? x.path.join(' / ') + ' / ' : x.folder ? x.folder + ' / ' : ''}{x.name}</span>
            <span className="small muted" style={{ whiteSpace: 'nowrap' }}>{x.num ? `position ${num2(x.num)} of ${x.count}` : x.hidden ? 'hidden: not numbered' : 'not in the order'}</span>
          </button>
          {/* no number: a hidden photo is left out of the numbers (and of the strip unless it shows hidden ones); one in no
              place of the order (a "maybe" pile) can be put at the end */}
          {!x.num && x.hidden && <button className="btn tiny" onClick={() => { s.hidePhotos([id], false).then(bumpSeries) }}>Unhide</button>}
          {!x.num && !x.hidden && x.in_order === false && <button className="btn tiny" onClick={() => {
            api.seriesPlace(x.id, [id]).then(() => { s.toast(`Placed at the end of “${x.name}”`); bumpSeries(); s.reloadSeries() }).catch(e => s.toast(e.message))
          }}>Place in {x.name}</button>}
        </div>
      ))}
    </div>
  )
}

/** The series a photo is in (refetched when series change); none while `id` is null. */
export function usePhotoSeries(id: number | null): NonNullable<Photo['series']> {
  const s = useStore()
  const rev = useSeriesRev()
  const [list, setList] = useState<NonNullable<Photo['series']>>([])
  useEffect(() => {
    if (id == null) return
    let alive = true
    api.photo(id).then(p => { if (alive) setList(p.series || []) }).catch(() => {})
    return () => { alive = false }
  }, [id, rev, s.series])
  return list
}
