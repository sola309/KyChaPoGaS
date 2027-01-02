import { useCallback, useEffect, useRef, useState } from 'react'
import type { AxiosError, AxiosRequestConfig } from 'axios'
import { api } from '../../api/client'
import { useUIStore } from '../../store/uiStore'

/**
 * 🪪 名刺 — 名刺を直して、入稿の PDF を書き出す場所(動画ではないので、タイムラインには置かない)。
 *  左: 名刺の一覧 / 残した版 / 画像
 *  中: 欄(表・裏の字・絵・QR・機能のトラック)/ 上級 = card.yaml をそのまま
 *  右: 実寸のプレビュー(入稿の PDF と同じ組み・仕上がり線と安全域)/ 下: PDF を書き出す・点検・ダウンロード・版を残す
 *  中身は backend/data/meishi/<名前>/card.yaml。組みは tools/meishi-kit/card.py。保存のたびに前の版が .history に残る。
 */

type Pair = [string, string]
interface CardData {
  title?: string
  front: {
    tab?: string; timecode?: string; name: string; role: string; role_x?: number; contacts: Pair[]
    qr: { url: string; caption?: string; size_mm?: number }
    preview: { left: { img: string; label: string }; right: { img: string; label: string }; caption?: string; badge?: string }
    sections?: unknown[]; cuts?: number[]; shots?: string[]; playhead_mm?: number
    [k: string]: unknown
  }
  back: {
    tab?: string; timecode?: string; title: string; title_en: string; circle: string; handle: string; lead: string
    years: [number, number]; period_label?: string; playhead_label?: string
    tracks: { track: string; clips: Pair[] }[]
    [k: string]: unknown
  }
  [k: string]: unknown
}
interface ImageItem { path: string; name: string; size: number }
interface Check { name: string; ok: boolean; detail: string }
interface RenderState {
  status: { state: 'running' | 'done' | 'failed'; step: string; error: string } | null
  report: { rendered: number; checks: Check[]; files: Record<string, number> } | null
  stale: boolean
}
interface Detail {
  slug: string; title: string; folder: string; yaml_error: string | null; data: CardData | null; mtime: string
  images: ImageItem[]; render: RenderState; versions: { name: string; files: string[] }[]
}
interface CardRow { slug: string; title: string; has_pdf: boolean; checks_ok: boolean | null }

const silent = { __silent: true } as unknown as AxiosRequestConfig
const SLUG = /^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$/
const OUT_FILES: [string, string][] = [
  ['card_97x61_2p.pdf', '入稿用 表裏 2 ページ(97×61)'], ['card_97x61_front.pdf', '表だけ'], ['card_97x61_back.pdf', '裏だけ'],
  ['card_91x55_2p.pdf', '塗り足しなし(91×55)'], ['look_1.png', '見本 表'], ['look_2.png', '見本 裏'],
]
const errText = (e: unknown, fb: string) => {
  const d = (e as AxiosError<{ detail?: unknown }>).response?.data?.detail
  return typeof d === 'string' ? d : fb
}
const mb = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}MB` : `${Math.max(1, Math.round(n / 1e3))}KB`)
const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x))

function Seg<T extends string>({ value, onChange, options }: { value: T; onChange: (v: T) => void; options: [T, string][] }) {
  return (
    <span className="inline-flex rounded border border-zinc-700 overflow-hidden flex-shrink-0">
      {options.map(([v, label]) => (
        <button key={v} onClick={() => onChange(v)}
          className={`px-2 py-0.5 ${value === v ? 'bg-purple-800 text-purple-100' : 'text-zinc-400 hover:bg-zinc-800'}`}>{label}</button>
      ))}
    </span>
  )
}

export function MeishiStudio() {
  const pushToast = useUIStore(s => s.pushToast)
  const [cards, setCards] = useState<CardRow[] | null>(null)
  const [slug, setSlug] = useState('')
  const [detail, setDetail] = useState<Detail | null>(null)
  const [data, setData] = useState<CardData | null>(null)
  const [saved, setSaved] = useState('')            // 保存してある中身(JSON の文字列)
  const [mtime, setMtime] = useState<string | null>(null)
  const [mode, setMode] = useState<'form' | 'yaml'>('form')
  const [yamlText, setYamlText] = useState('')
  const [yamlSaved, setYamlSaved] = useState('')
  const [side, setSide] = useState<'both' | 'front' | 'back'>('both')
  const [zoom, setZoom] = useState<'fit' | '1' | '2' | '4'>('fit')
  const [guides, setGuides] = useState(true)
  const [html, setHtml] = useState<string | null>(null)
  const [pvErr, setPvErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [pane, setPane] = useState<'list' | 'edit' | 'view'>('edit')
  const [newCard, setNewCard] = useState<{ title: string; slug: string } | null>(null)
  const [verName, setVerName] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)
  const frameRef = useRef<HTMLDivElement>(null)
  const [frameW, setFrameW] = useState(600)
  const dirty = data != null && JSON.stringify(data) !== saved
  const yamlDirty = mode === 'yaml' && yamlText !== yamlSaved
  const render = detail?.render
  const running = render?.status?.state === 'running'

  const loadCards = useCallback(async () => {
    const r = await api.get<CardRow[]>('/meishi/')
    setCards(r.data); return r.data
  }, [])
  const apply = useCallback((d: Detail) => {
    setDetail(d); setMtime(d.mtime)
    if (d.data) { setData(clone(d.data)); setSaved(JSON.stringify(d.data)) }
  }, [])
  const openCard = useCallback(async (s: string) => {
    setSlug(s); setDetail(null); setData(null); setHtml(null)
    try { localStorage.setItem('meishi.slug', s) } catch { /* 置けなくても続ける */ }
    const r = await api.get<Detail>(`/meishi/${s}`)
    apply(r.data)
    const y = await api.get<{ text: string; mtime: string }>(`/meishi/${s}/file`)
    setYamlText(y.data.text); setYamlSaved(y.data.text)
    if (r.data.yaml_error) setMode('yaml')
  }, [apply])
  useEffect(() => {
    void (async () => {
      try {
        const list = await loadCards()
        let want: string | null = null
        try { want = localStorage.getItem('meishi.slug') } catch { /* 同上 */ }
        const s = list.find(c => c.slug === want)?.slug ?? list[0]?.slug
        if (s) await openCard(s)
      } catch { /* 共通のトースト */ }
    })()
  }, [loadCards, openCard])

  // ---- 保存 ----
  async function save(force = false): Promise<boolean> {
    if (!slug) return true
    if (mode === 'yaml') {
      if (!yamlDirty) return true
      setBusy(true)
      try {
        const r = await api.put<{ mtime: string }>(`/meishi/${slug}/file`, { text: yamlText, base_mtime: force ? null : mtime }, silent)
        setYamlSaved(yamlText); setMtime(r.data.mtime)
        apply((await api.get<Detail>(`/meishi/${slug}`)).data)
        return true
      } catch (e) { return await onSaveError(e, force) } finally { setBusy(false) }
    }
    if (!dirty || !data) return true
    setBusy(true)
    try {
      const r = await api.put<{ mtime: string }>(`/meishi/${slug}/data`, { data, base_mtime: force ? null : mtime }, silent)
      setSaved(JSON.stringify(data)); setMtime(r.data.mtime)
      const y = await api.get<{ text: string }>(`/meishi/${slug}/file`)
      setYamlText(y.data.text); setYamlSaved(y.data.text)
      setDetail((await api.get<Detail>(`/meishi/${slug}`)).data)
      return true
    } catch (e) { return await onSaveError(e, force) } finally { setBusy(false) }
  }
  async function onSaveError(e: unknown, force: boolean): Promise<boolean> {
    const res = (e as AxiosError<{ detail?: unknown }>).response
    if (res?.status === 409 && !force) {
      if (window.confirm('card.yaml はほかの所で書き換えられています。\nこちらの内容で上書きしますか?(いまの中身は履歴に残ります)')) return await save(true)
      return false
    }
    pushToast(errText(e, '保存できませんでした'), 'error')
    return false
  }

  // ---- プレビュー(保存前の中身のまま組む)----
  const seq = useRef(0)
  useEffect(() => {
    if (!slug || (!data && mode === 'form')) return
    const t = window.setTimeout(async () => {
      const n = ++seq.current
      try {
        const body = { data: mode === 'form' ? data : null, sides: side === 'both' ? ['front', 'back'] : [side], bleed: 3, guides }
        const r = await api.post<{ html: string }>(`/meishi/${slug}/preview`, body, silent)
        if (n === seq.current) { setHtml(r.data.html); setPvErr(null) }
      } catch (e) { if (n === seq.current) setPvErr(errText(e, '名刺を組めませんでした')) }
    }, 400)
    return () => window.clearTimeout(t)
  }, [slug, data, side, guides, mode, mtime])

  useEffect(() => {
    const el = frameRef.current
    if (!el) return
    const ro = new ResizeObserver(() => setFrameW(el.clientWidth))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  // ---- 書き出し ----
  async function startRender() {
    if (!(await save())) return
    try { setDetail(d => d && { ...d, render: { ...d.render, status: { state: 'running', step: '始めています', error: '' } } }); await api.post(`/meishi/${slug}/render`, {}, silent) }
    catch (e) { pushToast(errText(e, '書き出しを始められませんでした'), 'error') }
  }
  useEffect(() => {
    if (!running || !slug) return
    const t = window.setInterval(async () => {
      try {
        const r = await api.get<RenderState>(`/meishi/${slug}/render`, silent)
        setDetail(d => d && { ...d, render: r.data })
        if (r.data.status?.state === 'running') return
        const bad = r.data.report?.checks.filter(c => !c.ok).length ?? 0
        pushToast(r.data.status?.state !== 'done' ? '書き出しに失敗しました' : bad ? `書き出しました(点検で × が ${bad} 個)` : '書き出しました(点検はすべて ○)',
          r.data.status?.state !== 'done' || bad ? 'error' : 'success')
        void loadCards().catch(() => {})
      } catch { /* 次の回で */ }
    }, 1500)
    return () => window.clearInterval(t)
  }, [running, slug, pushToast, loadCards])

  async function keepVersion() {
    try {
      const r = await api.post<Detail>(`/meishi/${slug}/versions`, { name: verName }, silent)
      setDetail(r.data); setVerName(''); pushToast('この版を残しました(versions/)', 'success')
    } catch (e) { pushToast(errText(e, '版を残せませんでした'), 'error') }
  }
  async function createCard() {
    if (!newCard || !(await save())) return
    if (!SLUG.test(newCard.slug)) { pushToast('フォルダ名は半角の英数字と - _ で 40 字まで(先頭は英数字)', 'error'); return }
    try {
      const r = await api.post<Detail>('/meishi/', { ...newCard, copy_from: slug }, silent)
      setNewCard(null); await loadCards(); await openCard(r.data.slug)
      pushToast('いまの名刺を写して、新しい名刺を作りました', 'success')
    } catch (e) { pushToast(errText(e, '作れませんでした'), 'error') }
  }
  async function upload(files: FileList | null) {
    if (!files?.length) return
    for (const f of Array.from(files)) {
      const fd = new FormData(); fd.append('file', f)
      try { await api.post(`/meishi/${slug}/images`, fd, { headers: { 'Content-Type': 'multipart/form-data' }, ...silent }) }
      catch (e) { pushToast(errText(e, `${f.name} を入れられませんでした`), 'error') }
    }
    try { setDetail((await api.get<Detail>(`/meishi/${slug}`)).data) } catch { /* 共通のトースト */ }
  }

  // ---- 欄 ----
  const upd = (fn: (d: CardData) => void) => setData(d => { if (!d) return d; const n = clone(d); fn(n); return n })
  const base = 'bg-zinc-900 border border-zinc-700 rounded px-2 py-1 text-xs min-w-0'
  const input = `w-full ${base}`
  const lab = 'text-[11px] text-zinc-500'
  const imgs = detail?.images ?? []
  const imgSelect = (value: string, on: (v: string) => void) => (
    <select value={value} onChange={e => on(e.target.value)} className={input}>
      {!imgs.some(i => i.path === value) && <option value={value}>{value}(無い)</option>}
      {imgs.map(i => <option key={i.path} value={i.path}>{i.path}</option>)}
    </select>
  )
  const row = (label: string, el: React.ReactNode) => (<label className="grid grid-cols-[6.5em_1fr] items-center gap-2"><span className={lab}>{label}</span>{el}</label>)

  // プレビューの拡大: fit = 欄の幅に合わせる・1 = 実寸(CSS の mm)
  const sheetPx = (97 + 12) * 96 / 25.4
  const scale = zoom === 'fit' ? Math.max(0.3, (frameW - 16) / sheetPx) : Number(zoom)
  const report = render?.report ?? null
  const bad = report?.checks.filter(c => !c.ok) ?? []
  const paneCls = (id: typeof pane, rest: string) => `${pane === id ? '' : 'max-lg:invisible'} max-lg:absolute max-lg:inset-0 flex flex-col ${rest}`

  return (
    <div className="flex-1 flex flex-col min-h-0 text-sm" onKeyDown={e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); void save() } }}>
      <div className="lg:hidden flex border-b border-zinc-800 flex-shrink-0">
        {([['list', '名刺'], ['edit', '中身'], ['view', 'プレビュー']] as [typeof pane, string][]).map(([id, l]) => (
          <button key={id} onClick={() => setPane(id)} className={`flex-1 py-1.5 text-xs ${pane === id ? 'text-purple-200 border-b-2 border-purple-500' : 'text-zinc-500'}`}>{l}</button>
        ))}
      </div>
      <div className="relative flex-1 flex min-h-0">
        {/* 左: 名刺 / 版 / 画像 */}
        <div className={paneCls('list', 'lg:w-60 lg:border-r border-zinc-800 overflow-y-auto p-3 space-y-4 flex-shrink-0')}>
          <div>
            <div className="text-zinc-300 font-bold mb-2">🪪 名刺</div>
            {cards && cards.length > 0 && (
              <select value={slug} onChange={e => void (async () => { if (await save()) await openCard(e.target.value) })()} className={input}>
                {cards.map(c => <option key={c.slug} value={c.slug}>{c.title}</option>)}
              </select>
            )}
            {detail && <div className="text-[10px] text-zinc-600 mt-1 font-mono break-all">{detail.folder}/</div>}
            {newCard ? (
              <div className="mt-2 space-y-1.5">
                <input autoFocus value={newCard.title} onChange={e => setNewCard({ ...newCard, title: e.target.value })} placeholder="名刺の名前(例: 2027 年の名刺)" className={input} />
                <input value={newCard.slug} onChange={e => setNewCard({ ...newCard, slug: e.target.value })} placeholder="フォルダ名(半角の英数字と - _)" className={`${input} font-mono`} />
                <div className="flex gap-2">
                  <button onClick={() => void createCard()} disabled={!newCard.slug} className="flex-1 py-1.5 rounded bg-purple-700 hover:bg-purple-600 disabled:opacity-40 text-xs font-bold">作る</button>
                  <button onClick={() => setNewCard(null)} className="px-3 py-1.5 rounded text-xs text-zinc-400 hover:bg-zinc-800">やめる</button>
                </div>
                <div className="text-[10px] text-zinc-600">いまの名刺の中身と絵を写して始めます(いまの名刺は変わりません)</div>
              </div>
            ) : (
              <button onClick={() => setNewCard({ title: '', slug: '' })} disabled={!slug} className="mt-1 text-xs text-zinc-500 hover:text-purple-300">＋ この名刺から新しく</button>
            )}
          </div>
          {detail && (
            <div>
              <div className="text-zinc-300 font-bold mb-1">残した版</div>
              {!detail.versions.length && <div className="text-[11px] text-zinc-500">まだありません(書き出したあと「版を残す」)</div>}
              {detail.versions.map(v => (
                <details key={v.name} className="text-xs mb-1">
                  <summary className="cursor-pointer text-zinc-300 font-mono">{v.name}</summary>
                  <div className="pl-3 mt-1 space-y-0.5">
                    {v.files.filter(f => f.endsWith('.pdf') || f.startsWith('look_') || f === 'card.yaml').map(f => (
                      f === 'card.yaml' ? <div key={f} className="text-zinc-500">card.yaml</div>
                        : <a key={f} href={`/api/meishi/${slug}/out/versions/${v.name}/${f}?download=1`} className="block text-purple-300 hover:underline">{f}</a>
                    ))}
                  </div>
                </details>
              ))}
            </div>
          )}
          {detail && (
            <div>
              <div className="flex items-center mb-2">
                <span className="text-zinc-300 font-bold">画像</span>
                <button onClick={() => fileRef.current?.click()} className="ml-auto text-xs text-zinc-500 hover:text-purple-300">＋ 入れる</button>
                <input ref={fileRef} type="file" multiple accept=".png,.jpg,.jpeg,.webp" hidden onChange={e => { void upload(e.target.files); e.target.value = '' }} />
              </div>
              <div className="grid grid-cols-3 gap-1.5">
                {imgs.filter(i => !i.path.includes('/shots/')).map(i => (
                  <div key={i.path} title={`${i.path} · ${mb(i.size)}`} className="rounded border border-zinc-800 overflow-hidden bg-zinc-900">
                    <img src={`/api/meishi/${slug}/img/${i.path.replace(/^img\//, '')}`} alt={i.name} loading="lazy" className="w-full aspect-video object-cover" />
                  </div>
                ))}
              </div>
              <div className="text-[10px] text-zinc-600 mt-1">新しい絵(VRM → I2I など)の生成はここではしません。できた絵を入れて、プレビューの絵で選びます</div>
            </div>
          )}
        </div>

        {/* 中: 欄 */}
        <div className={paneCls('edit', 'lg:w-[34%] lg:min-w-[330px] lg:border-r border-zinc-800 min-h-0 flex-shrink-0')}>
          <div className="flex items-center gap-2 px-3 py-1.5 border-b border-zinc-800 flex-shrink-0">
            <Seg value={mode} onChange={async v => { if (v !== mode && (await save())) setMode(v) }} options={[['form', '欄で直す'], ['yaml', '上級: card.yaml']]} />
            {(dirty || yamlDirty) && <span className="text-[10px] text-amber-400">● 未保存</span>}
            <button onClick={() => void save()} disabled={busy || !(dirty || yamlDirty)} title="Ctrl+S" className="ml-auto px-3 py-1 rounded bg-purple-700 hover:bg-purple-600 disabled:opacity-40 text-xs font-bold">保存</button>
          </div>
          {mode === 'yaml' ? (
            <>
              {detail?.yaml_error && <div className="px-3 py-1 text-xs text-red-300 bg-red-950/50">{detail.yaml_error}</div>}
              <textarea value={yamlText} onChange={e => setYamlText(e.target.value)} spellCheck={false}
                className="flex-1 min-h-0 w-full resize-none bg-zinc-950 p-3 font-mono text-[12px] leading-5 text-zinc-200 outline-none" />
              <div className="px-3 py-1 border-t border-zinc-800 text-[10px] text-zinc-600">保存するとプレビューに出ます · 前の版は .history に残ります</div>
            </>
          ) : data && (
            <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-4 text-xs">
              <section className="space-y-1.5">
                <div className="text-zinc-300 font-bold">表</div>
                {row('名前', <input value={data.front.name} onChange={e => upd(d => { d.front.name = e.target.value })} className={input} />)}
                {row('肩書', <input value={data.front.role} onChange={e => upd(d => { d.front.role = e.target.value })} className={input} />)}
                {data.front.contacts.map((c, i) => row(`連絡先 ${i + 1}`, (
                  <div className="flex gap-1">
                    <input value={c[0]} onChange={e => upd(d => { d.front.contacts[i][0] = e.target.value })} className={`${base} w-16 flex-shrink-0 font-mono`} />
                    <input value={c[1]} onChange={e => upd(d => { d.front.contacts[i][1] = e.target.value })} className={`${base} flex-1`} />
                  </div>
                )))}
                {row('QR の行き先', <input value={data.front.qr.url} onChange={e => upd(d => { d.front.qr.url = e.target.value })} className={`${input} font-mono`} />)}
                {row('QR の下の字', <input value={data.front.qr.caption ?? ''} onChange={e => upd(d => { d.front.qr.caption = e.target.value })} className={`${input} font-mono`} />)}
                {row('左の絵', imgSelect(data.front.preview.left.img, v => upd(d => { d.front.preview.left.img = v })))}
                {row('左の札', <input value={data.front.preview.left.label} onChange={e => upd(d => { d.front.preview.left.label = e.target.value })} className={input} />)}
                {row('右の絵', imgSelect(data.front.preview.right.img, v => upd(d => { d.front.preview.right.img = v })))}
                {row('右の札', <input value={data.front.preview.right.label} onChange={e => upd(d => { d.front.preview.right.label = e.target.value })} className={input} />)}
                {row('絵の下の字', <input value={data.front.preview.caption ?? ''} onChange={e => upd(d => { d.front.preview.caption = e.target.value })} className={`${input} font-mono`} />)}
                {row('右下の札', <input value={data.front.preview.badge ?? ''} onChange={e => upd(d => { d.front.preview.badge = e.target.value })} className={input} />)}
                {row('時刻', <input value={data.front.timecode ?? ''} onChange={e => upd(d => { d.front.timecode = e.target.value })} className={`${input} font-mono`} />)}
              </section>
              <section className="space-y-1.5">
                <div className="text-zinc-300 font-bold">裏</div>
                {row('題', <input value={data.back.title} onChange={e => upd(d => { d.back.title = e.target.value })} className={input} />)}
                {row('英題', <input value={data.back.title_en} onChange={e => upd(d => { d.back.title_en = e.target.value })} className={input} />)}
                {row('サークル', <input value={data.back.circle} onChange={e => upd(d => { d.back.circle = e.target.value })} className={input} />)}
                {row('名前・ID', <input value={data.back.handle} onChange={e => upd(d => { d.back.handle = e.target.value })} className={input} />)}
                {row('一行の説明', <input value={data.back.lead} onChange={e => upd(d => { d.back.lead = e.target.value })} className={input} />)}
                {row('年', (
                  <div className="flex items-center gap-1">
                    <input type="number" value={data.back.years[0]} onChange={e => upd(d => { d.back.years[0] = Number(e.target.value) })} className={`${base} w-20`} />
                    <span className="text-zinc-500">〜</span>
                    <input type="number" value={data.back.years[1]} onChange={e => upd(d => { d.back.years[1] = Number(e.target.value) })} className={`${base} w-20`} />
                    <span className="text-zinc-500 text-[10px]">{data.back.years[1] - data.back.years[0] + 1} 本</span>
                  </div>
                ))}
                {row('期間の字', <input value={data.back.period_label ?? ''} onChange={e => upd(d => { d.back.period_label = e.target.value })} className={input} />)}
                {row('再生位置の札', <input value={data.back.playhead_label ?? ''} onChange={e => upd(d => { d.back.playhead_label = e.target.value })} className={input} />)}
              </section>
              <section className="space-y-1.5">
                <div className="text-zinc-300 font-bold">裏の機能のトラック</div>
                {data.back.tracks.map((t, i) => (
                  <div key={i} className="rounded border border-zinc-800 p-1.5 space-y-1">
                    <input value={t.track} onChange={e => upd(d => { d.back.tracks[i].track = e.target.value })} className={`${base} w-28 font-bold`} />
                    {t.clips.map((c, k) => (
                      <div key={k} className="flex gap-1">
                        <input value={c[0]} onChange={e => upd(d => { d.back.tracks[i].clips[k][0] = e.target.value })} className={`${base} w-24 flex-shrink-0`} title="部屋の札" />
                        <input value={c[1]} onChange={e => upd(d => { d.back.tracks[i].clips[k][1] = e.target.value })} className={`${base} flex-1`} title="説明" />
                      </div>
                    ))}
                  </div>
                ))}
                <div className="text-[10px] text-zinc-600 leading-relaxed">構成・カット・Shots の行と細かい位置は「上級: card.yaml」で直します</div>
              </section>
            </div>
          )}
        </div>

        {/* 右: プレビュー / 書き出し */}
        <div className={paneCls('view', 'flex-1 min-w-0 min-h-0')}>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-1.5 border-b border-zinc-800 flex-shrink-0 text-xs">
            <Seg value={side} onChange={setSide} options={[['both', '表と裏'], ['front', '表'], ['back', '裏']]} />
            <Seg value={zoom} onChange={setZoom} options={[['fit', '幅に合わせる'], ['1', '実寸'], ['2', '200%'], ['4', '400%']]} />
            <label className="flex items-center gap-1 text-zinc-400" title="赤 = 仕上がり(断ち切り)の線 / 青の点線 = 字を入れてよい範囲(安全域 3.6mm)">
              <input type="checkbox" checked={guides} onChange={e => setGuides(e.target.checked)} className="accent-purple-500" />仕上がり線
            </label>
            {(dirty || yamlDirty) && <span className="text-amber-400/80 ml-auto">保存前の中身</span>}
          </div>
          {pvErr && <div className="px-3 py-1 text-xs text-red-300 bg-red-950/50 break-all">{pvErr}</div>}
          <div ref={frameRef} className="flex-1 min-h-0 overflow-auto bg-[#5b5e63]">
            {html && (
              <iframe title="名刺のプレビュー" srcDoc={html}
                style={{ width: sheetPx, height: side === 'both' ? (61 * 2 + 20) * 96 / 25.4 : (61 + 12) * 96 / 25.4, transform: `scale(${scale})`, transformOrigin: '0 0', border: 0 }}
                className="block" />
            )}
          </div>
          <div className="border-t border-zinc-800 max-h-[42%] overflow-y-auto flex-shrink-0 text-xs p-2 space-y-2">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-1">
              <button onClick={() => void startRender()} disabled={running || busy || !slug} className="px-3 py-1.5 rounded bg-purple-700 hover:bg-purple-600 disabled:opacity-40 font-bold">
                {running ? '書き出しています…' : 'PDF を書き出す'}
              </button>
              {running && <span className="text-zinc-400 animate-pulse">{render?.status?.step || '始めています'}</span>}
              {!running && report && <span className="text-zinc-500">前回 {new Date(report.rendered * 1000).toLocaleString('ja-JP', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })}</span>}
              {!running && render?.stale && <span className="text-amber-400">中身が前回の書き出しより新しい</span>}
            </div>
            {!running && render?.status?.state === 'failed' && <pre className="mx-1 p-2 rounded bg-red-950/60 border border-red-900 text-red-200 whitespace-pre-wrap break-all max-h-40 overflow-y-auto">{render.status.error}</pre>}
            {!running && report && (
              <div className="px-1 space-y-1.5">
                <details open={bad.length > 0}>
                  <summary className={`cursor-pointer ${bad.length ? 'text-red-300' : 'text-emerald-400'}`}>入稿データの点検 {report.checks.length - bad.length} / {report.checks.length} ○</summary>
                  <div className="mt-1 space-y-0.5">
                    {report.checks.map(c => (
                      <div key={c.name} className="flex gap-2"><span className={c.ok ? 'text-emerald-400' : 'text-red-400'}>{c.ok ? '○' : '×'}</span>
                        <span className="text-zinc-300 flex-shrink-0">{c.name}</span><span className="text-zinc-500 break-all">{c.detail}</span></div>
                    ))}
                  </div>
                </details>
                <div className="flex flex-wrap gap-x-3 gap-y-1 text-zinc-400">
                  <span>ダウンロード:</span>
                  {OUT_FILES.filter(([f]) => report.files?.[f]).map(([f, l]) => (
                    <a key={f} href={`/api/meishi/${slug}/out/${f}?download=1`} className="text-purple-300 hover:text-purple-200 underline">{l}({mb(report.files[f])})</a>
                  ))}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <input value={verName} onChange={e => setVerName(e.target.value)} placeholder="版の名前(例: C109 入稿)" className={`${base} w-56`} />
                  <button onClick={() => void keepVersion()} disabled={render?.stale} className="px-3 py-1 rounded border border-zinc-700 hover:bg-zinc-800 disabled:opacity-40"
                    title="いまの card.yaml と書き出した PDF を versions/ に写して凍らせる">版を残す</button>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
