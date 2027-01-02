import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react'

/**
 * 📖 本のプレビュー — 組版エンジン(tools/book-kit/engine/page.html)を iframe で開く。
 *  PDF の書き出しも同じページを開くので、ここで見えるページ送りがそのまま刷りになる。
 *  iframe は 2 枚。いつも裏で組み、組み上がってから表と入れ替える(打つたびに白くならない)。
 *  エンジンとのやりとり(postMessage)の決まりは tools/book-kit/README.md。
 */

export interface KitProblem { level: 'error' | 'warn'; where: string; what: string; detail?: string; page?: number }
export interface KitPage { no: number; kind: string; side: 'left' | 'right' }
export interface KitChapter {
  type: string; src: string | null; title: string | null; no: number | null
  start: number; pages: number
  sections: { no: string; title: string; page: number }[]
}
export interface KitReport {
  title: string; total_pages: number; first_page_no: number
  pages: KitPage[]; chapters: KitChapter[]; problems: KitProblem[]
}
export interface BookPreviewHandle { goto: (no: number) => void }

interface Props {
  slug: string
  spread: boolean
  guides: boolean
  fit: boolean
  /** 変わるたびに組み直す(原稿・設定・絵が変わった印) */
  buildKey: number
  /** 仕上がりの寸法 [幅, 高さ] と塗り足し(mm)。画面の幅に合わせる計算に使う */
  trimMm: [number, number]
  bleedMm: number
  /** 保存前の原稿(ファイル名 → 中身)。エンジンが組む直前に聞いてくる */
  getDrafts: () => Record<string, string>
  onReport: (report: KitReport, ms: number) => void
  onPage: (no: number) => void
  onBusy: (busy: boolean) => void
}

interface KitWindow extends Window {
  BookKit?: { goto: (no: number, smooth?: boolean) => boolean; current: () => number | null }
}

const PX_PER_MM = 96 / 25.4
const SIDE_MM = 16          // 紙の左右に残す地の色
const TIMEOUT_MS = 20000

export const BookPreview = forwardRef<BookPreviewHandle, Props>(function BookPreview(p, ref) {
  const f0 = useRef<HTMLIFrameElement>(null)
  const f1 = useRef<HTMLIFrameElement>(null)
  const boxRef = useRef<HTMLDivElement>(null)
  const [srcs, setSrcs] = useState<[string, string]>(['', ''])
  const [front, setFront] = useState<0 | 1>(0)
  const [shown, setShown] = useState(false)     // 1 回でも組み上がったか
  const [error, setError] = useState<string | null>(null)
  const [box, setBox] = useState({ w: 0, h: 0 })

  // 組んでいる最中の様子。描画には使わないので ref に持つ
  const st = useRef({
    front: 0 as 0 | 1, building: false, again: false, waiting: false, seq: 0, t0: 0,
    timer: 0, view: '', shownView: '', page: null as number | null, pendingGoto: null as number | null,
    visible: false,
  })
  const latest = useRef(p)
  useEffect(() => { latest.current = p })

  const win = (i: number) => (i === 0 ? f0 : f1).current?.contentWindow as KitWindow | null | undefined

  const build = useCallback(() => {
    const s = st.current, q = latest.current
    if (s.building) { s.again = true; return }
    if (!s.visible) { s.waiting = true; return }   // 隠れている間は測れない。見えたら組む
    s.building = true; s.waiting = false; s.seq += 1; s.t0 = performance.now()
    s.view = q.spread ? 'spread' : 'single'
    const back = s.front === 0 ? 1 : 0
    const url = `/api/books/kit/engine/page.html?book=${encodeURIComponent(q.slug)}&draft=1&v=${s.seq}`
      + (q.spread ? '&view=spread' : '') + (q.guides ? '&guides=1' : '')
    setSrcs(prev => (back === 0 ? [url, prev[1]] : [prev[0], url]))
    q.onBusy(true)
    window.clearTimeout(s.timer)
    s.timer = window.setTimeout(() => finish('組むのに時間がかかりすぎています(20 秒)'), TIMEOUT_MS)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const finish = useCallback((err: string | null) => {
    const s = st.current
    window.clearTimeout(s.timer)
    s.building = false
    setError(err)
    if (s.again) { s.again = false; build() } else latest.current.onBusy(false)
  }, [build])

  // エンジンからの知らせ
  useEffect(() => {
    const onMsg = (e: MessageEvent) => {
      if (e.origin !== location.origin || !e.data || e.data.source !== 'bookkit') return
      const s = st.current
      const idx = e.source === win(0) ? 0 : e.source === win(1) ? 1 : -1
      if (idx < 0) return
      const back = s.front === 0 ? 1 : 0
      const type = e.data.type as string
      if (type === 'hello') {
        (e.source as Window).postMessage({ source: 'bookstudio', type: 'drafts', files: latest.current.getDrafts() }, location.origin)
      } else if (type === 'page' && idx === s.front) {
        s.page = e.data.page
        latest.current.onPage(e.data.page)
      } else if ((type === 'ready' || type === 'error') && idx === back && s.building) {
        const bw = win(back), fw = win(s.front)
        let current = false
        try { current = new URLSearchParams(bw?.location.search ?? '').get('v') === String(s.seq) } catch { /* 読めなければ古い物として捨てる */ }
        if (!current) return
        if (type === 'error') { finish(String(e.data.error).split('\n')[0]); return }
        // 表で見ていた所を裏に写してから入れ替える
        try {
          if (s.pendingGoto != null) bw?.BookKit?.goto(s.pendingGoto)
          else if (fw && s.shownView === s.view) bw?.scrollTo(fw.scrollX, fw.scrollY)
          else {
            const first = (e.data.report as KitReport | undefined)?.pages[0]?.no
            const no = s.page ?? first
            if (no != null) bw?.BookKit?.goto(no)
          }
        } catch { /* 頭から見せる */ }
        s.pendingGoto = null
        s.front = back; s.shownView = s.view
        setFront(back); setShown(true)
        latest.current.onReport(e.data.report as KitReport, performance.now() - s.t0)
        const cur = bw?.BookKit?.current()
        if (cur != null) { s.page = cur; latest.current.onPage(cur) }
        finish(null)
      }
    }
    window.addEventListener('message', onMsg)
    return () => window.removeEventListener('message', onMsg)
  }, [finish])

  useEffect(() => { build() }, [build, p.buildKey, p.spread, p.guides])
  useEffect(() => () => window.clearTimeout(st.current.timer), [])

  // 入れ物の大きさ(拡大の計算と、見えているかどうか)
  useEffect(() => {
    const el = boxRef.current
    if (!el) return
    const ro = new ResizeObserver(() => {
      const w = el.clientWidth, h = el.clientHeight
      setBox({ w, h })
      st.current.visible = w > 0 && h > 0
      if (st.current.visible && st.current.waiting) build()
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [build])

  // 拡大を切り替えたら、見ていたページへ寄せ直す(100% の見開きは窓より広い)
  useEffect(() => {
    const id = window.setTimeout(() => {
      const s = st.current
      const w = (s.front === 0 ? f0 : f1).current?.contentWindow as KitWindow | null | undefined
      try { if (s.page != null && !s.building) w?.BookKit?.goto(s.page) } catch { /* まだ組めていない */ }
    }, 80)
    return () => window.clearTimeout(id)
  }, [p.fit])

  useImperativeHandle(ref, () => ({
    goto(no: number) {
      const s = st.current
      if (s.building) s.pendingGoto = no          // 組み上がった版もそこから見せる
      try { win(s.front)?.BookKit?.goto(no, true) } catch { /* まだ組めていない */ }
    },
  }), [])

  // 画面の幅に合わせる: iframe を紙の実寸の幅で開き、入れ物に合うように縮める
  const paperPx = ((p.spread ? 2 * p.trimMm[0] : p.trimMm[0]) + 2 * p.bleedMm + SIDE_MM) * PX_PER_MM
  const k = p.fit && box.w > 0 ? Math.min(2, box.w / paperPx) : 1
  const frame = (i: 0 | 1) => (
    <iframe ref={i === 0 ? f0 : f1} src={srcs[i] || undefined} title={i === front ? '本のプレビュー' : '本のプレビュー(組んでいる途中)'}
      className="absolute left-0 top-0 border-0 bg-[#5b5e63]"
      style={{
        width: box.w / k, height: box.h / k, transform: `scale(${k})`, transformOrigin: '0 0',
        opacity: i === front ? 1 : 0, pointerEvents: i === front ? 'auto' : 'none', zIndex: i === front ? 1 : 0,
      }} />
  )

  return (
    <div ref={boxRef} className="relative flex-1 min-h-0 min-w-0 overflow-hidden bg-[#5b5e63]">
      {frame(0)}{frame(1)}
      {!shown && !error && (
        <div className="absolute inset-0 z-10 flex items-center justify-center text-xs text-zinc-300">組んでいます…</div>
      )}
      {error && (
        <div className="absolute left-2 right-2 top-2 z-10 rounded bg-red-950/95 border border-red-800 px-3 py-2 text-xs text-red-200 break-all">
          組めませんでした: {error}
        </div>
      )}
    </div>
  )
})
