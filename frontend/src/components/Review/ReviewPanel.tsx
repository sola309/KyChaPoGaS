/** 💬 右のパネル: 版ごとのコメントの一覧・直しの返事・OK / まだ・同じ所への注文の移り変わり・まとめて渡す。 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { useProjectStore } from '../../store/projectStore'
import { useTimelineStore } from '../../store/timelineStore'
import { useUIStore } from '../../store/uiStore'
import {
  STATUS_COLOR, STATUS_LABEL, chainOf, currentVersion, frameOf, isPending, placeOf, shownComments, topClip, useReviewStore,
  type ReviewComment,
} from './reviewStore'

type Tab = 'all' | 'todo' | 'fixed' | 'draft'
const TABS: { id: Tab; label: string; has: (c: ReviewComment) => boolean }[] = [
  { id: 'all', label: '全部', has: () => true },
  { id: 'draft', label: '下書き', has: c => c.status === 'draft' },
  { id: 'todo', label: '未対応', has: isPending },
  { id: 'fixed', label: '直した', has: c => c.status === 'resolved' },
]

/** スレッドに貼る文。番号と原文を入れて、アプリを開かなくても読めるようにする */
function handoffText(pid: number, name: string, list: ReviewComment[], fps: number): string {
  const ver = [...new Set(list.map(c => c.version).filter(Boolean))].join('・')
  return [`${name}(project ${pid})${ver ? `の ${ver} ` : ''}にコメントを ${list.length} 件入れました。/api/comments/${pid}?status=open を読んで直してください。`,
    ...list.map(c => `- #${c.id} ${placeOf(c, fps)}${c.region ? '(範囲つき)' : ''}${c.prev_id != null ? `(#${c.prev_id} の続き)` : ''}: ${c.text}`)].join('\n')
}

function Still({ pid, c, className }: { pid: number; c: ReviewComment; className: string }) {
  const [bad, setBad] = useState(false)
  if (bad || c.clip_id == null) return null
  return (
    <span className={`relative block flex-shrink-0 bg-black rounded overflow-hidden ${className}`}>
      <img src={`/api/comments/${pid}/${c.id}/still`} alt="" loading="lazy" onError={() => setBad(true)} className="w-full block" />
      {c.region && <span className="absolute border border-amber-400"
        style={{ left: `${c.region.x * 100}%`, top: `${c.region.y * 100}%`, width: `${c.region.w * 100}%`, height: `${c.region.h * 100}%` }} />}
    </span>
  )
}

export function ReviewPanel({ projectId }: { projectId: number }) {
  const s = useReviewStore(useShallow(x => ({
    comments: x.comments, versions: x.versions, selected: x.selected, filter: x.filter,
    load: x.load, select: x.select, setFilter: x.setFilter, again: x.again, patch: x.patch, submit: x.submit, addVersion: x.addVersion,
  })))
  const { tracks, previewHidden, setCurrentFrame } = useTimelineStore(useShallow(x => ({
    tracks: x.tracks, previewHidden: x.previewHidden, setCurrentFrame: x.setCurrentFrame,
  })))
  const project = useProjectStore(x => x.activeProject)
  const fps = project?.fps ?? 24
  const [tab, setTab] = useState<Tab>('all')
  const [handoff, setHandoff] = useState('')
  const [verName, setVerName] = useState<string | null>(null)
  const selRef = useRef<HTMLDivElement>(null)
  const { load } = s

  useEffect(() => {
    const go = () => { void load(projectId).catch(() => { /* 知らせは api が出す */ }) }
    go()
    window.addEventListener('focus', go)      // スレッド側の返事を、戻ってきた時に出す
    return () => window.removeEventListener('focus', go)
  }, [projectId, load])
  useEffect(() => { selRef.current?.scrollIntoView({ block: 'nearest' }) }, [s.selected])

  const now = currentVersion(s.versions, tracks, previewHidden)
  const label = s.filter ?? now?.label ?? null
  const base = useMemo(() => shownComments(s.comments, s.versions, label), [s.comments, s.versions, label])
  const list = base.filter(TABS.find(t => t.id === tab)!.has).sort((a, b) => frameOf(a, fps) - frameOf(b, fps))
  const drafts = s.comments.filter(c => c.status === 'draft')

  const submit = async () => {
    const sent = await s.submit()
    if (sent.length) setHandoff(handoffText(projectId, project?.name ?? '', sent, fps))
  }
  const copy = async () => {
    // http(Tailscale)では navigator.clipboard が使えないので、選んで写す
    const el = document.querySelector<HTMLTextAreaElement>('[data-review-handoff]')
    el?.select()
    const ok = navigator.clipboard ? await navigator.clipboard.writeText(handoff).then(() => true, () => false) : document.execCommand('copy')
    useUIStore.getState().pushToast(ok ? 'コピーしました。スレッドに貼ってください' : 'コピーできませんでした。文を選んで写してください', ok ? 'success' : 'error')
  }
  const registerVersion = async () => {
    const tl = useTimelineStore.getState()
    const clip = topClip(tl.tracks, tl.clips, tl.currentFrame, tl.previewHidden)
    if (!verName?.trim() || clip?.asset_id == null) return
    await s.addVersion({ label: verName.trim(), track_id: clip.track_id, clip_id: clip.id, asset_id: clip.asset_id })
    setVerName(null)
  }

  return (
    <div className="h-full flex flex-col text-[12px]" data-review-panel>
      <div className="p-2 space-y-2 border-b border-zinc-800 flex-shrink-0">
        <div className="flex items-center gap-1.5">
          <select value={label ?? ''} onChange={e => s.setFilter(e.target.value === now?.label ? null : e.target.value)}
                  aria-label="見る版" className="flex-1 min-w-0 bg-zinc-800 border border-zinc-700 rounded px-1.5 py-1 text-zinc-100">
            {!s.versions.length && <option value="">版はまだありません</option>}
            {!!s.versions.length && label == null && <option value="">版を選ぶ</option>}
            {[...s.versions].reverse().map(v => (
              <option key={v.clip_id} value={v.label}>
                {v.label}{v.label === now?.label ? '(いま見ている版)' : ''} — {s.comments.filter(c => c.version === v.label).length} 件
              </option>
            ))}
          </select>
          <button type="button" onClick={() => setVerName(verName == null ? '' : null)} title="いま見えている通しを、新しい版として登録する"
                  className="px-2 py-1 rounded border border-zinc-700 text-zinc-300 hover:text-white whitespace-nowrap">+ 版</button>
        </div>
        {verName != null && (
          <div className="flex gap-1.5">
            <input autoFocus value={verName} onChange={e => setVerName(e.target.value)} placeholder="版の名前(例 v8a)"
                   onKeyDown={e => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) void registerVersion() }}
                   className="flex-1 min-w-0 bg-zinc-950 border border-zinc-700 rounded px-2 py-1 text-zinc-100" />
            <button type="button" onClick={() => void registerVersion()} disabled={!verName.trim()}
                    className="px-2 rounded bg-purple-700 text-white disabled:opacity-40">登録</button>
          </div>
        )}
        <div className="flex flex-wrap gap-1">
          {TABS.map(t => (
            <button key={t.id} type="button" onClick={() => setTab(t.id)}
                    className={`px-2 py-0.5 rounded border ${tab === t.id ? 'bg-purple-800 border-purple-500 text-white' : 'border-zinc-700 text-zinc-400'}`}>
              {t.label} {base.filter(t.has).length}
            </button>
          ))}
        </div>
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto p-2 space-y-2">
        {!list.length && <p className="text-zinc-500 py-4 text-center">コメントはありません</p>}
        {list.map(c => {
          const open = c.id === s.selected
          const chain = open ? chainOf(s.comments, c) : []
          return (
            <div key={c.id} ref={open ? selRef : undefined} data-review-comment={c.id}
                 className={`rounded border ${open ? 'border-sky-500 bg-sky-950/20' : 'border-zinc-800 bg-zinc-900'}`}>
              <button type="button" className="w-full text-left p-2"
                      onClick={() => { if (placeOf(c, fps) !== '全体') setCurrentFrame(frameOf(c, fps)); s.select(c.id) }}>
                <span className="flex items-center gap-1.5 mb-0.5">
                  <span className="font-mono text-yellow-300">{placeOf(c, fps)}</span>
                  <span className="text-zinc-600">#{c.id}</span>
                  {c.version && c.version !== label && <span className="text-amber-300">{c.version} から</span>}
                  <span className="ml-auto text-[11px]" style={{ color: STATUS_COLOR[c.status] }}>
                    {STATUS_LABEL[c.status]}{c.fixed_in ? ` ${c.fixed_in}` : ''}
                  </span>
                </span>
                <span className={`block whitespace-pre-wrap break-words text-zinc-200 ${open ? '' : 'line-clamp-3'}`}>{c.text}</span>
              </button>
              {open && (
                <div className="px-2 pb-2 space-y-2">
                  {chain.length === 1 && <Still pid={projectId} c={c} className="w-full" />}
                  {c.reply && <p className="whitespace-pre-wrap rounded border border-violet-900/60 bg-violet-950/40 px-2 py-1.5 text-violet-200">🤖 {c.reply}</p>}
                  <div className="flex gap-1.5">
                    {c.status === 'resolved' && (<>
                      <button type="button" onClick={() => void s.patch(c.id, { status: 'ok' })}
                              className="px-2.5 py-1 rounded bg-emerald-800 hover:bg-emerald-700 text-white">✓ OK</button>
                      <button type="button" onClick={() => s.again(c)}
                              className="px-2.5 py-1 rounded border border-rose-700 text-rose-300 hover:bg-rose-950">↩ まだ</button>
                    </>)}
                    {c.status === 'draft' && (
                      <button type="button" onClick={() => void s.patch(c.id, { status: 'discarded' })}
                              className="px-2.5 py-1 rounded border border-zinc-700 text-zinc-400">下書きを捨てる</button>
                    )}
                  </div>
                  {chain.length > 1 && (
                    <div>
                      <p className="text-zinc-400 mb-1">この所への注文の移り変わり({chain.length} 回)</p>
                      {chain.map(x => (
                        <div key={x.id} className={`flex gap-2 p-1.5 border-l-2 ${x.id === c.id ? 'border-sky-400 bg-sky-950/30' : 'border-zinc-700'}`}>
                          <Still pid={projectId} c={x} className="w-24 self-start" />
                          <p className="min-w-0 break-words text-zinc-300">
                            <b className="text-zinc-100">{x.version}</b> <span className="font-mono text-yellow-300">{placeOf(x, fps)}</span>
                            {x.fixed_in && <span className="text-emerald-400"> → {x.fixed_in}</span>}<br />{x.text}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )
        })}
      </div>

      {(drafts.length > 0 || handoff) && (
        <div className="p-2 border-t border-zinc-800 space-y-1.5 flex-shrink-0">
          {drafts.length > 0 && (
            <button type="button" onClick={() => void submit()} data-review-submit
                    className="w-full py-1.5 rounded bg-purple-700 hover:bg-purple-600 text-white">下書き {drafts.length} 件をまとめて渡す</button>
          )}
          {handoff && (<>
            <textarea readOnly value={handoff} rows={4} data-review-handoff
                      className="w-full bg-zinc-950 border border-zinc-700 rounded px-2 py-1 text-[11px] text-zinc-300" />
            <div className="flex gap-1.5">
              <button type="button" onClick={() => void copy()} className="flex-1 py-1 rounded border border-sky-700 text-sky-300">スレッドに貼る文をコピー</button>
              <button type="button" onClick={() => setHandoff('')} className="px-2 rounded border border-zinc-700 text-zinc-400">閉じる</button>
            </div>
          </>)}
        </div>
      )}
    </div>
  )
}
