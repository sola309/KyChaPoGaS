/**
 * サイドバーのプロジェクト一覧: まとめ(folder)ごとの開け閉め・ドラッグの並べ替え・検索。
 * folder の無い物 = 「進行中」(新しく作った物もここの一番上に出る)。
 * 並びは全員で共通(/api/projects/layout)、開け閉めはこの機械だけで覚える。
 */
import { useEffect, useMemo, useState } from 'react'
import { api } from '../api/client'
import type { Project } from '../api/client'
import { loadPref, savePref } from '../hooks/usePhoneUi'

const ACTIVE = ''                                   // 進行中 = folder なし
const OPEN_KEY = 'kychapogas:projectFoldersOpen'
interface Layout { folders: string[]; order: Record<string, number[]> }
type Drag = { kind: 'project'; id: number } | { kind: 'folder'; name: string }

const readOpen = (): Set<string> => {
  try { return new Set(JSON.parse(loadPref(OPEN_KEY) ?? '[""]') as string[]) } catch { return new Set([ACTIVE]) }
}
/** list の中で item を before の前(null = 最後)へ動かす */
function moveBefore<T>(list: T[], item: T, before: T | null): T[] {
  if (item === before) return list
  const rest = list.filter(x => x !== item)
  const at = before == null ? rest.length : rest.indexOf(before)
  return [...rest.slice(0, at), item, ...rest.slice(at)]
}

export function ProjectList({ projects, activeId, onPick, onChanged }: {
  projects: Project[]; activeId?: number; onPick: (p: Project) => void; onChanged: () => Promise<void>
}) {
  const [layout, setLayout] = useState<Layout>({ folders: [], order: {} })
  const [open, setOpen] = useState<Set<string>>(readOpen)
  const [query, setQuery] = useState('')
  const [drag, setDrag] = useState<Drag | null>(null)
  const [over, setOver] = useState<string | null>(null)

  useEffect(() => { void api.get<Layout>('/projects/layout').then(r => setLayout(r.data)).catch(() => { /* 並びが無くても出す */ }) }, [projects])

  const groups = useMemo(() => {
    const names = [...new Set(projects.map(p => p.folder ?? ACTIVE))]
    const rank = (n: string) => { const i = layout.folders.indexOf(n); return n === ACTIVE ? -1 : i < 0 ? layout.folders.length : i }
    names.sort((a, b) => rank(a) - rank(b))
    return names.map(name => {
      const ids = layout.order[name] ?? []
      // 並びに無い物(新しい物)は上・新しい順
      const pos = (p: Project) => ids.indexOf(p.id)
      const items = projects.filter(p => (p.folder ?? ACTIVE) === name)
        .sort((a, b) => (pos(a) < 0 || pos(b) < 0) && pos(a) !== pos(b) ? (pos(a) < 0 ? -1 : 1) : pos(a) - pos(b) || b.id - a.id)
      return { name, items }
    })
  }, [projects, layout])

  const toggle = (name: string) => setOpen(prev => {
    const n = new Set(prev)
    if (n.has(name)) n.delete(name); else n.add(name)
    savePref(OPEN_KEY, JSON.stringify([...n]))
    return n
  })
  const save = async (next: Layout) => { setLayout(next); await api.put('/projects/layout', next) }

  const dropOn = async (folder: string, before: number | null) => {
    const d = drag
    setDrag(null); setOver(null)
    if (!d) return
    if (d.kind === 'folder') {
      if (folder === ACTIVE || d.name === folder) return       // 進行中はいつも一番上
      await save({ ...layout, folders: moveBefore(groups.map(g => g.name).filter(n => n !== ACTIVE), d.name, folder) })
      return
    }
    const ids = groups.find(g => g.name === folder)?.items.map(p => p.id) ?? []
    const from = projects.find(p => p.id === d.id)?.folder ?? ACTIVE
    if (from !== folder) await api.patch(`/projects/${d.id}`, { folder: folder || null })
    await save({ ...layout, order: { ...layout.order, [folder]: moveBefore(ids.includes(d.id) ? ids : [...ids, d.id], d.id, before) } })
    if (from !== folder) await onChanged()
  }
  const target = (key: string, folder: string, before: number | null) => ({
    onDragOver: (e: React.DragEvent) => { if (drag) { e.preventDefault(); e.stopPropagation(); setOver(key) } },
    onDrop: (e: React.DragEvent) => { e.preventDefault(); e.stopPropagation(); void dropOn(folder, before).catch(() => { /* 知らせは api が出す */ }) },
  })
  const end = () => { setDrag(null); setOver(null) }

  const q = query.trim().toLowerCase()
  const shown = q
    ? groups.map(g => ({ ...g, items: g.items.filter(p => p.name.toLowerCase().includes(q)) })).filter(g => g.items.length)
    : groups

  return (
    <div data-project-list>
      <input value={query} onChange={e => setQuery(e.target.value)} placeholder="🔍 名前で探す" aria-label="プロジェクトを名前で探す"
             onKeyDown={e => { if (e.key === 'Escape') setQuery('') }}
             className="w-full mb-1 bg-zinc-800 text-xs text-white rounded px-2 py-1.5 outline-none border border-zinc-700 focus:border-purple-500" />
      {shown.map(g => {
        const isOpen = !!q || open.has(g.name)
        return (
          <div key={g.name || 'active'} data-folder={g.name}>
            <button type="button" draggable={g.name !== ACTIVE && !q} onClick={() => toggle(g.name)} aria-expanded={isOpen}
                    onDragStart={e => { e.dataTransfer.effectAllowed = 'move'; setDrag({ kind: 'folder', name: g.name }) }} onDragEnd={end}
                    {...target(`f:${g.name}`, g.name, null)}
                    className={`w-full text-left px-2 py-1.5 rounded text-xs flex items-center gap-1.5 hover:bg-zinc-800 ${
                      over === `f:${g.name}` ? 'bg-purple-900/60 text-white' : 'text-zinc-400'}`}>
              <span className="text-[9px]">{isOpen ? '▼' : '▶'}</span>
              <span className="truncate">{g.name || '🎬 進行中'}</span>
              <span className="ml-auto text-[10px] text-zinc-600">{g.items.length}</span>
            </button>
            {isOpen && g.items.map(p => (
              <button key={p.id} type="button" draggable={!q} onClick={() => onPick(p)} title={`${p.name}(project ${p.id})`} data-project={p.id}
                      onDragStart={e => { e.dataTransfer.effectAllowed = 'move'; setDrag({ kind: 'project', id: p.id }) }} onDragEnd={end}
                      {...target(`p:${p.id}`, g.name, p.id)}
                      className={`w-full text-left pl-6 pr-2 py-1.5 rounded text-[13px] truncate transition-colors border-t-2 ${
                        over === `p:${p.id}` && drag?.kind === 'project' ? 'border-purple-400' : 'border-transparent'} ${
                        activeId === p.id ? 'bg-purple-900/50 text-purple-200' : 'text-zinc-300 hover:bg-zinc-800'}`}>
                {p.name}
              </button>
            ))}
          </div>
        )
      })}
      {q && !shown.length && <p className="px-2 py-3 text-xs text-zinc-500">見つかりません</p>}
    </div>
  )
}
