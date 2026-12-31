import { useEffect, useRef, useState } from 'react'

// 🛟 控えの札(GPU の帯の右): プログラム / データ の 2 つ + 最後に復元を確かめた日。
// 中身は毎晩の控えの道具(tools/backup-kit)が書いた結果を /api/backup/status で読むだけ。
// 緑 = 24 時間以内かつ確かめ OK / 黄 = 1〜3 日 / 赤 = 3 日を超えた・失敗・まだ無い。

type Level = 'green' | 'yellow' | 'red'
interface Verify { method?: string; ok?: boolean; detail?: string }
interface GitNow {
  branch: string | null
  uncommitted: { modified: number; untracked: number; deleted: number }
  unpushed: { branch: string; upstream: string | null; ahead: number }[]
  checked_at: string
}
interface DataItem {
  name: string; label: string; level: Level; last_ok_at: string | null; time: string; ok: boolean
  bytes: number | null; files: number | null; transferred_bytes: number | null; dest: string | null
  verify: Verify | null; error: string | null
}
interface BackupStatus {
  program: {
    level: Level; exists: boolean; last_success_at: string | null; last_run_at: string | null; ok: boolean | null
    error: string | null; dest: string | null; commit: string | null; files: number | null; bytes: number | null
    verify: Verify | null; excluded: number; secret_scan: { ok?: boolean; scanned_files?: number; hits: string[] }
    git: GitNow | null
  }
  data: {
    level: Level; exists: boolean; last_success_at: string | null; last_run_at: string | null; ok: boolean | null
    error: string | null; remote: string | null; items: DataItem[]
  }
  restore: { exists: boolean; last_verified_at: string | null; machine: string | null; ok: boolean | null; summary: string | null }
}

const DOT: Record<Level, string> = { green: 'bg-emerald-500', yellow: 'bg-amber-400', red: 'bg-red-500' }
const TEXT: Record<Level, string> = { green: 'text-emerald-300', yellow: 'text-amber-300', red: 'text-red-300' }

function when(ts: string | null | undefined): string {
  if (!ts) return 'まだ無い'
  const d = new Date(ts)
  if (isNaN(d.getTime())) return ts
  const h = (Date.now() - d.getTime()) / 3.6e6
  const md = `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  const ago = h < 1 ? `${Math.max(1, Math.round(h * 60))} 分前` : h < 48 ? `${Math.round(h)} 時間前` : `${Math.round(h / 24)} 日前`
  return `${md}(${ago})`
}

function size(n: number | null | undefined): string {
  if (n == null) return '-'
  const u = ['B', 'KB', 'MB', 'GB', 'TB']
  let i = 0
  let v = n
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++ }
  return i === 0 ? `${v}B` : `${v.toFixed(v < 10 ? 1 : 0)}${u[i]}`
}

function Row({ k, children }: { k: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-2 py-0.5">
      <span className="w-24 flex-shrink-0 text-zinc-500">{k}</span>
      <span className="min-w-0 break-all text-zinc-200">{children}</span>
    </div>
  )
}

function ProgramPanel({ p }: { p: BackupStatus['program'] }) {
  const g = p.git
  const ahead = g?.unpushed.reduce((s, b) => s + b.ahead, 0) ?? 0
  return (
    <div>
      <div className="mb-1 text-[11px] font-medium text-zinc-200">プログラム(git の控えのブランチ)</div>
      <Row k="最後に上がった">{when(p.last_success_at)}</Row>
      {p.last_run_at && p.last_run_at !== p.last_success_at && <Row k="最後に走った">{when(p.last_run_at)}{p.ok === false && ' — 失敗'}</Row>}
      {p.error && <Row k="失敗のわけ"><span className="text-red-300">{p.error}</span></Row>}
      <Row k="送り先">{p.dest ?? '-'}{p.commit && <span className="text-zinc-500"> @{p.commit.slice(0, 9)}</span>}</Row>
      <Row k="中身">{p.files ?? '-'} ファイル・{size(p.bytes)}(中身・VRM の絵などドライブ側へ回した物 {p.excluded} 件)</Row>
      <Row k="確かめ">
        {p.verify ? <span className={p.verify.ok ? 'text-emerald-300' : 'text-red-300'}>{p.verify.ok ? 'OK' : 'NG'} — {p.verify.detail}</span> : '-'}
      </Row>
      <Row k="鍵の点検">
        {p.secret_scan.ok === undefined ? '-' : p.secret_scan.ok
          ? <span className="text-emerald-300">OK({p.secret_scan.scanned_files} ファイル)</span>
          : <span className="text-red-300">見つかった: {p.secret_scan.hits.join(', ')}</span>}
      </Row>
      <div className="mt-2 mb-1 text-[11px] font-medium text-zinc-200">いまの作業ツリー{g && <span className="ml-1 text-[10px] font-normal text-zinc-500">({when(g.checked_at)} に数えた)</span>}</div>
      {g ? (
        <>
          <Row k="ブランチ">{g.branch ?? '(ブランチ外)'}</Row>
          <Row k="未コミット">変更 {g.uncommitted.modified}・未追跡 {g.uncommitted.untracked}・削除 {g.uncommitted.deleted}</Row>
          <Row k="origin に未 push">
            {ahead === 0 ? 'なし' : g.unpushed.map(b => `${b.branch} ${b.ahead} 件`).join('・')}
          </Row>
          <div className="mt-1 text-[10px] text-zinc-500">未コミット・未 push の物も、毎晩の控えのブランチには入っている(作業ブランチはそのまま)。</div>
        </>
      ) : <Row k="">数えられなかった</Row>}
    </div>
  )
}

function DataPanel({ d }: { d: BackupStatus['data'] }) {
  return (
    <div>
      <div className="mb-1 text-[11px] font-medium text-zinc-200">データ(暗号化して Google ドライブ)</div>
      <Row k="最後の控え">{when(d.last_success_at)}</Row>
      {d.last_run_at && d.last_run_at !== d.last_success_at && <Row k="最後に走った">{when(d.last_run_at)}{d.ok === false && ' — 失敗'}</Row>}
      {d.error && <Row k="失敗のわけ"><span className="text-red-300">{d.error}</span></Row>}
      <Row k="送り先">{d.remote ?? '-'}</Row>
      <table className="mt-1.5 w-full border-collapse text-[10px]">
        <thead>
          <tr className="text-zinc-500">
            <th className="py-0.5 pr-1 text-left font-normal">項目</th>
            <th className="py-0.5 pr-1 text-left font-normal">最後の控え</th>
            <th className="py-0.5 pr-1 text-right font-normal">大きさ</th>
            <th className="py-0.5 text-left font-normal">確かめ</th>
          </tr>
        </thead>
        <tbody>
          {d.items.map(it => (
            <tr key={it.name} className="border-t border-zinc-800 align-top" title={it.error ?? it.dest ?? ''}>
              <td className="py-1 pr-1">
                <span className="flex items-start gap-1">
                  <span className={`mt-[3px] h-1.5 w-1.5 flex-shrink-0 rounded-full ${DOT[it.level]}`} />
                  <span className="text-zinc-200">{it.label}</span>
                </span>
              </td>
              <td className={`py-1 pr-1 whitespace-nowrap ${TEXT[it.level]}`}>{when(it.last_ok_at)}</td>
              <td className="py-1 pr-1 text-right whitespace-nowrap text-zinc-300 tabular-nums">
                {size(it.bytes)}<div className="text-zinc-500">{it.files ?? '-'} 件</div>
              </td>
              <td className={`py-1 ${it.ok ? 'text-zinc-400' : 'text-red-300'}`}>{it.ok ? it.verify?.detail : (it.error ?? it.verify?.detail)}</td>
            </tr>
          ))}
          {d.items.length === 0 && <tr><td colSpan={4} className="py-1 text-zinc-500">まだ一度も控えていない</td></tr>}
        </tbody>
      </table>
    </div>
  )
}

export function BackupStatusBadges() {
  const [st, setSt] = useState<BackupStatus | null>(null)
  const [open, setOpen] = useState<'program' | 'data' | null>(null)
  const box = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const load = () => {
      if (document.visibilityState !== 'visible') return
      fetch('/api/backup/status').then(r => (r.ok ? r.json() : null)).then(j => { if (j) setSt(j as BackupStatus) }).catch(() => {})
    }
    load()
    const timer = window.setInterval(load, 60_000)
    document.addEventListener('visibilitychange', load)
    return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', load) }
  }, [])

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(null) }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(null) }
    window.addEventListener('mousedown', onDown)
    window.addEventListener('keydown', onKey)
    return () => { window.removeEventListener('mousedown', onDown); window.removeEventListener('keydown', onKey) }
  }, [open])

  if (!st) return null
  const chip = (id: 'program' | 'data', label: string, level: Level, last: string | null) => (
    <button
      onClick={() => setOpen(open === id ? null : id)}
      className={`flex items-center gap-1 rounded px-1.5 leading-[18px] text-[10px] ${open === id ? 'bg-zinc-700' : 'hover:bg-zinc-800'}`}
      title={`${label}の控え: ${when(last)}(押すと中身)`}
    >
      <span className={`h-2 w-2 rounded-full ${DOT[level]}`} />
      <span className="text-zinc-300">{label}</span>
    </button>
  )
  const r = st.restore
  return (
    <div ref={box} className="relative flex h-6 flex-shrink-0 items-center gap-0.5 border-b border-l border-zinc-800 bg-zinc-900 px-1 select-none">
      <span className="px-1 text-[10px] text-zinc-600">控え</span>
      {chip('program', 'プログラム', st.program.level, st.program.last_success_at)}
      {chip('data', 'データ', st.data.level, st.data.last_success_at)}
      <span
        className={`px-1 text-[10px] tabular-nums ${!r.last_verified_at ? 'text-zinc-600' : r.ok ? 'text-zinc-400' : 'text-red-400'}`}
        title={r.last_verified_at ? `最後に復元を確かめた日: ${when(r.last_verified_at)}・${r.machine ?? ''}${r.summary ? ` — ${r.summary}` : ''}` : '復元はまだ確かめていない'}
      >
        復元 {r.last_verified_at ? (() => { const d = new Date(r.last_verified_at); return `${r.ok ? '' : '失敗 '}${d.getMonth() + 1}/${d.getDate()}` })() : '未'}
      </span>
      {open && (
        <div className="absolute top-6 right-0 z-50 max-h-[75vh] w-[420px] max-w-[95vw] overflow-auto rounded-b border border-zinc-700 bg-zinc-900 p-3 text-[11px] shadow-xl">
          {open === 'program' ? <ProgramPanel p={st.program} /> : <DataPanel d={st.data} />}
          <div className="mt-2 border-t border-zinc-800 pt-1.5 text-[10px] text-zinc-500">
            復元の確かめ: {r.last_verified_at ? `${when(r.last_verified_at)}・${r.machine ?? ''}${r.ok === false ? '(失敗)' : ''}` : 'まだ'}
            {' '}・ 緑 = 24 時間以内に控えて確かめ OK / 黄 = 1〜3 日 / 赤 = 3 日超か失敗
          </div>
        </div>
      )}
    </div>
  )
}
