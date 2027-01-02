import { JobProgressPill } from './components/JobProgressPill'
import { useState, useEffect, useCallback, lazy, Suspense } from 'react'
import { Sidebar } from './components/Sidebar'
import { ProjectView } from './pages/ProjectView'
import { GpuStatusBar } from './components/GpuStatusBar'
import { BackupStatusBadges } from './components/BackupStatusBadges'
import { CollabToasts } from './components/CollabToasts'
import { MobileNotice } from './components/MobileNotice'
import { BrandLogo } from './components/BrandLogo'
import { SettingsModal } from './components/SettingsModal'
import { InspectOverlay } from './components/InspectOverlay'
import { useUIStore } from './store/uiStore'
import { CAPTURE } from './capture'

// 編集以外の画面は開いた時に読み込む(コード分割)。既定の編集画面が最初に必要とするJSから
// pixi.js(コンパニオン)や xterm(ターミナル)を外し、初期ロードを軽くする。
const TerminalPanel     = lazy(() => import('./components/Terminal/TerminalPanel').then(m => ({ default: m.TerminalPanel })))
const CompanionView     = lazy(() => import('./companion/CompanionView').then(m => ({ default: m.CompanionView })))
const MusicStudio       = lazy(() => import('./components/Music/MusicStudio').then(m => ({ default: m.MusicStudio })))
const CompositionStudio = lazy(() => import('./components/Composition/CompositionStudio').then(m => ({ default: m.CompositionStudio })))
const AiModeView        = lazy(() => import('./components/AiMode/AiModeView').then(m => ({ default: m.AiModeView })))
const PuppetStudioView  = lazy(() => import('./components/PuppetStudio/PuppetStudioView').then(m => ({ default: m.PuppetStudioView })))
const LoraLab           = lazy(() => import('./components/Lora/LoraLab').then(m => ({ default: m.LoraLab })))
const BookStudio        = lazy(() => import('./components/Book/BookStudio').then(m => ({ default: m.BookStudio })))
const SiteStudio        = lazy(() => import('./components/Site/SiteStudio').then(m => ({ default: m.SiteStudio })))
const MeishiStudio      = lazy(() => import('./components/Meishi/MeishiStudio').then(m => ({ default: m.MeishiStudio })))
const IllustStudio      = lazy(() => import('./components/Illust/IllustStudio').then(m => ({ default: m.IllustStudio })))

const AppFallback = () => (
  <div className="flex flex-1 items-center justify-center text-xs text-zinc-500">読み込み中…</div>
)

const MIN_TERM_H  = 160
const MAX_TERM_H  = 600
const DEFAULT_H   = 280

// 埋め込みターミナルUIは一時的に非表示（コードはアーカイブとして保持）。
// 復活させるには true に戻す（バックエンドのIP制限/--no-terminal も併用可）。
const TERMINAL_UI_ENABLED = false

function App() {
  const [termOpen,  setTermOpen]  = useState(false)
  const [termH,     setTermH]     = useState(DEFAULT_H)
  // The embedded terminal can be disabled server-side (KYCHAPOGAS_DISABLE_TERMINAL)
  // so shared collaborators can't get a host shell.
  const [termBackendEnabled, setTermEnabled] = useState(true)
  const termEnabled = TERMINAL_UI_ENABLED && termBackendEnabled

  useEffect(() => {
    if (!TERMINAL_UI_ENABLED) return
    fetch('/api/health')
      .then(r => r.json())
      .then(d => setTermEnabled(d.terminal_enabled !== false))
      .catch(() => { /* keep default */ })
  }, [])

  // Auto-apply UI updates: poll the build id and soft-reload when it changes
  // (so improvements appear without a manual hard reload).
  useEffect(() => {
    if (CAPTURE) return          // 🎥 撮影中に新しいビルドで読み直されると絵が飛ぶ
    let initial: string | null = null
    let reloading = false
    const check = async () => {
      try {
        const { build } = await (await fetch('/api/build-id', { cache: 'no-store' })).json()
        if (!build) return
        if (initial === null) { initial = build; return }
        if (build !== initial && !reloading) {
          reloading = true
          useUIStore.getState().pushToast('新しいバージョンを読み込みます…', 'info')
          setTimeout(() => location.reload(), 900)
        }
      } catch { /* ignore */ }
    }
    const t = setInterval(() => { if (document.visibilityState === 'visible') check() }, 10000)
    check()
    return () => clearInterval(t)
  }, [])

  // Ctrl+` to toggle terminal (same as VS Code) — only when enabled
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === '`') {
        e.preventDefault()
        if (termEnabled) setTermOpen(v => !v)
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [termEnabled])

  // Drag divider to resize terminal height
  const handleDividerDrag = useCallback((e: React.MouseEvent) => {
    e.preventDefault()
    const startY = e.clientY
    const startH = termH

    const onMove = (ev: MouseEvent) => {
      const dy = startY - ev.clientY   // drag up = bigger terminal
      setTermH(Math.max(MIN_TERM_H, Math.min(MAX_TERM_H, startH + dy)))
    }
    const onUp = () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }, [termH])

  const navOpen    = useUIStore(s => s.navOpen)
  const panelOpen  = useUIStore(s => s.panelOpen)
  const toggleNav  = useUIStore(s => s.toggleNav)
  const togglePanel = useUIStore(s => s.togglePanel)
  const closeDrawers = useUIStore(s => s.closeDrawers)

  // Platform: one app active at a time (video editor / AI companion …)
  const [activeApp, setActiveApp] = useState<'editor' | 'companion' | 'music' | 'compose' | 'lora' | 'ai' | 'studio' | 'book' | 'site' | 'meishi' | 'illust'>('editor')
  const [showSettings, setShowSettings] = useState(false)
  const inspectMode = useUIStore(s => s.inspectMode)
  const setInspectMode = useUIStore(s => s.setInspectMode)
  const APPS = [
    { id: 'editor' as const, label: '🎬 編集' },
    { id: 'ai' as const, label: '🤖 AI' },
    { id: 'compose' as const, label: '📝 構成' },
    { id: 'music' as const, label: '🎵 音楽' },
    { id: 'lora' as const, label: '🧪 LoRA' },
    { id: 'companion' as const, label: '🎭 コンパニオン' },
    { id: 'studio' as const, label: '🎎 スタジオ' },
    { id: 'book' as const, label: '📖 同人誌' },
    { id: 'site' as const, label: '🌐 HP' },
    { id: 'meishi' as const, label: '🪪 名刺' },
    { id: 'illust' as const, label: '🎴 イラスト' },
  ]

  return (
    <div className="app-root flex flex-col h-screen bg-zinc-950 text-zinc-100 overflow-hidden">
      {/* GPU / VRAM status bar(モバイルでは非表示にして縦を節約) */}
      <div className="max-sm:hidden [@media(max-height:500px)_and_(pointer:coarse)]:hidden flex items-stretch bg-zinc-900"><div className="flex-1 min-w-0"><GpuStatusBar /></div><BackupStatusBadges /></div>

      {/* App launcher — one app active at a time.
          スマホ幅では絵文字のみ(アクティブタブだけラベル表示)+横スクロールで視認性を確保 */}
      <div className="flex items-center gap-1 px-2 py-1 border-b border-zinc-800 bg-zinc-950 flex-shrink-0 overflow-x-auto">
        {APPS.map(a => {
          const [emoji, ...rest] = a.label.split(' ')
          const text = rest.join(' ')
          const active = activeApp === a.id
          return (
            <button
              key={a.id}
              onClick={() => setActiveApp(a.id)}
              className={`flex-shrink-0 text-[11px] px-2 sm:px-2.5 py-1.5 sm:py-1 rounded transition-colors ${
                active ? 'bg-purple-800 text-purple-100' : 'text-zinc-400 hover:bg-zinc-800'
              }`}
              title={text}
            >
              <span className="text-[13px] sm:text-[11px]">{emoji}</span>
              <span className={active ? 'inline ml-1' : 'hidden sm:inline sm:ml-1'}>{text}</span>
            </button>
          )
        })}
        <span className="ml-auto flex items-center gap-2 max-sm:sticky max-sm:right-0 max-sm:bg-zinc-950 max-sm:pl-1">
          {/* スマホ幅: 下の段にもロゴがあるので、ここでは出さない(⚙ が画面の外へ押し出されていた) */}
          <span className="contents max-sm:hidden"><BrandLogo className="text-[10px] font-bold tracking-widest text-purple-400/70" /></span>
          <button
            onClick={() => setInspectMode(!inspectMode)}
            className={`px-2 text-lg leading-none rounded ${inspectMode ? 'bg-sky-600' : 'hover:bg-zinc-700'}`}
            title="UIインスペクトモード — クリックした要素をAIと共有"
          >🎯</button>
          <button
            onClick={() => setShowSettings(true)}
            className="text-zinc-400 hover:text-zinc-100 text-sm px-1"
            title="設定（APIキー・プロバイダ・エンジン）"
            aria-label="設定"
          >⚙</button>
        </span>
      </div>

      {showSettings && <SettingsModal onClose={() => setShowSettings(false)} />}
      <InspectOverlay />

      {/* Collaboration join/leave toasts */}
      {!CAPTURE && <CollabToasts />}

      {/* Small-screen guidance */}
      <MobileNotice />

      {/* Mobile/tablet top bar — drawer toggles (hidden on lg where panels are inline) */}
      <div className="lg:hidden flex items-center gap-2 px-2 py-1.5 border-b border-zinc-800 bg-zinc-900 flex-shrink-0">
        <button
          onClick={toggleNav}
          className="px-2 py-1 rounded text-zinc-300 hover:bg-zinc-800 text-lg leading-none"
          title="プロジェクト一覧"
          aria-label="プロジェクト一覧"
        >☰</button>
        <BrandLogo className="text-xs font-bold tracking-widest text-purple-400" />
        <button
          onClick={togglePanel}
          className="ml-auto px-2 py-1 rounded text-zinc-300 hover:bg-zinc-800"
          title="アセット / 生成 / ジョブ"
          aria-label="アセット / 生成 / ジョブ"
        >✨</button>
      </div>

      {/* Main area — the active app */}
      <Suspense fallback={<AppFallback />}>
      {activeApp === 'companion' ? (
        <div className="flex flex-1 min-h-0">
          <CompanionView />
        </div>
      ) : activeApp === 'music' ? (
        <MusicStudio />
      ) : activeApp === 'compose' ? (
        <CompositionStudio />
      ) : activeApp === 'lora' ? (
        <LoraLab />
      ) : activeApp === 'ai' ? (
        <AiModeView />
      ) : activeApp === 'studio' ? (
        <PuppetStudioView />
      ) : activeApp === 'book' ? (
        <BookStudio />
      ) : activeApp === 'site' ? (
        <SiteStudio />
      ) : activeApp === 'meishi' ? (
        <MeishiStudio />
      ) : activeApp === 'illust' ? (
        <IllustStudio />
      ) : (
        <div className="flex flex-1 min-h-0 relative">
          {/* Backdrop behind the mobile drawers */}
          {(navOpen || panelOpen) && (
            <div
              className="lg:hidden fixed inset-0 bg-black/50 z-40"
              onClick={closeDrawers}
            />
          )}
          <Sidebar
            onOpenTerminal={() => termEnabled && setTermOpen(v => !v)}
            termOpen={termOpen}
            terminalEnabled={termEnabled}
          />
          <ProjectView />
        </div>
      )}
      </Suspense>

      {/* Bottom terminal drawer */}
      {termOpen && termEnabled && (
        <>
          {/* Drag handle */}
          <div
            className="h-1.5 flex-shrink-0 bg-zinc-800 hover:bg-purple-700 cursor-row-resize transition-colors"
            onMouseDown={handleDividerDrag}
            title="ターミナルの高さを調整"
          />

          {/* Terminal container */}
          <div
            className="flex flex-col flex-shrink-0 border-t border-zinc-800"
            style={{ height: termH }}
          >
            {/* Terminal toolbar */}
            <div className="flex items-center gap-2 px-3 py-1.5 bg-zinc-900 border-b border-zinc-800 flex-shrink-0">
              <span className="text-xs text-zinc-400 font-mono">
                Terminal
                <span className="text-zinc-600 ml-2 text-[10px]">
                  claude auth — ログイン　claude — Claude Code起動
                </span>
              </span>
              <div className="ml-auto flex items-center gap-1">
                <span className="text-[10px] text-zinc-600">Ctrl+`</span>
                <button
                  onClick={() => setTermOpen(false)}
                  className="ml-2 text-zinc-500 hover:text-zinc-200 text-sm w-5 h-5 flex items-center justify-center"
                  title="ターミナルを閉じる"
                >✕</button>
              </div>
            </div>

            {/* xterm.js mount point */}
            <div className="flex-1 min-h-0">
              <Suspense fallback={null}><TerminalPanel visible={termOpen} /></Suspense>
            </div>
          </div>
        </>
      )}
      {!CAPTURE && <JobProgressPill />}
    </div>
  )
}

export default App
