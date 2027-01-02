import { useCallback, useEffect, useRef, useState } from 'react'
import type { AxiosError, AxiosRequestConfig } from 'axios'
import { api } from '../../api/client'
import { useUIStore } from '../../store/uiStore'
import { BookPreview } from './BookPreview'
import type { BookPreviewHandle, KitProblem, KitReport } from './BookPreview'

/**
 * 📖 同人誌(id は book のまま)— 同人誌・技術書を作る場所(動画ではないので、タイムラインには置かない)。
 *  左: 本の選択 / 目次(章・節とページ)/ 画像 / 本の設定
 *  中: 原稿(Markdown の小さな部分集合。記法は tools/book-kit/README.md)
 *  右: プレビュー(刷りと同じ組版)/ 点検 / PDF の書き出し
 *  原稿は backend/data/books/<フォルダ名>/ のファイル。保存のたびに前の版が .history に残る。
 *  ファイルをほかの所(エディタや AI)で書き換えると、開いている画面も追いかけて組み直す。
 *  ✍ 書きたいこと = 人が自由に書く欄(本のフォルダの memo.md)。打つ手が止まると自動で保存し、本には載らない。
 */

interface BookRow { slug: string; title: string; subtitle: string; mtime: number; pages: number | null; has_pdf: boolean }
interface Section { type: string; src: string | null; title: string | null; exists: boolean | null; raw: Record<string, unknown> }
interface ImageItem { name: string; path: string; size: number; w: number | null; h: number | null }
interface Check { name: string; ok: boolean; detail: string }
interface RenderStatus { state: 'running' | 'done' | 'failed'; step: string | null; error: string | null }
interface RenderReport {
  total_pages: number; checks: Check[]; files: Record<string, number>
  proofs: string[]; png: boolean; rendered: number
}
interface RenderState { status: RenderStatus | null; report: RenderReport | null; stale: boolean; log: string }
interface Detail {
  slug: string; title: string; yaml_error: string | null; folder: string
  trim_mm: [number, number] | null; bleed_mm: number | null
  sections: Section[]; loose: { src: string; title: string }[]; images: ImageItem[]; render: RenderState
}
interface FileBody { path: string; text: string; mtime: string }
type Pane = 'toc' | 'edit' | 'view'

// 失敗をこの画面の中で扱うとき、共通のエラートーストは出さない(__silent)
const silent = { __silent: true } as unknown as AxiosRequestConfig
const SLUG = /^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$/
const KIND_LABEL: Record<string, string> = { title: '扉', toc: '目次', colophon: '奥付' }
const OUT_FILES: [string, string][] = [['book.pdf', 'PDF'], ['book_gray.pdf', 'グレー版'], ['book_outline.pdf', 'アウトライン版']]
const POLL_MS = 4000
const MEMO = 'memo.md'      // ✍ 書きたいこと(人が書く欄)。目次には入れない
const AUTOSAVE_MS = 1500    // 書きたいことは、打つ手がこれだけ止まったら保存する

const ls = {
  get(k: string) { try { return localStorage.getItem(k) } catch { return null } },
  set(k: string, v: string) { try { localStorage.setItem(k, v) } catch { /* 置けなくても続ける */ } },
  del(k: string) { try { localStorage.removeItem(k) } catch { /* 同上 */ } },
}
const draftKey = (slug: string, path: string) => `book.draft.${slug}.${path}`
function readDraft(slug: string, path: string): { text: string; base_mtime: string | null } | null {
  try {
    const d = JSON.parse(ls.get(draftKey(slug, path)) ?? 'null')
    return d && typeof d.text === 'string' ? d : null
  } catch { return null }
}
const mb = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}MB` : `${Math.max(1, Math.round(n / 1e3))}KB`)

// ---- 原稿の欄(textarea)の操作 ----
/** カーソルの所へ字を入れる。元に戻す(Ctrl+Z)が効くように、まず execCommand で入れる */
function put(ta: HTMLTextAreaElement, s: string, select?: [number, number]) {
  const at = ta.selectionStart
  ta.focus()
  if (!document.execCommand('insertText', false, s)) {
    ta.setRangeText(s, at, ta.selectionEnd, 'end')
    ta.dispatchEvent(new Event('input', { bubbles: true }))
  }
  if (select) ta.setSelectionRange(at + select[0], at + select[1])
}

/** 選んだ字を記号で包む。選んでいなければ仮の字を入れて選ぶ */
function wrap(ta: HTMLTextAreaElement, before: string, after: string, dummy: string) {
  const cur = ta.value.slice(ta.selectionStart, ta.selectionEnd) || dummy
  put(ta, before + cur + after, [before.length, before.length + cur.length])
}

/** かたまりの記法(見出し・図・表など)を、前後に空行をあけて入れる。word があればそこを選ぶ */
function block(ta: HTMLTextAreaElement, s: string, word?: string) {
  ta.setSelectionRange(ta.selectionEnd, ta.selectionEnd)
  const before = ta.value.slice(0, ta.selectionEnd), after = ta.value.slice(ta.selectionEnd)
  const pre = !before || before.endsWith('\n\n') ? '' : before.endsWith('\n') ? '\n' : '\n\n'
  const post = after.startsWith('\n\n') ? '' : !after || after.startsWith('\n') ? '\n' : '\n\n'
  const at = word ? s.indexOf(word) : -1
  const from = pre.length + (at < 0 ? s.length : at)
  put(ta, pre + s + post, [from, from + (at < 0 || !word ? 0 : word.length)])
}

/** 注: 本文に新しい番号の [^n] を入れ、原稿の終わりに注の文の行を足す */
function footnote(ta: HTMLTextAreaElement) {
  const ids = [...ta.value.matchAll(/\[\^(\d+)\]/g)].map(m => Number(m[1]))
  const n = (ids.length ? Math.max(...ids) : 0) + 1
  put(ta, `[^${n}]`)
  ta.setSelectionRange(ta.value.length, ta.value.length)
  const head = `${ta.value.endsWith('\n\n') ? '' : ta.value.endsWith('\n') ? '\n' : '\n\n'}[^${n}]: `
  put(ta, `${head}注の文\n`, [head.length, head.length + 3])
}

const TOOLS: { label: string; title: string; run: (ta: HTMLTextAreaElement) => void }[] = [
  { label: '節', title: '節の見出し ## ', run: ta => block(ta, '## 節の題', '節の題') },
  { label: '小見出し', title: '小見出し ### ', run: ta => block(ta, '### 小見出し', '小見出し') },
  { label: 'リード', title: '章のはじめのリード文 > ', run: ta => block(ta, '> リード文', 'リード文') },
  { label: '太字', title: '**太字**', run: ta => wrap(ta, '**', '**', '太字') },
  { label: 'ルビ', title: '{漢字|よみ}', run: ta => { const cur = ta.value.slice(ta.selectionStart, ta.selectionEnd) || '漢字'; put(ta, `{${cur}|よみ}`, [cur.length + 2, cur.length + 4]) } },
  { label: '注', title: '注 [^1](章の終わりにまとまる)', run: footnote },
  { label: '図', title: '図 ![題](img/ファイル){w=80%}。左の「画像」から選んでも入る', run: ta => block(ta, '![図の題](img/ファイル名.png){w=80%}', '図の題') },
  { label: '表', title: '表(下の「表: 題」が表の題)', run: ta => block(ta, '| 見出し | 見出し |\n|---|---|\n| 中身 | 中身 |\n表: 表の題', '表の題') },
  { label: '囲み', title: '囲み :::note 題 … :::(note のほかに warn・tip・column)', run: ta => block(ta, ':::note 囲みの題\n本文\n:::', '囲みの題') },
  { label: 'コード', title: 'コード ```言語 題', run: ta => block(ta, '```python コードの題\nprint("hello")\n```', 'print("hello")') },
  { label: '改ページ', title: '改ページ ---', run: ta => block(ta, '---') },
]

/** n 番目(0 始まり)の節(## )の行が始まる位置。コードと囲みの中は数えない */
function nthSection(text: string, n: number): number {
  let at = 0, fence = false, box = false, k = 0
  for (const line of text.split('\n')) {
    if (/^```/.test(line)) fence = !fence
    else if (!fence && /^:::\w/.test(line)) box = true
    else if (!fence && /^:::\s*$/.test(line)) box = false
    else if (!fence && !box && /^## /.test(line) && k++ === n) return at
    at += line.length + 1
  }
  return -1
}

/** 原稿の at 文字目を欄の上のほうに出す。そこまでの高さは、同じ字組みの見えない箱で測る */
function showAt(ta: HTMLTextAreaElement, at: number) {
  const cs = getComputedStyle(ta)
  const m = document.createElement('div')
  m.style.cssText = `position:absolute;visibility:hidden;left:-9999px;top:0;box-sizing:border-box;white-space:pre-wrap;overflow-wrap:break-word;width:${ta.clientWidth}px;font:${cs.font};line-height:${cs.lineHeight};letter-spacing:${cs.letterSpacing};padding:${cs.padding}`
  m.textContent = ta.value.slice(0, at)
  document.body.append(m)
  const y = m.scrollHeight - parseFloat(cs.paddingBottom)
  m.remove()
  ta.focus()
  ta.setSelectionRange(at, at)
  ta.scrollTop = Math.max(0, y - 48)
}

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

export function BookStudio() {
  const pushToast = useUIStore(s => s.pushToast)
  const [books, setBooks] = useState<BookRow[] | null>(null)
  const [slug, setSlug] = useState('')
  const [detail, setDetail] = useState<Detail | null>(null)
  const [render, setRender] = useState<RenderState | null>(null)
  // 開いている原稿(book.yaml か章の .md)
  const [path, setPath] = useState('')
  const [text, setText] = useState('')
  const [saved, setSaved] = useState('')
  const [baseMtime, setBaseMtime] = useState<string | null>(null)
  // プレビュー
  // 狭い画面(スマホ)の見開きは字が読めないので、1 ページから始める
  const [view, setView] = useState<'spread' | 'single'>(() => (window.innerWidth < 1024 ? 'single' : 'spread'))
  const [zoom, setZoom] = useState<'fit' | 'full'>('fit')
  const [guides, setGuides] = useState(false)
  const [mode, setMode] = useState<'live' | 'proof'>('live')
  const [buildKey, setBuildKey] = useState(0)
  const [building, setBuilding] = useState(false)
  const [kit, setKit] = useState<KitReport | null>(null)
  const [page, setPage] = useState<number | null>(null)
  // そのほか
  const [pane, setPane] = useState<Pane>('edit')
  const [busy, setBusy] = useState(false)
  const [withPng, setWithPng] = useState(false)
  const [newBook, setNewBook] = useState<{ title: string; slug: string } | null>(null)
  const [newChapter, setNewChapter] = useState<string | null>(null)
  const [savedAt, setSavedAt] = useState<Date | null>(null)   // 書きたいことを最後に保存した時刻

  const taRef = useRef<HTMLTextAreaElement>(null)
  const pvRef = useRef<BookPreviewHandle>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const builtText = useRef('')                    // プレビューが最後に組んだ、開いている原稿の中身
  const buildMs = useRef(600)                     // 前の組み上がりにかかった時間
  const seen = useRef<Record<string, number>>({}) // この画面が知っている、本ごとの最後の書き換えの時刻
  const pendingJump = useRef<number | null>(null) // 原稿を開いたあとで出す節(何番目か)
  const stepTo = useRef<{ no: number; t: number } | null>(null) // ◀ ▶ の行き先
  const lastDoc = useRef('')                       // 書きたいことの前に開いていた原稿(スマホの「原稿」で戻る先)
  const dirty = text !== saved
  const isMd = path.endsWith('.md')
  const isMemo = path === MEMO
  const isChapter = isMd && !isMemo   // プレビュー・記法のボタン・図を入れるのは章の原稿だけ
  const running = render?.status?.state === 'running'
  const now = useRef({ path, dirty, baseMtime, busy, text })
  useEffect(() => { now.current = { path, dirty, baseMtime, busy, text } })

  // ---- 読み込み ----
  const loadBooks = useCallback(async () => {
    const r = await api.get<BookRow[]>('/books/')
    for (const b of r.data) seen.current[b.slug] = b.mtime
    setBooks(r.data)
    return r.data
  }, [])

  const loadDetail = useCallback(async (s: string) => {
    const r = await api.get<Detail>(`/books/${s}`)
    setDetail(r.data); setRender(r.data.render)
    return r.data
  }, [])

  const openFile = useCallback(async (s: string, p: string, quiet = false) => {
    const r = await api.get<FileBody>(`/books/${s}/file`, { params: { path: p }, ...(quiet ? silent : {}) })
    const draft = readDraft(s, p)
    const restore = draft != null && draft.text !== r.data.text
    if (draft && !restore) ls.del(draftKey(s, p))
    builtText.current = r.data.text
    setPath(p); setSaved(r.data.text); setText(restore ? draft.text : r.data.text)
    setBaseMtime(restore ? draft.base_mtime : r.data.mtime)
    ls.set(`book.path.${s}`, p)
    if (p !== MEMO) lastDoc.current = p
    if (restore) pushToast(`${p}: 保存していなかった下書きを戻しました`, 'info')
  }, [pushToast])

  const openBook = useCallback(async (s: string) => {
    setSlug(s); setDetail(null); setRender(null); setKit(null); setPage(null)
    setPath(''); setText(''); setSaved(''); setMode('live'); setSavedAt(null)
    ls.set('book.slug', s)
    const d = await loadDetail(s)
    const names = ['book.yaml', ...d.sections.map(x => x.src), ...d.loose.map(x => x.src)]
    const want = ls.get(`book.path.${s}`)
    const first = d.sections.find(x => x.type === 'chapter' && x.exists)?.src
    await openFile(s, d.yaml_error ? 'book.yaml' : want && names.includes(want) ? want : first ?? 'book.yaml')
  }, [loadDetail, openFile])

  useEffect(() => {
    void (async () => {
      try {
        const list = await loadBooks()
        const want = ls.get('book.slug')
        const s = list.find(b => b.slug === want)?.slug ?? list[0]?.slug
        if (s) await openBook(s)
      } catch { /* 知らせは api の共通のトーストが出す */ }
    })()
  }, [loadBooks, openBook])

  // ---- 保存 ----
  async function save(force = false): Promise<boolean> {
    if (!slug || !path || !dirty) return true
    const sent = text
    setBusy(true)
    try {
      const r = await api.put<FileBody>(`/books/${slug}/file`, { path, text: sent, base_mtime: force ? null : baseMtime }, silent)
      setSaved(sent); setBaseMtime(r.data.mtime)
      if (path === MEMO) setSavedAt(new Date())
      await Promise.all([loadDetail(slug), loadBooks()])
      if (path === 'book.yaml') setBuildKey(k => k + 1)   // 設定は保存してからプレビューに出る
      return true
    } catch (e) {
      const res = (e as AxiosError<{ detail?: unknown }>).response
      if (res?.status === 409 && !force) {
        if (window.confirm(`${path} はほかの所で書き換えられています。\nこちらの内容で上書きしますか?(いまのファイルの中身は履歴に残ります)`)) return await save(true)
        return false
      }
      pushToast(typeof res?.data?.detail === 'string' ? res.data.detail : '保存できませんでした', 'error')
      return false
    } finally { setBusy(false) }
  }

  // 保存していない原稿は、この端末の下書きにも持つ(新しい版の自動の読み直し・タブの切り替えで消えないように)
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

  // 打つ手が止まったら、保存前の原稿のままプレビューを組み直す
  useEffect(() => {
    if (!isChapter || text === builtText.current) return
    const t = window.setTimeout(() => setBuildKey(k => k + 1), Math.min(3000, Math.max(600, buildMs.current * 1.5)))
    return () => window.clearTimeout(t)
  }, [text, isChapter])

  // ✍ 書きたいこと: 打つ手が止まったら自動で保存する(前の版は .history に残る)
  const saveNow = useRef<() => Promise<boolean>>(async () => true)
  useEffect(() => { saveNow.current = save })
  useEffect(() => {
    if (!isMemo || !dirty || busy) return
    const t = window.setTimeout(() => { void saveNow.current() }, AUTOSAVE_MS)
    return () => window.clearTimeout(t)
  }, [isMemo, dirty, busy, text])

  // ほかの所(エディタ・AI)での書き換えを追いかける
  useEffect(() => {
    if (!slug) return
    const t = window.setInterval(async () => {
      if (document.visibilityState !== 'visible' || now.current.busy) return
      try {
        const r = await api.get<BookRow[]>('/books/', silent)
        const m = r.data.find(b => b.slug === slug)?.mtime
        if (m == null || m === seen.current[slug]) return
        seen.current[slug] = m
        setBooks(r.data)
        await loadDetail(slug)
        const { path: p, dirty: d } = now.current
        if (p && !d) {   // 書きかけがあれば、そちらを守る(保存のときに上書きするかを聞く)
          const f = await api.get<FileBody>(`/books/${slug}/file`, { params: { path: p }, ...silent })
          if (now.current.path === p && !now.current.dirty && f.data.mtime !== now.current.baseMtime) {
            builtText.current = f.data.text
            setText(f.data.text); setSaved(f.data.text); setBaseMtime(f.data.mtime)
          }
        }
        setBuildKey(k => k + 1)
      } catch { /* 次の回でまた見る */ }
    }, POLL_MS)
    return () => window.clearInterval(t)
  }, [slug, loadDetail])

  // ---- 開く・動く ----
  async function selectBook(s: string) {
    if (s === slug || !(await save())) return
    try { await openBook(s) } catch { /* 共通のトースト */ }
  }

  /** 原稿を開き、プレビューをそのページへ、原稿の欄をその節へ動かす */
  async function show(p: string | null, pageNo?: number, sectionIdx?: number) {
    if (pageNo != null) pvRef.current?.goto(pageNo)
    if (!p) return
    if (p !== path) {
      if (!(await save())) return
      pendingJump.current = sectionIdx ?? null
      try { await openFile(slug, p) } catch { pendingJump.current = null; return }
    } else if (sectionIdx != null) jumpTo(sectionIdx)
    setPane(v => (v === 'toc' ? 'edit' : v))
  }
  function jumpTo(n: number) {
    const ta = taRef.current
    const at = ta ? nthSection(ta.value, n) : -1
    if (ta && at >= 0) showAt(ta, at)
  }
  useEffect(() => {
    if (pendingJump.current == null) return
    const n = pendingJump.current
    pendingJump.current = null
    jumpTo(n)
  }, [path, saved])

  /** ✍ 書きたいことを開く。まだファイルが無ければ空の欄から始める(最初の保存で memo.md ができる) */
  async function openMemo() {
    setPane('edit')
    if (!slug || path === MEMO || !(await save())) return
    try {
      if (!detail?.loose.some(l => l.src === MEMO)) throw Object.assign(new Error('まだ無い'), { response: { status: 404 } })
      await openFile(slug, MEMO, true)
    } catch (e) {
      if ((e as AxiosError).response?.status !== 404) { pushToast('書きたいことを開けませんでした', 'error'); return }
      const draft = readDraft(slug, MEMO)
      builtText.current = ''
      setPath(MEMO); setSaved(''); setText(draft?.text ?? ''); setBaseMtime(null)
      ls.set(`book.path.${slug}`, MEMO)
    }
  }

  function step(d: -1 | 1) {
    if (!kit?.pages.length || page == null) return
    const first = kit.pages[0].no, last = kit.pages[kit.pages.length - 1].no
    // 続けて押したときは、動いている途中のページでなく、さっきの行き先から数える
    const going = stepTo.current && performance.now() - stepTo.current.t < 800 ? stepTo.current.no : page
    const next = view === 'spread' ? (Math.floor(going / 2) + d) * 2 + (d < 0 ? 1 : 0) : going + d
    const no = Math.min(last, Math.max(first, next))
    stepTo.current = { no, t: performance.now() }
    pvRef.current?.goto(no)
  }

  // ---- 目次(book.yaml の sections)----
  async function refreshAfterYaml() {
    await Promise.all([loadDetail(slug), loadBooks()])
    if (now.current.path === 'book.yaml') await openFile(slug, 'book.yaml')
    setBuildKey(k => k + 1)
  }
  async function putSections(next: Section['raw'][], done?: string) {
    if (path === 'book.yaml' && !(await save())) return
    setBusy(true)
    try {
      const r = await api.put<{ comments_kept: boolean }>(`/books/${slug}/sections`, { sections: next })
      await refreshAfterYaml()
      if (!r.data.comments_kept) pushToast('book.yaml を書き直しました(コメントつきの前の版は履歴にあります)', 'info')
      else if (done) pushToast(done, 'success')
    } catch { /* 共通のトースト */ } finally { setBusy(false) }
  }
  function moveSection(i: number, d: -1 | 1) {
    if (!detail || i + d < 0 || i + d >= detail.sections.length) return
    const next = detail.sections.map(s => s.raw);
    [next[i], next[i + d]] = [next[i + d], next[i]]
    void putSections(next)
  }
  function removeSection(i: number) {
    if (!detail) return
    void putSections(detail.sections.filter((_, k) => k !== i).map(s => s.raw), '本から外しました(原稿のファイルは残っています)')
  }
  function addBack(src: string) {
    if (!detail) return
    const next = detail.sections.map(s => s.raw)
    const at = detail.sections.findIndex(s => s.type === 'colophon')
    next.splice(at < 0 ? next.length : at, 0, { type: 'chapter', src })
    void putSections(next, '本に入れました')
  }
  async function addChapter() {
    if (newChapter == null || !(await save())) return
    setBusy(true)
    try {
      const r = await api.post<{ src: string }>(`/books/${slug}/chapters`, { title: newChapter })
      setNewChapter(null)
      await Promise.all([loadDetail(slug), loadBooks()])
      await openFile(slug, r.data.src)
      setBuildKey(k => k + 1)
      setPane(v => (v === 'toc' ? 'edit' : v))
    } catch { /* 共通のトースト */ } finally { setBusy(false) }
  }
  async function createBook() {
    if (!newBook || !(await save())) return
    if (!SLUG.test(newBook.slug)) { pushToast('フォルダ名は半角の英数字と - _ で 40 字まで(先頭は英数字)', 'error'); return }
    setBusy(true)
    try {
      const r = await api.post<Detail>('/books/', newBook)
      setNewBook(null)
      await loadBooks()
      await openBook(r.data.slug)
    } catch { /* 共通のトースト */ } finally { setBusy(false) }
  }

  // ---- 画像 ----
  async function upload(files: FileList | null) {
    if (!files?.length) return
    setBusy(true)
    for (const f of Array.from(files)) {
      const fd = new FormData(); fd.append('file', f)
      try { await api.post(`/books/${slug}/images`, fd, { headers: { 'Content-Type': 'multipart/form-data' } }) } catch { /* 共通のトースト */ }
    }
    try { await loadDetail(slug) } catch { /* 共通のトースト */ }
    setBusy(false)
  }
  function insertImage(im: ImageItem) {
    if (!isChapter || !taRef.current) { pushToast('章の原稿を開いてから、入れる所にカーソルを置いてください', 'info'); return }
    block(taRef.current, `![図の題](${im.path}){w=80%}`, '図の題')
    setPane(v => (v === 'toc' ? 'edit' : v))
  }

  // ---- 書き出し ----
  async function startRender() {
    if (!(await save())) return
    try {
      const r = await api.post<RenderState>(`/books/${slug}/render`, { png: withPng })
      setRender(r.data)
    } catch { /* 共通のトースト */ }
  }
  useEffect(() => {
    if (!running || !slug) return
    const t = window.setInterval(async () => {
      try {
        const r = await api.get<RenderState>(`/books/${slug}/render`, silent)
        setRender(r.data)
        if (r.data.status?.state === 'running') return
        const ok = r.data.status?.state === 'done'
        const bad = r.data.report?.checks.filter(c => !c.ok).length ?? 0
        pushToast(!ok ? '書き出しに失敗しました' : bad ? `書き出しました(点検で × が ${bad} 個)` : '書き出しました(点検はすべて ○)', !ok || bad ? 'error' : 'success')
        void loadBooks().catch(() => {})
      } catch { /* 次の回でまた見る */ }
    }, 1500)
    return () => window.clearInterval(t)
  }, [running, slug, pushToast, loadBooks])

  // ---- 描く ----
  const trim: [number, number] = Array.isArray(detail?.trim_mm) && detail.trim_mm.length === 2 ? detail.trim_mm : [182, 257]
  const bleed = typeof detail?.bleed_mm === 'number' ? detail.bleed_mm : 3
  const report = render?.report ?? null
  const errors = kit?.problems.filter(pr => pr.level === 'error').length ?? 0
  const warns = (kit?.problems.length ?? 0) - errors
  const badChecks = report?.checks.filter(c => !c.ok) ?? []
  const lastPage = kit?.pages.length ? kit.pages[kit.pages.length - 1].no : null
  const paneCls = (id: Pane, rest: string) => `${pane === id ? '' : 'max-lg:invisible'} max-lg:absolute max-lg:inset-0 flex flex-col ${rest}`
  const input = 'w-full bg-zinc-900 border border-zinc-700 rounded px-2 py-1.5'
  const mini = 'px-1 text-zinc-500 hover:text-zinc-100 disabled:opacity-30'

  function tocRow(s: Section, i: number) {
    const ch = kit?.chapters.find(c => (s.src ? c.src === s.src : c.type === s.type))
    const start = ch?.start ?? kit?.pages.find(pg => pg.kind === s.type)?.no
    const title = s.type === 'chapter'
      ? (ch?.title ?? s.title ?? s.src ?? '(原稿なし)')
      : (KIND_LABEL[s.type] ?? s.type)
    const probs = s.src ? (kit?.problems.filter(pr => pr.where === s.src) ?? []) : []
    const open = !!s.src && s.src === path
    return (
      <div key={`${s.type}:${s.src ?? i}`} className={`group rounded mb-0.5 ${open ? 'bg-purple-900/60 text-purple-200' : 'hover:bg-zinc-800 text-zinc-300'}`}>
        <div className="flex items-center">
          <button onClick={() => void show(s.exists ? s.src : null, start)} className="flex-1 min-w-0 flex items-baseline gap-1.5 text-left px-2 py-1.5 text-xs">
            {ch?.no != null && <span className="opacity-60 tabular-nums flex-shrink-0">{ch.no}</span>}
            <span className="truncate">{title}</span>
            {s.exists === false && <span className="text-red-400 flex-shrink-0">原稿がない</span>}
            {probs.length > 0 && (
              <span className={`flex-shrink-0 ${probs.some(pr => pr.level === 'error') ? 'text-red-400' : 'text-amber-400'}`} title={probs.map(pr => pr.what).join(' / ')}>△{probs.length}</span>
            )}
          </button>
          <span className={`${open ? 'flex' : 'hidden group-hover:flex'} items-center flex-shrink-0 text-[10px]`}>
            <button className={mini} disabled={busy || i === 0} onClick={() => moveSection(i, -1)} title="前へ">▲</button>
            <button className={mini} disabled={busy || !detail || i === detail.sections.length - 1} onClick={() => moveSection(i, 1)} title="後ろへ">▼</button>
            {s.type === 'chapter' && <button className={mini} disabled={busy} onClick={() => removeSection(i)} title="本から外す(原稿のファイルは残る)">✕</button>}
          </span>
          {start != null && (
            <span className="text-[10px] opacity-60 tabular-nums pr-2 flex-shrink-0">
              p.{start}{ch && ch.pages > 1 ? `–${start + ch.pages - 1}` : ''}
            </span>
          )}
        </div>
        {s.type === 'chapter' && ch?.sections.map((h, n) => (
          <button key={n} onClick={() => void show(s.src, h.page, n)}
            className={`w-full flex items-baseline gap-1.5 text-left pl-5 pr-2 py-0.5 text-[11px] hover:text-zinc-100 ${open ? 'text-purple-100' : 'text-zinc-400'}`}>
            <span className="opacity-60 tabular-nums flex-shrink-0">{h.no}</span>
            <span className="truncate flex-1">{h.title}</span>
            <span className="text-[10px] opacity-60 tabular-nums flex-shrink-0">p.{h.page}</span>
          </button>
        ))}
      </div>
    )
  }

  function problemRow(pr: KitProblem, i: number) {
    const src = detail?.sections.find(s => s.src === pr.where && s.exists)?.src ?? (pr.where === 'book.yaml' ? 'book.yaml' : null)
    return (
      <button key={i} onClick={() => void show(src, pr.page)} className="block w-full text-left px-1 py-0.5 rounded hover:bg-zinc-800">
        <span className={pr.level === 'error' ? 'text-red-400' : 'text-amber-400'}>{pr.level === 'error' ? '✕' : '△'}</span>
        {pr.page != null && <span className="text-zinc-500 tabular-nums"> p.{pr.page}</span>}
        <span className="font-mono text-zinc-500"> {pr.where}</span>
        <span className="text-zinc-300"> {pr.what}</span>
        {pr.detail && <span className="text-zinc-500"> — {pr.detail}</span>}
      </button>
    )
  }

  return (
    <div className="flex-1 flex flex-col min-h-0 text-sm"
      onKeyDown={e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); void save() } }}>
      {/* スマホ幅: 3 つの面を切り替える */}
      <div className="lg:hidden flex border-b border-zinc-800 flex-shrink-0">
        {([['toc', '目次'], ['edit', '原稿'], ['view', 'プレビュー']] as [Pane, string][]).map(([id, label]) => {
          const on = pane === id && !(id === 'edit' && isMemo)
          return (
            <button key={id} onClick={() => { if (id === 'edit' && isMemo && lastDoc.current) void show(lastDoc.current); else setPane(id) }}
              className={`flex-1 py-1.5 text-xs ${on ? 'text-purple-200 border-b-2 border-purple-500' : 'text-zinc-500'}`}>{label}</button>
          )
        })}
        <button onClick={() => void openMemo()} disabled={!slug}
          className={`flex-1 py-1.5 text-xs ${pane === 'edit' && isMemo ? 'text-amber-200 border-b-2 border-amber-500' : 'text-zinc-500'}`}>✍ 書きたいこと</button>
      </div>

      <div className="relative flex-1 flex min-h-0">
        {/* 左: 本 / 目次 / 画像 */}
        <div className={paneCls('toc', 'lg:w-64 lg:border-r border-zinc-800 overflow-y-auto p-3 space-y-4 flex-shrink-0')}>
          <div>
            <div className="text-zinc-300 font-bold mb-2">📖 同人誌</div>
            {books && !books.length && <div className="text-xs text-zinc-500 mb-1">まだ本がありません</div>}
            {!!books?.length && (
              <select value={slug} onChange={e => void selectBook(e.target.value)} className={input}>
                {books.map(b => <option key={b.slug} value={b.slug}>{b.title}</option>)}
              </select>
            )}
            {detail && <div className="text-[10px] text-zinc-600 mt-1 font-mono break-all">{detail.folder}/</div>}
            {newBook ? (
              <div className="mt-2 space-y-1.5">
                <input autoFocus value={newBook.title} onChange={e => setNewBook({ ...newBook, title: e.target.value })} placeholder="本の題(あとで変えられる)" className={input} />
                <input value={newBook.slug} onChange={e => setNewBook({ ...newBook, slug: e.target.value })} placeholder="フォルダ名(半角の英数字と - _)"
                  onKeyDown={e => { if (e.key === 'Enter') void createBook() }} className={`${input} font-mono text-[12px]`} />
                <div className="flex gap-2">
                  <button onClick={() => void createBook()} disabled={busy || !newBook.slug} className="flex-1 py-1.5 rounded bg-purple-700 hover:bg-purple-600 disabled:opacity-40 text-xs font-bold">作る</button>
                  <button onClick={() => setNewBook(null)} className="px-3 py-1.5 rounded text-xs text-zinc-400 hover:bg-zinc-800">やめる</button>
                </div>
                <div className="text-[10px] text-zinc-600 leading-relaxed">ひな形(B5・横書き・左綴じ)から作ります</div>
              </div>
            ) : (
              <button onClick={() => setNewBook({ title: '', slug: '' })} className="mt-1 text-xs text-zinc-500 hover:text-purple-300">＋ 新しい本</button>
            )}
          </div>

          {detail && (
            <button onClick={() => void openMemo()}
              className={`w-full text-left px-2 py-2 rounded border text-xs ${isMemo ? 'bg-amber-900/40 border-amber-700 text-amber-100' : 'border-zinc-700 hover:bg-zinc-800 text-zinc-200'}`}>
              <span className="font-bold">✍ 書きたいこと</span>
              <div className="text-[10px] text-zinc-500 mt-0.5">人が自由に書く欄 · 自動で保存 · 本には載らない</div>
            </button>
          )}

          {detail && (
            <div>
              <div className="text-zinc-300 font-bold mb-2">目次</div>
              {detail.yaml_error && <div className="text-xs text-red-400 mb-2 break-all">book.yaml が読めません: {detail.yaml_error}</div>}
              {detail.sections.map(tocRow)}
              {newChapter != null ? (
                <div className="mt-1 flex gap-1">
                  <input autoFocus value={newChapter} onChange={e => setNewChapter(e.target.value)} placeholder="章の題"
                    onKeyDown={e => { if (e.key === 'Enter') void addChapter(); if (e.key === 'Escape') setNewChapter(null) }} className={`${input} text-xs`} />
                  <button onClick={() => void addChapter()} disabled={busy} className="px-2 rounded bg-purple-700 hover:bg-purple-600 disabled:opacity-40 text-xs font-bold flex-shrink-0">足す</button>
                </div>
              ) : (
                <button onClick={() => setNewChapter('')} disabled={!!detail.yaml_error} className="mt-1 text-xs text-zinc-500 hover:text-purple-300 disabled:opacity-40">＋ 章</button>
              )}
              {detail.loose.some(l => l.src !== MEMO) && (
                <div className="mt-3">
                  <div className="text-[10px] text-zinc-500 mb-1">本に入っていない原稿</div>
                  {detail.loose.filter(l => l.src !== MEMO).map(l => (
                    <div key={l.src} className={`flex items-center rounded text-xs ${l.src === path ? 'bg-purple-900/60 text-purple-200' : 'text-zinc-400 hover:bg-zinc-800'}`}>
                      <button onClick={() => void show(l.src)} className="flex-1 min-w-0 text-left px-2 py-1 truncate">{l.title || l.src}</button>
                      <button onClick={() => addBack(l.src)} disabled={busy} className="px-2 text-[10px] text-zinc-500 hover:text-purple-300 flex-shrink-0">＋ 入れる</button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {detail && (
            <div>
              <div className="flex items-center mb-2">
                <span className="text-zinc-300 font-bold">画像</span>
                <button onClick={() => fileRef.current?.click()} disabled={busy} className="ml-auto text-xs text-zinc-500 hover:text-purple-300">＋ 入れる</button>
                <input ref={fileRef} type="file" multiple accept=".png,.jpg,.jpeg,.webp,.svg" hidden
                  onChange={e => { void upload(e.target.files); e.target.value = '' }} />
              </div>
              {!detail.images.length && <div className="text-xs text-zinc-500">img/ に置いた絵を原稿から使えます</div>}
              <div className="grid grid-cols-3 gap-1.5">
                {detail.images.map(im => (
                  <button key={im.name} onClick={() => insertImage(im)} title={`${im.path}${im.w ? ` · ${im.w}×${im.h}` : ''} · ${mb(im.size)}\n押すと原稿のカーソルの所に入れる`}
                    className="rounded border border-zinc-800 hover:border-purple-600 bg-zinc-200 overflow-hidden">
                    <img src={`/api/books/kit/b/${slug}/${im.path}`} alt={im.name} loading="lazy" className="w-full aspect-square object-contain" />
                  </button>
                ))}
              </div>
            </div>
          )}

          {detail && (
            <button onClick={() => void show('book.yaml')}
              className={`w-full text-left px-2 py-1.5 rounded text-xs ${path === 'book.yaml' ? 'bg-purple-900/60 text-purple-200' : 'hover:bg-zinc-800 text-zinc-300'}`}>
              ⚙ 本の設定(book.yaml)
              <div className="text-[10px] text-zinc-600">判型・余白・字の大きさ・扉・奥付</div>
            </button>
          )}
        </div>

        {/* 中: 原稿 */}
        <div className={paneCls('edit', 'lg:w-[36%] lg:min-w-[340px] lg:border-r border-zinc-800 min-h-0 flex-shrink-0')}>
          <div className="flex items-center gap-2 px-3 py-1.5 border-b border-zinc-800 flex-shrink-0">
            {isMemo
              ? <span className="text-xs text-amber-200 font-bold truncate">✍ 書きたいこと</span>
              : <span className="font-mono text-xs text-zinc-300 truncate">{path || '—'}</span>}
            {isMemo
              ? <span className="text-[10px] flex-shrink-0">{busy ? <span className="text-zinc-400">保存しています…</span>
                  : dirty ? <span className="text-amber-400">● まもなく自動で保存</span>
                  : savedAt ? <span className="text-emerald-400">✓ 保存しました {savedAt.toLocaleTimeString('ja-JP')}</span>
                  : <span className="text-zinc-500">打つ手が止まると自動で保存</span>}</span>
              : dirty && <span className="text-[10px] text-amber-400 flex-shrink-0">● 未保存</span>}
            <button onClick={() => void save()} disabled={!dirty || busy} title="Ctrl+S"
              className="ml-auto px-3 py-1 rounded bg-purple-700 hover:bg-purple-600 disabled:opacity-40 text-xs font-bold flex-shrink-0">保存</button>
          </div>
          {isChapter && (
            <div className="flex flex-wrap gap-1 px-3 py-1.5 border-b border-zinc-800 flex-shrink-0">
              {TOOLS.map(t => (
                <button key={t.label} title={t.title} onMouseDown={e => e.preventDefault()} onClick={() => taRef.current && t.run(taRef.current)}
                  className="px-1.5 py-0.5 rounded text-[11px] text-zinc-400 bg-zinc-900 border border-zinc-800 hover:border-zinc-600 hover:text-zinc-100">{t.label}</button>
              ))}
            </div>
          )}
          <textarea ref={taRef} value={text} onChange={e => setText(e.target.value)} disabled={!path} spellCheck={false}
            placeholder={isMemo ? '書きたいこと・構成の案・直したい所を、ここに自由に書いてください。\n記法はいりません。打つ手が止まると自動で保存され、本には載りません。' : undefined}
            className={`flex-1 min-h-0 w-full resize-none bg-zinc-950 p-3 text-zinc-200 outline-none placeholder:text-zinc-600 ${isMemo ? 'text-[15px] leading-7' : 'font-mono text-[13px] leading-6'}`} />
          <div className="px-3 py-1 border-t border-zinc-800 text-[10px] text-zinc-600 flex-shrink-0">
            {text.length.toLocaleString()} 字(記号こみ){isMemo ? ' · 自動で保存(前の版は .history に残る)· 本には載りません' : isChapter ? ' · 打つ手が止まるとプレビューに出ます' : path === 'book.yaml' ? ' · 保存するとプレビューに出ます' : ''}
          </div>
        </div>

        {/* 右: プレビュー / 点検 / 書き出し */}
        <div className={paneCls('view', 'flex-1 min-w-0 min-h-0')}>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-1.5 border-b border-zinc-800 flex-shrink-0 text-xs">
            <Seg value={mode} onChange={setMode} options={[['live', 'いまの原稿'], ['proof', '書き出した刷り']]} />
            {mode === 'live' && (
              <>
                <Seg value={view} onChange={setView} options={[['spread', '見開き'], ['single', '1 ページ']]} />
                <Seg value={zoom} onChange={setZoom} options={[['fit', '幅に合わせる'], ['full', '100%']]} />
                <label className="flex items-center gap-1 text-zinc-400" title="赤 = 仕上がり(断ち切り)の線 / 青の点線 = 字を入れてよい範囲">
                  <input type="checkbox" checked={guides} onChange={e => setGuides(e.target.checked)} className="accent-purple-500" />仕上がり線
                </label>
                <span className="ml-auto flex items-center gap-1 text-zinc-400">
                  {building && <span className="text-zinc-500 animate-pulse mr-1">組んでいます…</span>}
                  {dirty && isChapter && !building && <span className="text-amber-400/80 mr-1">保存前の原稿</span>}
                  <button className={mini} onClick={() => step(-1)} disabled={page == null}>◀</button>
                  <span className="tabular-nums">p.{page ?? '–'}{lastPage != null ? ` / ${lastPage}` : ''}</span>
                  <button className={mini} onClick={() => step(1)} disabled={page == null}>▶</button>
                </span>
              </>
            )}
          </div>

          <div className={mode === 'live' ? 'flex flex-1 min-h-0' : 'hidden'}>
            {detail && !detail.yaml_error && (
              <BookPreview key={slug} ref={pvRef} slug={slug} spread={view === 'spread'} guides={guides} fit={zoom === 'fit'}
                buildKey={buildKey} trimMm={trim} bleedMm={bleed}
                getDrafts={() => { builtText.current = text; return isChapter && dirty ? { [path]: text } : {} }}
                onReport={(r, ms) => { setKit(r); buildMs.current = ms }} onPage={setPage} onBusy={setBuilding} />
            )}
            {detail?.yaml_error && (
              <div className="flex-1 flex items-center justify-center p-6 text-xs text-red-300 bg-[#5b5e63]">book.yaml を直して保存すると、ここに本が出ます</div>
            )}
          </div>
          {mode === 'proof' && (
            <div className="flex-1 min-h-0 overflow-y-auto bg-[#5b5e63] p-3 space-y-3">
              {!report?.proofs?.length && <div className="text-xs text-zinc-200">まだ書き出していません(下の「PDF を書き出す」)</div>}
              {report?.proofs?.map(name => (
                <img key={name} src={`/api/books/${slug}/out/proof/${name}?t=${report.rendered}`} alt={name} loading="lazy" className="w-full shadow-lg" />
              ))}
            </div>
          )}

          <div className="border-t border-zinc-800 max-h-[38%] overflow-y-auto flex-shrink-0 text-xs p-2 space-y-2">
            {/* 組版の点検(プレビューが組むたびに出る) */}
            <div>
              <div className="flex items-center gap-2 px-1">
                <span className="text-zinc-300 font-bold">組版の点検</span>
                {!kit ? <span className="text-zinc-600">—</span>
                  : !kit.problems.length ? <span className="text-emerald-400">問題なし</span>
                  : <span className="text-zinc-400">{errors > 0 && <span className="text-red-400">✕ {errors} </span>}{warns > 0 && <span className="text-amber-400">△ {warns}</span>}</span>}
                {kit && <span className="text-zinc-600">{kit.total_pages} ページ</span>}
              </div>
              {kit?.problems.map(problemRow)}
            </div>

            {/* 書き出し(PDF・校正の画像・入稿データの点検) */}
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-1">
              <button onClick={() => void startRender()} disabled={running || busy || !detail || !!detail.yaml_error}
                className="px-3 py-1.5 rounded bg-purple-700 hover:bg-purple-600 disabled:opacity-40 font-bold">
                {running ? '書き出しています…' : 'PDF を書き出す'}
              </button>
              <label className="flex items-center gap-1 text-zinc-400" title="1 ページずつのグレーの PNG(600dpi)も作る。時間がかかる">
                <input type="checkbox" checked={withPng} onChange={e => setWithPng(e.target.checked)} className="accent-purple-500" />PNG(600dpi)も
              </label>
              {running && <span className="text-zinc-400 animate-pulse">{render?.status?.step || '始めています'}</span>}
              {!running && report && (
                <span className="text-zinc-500">
                  前回 {new Date(report.rendered * 1000).toLocaleString('ja-JP', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })} · {report.total_pages} ページ
                </span>
              )}
              {!running && render?.stale && <span className="text-amber-400">原稿が前回の書き出しより新しい</span>}
            </div>
            {!running && render?.status?.state === 'failed' && (
              <pre className="mx-1 p-2 rounded bg-red-950/60 border border-red-900 text-red-200 whitespace-pre-wrap break-all max-h-40 overflow-y-auto">{render.status.error}{render.log ? `\n${render.log}` : ''}</pre>
            )}
            {!running && report && (
              <div className="px-1 space-y-1">
                <details>
                  <summary className={`cursor-pointer ${badChecks.length ? 'text-red-300' : 'text-emerald-400'}`}>
                    入稿データの点検 {report.checks.length - badChecks.length} / {report.checks.length} ○{badChecks.length ? `(× ${badChecks.map(c => c.name).join('・')})` : ''}
                  </summary>
                  <div className="mt-1 space-y-0.5">
                    {report.checks.map(c => (
                      <div key={c.name} className="flex gap-2">
                        <span className={c.ok ? 'text-emerald-400' : 'text-red-400'}>{c.ok ? '○' : '×'}</span>
                        <span className="text-zinc-300 flex-shrink-0">{c.name}</span>
                        <span className="text-zinc-500 break-all">{c.detail}</span>
                      </div>
                    ))}
                  </div>
                </details>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-zinc-400">
                  <span>ダウンロード:</span>
                  {OUT_FILES.filter(([f]) => report.files?.[f]).map(([f, label]) => (
                    <a key={f} href={`/api/books/${slug}/out/${f}?download=1`} className="text-purple-300 hover:text-purple-200 underline">{label}({mb(report.files[f])})</a>
                  ))}
                  {report.png && detail && <span className="text-zinc-500">PNG は <span className="font-mono">{detail.folder}/out/png/</span></span>}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
