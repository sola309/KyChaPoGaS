/** 💬 プレビューの下に出す、コメントを書く帯。絵の上をドラッグすると範囲が付く(ReviewOverlay)。 */
import { useEffect, useRef, useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { useTimelineStore } from '../../store/timelineStore'
import { currentVersion, topClip, useReviewStore } from './reviewStore'

export function ReviewComposer() {
  const { on, region, prev, setRegion, again, add } = useReviewStore(useShallow(s => ({
    on: s.on, region: s.region, prev: s.prev, setRegion: s.setRegion, again: s.again, add: s.add,
  })))
  const currentFrame = useTimelineStore(s => s.currentFrame)
  const [text, setText] = useState('')
  const [pinned, setPinned] = useState<number | null>(null)   // 書き始めたコマ(その後に再生しても動かない)
  const [busy, setBusy] = useState(false)
  const ref = useRef<HTMLTextAreaElement>(null)
  useEffect(() => { if (prev) ref.current?.focus() }, [prev])
  if (!on) return null
  const frame = pinned ?? currentFrame

  const save = async () => {
    if (!text.trim() || busy) return
    setBusy(true)
    try {
      const tl = useTimelineStore.getState()
      const clip = topClip(tl.tracks, tl.clips, frame, tl.previewHidden)
      const ver = useReviewStore.getState().versions.find(v => v.clip_id === clip?.id)
        ?? currentVersion(useReviewStore.getState().versions, tl.tracks, tl.previewHidden)
      await add({
        text: text.trim(), frame, region, status: 'draft', prev_id: prev?.id ?? null,
        version: ver?.label ?? null, track_id: clip?.track_id ?? null, clip_id: clip?.id ?? null, asset_id: clip?.asset_id ?? null,
      })
      setText(''); setPinned(null)
    } catch { /* 通信エラーの知らせは api が出す。書いた文は残す */ } finally { setBusy(false) }
  }

  return (
    <div className="flex-shrink-0 border-t border-sky-900 bg-zinc-900 px-3 py-2 flex flex-wrap items-end gap-2" data-review-composer>
      <button type="button" onClick={() => setPinned(pinned == null ? currentFrame : null)}
              className={`font-mono text-[13px] rounded border px-2 h-9 ${pinned == null ? 'border-zinc-700 text-yellow-300' : 'border-yellow-500 bg-yellow-950 text-yellow-200'}`}
              title={pinned == null ? 'いまのコマ。書き始めるとこのコマに留まる' : '押すと、いまのコマに付け直す'}>
        {frame}f{pinned != null && ' 📌'}
      </button>
      <textarea ref={ref} value={text} rows={2} data-review-text
                onChange={e => { if (pinned == null && e.target.value) setPinned(currentFrame); setText(e.target.value) }}
                onKeyDown={e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !e.nativeEvent.isComposing) { e.preventDefault(); void save() } }}
                placeholder={prev ? `#${prev.id} の続き: まだ直してほしい所` : 'ここに書く。絵の上をドラッグすると範囲も付く'}
                className="flex-1 min-w-[180px] bg-zinc-950 border border-zinc-700 focus:border-sky-500 outline-none rounded px-2 py-1 text-[13px] text-zinc-100 resize-none" />
      {region && <button type="button" onClick={() => setRegion(null)} className="h-9 px-2 text-[12px] rounded border border-sky-700 text-sky-300">範囲 ✕</button>}
      {prev && <button type="button" onClick={() => again(null)} className="h-9 px-2 text-[12px] rounded border border-rose-800 text-rose-300">#{prev.id} の続き ✕</button>}
      <button type="button" onClick={() => void save()} disabled={!text.trim() || busy} data-review-save title="Ctrl+Enter"
              className="h-9 px-3 rounded bg-sky-700 hover:bg-sky-600 text-white text-[12px] disabled:opacity-40">下書きに足す</button>
    </div>
  )
}
