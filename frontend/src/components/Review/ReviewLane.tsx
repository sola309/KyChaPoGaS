/** 💬 タイムラインの列: いま見ている版のコメントの印。押すとそのコマへ。コメントが無い作品では列を出さない。 */
import { useMemo } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { useTimelineStore } from '../../store/timelineStore'
import { STATUS_COLOR, STATUS_LABEL, currentVersion, frameOf, placeOf, shownComments, useReviewStore } from './reviewStore'

export function ReviewLane({ pixelsPerFrame, fps, totalWidth }: { pixelsPerFrame: number; fps: number; totalWidth: number }) {
  const { comments, versions, filter, selected, select, on } = useReviewStore(useShallow(s => ({
    comments: s.comments, versions: s.versions, filter: s.filter, selected: s.selected, select: s.select, on: s.on,
  })))
  const { tracks, previewHidden, setCurrentFrame } = useTimelineStore(useShallow(s => ({
    tracks: s.tracks, previewHidden: s.previewHidden, setCurrentFrame: s.setCurrentFrame,
  })))
  const label = filter ?? currentVersion(versions, tracks, previewHidden)?.label ?? null
  const shown = useMemo(() => shownComments(comments, versions, label), [comments, versions, label])
  if (!shown.length && !on) return null
  return (
    <div className="flex flex-shrink-0 border-b border-zinc-800/60" style={{ height: 20 }} data-review-lane>
      <div className="w-28 flex-shrink-0 sticky left-0 z-30 bg-zinc-900 border-r border-zinc-800 px-2 text-[10px] text-zinc-400 flex items-center truncate">
        💬 {label ?? 'コメント'}
      </div>
      <div className="relative" style={{ width: totalWidth }}>
        {shown.filter(c => placeOf(c, fps) !== '全体').map(c => {
          const f = frameOf(c, fps)
          return (
            <button key={c.id} type="button"
                    className={`absolute rounded-full ${c.id === selected ? 'ring-2 ring-white z-10' : ''}`}
                    style={{ left: f * pixelsPerFrame - 5, top: 5, width: 10, height: 10, background: STATUS_COLOR[c.status] }}
                    title={`#${c.id} ${f}f ${STATUS_LABEL[c.status]}\n${c.text}`}
                    onPointerDown={e => e.stopPropagation()}
                    onClick={e => { e.stopPropagation(); setCurrentFrame(f); select(c.id) }} />
          )
        })}
      </div>
    </div>
  )
}
