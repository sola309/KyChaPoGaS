/** 💬 版へのコメント: 読み書きと「いま見ている版」の決め方。保存は backend の /api/comments/<pid>。 */
import { create } from 'zustand'
import { api } from '../../api/client'
import type { Clip, Track } from '../../api/client'

export type ReviewStatus = 'draft' | 'open' | 'doing' | 'resolved' | 'ok' | 'again' | 'wontfix'
export interface Region { x: number; y: number; w: number; h: number }
export interface ReviewComment {
  id: number; t_sec: number; text: string; status: ReviewStatus; ts?: string
  frame?: number | null; frame_end?: number | null; region?: Region | null
  version?: string | null; clip_id?: number | null; asset_id?: number | null
  shot_id?: string | null; author?: string
  reply?: string | null; fixed_in?: string | null; prev_id?: number | null
}
export interface ReviewVersion { label: string; track_id: number; clip_id: number; asset_id: number; ts: string }

export const STATUS_LABEL: Record<ReviewStatus, string> = {
  draft: '下書き', open: '未対応', doing: '対応中', resolved: '直した', ok: 'OK', again: 'まだ → 次へ', wontfix: '見送り',
}
export const STATUS_COLOR: Record<ReviewStatus, string> = {
  draft: '#a1a1aa', open: '#fbbf24', doing: '#38bdf8', resolved: '#4ade80', ok: '#15803d', again: '#fb7185', wontfix: '#52525b',
}
/** まだ手が要る物(新しい版へ引き継いで見せる) */
export const isPending = (c: ReviewComment) => c.status === 'open' || c.status === 'doing'

interface ReviewState {
  pid: number | null
  comments: ReviewComment[]
  versions: ReviewVersion[]
  on: boolean                 // コメントを書く帯を出しているか
  selected: number | null
  filter: string | null       // 見る版(null = いま見ている版)
  region: Region | null       // 書きかけのコメントの範囲
  prev: ReviewComment | null  // 「まだ」の相手
  load: (pid: number) => Promise<void>
  setOn: (on: boolean) => void
  select: (id: number | null) => void
  setFilter: (v: string | null) => void
  setRegion: (r: Region | null) => void
  again: (c: ReviewComment | null) => void
  add: (body: Record<string, unknown>) => Promise<void>
  patch: (id: number, body: Record<string, unknown>) => Promise<void>
  submit: () => Promise<ReviewComment[]>
  addVersion: (v: Omit<ReviewVersion, 'ts'>) => Promise<void>
}

export const useReviewStore = create<ReviewState>((set, get) => ({
  pid: null, comments: [], versions: [], on: false, selected: null, filter: null, region: null, prev: null,
  load: async pid => {
    if (get().pid !== pid) set({ pid, comments: [], versions: [], selected: null, filter: null, region: null, prev: null })
    const [c, v] = await Promise.all([
      api.get<ReviewComment[]>(`/comments/${pid}`), api.get<ReviewVersion[]>(`/comments/${pid}/versions`),
    ])
    if (get().pid === pid) set({ comments: c.data, versions: v.data })
  },
  setOn: on => set(on ? { on } : { on, region: null, prev: null }),
  select: selected => set({ selected }),
  setFilter: filter => set({ filter, selected: null }),
  setRegion: region => set({ region }),
  again: prev => set(prev ? { prev, on: true, region: prev.region ?? null } : { prev, region: null }),
  add: async body => {
    const pid = get().pid
    if (pid == null) return
    const { data } = await api.post<ReviewComment>(`/comments/${pid}`, body)
    set({ region: null, prev: null, selected: data.id })
    await get().load(pid)
  },
  patch: async (id, body) => {
    const pid = get().pid
    if (pid == null) return
    await api.patch(`/comments/${pid}/${id}`, body)
    await get().load(pid)
  },
  submit: async () => {
    const pid = get().pid
    if (pid == null) return []
    const { data } = await api.post<ReviewComment[]>(`/comments/${pid}/submit`)
    await get().load(pid)
    return data
  },
  addVersion: async v => {
    const pid = get().pid
    if (pid == null) return
    await api.post(`/comments/${pid}/versions`, v)
    await get().load(pid)
  },
}))

/** いま画面の一番上に見えている映像クリップ(版の判定・コメントの相手) */
export function topClip(tracks: Track[], clips: Clip[], frame: number, previewHidden: number[]): Clip | null {
  const order = tracks
    .filter(t => t.track_type === 'video' && !t.hidden && !previewHidden.includes(t.id))
    .sort((a, b) => a.order - b.order)
  for (const t of order) {
    const c = clips.find(x => x.track_id === t.id && x.asset_id != null
      && x.start_frame <= frame && frame < x.start_frame + x.duration_frames)
    if (c) return c
  }
  return null
}

/** いま見ている版: 見えているトラックにある版のうち、いちばん新しい物 */
export function currentVersion(versions: ReviewVersion[], tracks: Track[], previewHidden: number[]): ReviewVersion | null {
  const visible = new Set(tracks.filter(t => !t.hidden && !previewHidden.includes(t.id)).map(t => t.id))
  return [...versions].reverse().find(v => visible.has(v.track_id)) ?? null
}

/** 一覧と印に出すコメント: その版の物 + 前の版でまだ終わっていない物。版の無い物(ショット編集の指示など)も出す */
export function shownComments(comments: ReviewComment[], versions: ReviewVersion[], label: string | null): ReviewComment[] {
  const at = versions.findIndex(v => v.label === label)
  return comments.filter(c => {
    if (!c.version || label == null || c.version === label) return true
    const i = versions.findIndex(v => v.label === c.version)
    return isPending(c) && i >= 0 && i < at
  })
}

/** 同じ所への注文を古い順に並べる(前へ prev_id をたどり、後ろへも伸ばす) */
export function chainOf(comments: ReviewComment[], c: ReviewComment): ReviewComment[] {
  const byId = new Map(comments.map(x => [x.id, x]))
  const seen = new Set([c.id])
  const out = [c]
  for (let p = c.prev_id; p != null && !seen.has(p) && byId.has(p); p = byId.get(p)!.prev_id) { seen.add(p); out.unshift(byId.get(p)!) }
  for (let n = comments.find(x => x.prev_id === c.id); n && !seen.has(n.id);) {
    seen.add(n.id); out.push(n)
    const id = n.id
    n = comments.find(x => x.prev_id === id)
  }
  return out
}

export const frameOf = (c: ReviewComment, fps: number) => c.frame ?? Math.round(c.t_sec * fps)
/** 場所の見せ方。版への注文でコマの無い物 = 全体への注文 */
export const placeOf = (c: ReviewComment, fps: number) => c.version && c.frame == null ? '全体' : `${frameOf(c, fps)}f`
