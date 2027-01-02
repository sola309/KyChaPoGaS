import { useCallback, useEffect, useRef, useState } from 'react'
import type { AxiosError, AxiosRequestConfig } from 'axios'
import { api } from '../../api/client'
import { useUIStore } from '../../store/uiStore'
import { SitePreview } from './SitePreview'

/**
 * 🌐 HP — sola309.com を書いて公開する場所(動画ではないので、タイムラインには置かない)。
 *  左: ページの一覧(ホームの設定・ブログ・ページ)/ 画像
 *  中: 原稿(記事は上の欄で題・日付・住所などを直し、下に本文の Markdown。記法は tools/site-kit/README.md)
 *  右: プレビュー(書き出しと同じ HTML)/ 下の帯: 点検・書き出す・公開する
 *  中身は backend/data/sites/<名前>/ のファイル。保存のたびに前の版が .history に残る。
 *  「公開する」は、変わる物の一覧を見せてから、もう一度押したときだけ GitHub Pages へ送る。下書き(draft)の記事は公開されない。
 */

interface PostRow { file: string; title: string; date: string; path: string; tags: string[]; draft: boolean; thumb: string | null; chars: number }
interface PageRow { file: string; title: string; path: string }
interface ImageItem { name: string; path: string; size: number; w: number | null; h: number | null }
interface Detail {
  slug: string; title: string; url: string; folder: string; yaml_error: string | null
  posts: PostRow[]; pages: PageRow[]; images: ImageItem[]; mtime: number; built: number | null
  last_publish: PublishResult | null
}
interface SiteRow { slug: string; title: string; mtime: number }
interface FileBody { path: string; text: string; mtime: string }
interface Change { st: string; path: string }
interface PublishResult {
  ok: boolean; pushed: boolean; files?: number; mb?: number; problems?: string[]; changes?: Change[]
  fingerprint?: string; cname?: string | null; head?: string; commit?: string; error?: string; at?: number
}
interface CheckResult { problems: { page: string; what: string; detail: string }[]; pages: number; drafts: string[] }
interface HistoryRow { commit: string; at: string; message: string }
type Pane = 'list' | 'edit' | 'view'

const silent = { __silent: true } as unknown as AxiosRequestConfig
const POLL_MS = 4000
const POST_SLUG = /^[a-z0-9][a-z0-9-]{0,59}$/
const ST_LABEL: Record<string, [string, string]> = { A: ['足す', 'text-emerald-400'], M: ['変わる', 'text-amber-300'], D: ['消える', 'text-red-400'] }

const ls = {
  get(k: string) { try { return localStorage.getItem(k) } catch { return null } },
  set(k: string, v: string) { try { localStorage.setItem(k, v) } catch { /* 置けなくても続ける */ } },
  del(k: string) { try { localStorage.removeItem(k) } catch { /* 同上 */ } },
}
const draftKey = (slug: string, path: string) => `site.draft.${slug}.${path}`
function readDraft(slug: string, path: string): { text: string; base_mtime: string | null } | null {
  try {
    const d = JSON.parse(ls.get(draftKey(slug, path)) ?? 'null')
    return d && typeof d.text === 'string' ? d : null
  } catch { return null }
}
const mb = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}MB` : `${Math.max(1, Math.round(n / 1e3))}KB`)
const errText = (e: unknown, fallback: string) => {
  const d = (e as AxiosError<{ detail?: unknown }>).response?.data?.detail
  return typeof d === 'string' ? d : fallback
}

// ---- 記事の頭(front matter)。site-kit が書く「キー: 値」の 1 行ずつの形だけを扱い、知らない行はそのまま残す ----
interface Front { lines: string[]; body: string; ok: boolean }
function splitFront(text: string): Front {
  const m = text.match(/^---\n([\s\S]*?)\n---\n?/)
  if (!m) return { lines: [], body: text, ok: false }
  return { lines: m[1].split('\n'), body: text.slice(m[0].length), ok: true }
}
function joinFront(f: Front): string {
  return `---\n${f.lines.join('\n')}\n---\n${f.body.startsWith('\n') ? '' : '\n'}${f.body}`
}
function getKey(f: Front, key: string): string {
  const line = f.lines.find(l => l.startsWith(`${key}:`))
  if (!line) return ''
  const v = line.slice(key.length + 1).trim()
  if (v.startsWith('"')) { try { return JSON.parse(v) } catch { return v.slice(1, -1) } }
  return v
}
function setKey(f: Front, key: string, value: string | null, raw = false): Front {
  const line = value == null ? null : `${key}: ${raw ? value : JSON.stringify(value)}`
  const i = f.lines.findIndex(l => l.startsWith(`${key}:`))
  const lines = [...f.lines]
  if (i >= 0) { if (line == null) lines.splice(i, 1); else lines[i] = line }
  else if (line != null) lines.push(line)
  return { ...f, lines }
}
function getTags(f: Front): string[] {
  const v = getKey(f, 'tags').trim()
  if (!v.startsWith('[')) return []
  return v.slice(1, -1).split(',').map(s => s.trim().replace(/^["']|["']$/g, '')).filter(Boolean)
}

// ---- 原稿の欄の操作(📖 同人誌 と同じ) ----
function put(ta: HTMLTextAreaElement, s: string, select?: [number, number]) {
  const at = ta.selectionStart
  ta.focus()
  if (!document.execCommand('insertText', false, s)) {
    ta.setRangeText(s, at, ta.selectionEnd, 'end')
    ta.dispatchEvent(new Event('input', { bubbles: true }))
  }
  if (select) ta.setSelectionRange(at + select[0], at + select[1])
}
function wrap(ta: HTMLTextAreaElement, before: string, after: string, dummy: string) {
  const cur = ta.value.slice(ta.selectionStart, ta.selectionEnd) || dummy
  put(ta, before + cur + after, [before.length, before.length + cur.length])
}
function block(ta: HTMLTextAreaElement, s: string, word?: string) {
  ta.setSelectionRange(ta.selectionEnd, ta.selectionEnd)
  const before = ta.value.slice(0, ta.selectionEnd), after = ta.value.slice(ta.selectionEnd)
  const pre = !before || before.endsWith('\n\n') ? '' : before.endsWith('\n') ? '\n' : '\n\n'
  const post = after.startsWith('\n\n') ? '' : !after || after.startsWith('\n') ? '\n' : '\n\n'
  const at = word ? s.indexOf(word) : -1
  const from = pre.length + (at < 0 ? s.length : at)
  put(ta, pre + s + post, [from, from + (at < 0 || !word ? 0 : word.length)])
}
const TOOLS: { label: string; title: string; run: (ta: HTMLTextAreaElement) => void }[] = [
  { label: '見出し', title: '見出し ## ', run: ta => block(ta, '## 見出し', '見出し') },
  { label: '小見出し', title: '小見出し ### ', run: ta => block(ta, '### 小見出し', '小見出し') },
  { label: '太字', title: '**太字**', run: ta => wrap(ta, '**', '**', '太字') },
  { label: 'リンク', title: '[字](https://…)', run: ta => { const cur = ta.value.slice(ta.selectionStart, ta.selectionEnd) || 'リンクの字'; put(ta, `[${cur}](https://)`, [cur.length + 3, cur.length + 11]) } },
  { label: '箇条書き', title: '- ', run: ta => block(ta, '- 項目\n- 項目', '項目') },
  { label: '画像', title: '![説明](img/ファイル)。左の「画像」から選んでも入る', run: ta => block(ta, '![絵の説明](img/ファイル名.jpg)', '絵の説明') },
  { label: 'ニコニコ', title: '::: video sm番号(ニコニコの埋め込み)', run: ta => block(ta, '::: video sm00000000', 'sm00000000') },
  { label: 'YouTube', title: '::: video youtube:ID(YouTube の埋め込み)', run: ta => block(ta, '::: video youtube:XXXXXXXXXXX', 'XXXXXXXXXXX') },
  { label: '杏子のメモ', title: '::: kyoko 題 … :::(杏子のメモの囲み)', run: ta => block(ta, '::: kyoko 杏子のメモ\nここに書く\n:::', 'ここに書く') },
]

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

export function SiteStudio() {
  const pushToast = useUIStore(s => s.pushToast)
  const [sites, setSites] = useState<SiteRow[] | null>(null)
  const [slug, setSlug] = useState('')
  const [detail, setDetail] = useState<Detail | null>(null)
  // 開いている原稿(site.yaml・posts/…・pages/…)
  const [path, setPath] = useState('')
  const [text, setText] = useState('')
  const [saved, setSaved] = useState('')
  const [baseMtime, setBaseMtime] = useState<string | null>(null)
  // プレビュー
  const [viewPath, setViewPath] = useState('/')
  const [html, setHtml] = useState<string | null>(null)
  const [paths, setPaths] = useState<string[]>([])
  const [width, setWidth] = useState<'pc' | 'sp'>(() => (window.innerWidth < 1024 ? 'sp' : 'pc'))
  const [building, setBuilding] = useState(false)
  const [previewError, setPreviewError] = useState<string | null>(null)
  // 点検・書き出し・公開
  const [check, setCheck] = useState<CheckResult | null>(null)
  const [plan, setPlan] = useState<PublishResult | null>(null)
  const [message, setMessage] = useState('')
  const [phase, setPhase] = useState<'' | 'render' | 'plan' | 'push'>('')
  const [result, setResult] = useState<PublishResult | null>(null)
  const [live, setLive] = useState<{ state: 'wait' | 'ok' | 'late'; url: string } | null>(null)
  const [history, setHistory] = useState<HistoryRow[] | null>(null)
  // そのほか
  const [pane, setPane] = useState<Pane>('edit')
  const [busy, setBusy] = useState(false)
  const [newPost, setNewPost] = useState<{ title: string; slug: string; date: string } | null>(null)

  const taRef = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const seen = useRef<Record<string, number>>({})
  const dirty = text !== saved
  const isPost = path.startsWith('posts/')
  const isMd = path.endsWith('.md')
  const fm = isPost ? splitFront(text) : null
  const now = useRef({ path, dirty, baseMtime, busy, text, viewPath })
  useEffect(() => { now.current = { path, dirty, baseMtime, busy, text, viewPath } })

  // ---- 読み込み ----
  const loadSites = useCallback(async () => {
    const r = await api.get<SiteRow[]>('/sites/')
    for (const s of r.data) seen.current[s.slug] = s.mtime
    setSites(r.data)
    return r.data
  }, [])
  const loadDetail = useCallback(async (s: string) => {
    const r = await api.get<Detail>(`/sites/${s}`)
    setDetail(r.data)
    return r.data
  }, [])

  /** 原稿を開いた時に、プレビューをその原稿のページへ動かす */
  const pageOf = useCallback((d: Detail | null, p: string) => {
    if (p.startsWith('posts/')) return d?.posts.find(x => x.file === p)?.path || '/ブログ'
    if (p.startsWith('pages/')) return d?.pages.find(x => x.file === p)?.path || '/'
    return '/'
  }, [])

  const openFile = useCallback(async (s: string, p: string, d: Detail | null) => {
    const r = await api.get<FileBody>(`/sites/${s}/file`, { params: { path: p } })
    const draft = readDraft(s, p)
    const restore = draft != null && draft.text !== r.data.text
    if (draft && !restore) ls.del(draftKey(s, p))
    setPath(p); setSaved(r.data.text); setText(restore ? draft.text : r.data.text)
    setBaseMtime(restore ? draft.base_mtime : r.data.mtime)
    setViewPath(pageOf(d, p))
    ls.set(`site.path.${s}`, p)
    if (restore) pushToast(`${p}: 保存していなかった下書きを戻しました`, 'info')
  }, [pushToast, pageOf])

  const openSite = useCallback(async (s: string) => {
    setSlug(s); setDetail(null); setPath(''); setText(''); setSaved(''); setPlan(null); setResult(null); setCheck(null)
    ls.set('site.slug', s)
    const d = await loadDetail(s)
    const names = ['site.yaml', ...d.posts.map(x => x.file), ...d.pages.map(x => x.file)]
    const want = ls.get(`site.path.${s}`)
    await openFile(s, want && names.includes(want) ? want : d.posts[0]?.file ?? 'site.yaml', d)
  }, [loadDetail, openFile])

  useEffect(() => {
    void (async () => {
      try {
        const list = await loadSites()
        const want = ls.get('site.slug')
        const s = list.find(x => x.slug === want)?.slug ?? list[0]?.slug
        if (s) await openSite(s)
      } catch { /* 知らせは api の共通のトーストが出す */ }
    })()
  }, [loadSites, openSite])

  // ---- 保存 ----
  async function save(force = false): Promise<boolean> {
    if (!slug || !path || !dirty) return true
    const sent = text
    setBusy(true)
    try {
      const r = await api.put<FileBody>(`/sites/${slug}/file`, { path, text: sent, base_mtime: force ? null : baseMtime }, silent)
      setSaved(sent); setBaseMtime(r.data.mtime)
      const d = await loadDetail(slug)
      await loadSites()
      if (isPost) setViewPath(pageOf(d, path))   // 住所を変えたら、プレビューも新しい住所へ
      return true
    } catch (e) {
      const res = (e as AxiosError<{ detail?: unknown }>).response
      if (res?.status === 409 && !force && typeof res.data?.detail === 'string' && res.data.detail.includes('ほかの所')) {
        if (window.confirm(`${path} はほかの所で書き換えられています。\nこちらの内容で上書きしますか?(いまのファイルの中身は履歴に残ります)`)) return await save(true)
        return false
      }
      pushToast(errText(e, '保存できませんでした'), 'error')
      return false
    } finally { setBusy(false) }
  }

  // 保存していない原稿は、この端末の下書きにも持つ
  const writeDraft = useRef<() => void>(() => {})
  useEffect(() => {
    if (!slug || !path) return
    const key = draftKey(slug, path)
    if (!dirty) { writeDraft.current = () => {}; ls.del(key); return }
    const write = () => ls.set(key, JSON.stringify({ text, base_mtime: baseMtime }))
    writeDraft.current = write
    const t = window.setTimeout(write, 500)
    return () => window.clearTimeout(t)
  }, [slug, path, text, dirty, baseMtime])
  useEffect(() => {
    const flush = () => writeDraft.current()
    window.addEventListener('pagehide', flush)
    return () => { window.removeEventListener('pagehide', flush); flush() }
  }, [])

  // ---- プレビュー: 打つ手が止まったら、保存前の原稿のまま組み直す(backend で組む・軽い) ----
  const previewSeq = useRef(0)
  useEffect(() => {
    if (!slug || !path) return
    const t = window.setTimeout(async () => {
      const seq = ++previewSeq.current
      setBuilding(true)
      try {
        const r = await api.post<{ html: string; paths: string[] }>(`/sites/${slug}/preview`,
          { path: viewPath, drafts: dirty ? { [path]: text } : {} }, silent)
        if (seq !== previewSeq.current) return
        setHtml(r.data.html); setPaths(r.data.paths); setPreviewError(null)
      } catch (e) {
        if (seq === previewSeq.current) setPreviewError(errText(e, 'ページを組めませんでした'))
      } finally { if (seq === previewSeq.current) setBuilding(false) }
    }, dirty ? 600 : 50)
    return () => window.clearTimeout(t)
  }, [slug, path, text, dirty, viewPath, detail?.mtime])

  // ほかの所(エディタ・AI)での書き換えを追いかける
  useEffect(() => {
    if (!slug) return
    const t = window.setInterval(async () => {
      if (document.visibilityState !== 'visible' || now.current.busy) return
      try {
        const r = await api.get<SiteRow[]>('/sites/', silent)
        const m = r.data.find(x => x.slug === slug)?.mtime
        if (m == null || m === seen.current[slug]) return
        seen.current[slug] = m
        setSites(r.data)
        await loadDetail(slug)
        const { path: p, dirty: d } = now.current
        if (p && !d) {
          const f = await api.get<FileBody>(`/sites/${slug}/file`, { params: { path: p }, ...silent })
          if (now.current.path === p && !now.current.dirty && f.data.mtime !== now.current.baseMtime) {
            setText(f.data.text); setSaved(f.data.text); setBaseMtime(f.data.mtime)
          }
        }
      } catch { /* 次の回でまた見る */ }
    }, POLL_MS)
    return () => window.clearInterval(t)
  }, [slug, loadDetail])

  // ---- 開く・足す ----
  async function show(p: string) {
    if (p !== path) {
      if (!(await save())) return
      try { await openFile(slug, p, detail) } catch { return }
    }
    setPane(v => (v === 'list' ? 'edit' : v))
  }
  async function createPost() {
    if (!newPost || !(await save())) return
    if (!POST_SLUG.test(newPost.slug)) { pushToast('住所の終わりは半角の英小文字・数字・- で(例 making-call-my-name)', 'error'); return }
    setBusy(true)
    try {
      const r = await api.post<Detail & { file: string }>(`/sites/${slug}/posts`, newPost, silent)
      setNewPost(null)
      setDetail(r.data)
      await openFile(slug, r.data.file, r.data)
      setPane(v => (v === 'list' ? 'edit' : v))
      pushToast('記事を作りました(下書き。公開には出ません)', 'success')
    } catch (e) { pushToast(errText(e, '記事を作れませんでした'), 'error') } finally { setBusy(false) }
  }
  async function upload(files: FileList | null) {
    if (!files?.length) return
    setBusy(true)
    for (const f of Array.from(files)) {
      const fd = new FormData(); fd.append('file', f)
      try { await api.post(`/sites/${slug}/images`, fd, { headers: { 'Content-Type': 'multipart/form-data' }, ...silent }) }
      catch (e) { pushToast(errText(e, `${f.name} を入れられませんでした`), 'error') }
    }
    try { await loadDetail(slug) } catch { /* 共通のトースト */ }
    setBusy(false)
  }
  function insertImage(im: ImageItem) {
    if (!isMd || !taRef.current) { pushToast('記事かページの原稿を開いてから、入れる所にカーソルを置いてください', 'info'); return }
    block(taRef.current, `![絵の説明](${im.path})`, '絵の説明')
    setPane(v => (v === 'list' ? 'edit' : v))
  }
  function setFront(next: Front) { setText(joinFront(next)) }

  // ---- 点検・書き出し・公開 ----
  async function runCheck() {
    if (!(await save())) return
    try { setCheck((await api.get<CheckResult>(`/sites/${slug}/check`)).data) } catch { /* 共通のトースト */ }
  }
  async function runRender() {
    if (!(await save())) return
    setPhase('render')
    try {
      const r = await api.post<Detail>(`/sites/${slug}/render`, {}, silent)
      setDetail(r.data); pushToast('書き出しました(out/。まだ公開していません)', 'success')
    } catch (e) { pushToast(errText(e, '書き出せませんでした'), 'error') } finally { setPhase('') }
  }
  async function openPlan() {
    if (!(await save())) return
    setPhase('plan'); setResult(null); setLive(null)
    try {
      const p = await api.post<PublishResult>(`/sites/${slug}/publish/plan`, {}, silent)
      setPlan(p.data)
      try { setCheck((await api.get<CheckResult>(`/sites/${slug}/check`, silent)).data) }
      catch (e) { pushToast(errText(e, '点検ができませんでした'), 'error') }
      const post = detail?.posts.find(x => x.file === path)
      setMessage(post ? `HP を更新: ${post.title}` : 'HP を更新')
    } catch (e) { pushToast(errText(e, '変わる物の一覧を出せませんでした'), 'error') } finally { setPhase('') }
  }
  async function push() {
    if (!plan?.fingerprint) return
    setPhase('push')
    try {
      const r = await api.post<PublishResult>(`/sites/${slug}/publish`, { fingerprint: plan.fingerprint, message }, silent)
      setResult(r.data); setPlan(null)
      if (r.data.pushed && r.data.ok) { pushToast('公開しました。1 分ほどで HP に出ます', 'success'); watchLive() }
      else pushToast(r.data.error || '公開できませんでした', 'error')
      void loadHistory()
    } catch (e) { pushToast(errText(e, '公開できませんでした'), 'error') } finally { setPhase('') }
  }
  /** GitHub Pages の入れ替わりを待って、開いているページが新しい中身で出たかを見る */
  function watchLive() {
    const target = now.current.viewPath
    let n = 0
    setLive({ state: 'wait', url: '' })
    const tick = async () => {
      n++
      try {
        const r = await api.get<{ url: string; status: number | null; same: boolean }>(`/sites/${slug}/publish/verify`, { params: { path: target }, ...silent })
        if (r.data.same) { setLive({ state: 'ok', url: r.data.url }); return }
        if (n >= 18) { setLive({ state: 'late', url: r.data.url }); return }
      } catch { if (n >= 18) { setLive({ state: 'late', url: '' }); return } }
      window.setTimeout(tick, 10000)
    }
    window.setTimeout(tick, 15000)
  }
  const loadHistory = useCallback(async () => {
    if (!slug) return
    try { setHistory((await api.get<HistoryRow[]>(`/sites/${slug}/history`, silent)).data) } catch { /* 出せなくても続ける */ }
  }, [slug])
  useEffect(() => { void loadHistory() }, [loadHistory])

  // ---- 描く ----
  const paneCls = (id: Pane, rest: string) => `${pane === id ? '' : 'max-lg:invisible'} max-lg:absolute max-lg:inset-0 flex flex-col ${rest}`
  const input = 'w-full bg-zinc-900 border border-zinc-700 rounded px-2 py-1.5'
  const small = 'bg-zinc-900 border border-zinc-700 rounded px-2 py-1 text-xs'
  const openRow = (p: string) => (p === path ? 'bg-purple-900/60 text-purple-200' : 'hover:bg-zinc-800 text-zinc-300')
  const drafts = detail?.posts.filter(x => x.draft) ?? []
  const pushing = phase === 'push'

  return (
    <div className="flex-1 flex flex-col min-h-0 text-sm"
      onKeyDown={e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); void save() } }}>
      {/* スマホ幅: 3 つの面を切り替える */}
      <div className="lg:hidden flex border-b border-zinc-800 flex-shrink-0">
        {([['list', 'ページ'], ['edit', '原稿'], ['view', 'プレビュー']] as [Pane, string][]).map(([id, label]) => (
          <button key={id} onClick={() => setPane(id)}
            className={`flex-1 py-1.5 text-xs ${pane === id ? 'text-purple-200 border-b-2 border-purple-500' : 'text-zinc-500'}`}>{label}</button>
        ))}
      </div>

      <div className="relative flex-1 flex min-h-0">
        {/* 左: ページの一覧 / 画像 */}
        <div className={paneCls('list', 'lg:w-64 lg:border-r border-zinc-800 overflow-y-auto p-3 space-y-4 flex-shrink-0')}>
          <div>
            <div className="text-zinc-300 font-bold mb-1">🌐 HP</div>
            {sites && !sites.length && <div className="text-xs text-zinc-500">サイトがありません(backend/data/sites/)</div>}
            {sites && sites.length > 1 && (
              <select value={slug} onChange={e => void (async () => { if (await save()) await openSite(e.target.value) })()} className={input}>
                {sites.map(s => <option key={s.slug} value={s.slug}>{s.title}</option>)}
              </select>
            )}
            {detail && (
              <>
                <a href={detail.url} target="_blank" rel="noopener" className="block text-xs text-purple-300 hover:text-purple-200 underline break-all">{detail.url.replace(/^https?:\/\//, '')} ↗</a>
                <div className="text-[10px] text-zinc-600 mt-0.5 font-mono break-all">{detail.folder}/</div>
              </>
            )}
          </div>

          {detail && (
            <div>
              <div className="text-zinc-300 font-bold mb-1">ホーム</div>
              <button onClick={() => void show('site.yaml')} className={`w-full text-left px-2 py-1.5 rounded text-xs ${openRow('site.yaml')}`}>
                ⚙ サイトの設定(site.yaml)
                <div className="text-[10px] text-zinc-600">名乗り・リンク・毎年 11/11・KyChaPoGaS・同人誌</div>
              </button>
              {detail.yaml_error && <div className="text-xs text-red-400 mt-1 break-all">{detail.yaml_error}</div>}
            </div>
          )}

          {detail && (
            <div>
              <div className="flex items-center mb-1">
                <span className="text-zinc-300 font-bold">ブログ</span>
                <span className="ml-2 text-[10px] text-zinc-600">{detail.posts.length} 本{drafts.length ? ` · 下書き ${drafts.length}` : ''}</span>
              </div>
              {newPost ? (
                <div className="mb-2 space-y-1.5">
                  <input autoFocus value={newPost.title} onChange={e => setNewPost({ ...newPost, title: e.target.value })} placeholder="記事の題" className={`${input} text-xs`} />
                  <div className="flex items-center gap-1 text-[11px] text-zinc-500">
                    <span className="flex-shrink-0">/ブログ/</span>
                    <input value={newPost.slug} onChange={e => setNewPost({ ...newPost, slug: e.target.value.toLowerCase() })} placeholder="making-call-my-name"
                      onKeyDown={e => { if (e.key === 'Enter') void createPost() }} className={`${small} flex-1 min-w-0 font-mono`} />
                  </div>
                  <input value={newPost.date} onChange={e => setNewPost({ ...newPost, date: e.target.value })} placeholder="日付 2026/12/31(空 = 今日)" className={`${small} w-full font-mono`} />
                  <div className="flex gap-2">
                    <button onClick={() => void createPost()} disabled={busy || !newPost.slug} className="flex-1 py-1.5 rounded bg-purple-700 hover:bg-purple-600 disabled:opacity-40 text-xs font-bold">作る(下書き)</button>
                    <button onClick={() => setNewPost(null)} className="px-3 py-1.5 rounded text-xs text-zinc-400 hover:bg-zinc-800">やめる</button>
                  </div>
                </div>
              ) : (
                <button onClick={() => setNewPost({ title: '', slug: '', date: '' })} className="mb-1 text-xs text-zinc-500 hover:text-purple-300">＋ 新しい記事</button>
              )}
              {detail.posts.map(x => (
                <button key={x.file} onClick={() => void show(x.file)} className={`w-full text-left px-2 py-1.5 rounded mb-0.5 text-xs ${openRow(x.file)}`}>
                  <div className="flex items-baseline gap-1.5">
                    <span className="text-[10px] font-mono opacity-60 flex-shrink-0">{x.date}</span>
                    {x.draft && <span className="text-[10px] px-1 rounded bg-amber-900/70 text-amber-200 flex-shrink-0">下書き</span>}
                  </div>
                  <div className="truncate">{x.title}</div>
                  {x.tags.length > 0 && <div className="text-[10px] text-zinc-500 truncate">{x.tags.map(t => `#${t}`).join(' ')}</div>}
                </button>
              ))}
            </div>
          )}

          {detail && (
            <div>
              <div className="text-zinc-300 font-bold mb-1">ページ</div>
              {detail.pages.map(x => (
                <button key={x.file} onClick={() => void show(x.file)} className={`w-full text-left px-2 py-1.5 rounded text-xs ${openRow(x.file)}`}>
                  {x.title} <span className="text-[10px] text-zinc-600 font-mono">{x.path}</span>
                </button>
              ))}
              <div className="text-[10px] text-zinc-600 mt-1 leading-relaxed">プロジェクトとポッキーの年表のページは site.yaml から組まれます</div>
            </div>
          )}

          {detail && (
            <div>
              <div className="flex items-center mb-2">
                <span className="text-zinc-300 font-bold">画像</span>
                <button onClick={() => fileRef.current?.click()} disabled={busy} className="ml-auto text-xs text-zinc-500 hover:text-purple-300">＋ 入れる</button>
                <input ref={fileRef} type="file" multiple accept=".png,.jpg,.jpeg,.webp,.svg,.gif" hidden
                  onChange={e => { void upload(e.target.files); e.target.value = '' }} />
              </div>
              <div className="grid grid-cols-3 gap-1.5">
                {detail.images.map(im => (
                  <button key={im.name} onClick={() => insertImage(im)} title={`${im.path}${im.w ? ` · ${im.w}×${im.h}` : ''} · ${mb(im.size)}\n押すと原稿のカーソルの所に入れる`}
                    className={`rounded border overflow-hidden bg-zinc-900 ${im.size > 2e6 ? 'border-amber-700' : 'border-zinc-800 hover:border-purple-600'}`}>
                    <img src={`/api/sites/${slug}/view/${im.path}`} alt={im.name} loading="lazy" className="w-full aspect-square object-cover" />
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* 中: 原稿 */}
        <div className={paneCls('edit', 'lg:w-[38%] lg:min-w-[340px] lg:border-r border-zinc-800 min-h-0 flex-shrink-0')}>
          <div className="flex items-center gap-2 px-3 py-1.5 border-b border-zinc-800 flex-shrink-0">
            <span className="font-mono text-xs text-zinc-300 truncate">{path || '—'}</span>
            {dirty && <span className="text-[10px] text-amber-400 flex-shrink-0">● 未保存</span>}
            <button onClick={() => void save()} disabled={!dirty || busy} title="Ctrl+S"
              className="ml-auto px-3 py-1 rounded bg-purple-700 hover:bg-purple-600 disabled:opacity-40 text-xs font-bold flex-shrink-0">保存</button>
          </div>
          {fm?.ok && (
            <div className="grid grid-cols-[4.5em_1fr] items-center gap-x-2 gap-y-1 px-3 py-2 border-b border-zinc-800 flex-shrink-0 text-xs">
              <label className="text-zinc-500">題</label>
              <input value={getKey(fm, 'title')} onChange={e => setFront(setKey(fm, 'title', e.target.value))} className={small} />
              <label className="text-zinc-500">日付</label>
              <input value={getKey(fm, 'date')} onChange={e => setFront(setKey(fm, 'date', e.target.value))} className={`${small} font-mono`} placeholder="2026/12/31" />
              <label className="text-zinc-500">住所</label>
              <input value={getKey(fm, 'path')} onChange={e => setFront(setKey(fm, 'path', e.target.value))} className={`${small} font-mono`} />
              <label className="text-zinc-500">サムネ</label>
              <select value={getKey(fm, 'thumb')} onChange={e => setFront(setKey(fm, 'thumb', e.target.value || null, true))} className={small}>
                <option value="">(なし)</option>
                {detail?.images.map(im => <option key={im.path} value={im.path}>{im.name}</option>)}
              </select>
              <label className="text-zinc-500">タグ</label>
              <input value={getTags(fm).join(', ')} placeholder="メイキング, イベント(, で分ける)"
                onChange={e => {
                  const tags = e.target.value.split(/[,、]/).map(s => s.trim()).filter(Boolean)
                  setFront(setKey(fm, 'tags', `[${tags.map(t => JSON.stringify(t)).join(', ')}]`, true))
                }} className={small} />
              <span />
              <label className="flex items-center gap-1.5 text-zinc-300" title="下書きの記事は書き出さない(公開に出ない)。プレビューには出る">
                <input type="checkbox" checked={getKey(fm, 'draft') === 'true'} onChange={e => setFront(setKey(fm, 'draft', e.target.checked ? 'true' : null, true))} className="accent-amber-500" />
                下書き(公開に出さない)
              </label>
            </div>
          )}
          {isMd && (
            <div className="flex flex-wrap gap-1 px-3 py-1.5 border-b border-zinc-800 flex-shrink-0">
              {TOOLS.map(t => (
                <button key={t.label} title={t.title} onMouseDown={e => e.preventDefault()} onClick={() => taRef.current && t.run(taRef.current)}
                  className="px-1.5 py-0.5 rounded text-[11px] text-zinc-400 bg-zinc-900 border border-zinc-800 hover:border-zinc-600 hover:text-zinc-100">{t.label}</button>
              ))}
            </div>
          )}
          <textarea ref={taRef} value={fm?.ok ? fm.body : text} disabled={!path} spellCheck={false}
            onChange={e => setText(fm?.ok ? joinFront({ ...fm, body: e.target.value }) : e.target.value)}
            className="flex-1 min-h-0 w-full resize-none bg-zinc-950 p-3 font-mono text-[13px] leading-6 text-zinc-200 outline-none" />
          <div className="px-3 py-1 border-t border-zinc-800 text-[10px] text-zinc-600 flex-shrink-0">
            {(fm?.ok ? fm.body : text).length.toLocaleString()} 字(記号こみ) · 打つ手が止まるとプレビューに出ます · 保存のたびに前の版が .history に残る
          </div>
        </div>

        {/* 右: プレビュー / 点検・書き出し・公開 */}
        <div className={paneCls('view', 'flex-1 min-w-0 min-h-0')}>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-1.5 border-b border-zinc-800 flex-shrink-0 text-xs">
            <select value={viewPath} onChange={e => setViewPath(e.target.value)} className={`${small} max-w-[18rem]`}>
              {(paths.includes(viewPath) ? paths : [viewPath, ...paths]).map(p => <option key={p} value={p}>{p}</option>)}
            </select>
            <Seg value={width} onChange={setWidth} options={[['pc', 'PC 幅'], ['sp', 'スマホ幅']]} />
            <span className="ml-auto flex items-center gap-2 text-zinc-400">
              {building && <span className="text-zinc-500 animate-pulse">組んでいます…</span>}
              {dirty && !building && <span className="text-amber-400/80">保存前の原稿</span>}
              {fm?.ok && getKey(fm, 'draft') === 'true' && <span className="text-amber-300">下書き(公開されない)</span>}
              <a href={`/api/sites/${slug}/view${viewPath === '/' ? '/' : viewPath}`} target="_blank" rel="noopener" className="text-purple-300 hover:text-purple-200">別の窓 ↗</a>
            </span>
          </div>
          {previewError && <div className="px-3 py-1.5 text-xs text-red-300 bg-red-950/50 border-b border-red-900 break-all">{previewError}</div>}
          <SitePreview html={html} width={width} onNavigate={p => { if (p !== now.current.viewPath) setViewPath(p) }} />

          <div className="border-t border-zinc-800 max-h-[45%] overflow-y-auto flex-shrink-0 text-xs p-2 space-y-2">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-1">
              <button onClick={() => void runCheck()} disabled={!!phase || busy || !detail} className="px-3 py-1.5 rounded border border-zinc-700 hover:bg-zinc-800 disabled:opacity-40">点検</button>
              <button onClick={() => void runRender()} disabled={!!phase || busy || !detail} className="px-3 py-1.5 rounded border border-zinc-700 hover:bg-zinc-800 disabled:opacity-40"
                title="out/ に書き出すだけ(公開はしない)">{phase === 'render' ? '書き出しています…' : '書き出す'}</button>
              <button onClick={() => void openPlan()} disabled={!!phase || busy || !detail}
                className="px-3 py-1.5 rounded bg-purple-700 hover:bg-purple-600 disabled:opacity-40 font-bold">{phase === 'plan' ? '一覧を作っています…' : '公開する…'}</button>
              {detail?.built && <span className="text-zinc-500">前の書き出し {new Date(detail.built * 1000).toLocaleString('ja-JP', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })}</span>}
            </div>

            {check && (
              <div className="px-1">
                <span className="text-zinc-300 font-bold">点検</span>{' '}
                {!check.problems.length ? <span className="text-emerald-400">問題なし({check.pages} ページ)</span>
                  : <span className="text-amber-400">△ {check.problems.length}</span>}
                {check.problems.map((p, i) => (
                  <div key={i} className="text-zinc-400"><span className="text-amber-400">△</span> <span className="font-mono text-zinc-500">{p.page}</span> {p.what} <span className="text-zinc-500 break-all">— {p.detail}</span></div>
                ))}
              </div>
            )}

            {/* 公開の確かめ: 変わる物の一覧 → もう一度押すと送る */}
            {plan && (
              <div className="mx-1 p-2 rounded border border-purple-800 bg-purple-950/30 space-y-1.5">
                <div className="font-bold text-purple-100">公開すると変わる物({plan.changes?.length ?? 0})</div>
                {plan.error && <div className="text-red-300">{plan.error}</div>}
                {!!plan.problems?.length && <div className="text-red-300">止めた: {plan.problems.join(' / ')}</div>}
                <div className="max-h-40 overflow-y-auto font-mono text-[11px] space-y-0.5">
                  {plan.changes?.map(c => {
                    const [label, cls] = ST_LABEL[c.st] ?? [c.st, 'text-zinc-400']
                    return <div key={c.path}><span className={`${cls} inline-block w-12`}>{label}</span><span className="text-zinc-300 break-all">{c.path}</span></div>
                  })}
                  {!plan.changes?.length && <div className="text-zinc-500">変わる物はありません(公開されている物と同じ)</div>}
                </div>
                <div className="text-zinc-400">
                  全部で {plan.files} ファイル・{plan.mb}MB · 独自の住所(CNAME): {plan.cname ? <span className="text-emerald-400">{plan.cname} のまま</span> : <span className="text-red-300">なし</span>}
                  {drafts.length > 0 && <span className="text-amber-300"> · 下書き {drafts.length} 本は公開されません</span>}
                </div>
                {plan.ok && !!plan.changes?.length && (
                  <div className="flex flex-wrap items-center gap-2">
                    <input value={message} onChange={e => setMessage(e.target.value)} className={`${small} flex-1 min-w-[12rem]`} placeholder="公開の記録に残す一言" />
                    <button onClick={() => void push()} disabled={pushing} className="px-3 py-1.5 rounded bg-rose-700 hover:bg-rose-600 disabled:opacity-40 font-bold">
                      {pushing ? '送っています…' : 'この内容で公開する'}
                    </button>
                    <button onClick={() => setPlan(null)} disabled={pushing} className="px-2 py-1.5 rounded text-zinc-400 hover:bg-zinc-800">やめる</button>
                  </div>
                )}
              </div>
            )}
            {result && (
              <div className={`mx-1 p-2 rounded border ${result.pushed && result.ok ? 'border-emerald-800 bg-emerald-950/30 text-emerald-200' : 'border-red-900 bg-red-950/40 text-red-200'}`}>
                {result.pushed && result.ok ? `公開しました(${result.commit})` : `公開しませんでした: ${result.error ?? ''}`}
                {live?.state === 'wait' && <span className="text-zinc-400 animate-pulse"> · HP に出るのを待っています…</span>}
                {live?.state === 'ok' && <span> · HP に出ました ✓ <a href={live.url} target="_blank" rel="noopener" className="underline">{decodeURI(live.url)}</a></span>}
                {live?.state === 'late' && <span className="text-amber-300"> · 3 分たっても新しい中身が見えません(GitHub の入れ替わり待ちか、別の住所を開いています)</span>}
              </div>
            )}
            {history && history.length > 0 && (
              <details className="px-1">
                <summary className="cursor-pointer text-zinc-400">公開の記録({history.length})</summary>
                <div className="mt-1 space-y-0.5">
                  {history.map(h => (
                    <div key={h.commit} className="flex gap-2 text-zinc-400">
                      <a href={`https://github.com/sola309/sola309.github.io/commit/${h.commit}`} target="_blank" rel="noopener" className="font-mono text-purple-300 hover:underline flex-shrink-0">{h.commit}</a>
                      <span className="text-zinc-500 flex-shrink-0">{new Date(h.at).toLocaleString('ja-JP', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })}</span>
                      <span className="truncate">{h.message}</span>
                    </div>
                  ))}
                </div>
              </details>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
