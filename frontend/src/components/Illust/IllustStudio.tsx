import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import { useUIStore } from '../../store/uiStore'

/**
 * 🎴 イラスト — イベントイラスト(年賀状など季節の 1 枚絵)をためていく場所。
 *  上: 選んだ絵を大きく / 右: 日付・題・衣装・覚え書き・部品・前の版
 *  下: 1 年 = 1 行のタイムライン。絵はイベントの日付の位置に並ぶ(11/11 に印)
 *  中身は outputs/event-illust/<日付>_<名前>/。消す操作は無い。差し替えると前の絵は history に残る。
 */

interface FileItem { path: string; name: string; size: number }
interface Item {
  slug: string; date: string; event: string; title: string; image?: string; size?: [number, number]; stamp: number
  character?: string; note?: string; project?: number; asset?: number; parts: FileItem[]
  versions: { name: string; path: string | null; note: string }[]
}

const url = (it: Item, path: string, thumb = false) =>
  `/api/illust/${it.slug}/file?path=${encodeURIComponent(path)}${thumb ? '&thumb=1' : ''}&v=${it.stamp}`
const yearOf = (d: string) => Number(d.slice(0, 4))
const posOf = (d: string) => {
  const y = yearOf(d), t = Date.UTC(y, Number(d.slice(5, 7)) - 1, Number(d.slice(8, 10)))
  return (t - Date.UTC(y, 0, 1)) / (Date.UTC(y + 1, 0, 1) - Date.UTC(y, 0, 1))
}
const today = () => {
  const n = new Date()
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, '0')}-${String(n.getDate()).padStart(2, '0')}`
}
const FIELD = 'w-full bg-zinc-900 border border-zinc-700 rounded px-2 py-1 text-[12px] text-zinc-100 focus:outline-none focus:border-purple-500'
const BTN = 'px-2 py-1 rounded border border-zinc-700 text-zinc-300 hover:bg-zinc-800 disabled:opacity-40'
const EMPTY = { date: '', event: '', title: '', character: '', note: '' }

export function IllustStudio() {
  const pushToast = useUIStore(s => s.pushToast)
  const [items, setItems] = useState<Item[] | null>(null)
  const [slug, setSlug] = useState('')
  const [view, setView] = useState<string | null>(null)       // 前の版・部品を見ているときの path
  const [edit, setEdit] = useState<Pick<Item, 'event' | 'title' | 'character' | 'note'> | null>(null)
  const [adding, setAdding] = useState<typeof EMPTY | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [full, setFull] = useState(false)
  const swapRef = useRef<HTMLInputElement>(null)

  const load = useCallback(async () => {
    const r = await api.get<Item[]>('/illust/')
    setItems(r.data)
    setSlug(s => (r.data.some(i => i.slug === s) ? s : r.data[0]?.slug ?? ''))
  }, [])
  // eslint-disable-next-line react-hooks/set-state-in-effect -- 開いたときに一覧を読む
  useEffect(() => { load().catch(() => setItems([])) }, [load])
  useEffect(() => {
    if (!full) return
    const f = (e: KeyboardEvent) => { if (e.key === 'Escape') setFull(false) }
    window.addEventListener('keydown', f)
    return () => window.removeEventListener('keydown', f)
  }, [full])

  const cur = items?.find(i => i.slug === slug) ?? null
  const now = today()
  const years = useMemo(() => {
    const ys = [...(items ?? []).map(i => yearOf(i.date)), Number(now.slice(0, 4))]
    const a = Math.min(...ys), b = Math.max(...ys)
    return Array.from({ length: b - a + 1 }, (_, i) => b - i)
  }, [items, now])

  const pick = (s: string) => { setSlug(s); setView(null); setEdit(null) }
  const run = async (f: () => Promise<Item>, msg: string) => {
    setBusy(true)
    try { const it = await f(); await load(); pick(it.slug); pushToast(msg, 'success'); return true }
    catch { return false /* 共通のトースト */ } finally { setBusy(false) }
  }
  const add = async () => {
    if (!adding || !file) return
    const fd = new FormData()
    Object.entries(adding).forEach(([k, v]) => fd.append(k, v))
    fd.append('image', file)
    if (await run(async () => (await api.post<Item>('/illust/', fd, { headers: { 'Content-Type': 'multipart/form-data' } })).data, '絵を足しました')) { setAdding(null); setFile(null) }
  }
  const swap = async (f: File) => {
    if (!cur) return
    const fd = new FormData()
    fd.append('image', f)
    await run(async () => (await api.post<Item>(`/illust/${cur.slug}/image`, fd, { headers: { 'Content-Type': 'multipart/form-data' } })).data, '差し替えました(前の絵は「前の版」に残っています)')
  }
  const save = async () => {
    if (cur && edit) await run(async () => (await api.patch<Item>(`/illust/${cur.slug}`, edit)).data, '保存しました')
  }

  if (!items) return <div className="flex-1 flex items-center justify-center text-zinc-500 text-xs">読み込み中…</div>
  const shown = view ?? cur?.image ?? null

  return (
    <div className="flex-1 min-h-0 flex flex-col text-[11px] text-zinc-300">
      <div className="flex items-center gap-2 px-3 py-1.5 border-b border-zinc-800 bg-zinc-900 flex-shrink-0">
        <span className="text-zinc-100 text-[12px]">🎴 イベントイラスト</span>
        <span className="text-zinc-500">{items.length} 枚</span>
        <button className={`${BTN} ml-auto`} onClick={() => { setAdding({ ...EMPTY, date: now }); setFile(null) }}>＋ 絵を足す</button>
      </div>

      <div className="flex-1 min-h-0 flex max-lg:flex-col max-lg:overflow-y-auto">
        {/* 大きな絵 */}
        <div className="flex-1 min-w-0 min-h-0 max-lg:flex-none max-lg:h-[62vh] bg-zinc-950 flex items-center justify-center p-3 relative">
          {cur && shown ? (
            <img src={url(cur, shown)} alt={`${cur.event} ${cur.title}`} onClick={() => setFull(true)}
              className={`max-w-full max-h-full object-contain shadow-2xl cursor-zoom-in ${view?.startsWith('parts/') ? 'bg-zinc-400' : ''}`} />
          ) : <span className="text-zinc-600">まだ絵がありません。「＋ 絵を足す」から始めます。</span>}
          {view && (
            <button className={`${BTN} absolute top-4 left-4 bg-zinc-900`} onClick={() => setView(null)}>← 今の絵に戻る</button>
          )}
        </div>

        {/* 情報 */}
        {cur && (
          <div className="w-80 max-lg:w-full flex-shrink-0 border-l border-zinc-800 bg-zinc-900/60 lg:overflow-y-auto p-3 space-y-3">
            {edit ? (
              <div className="space-y-2">
                {([['event', 'イベント'], ['title', '題'], ['character', '人物・衣装']] as const).map(([k, l]) => (
                  <label key={k} className="block"><span className="text-zinc-500">{l}</span>
                    <input className={FIELD} value={edit[k] ?? ''} onChange={e => setEdit({ ...edit, [k]: e.target.value })} /></label>
                ))}
                <label className="block"><span className="text-zinc-500">覚え書き</span>
                  <textarea className={FIELD} rows={5} value={edit.note ?? ''} onChange={e => setEdit({ ...edit, note: e.target.value })} /></label>
                <div className="flex gap-2">
                  <button className={BTN} disabled={busy || !edit.event.trim()} onClick={() => void save()}>保存</button>
                  <button className={BTN} onClick={() => setEdit(null)}>やめる</button>
                </div>
              </div>
            ) : (
              <div className="space-y-1.5">
                <div className="font-mono text-zinc-500">{cur.date.replaceAll('-', '.')}</div>
                <div className="text-[14px] text-zinc-100 leading-snug">{cur.event}</div>
                {cur.title && <div className="text-[12px] text-zinc-300">{cur.title}</div>}
                {cur.character && <div className="text-zinc-400 pt-1">{cur.character}</div>}
                {cur.note && <div className="text-zinc-400 whitespace-pre-wrap leading-relaxed">{cur.note}</div>}
                <div className="text-zinc-600">
                  {cur.size && `${cur.size[0]}×${cur.size[1]}`}{cur.project != null && ` ・ プロジェクト ${cur.project}`}
                </div>
              </div>
            )}
            <div className="flex flex-wrap gap-1.5">
              {cur.image && <a className={BTN} href={url(cur, cur.image)} download={`${cur.date}_${cur.event}.${cur.image.split('.').pop()}`}>⬇ ダウンロード</a>}
              {!edit && <button className={BTN} onClick={() => setEdit({ event: cur.event, title: cur.title, character: cur.character ?? '', note: cur.note ?? '' })}>✎ 直す</button>}
              <button className={BTN} disabled={busy} onClick={() => swapRef.current?.click()}>絵を差し替える</button>
              <input ref={swapRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden"
                onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void swap(f) }} />
            </div>
            {cur.versions.length > 0 && (
              <Shelf title="前の版" note="差し替える前の絵">
                {cur.versions.map(v => v.path && <Thumb key={v.name} src={url(cur, v.path, true)} label={v.note || v.name} on={view === v.path} onClick={() => setView(v.path)} />)}
              </Shelf>
            )}
            {cur.parts.length > 0 && (
              <Shelf title="部品" note="背景を抜いた人物・字など">
                {cur.parts.map(p => <Thumb key={p.path} src={url(cur, p.path, true)} label={p.name} light on={view === p.path} onClick={() => setView(p.path)} />)}
              </Shelf>
            )}
          </div>
        )}
      </div>

      {/* 1 年 = 1 行のタイムライン */}
      <div className="flex-shrink-0 max-h-[34vh] overflow-auto border-t border-zinc-800 bg-zinc-900">
        <div className="min-w-[640px]">
          <div className="flex sticky top-0 bg-zinc-900 z-20 border-b border-zinc-800 text-[10px] text-zinc-500">
            <div className="w-14 flex-shrink-0" />
            <div className="flex-1 grid grid-cols-12 pr-14">{Array.from({ length: 12 }, (_, i) => <span key={i} className="border-l border-zinc-800 pl-1 py-0.5">{i + 1}月</span>)}</div>
          </div>
          {years.map(y => (
            <div key={y} className="flex border-b border-zinc-800/70 h-[76px]">
              <div className="w-14 flex-shrink-0 flex items-center justify-center font-mono text-zinc-400 border-r border-zinc-800">{y}</div>
              <div className="flex-1 pr-14 min-w-0">
                <div className="relative h-full">
                  <span className="absolute inset-y-0 border-l border-dashed border-rose-800/70" style={{ left: `${posOf(`${y}-11-11`) * 100}%` }} title="11月11日 ポッキーの日">
                    <span className="absolute bottom-0.5 left-1 text-[9px] text-rose-400/70 whitespace-nowrap">11/11</span>
                  </span>
                  {String(y) === now.slice(0, 4) && <span className="absolute inset-y-0 w-px bg-fuchsia-500 z-10" style={{ left: `${posOf(now) * 100}%` }} title="今日" />}
                  {items.filter(i => yearOf(i.date) === y).reverse().map(i => (
                    <button key={i.slug} onClick={() => pick(i.slug)} title={`${i.date} ${i.event}`}
                      className={`absolute top-1.5 h-16 w-12 rounded overflow-hidden border-2 hover:z-10 ${i.slug === slug ? 'border-purple-500 z-10' : 'border-zinc-700 hover:border-zinc-400'}`}
                      style={{ left: `calc(${posOf(i.date) * 100}% + 3px)` }}>
                      {i.image && <img src={url(i, i.image, true)} alt={i.event} className="w-full h-full object-cover" />}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {full && cur && shown && (
        <div className="fixed inset-0 z-[60] bg-black/90 flex items-center justify-center p-2 cursor-zoom-out" onClick={() => setFull(false)}>
          <img src={url(cur, shown)} alt={cur.event} className={`max-w-full max-h-full object-contain ${view?.startsWith('parts/') ? 'bg-zinc-400' : ''}`} />
        </div>
      )}

      {adding && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-3" onClick={() => !busy && setAdding(null)}>
          <div className="bg-zinc-900 border border-zinc-700 rounded-lg p-4 w-96 max-w-full space-y-2" onClick={e => e.stopPropagation()}>
            <div className="text-[13px] text-zinc-100">絵を足す</div>
            <label className="block"><span className="text-zinc-500">絵(PNG・JPEG・WebP)</span>
              <input type="file" accept="image/png,image/jpeg,image/webp" className="block w-full text-zinc-400 mt-1" onChange={e => setFile(e.target.files?.[0] ?? null)} /></label>
            <label className="block"><span className="text-zinc-500">イベントの日付</span>
              <input type="date" className={`${FIELD} [color-scheme:dark]`} value={adding.date} onChange={e => setAdding({ ...adding, date: e.target.value })} /></label>
            {([['event', 'イベント(例: ポッキーの日 2027)'], ['title', '題'], ['character', '人物・衣装'], ['note', '覚え書き']] as const).map(([k, l]) => (
              <label key={k} className="block"><span className="text-zinc-500">{l}</span>
                <input className={FIELD} value={adding[k]} onChange={e => setAdding({ ...adding, [k]: e.target.value })} /></label>
            ))}
            <div className="flex gap-2 pt-1">
              <button className="px-3 py-1 rounded bg-purple-800 text-purple-100 disabled:opacity-40" disabled={busy || !file || !adding.date || !adding.event.trim()} onClick={() => void add()}>足す</button>
              <button className={BTN} disabled={busy} onClick={() => setAdding(null)}>やめる</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function Shelf({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="text-zinc-400 mb-1">{title}<span className="text-zinc-600 ml-2 text-[10px]">{note}</span></div>
      <div className="grid grid-cols-4 gap-1.5">{children}</div>
    </div>
  )
}

function Thumb({ src, label, on, light, onClick }: { src: string; label: string; on: boolean; light?: boolean; onClick: () => void }) {
  return (
    <button onClick={onClick} title={label} className={`rounded border overflow-hidden ${on ? 'border-purple-500' : 'border-zinc-700 hover:border-zinc-500'}`}>
      <img src={src} alt={label} className={`w-full h-20 object-contain ${light ? 'bg-zinc-400' : 'bg-zinc-950'}`} />
      <span className="block truncate px-1 py-0.5 text-[9px] text-zinc-500">{label}</span>
    </button>
  )
}
