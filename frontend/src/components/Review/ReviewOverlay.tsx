/** 💬 プレビューの上: 選んだコメントの範囲を見せ、書いている間はドラッグで範囲を付ける。 */
import { useRef, useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { useProjectStore } from '../../store/projectStore'
import { useTimelineStore } from '../../store/timelineStore'
import { frameOf, useReviewStore, type Region } from './reviewStore'

type View = { x: number; y: number; w: number; h: number }
const clamp01 = (v: number) => Math.max(0, Math.min(1, v))

export function ReviewOverlay({ box, view }: { box: { w: number; h: number }; view: View }) {
  const { on, region, setRegion, comments, selected } = useReviewStore(useShallow(s => ({
    on: s.on, region: s.region, setRegion: s.setRegion, comments: s.comments, selected: s.selected,
  })))
  const currentFrame = useTimelineStore(s => s.currentFrame)
  const fps = useProjectStore(s => s.activeProject?.fps ?? 24)
  const ref = useRef<HTMLDivElement>(null)
  const start = useRef<{ x: number; y: number } | null>(null)
  const [drag, setDrag] = useState<Region | null>(null)

  const sel = comments.find(c => c.id === selected)
  const shown = sel?.region && frameOf(sel, fps) === currentFrame ? sel : null
  if (!on && !shown) return null

  const at = (e: React.PointerEvent) => {
    const rc = ref.current!.getBoundingClientRect()
    return {
      x: clamp01(view.x + (e.clientX - rc.left) / rc.width * view.w),
      y: clamp01(view.y + (e.clientY - rc.top) / rc.height * view.h),
    }
  }
  const rectTo = (e: React.PointerEvent): Region | null => {
    if (!start.current) return null
    const p = at(e), s = start.current
    return { x: Math.min(p.x, s.x), y: Math.min(p.y, s.y), w: Math.abs(p.x - s.x), h: Math.abs(p.y - s.y) }
  }
  const style = (r: Region) => ({
    left: (r.x - view.x) / view.w * box.w, top: (r.y - view.y) / view.h * box.h,
    width: r.w / view.w * box.w, height: r.h / view.h * box.h,
  })
  const mine = drag ?? region

  return (
    <div className={`absolute inset-0 flex items-center justify-center z-30 ${on ? '' : 'pointer-events-none'}`}>
      <div ref={ref} className="relative overflow-hidden" data-review-overlay
           style={{ width: box.w, height: box.h, touchAction: on ? 'none' : undefined, cursor: on ? 'crosshair' : undefined }}
           onPointerDown={e => {
             if (!on || e.button !== 0) return
             e.stopPropagation()
             start.current = at(e)
             e.currentTarget.setPointerCapture(e.pointerId)
           }}
           onPointerMove={e => { if (start.current) setDrag(rectTo(e)) }}
           onPointerUp={e => {
             const r = rectTo(e)
             start.current = null; setDrag(null)
             // 小さすぎる囲みは、ただのクリックとみなす
             if (r) setRegion(r.w > 0.01 && r.h > 0.01 ? r : null)
           }}
           onPointerCancel={() => { start.current = null; setDrag(null) }}>
        {shown?.region && (
          <div className="absolute border-2 border-amber-400 rounded-sm pointer-events-none" style={style(shown.region)}>
            <span className="absolute left-0 top-0 bg-amber-500 text-black text-[10px] px-1">#{shown.id}</span>
          </div>
        )}
        {on && mine && <div className="absolute border-2 border-sky-400 bg-sky-400/10 rounded-sm pointer-events-none" style={style(mine)} />}
      </div>
    </div>
  )
}
