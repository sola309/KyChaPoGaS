import { useEffect, useRef, useState } from 'react'

/**
 * 🌐 HP のプレビュー。backend が書き出しと同じ部品(tools/site-kit/render.py)で組んだ HTML を iframe(srcdoc)に入れる。
 * 組み直しで白くならないよう、iframe を 2 枚持ち、裏で読み終えてから入れ替える(📖 同人誌 の BookPreview と同じ考え方)。
 * 中のリンクを押すと、その iframe は /api/sites/<名前>/view/… (保存してある中身)へ進む。
 */
export function SitePreview({ html, width, onNavigate }: {
  html: string | null
  width: 'pc' | 'sp'
  onNavigate?: (path: string) => void
}) {
  const [front, setFront] = useState(0)
  const frontRef = useRef(0)
  const pending = useRef<string | null>(null)   // 裏の iframe に入れて、読み終えるのを待っている HTML
  const scroll = useRef(0)
  const frames = useRef<(HTMLIFrameElement | null)[]>([null, null])

  // 新しい HTML は裏の iframe に入れる(読み終えたら onLoad で表と入れ替える)
  useEffect(() => {
    if (html == null) return
    const f = frontRef.current
    try { scroll.current = frames.current[f]?.contentWindow?.scrollY ?? 0 } catch { /* 読めなくても続ける */ }
    pending.current = html
    frames.current[1 - f]?.setAttribute('srcdoc', html)
  }, [html])

  function loaded(i: number) {
    const el = frames.current[i]
    const w = el?.contentWindow
    if (!el || !w) return
    // 裏で読み終えた物を表にする。前と同じ位置までスクロールしておく(打つたびに上へ戻らないように)
    if (i !== frontRef.current && pending.current != null && el.srcdoc === pending.current) {
      try { w.scrollTo(0, scroll.current) } catch { /* 同上 */ }
      pending.current = null
      frontRef.current = i
      setFront(i)
    }
    // 中のリンクで進んだときは、行き先の住所を親へ知らせる
    try {
      const p = decodeURIComponent(w.location.pathname)
      const m = p.match(/^\/api\/sites\/[^/]+\/view(\/.*)?$/)
      if (m && onNavigate) onNavigate((m[1] ?? '/').replace(/\/$/, '') || '/')
    } catch { /* about:srcdoc など */ }
  }

  return (
    <div className="relative flex-1 min-h-0 overflow-auto bg-[#08060a] flex justify-center">
      <div className="relative h-full" style={{ width: width === 'sp' ? 390 : '100%', maxWidth: '100%' }}>
        {[0, 1].map(i => (
          <iframe key={i} ref={n => { frames.current[i] = n }} title={`HP のプレビュー ${i + 1}`} onLoad={() => loaded(i)}
            className={`absolute inset-0 w-full h-full border-0 bg-[#0d090b] ${i === front ? '' : 'invisible'} ${width === 'sp' ? 'border-x border-zinc-800' : ''}`} />
        ))}
        {html == null && <div className="absolute inset-0 flex items-center justify-center text-xs text-zinc-500">組んでいます…</div>}
      </div>
    </div>
  )
}
