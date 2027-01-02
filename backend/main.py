import asyncio
import logging
import os
from pathlib import Path

import httpx
from fastapi import FastAPI, WebSocket, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager

from app.db.database import create_db_and_tables
from app.routers import (projects, assets, tracks, clips, jobs, generation, llm, system,
                         analysis, puppet, companion, settings as settings_router, engines as engines_router,
                         mad as mad_router, inspect as inspect_router, comments as comments_router,
                         music as music_router, lora as lora_router)
from app.routers import rain as rain_router   # 🌧 雨フィルター(app/services/rain_fx.py)
from app.routers import satsuei as satsuei_router   # 🎬 撮影レイヤー(app/services/satsuei_fx.py)
from app.routers import library as library_router   # 📚 共有素材ライブラリ(app/services/library_cuts.py)
from app.routers import credits as credits_router   # 🔤 字幕クリップ(app/services/credit_fx.py)
from app.services import job_runner

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("main")

TERMINAL_HOST = os.getenv("TERMINAL_HOST", "127.0.0.1")
TERMINAL_PORT = os.getenv("TERMINAL_PORT", "8765")
FRONTEND_DIST = Path(__file__).parent.parent / "frontend" / "dist"

# The embedded terminal gives a real shell on the host, so it is gated by the
# request's SOURCE IP (which Tailscale enforces — peers cannot spoof it). The
# app's display names are user-chosen and must NOT be used for this.
#
#   KYCHAPOGAS_DISABLE_TERMINAL=1   → terminal OFF for everyone (hard kill).
#   ADMIN_TERMINAL_IPS=100.x,...    → terminal ONLY from these IPs (+ loopback).
#                                     The admin's own Tailscale IP(s); invited
#                                     collaborators get a different IP → no terminal.
#   (neither set)                   → terminal allowed for all (solo mode).
#
# See docs/collaborator-invite-tailscale.md.
TERMINAL_DISABLED = os.getenv("KYCHAPOGAS_DISABLE_TERMINAL", "").lower() in ("1", "true", "yes", "on")
ADMIN_TERMINAL_IPS = {ip.strip() for ip in os.getenv("ADMIN_TERMINAL_IPS", "").split(",") if ip.strip()}
_LOOPBACK = {"127.0.0.1", "::1", "localhost", None, ""}


def terminal_allowed(ip: str | None) -> bool:
    if TERMINAL_DISABLED:
        return False
    if not ADMIN_TERMINAL_IPS:
        return True                      # solo mode — no collaborators configured
    return ip in ADMIN_TERMINAL_IPS or ip in _LOOPBACK


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_db_and_tables()
    from app.services.collab import set_loop
    set_loop(asyncio.get_running_loop())   # enable sync→async edit broadcasts
    runner_task = asyncio.create_task(job_runner.run_forever())
    from app.services import night_batch
    night_batch.ensure_started()   # 🌙夜間バッチ常駐ループ(state.runningでON/OFF)
    yield
    runner_task.cancel()
    try:
        await runner_task
    except asyncio.CancelledError:
        pass


app = FastAPI(
    title="KyChaPoGaS API",
    description="A MAD Video Creation Studio — backend API",
    version="0.1.0",
    lifespan=lifespan,
    redirect_slashes=False,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
# JSON/JSバンドルの転送量を数分の1に。SSEはgzipバッファでイベントが届かなくなるため除外。
# 動画/画像/音声/バイナリ(Content-Typeで判定)も除外: 圧縮率ゼロでCPUだけ食い、
# 206 Range応答のContent-Lengthが消えてシークが重くなる(実測: 6MB動画 0.005s→0.14s)。
from starlette.middleware.gzip import GZipMiddleware, GZipResponder  # noqa: E402
from starlette.datastructures import Headers as _Headers  # noqa: E402

_GZIP_TYPES = ("application/json", "text/", "application/javascript",
               "application/xml", "image/svg+xml", "application/wasm")


class _TypedGZipResponder(GZipResponder):
    async def send_with_gzip(self, message):
        if message["type"] == "http.response.start":
            ctype = _Headers(raw=message["headers"]).get("content-type", "")
            if not ctype.startswith(_GZIP_TYPES):
                # 親クラスの「既にContent-Encodingあり」経路 = 無加工で素通し
                self.initial_message = message
                self.content_encoding_set = True
                return
        await super().send_with_gzip(message)


class SelectiveGZipMiddleware(GZipMiddleware):
    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if path.endswith("/stream/sse") or path.endswith("/gpu/stream"):
            await self.app(scope, receive, send)
            return
        if "gzip" not in _Headers(scope=scope).get("Accept-Encoding", ""):
            await self.app(scope, receive, send)
            return
        await _TypedGZipResponder(self.app, self.minimum_size,
                                  compresslevel=self.compresslevel)(scope, receive, send)


app.add_middleware(SelectiveGZipMiddleware, minimum_size=1024, compresslevel=6)

app.include_router(projects.router, prefix="/api")
app.include_router(assets.router, prefix="/api")
app.include_router(tracks.router, prefix="/api")
app.include_router(clips.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(generation.router, prefix="/api")
app.include_router(llm.router, prefix="/api")
app.include_router(system.router, prefix="/api")
app.include_router(analysis.router, prefix="/api")
app.include_router(puppet.router, prefix="/api")
app.include_router(companion.router, prefix="/api")
app.include_router(settings_router.router, prefix="/api")
app.include_router(engines_router.router, prefix="/api")
app.include_router(mad_router.router, prefix="/api")
app.include_router(inspect_router.router, prefix="/api")
app.include_router(comments_router.router, prefix="/api")
app.include_router(music_router.router, prefix="/api")
app.include_router(lora_router.router, prefix="/api")
app.include_router(rain_router.router, prefix="/api")
app.include_router(satsuei_router.router, prefix="/api")
app.include_router(library_router.router, prefix="/api")
app.include_router(credits_router.router, prefix="/api")
from app.routers import comps as comps_router  # noqa: E402
app.include_router(comps_router.router, prefix="/api")
from app.routers import books as books_router  # noqa: E402
app.include_router(books_router.router, prefix="/api")
from app.routers import sites as sites_router  # noqa: E402
app.include_router(sites_router.router, prefix="/api")
from app.routers import meishi as meishi_router  # noqa: E402
app.include_router(meishi_router.router, prefix="/api")
from app.routers import illust as illust_router  # noqa: E402
app.include_router(illust_router.router, prefix="/api")
from app.routers import backup_status as backup_status_router  # noqa: E402  🛟 控えの札
app.include_router(backup_status_router.router, prefix="/api")


@app.get("/api/build-id")
def build_id():
    """Current frontend build id (the hashed JS filename) — changes on every rebuild.
    The client polls this and auto-reloads when it changes, so UI updates apply
    without a manual hard reload."""
    import re
    try:
        html = (FRONTEND_DIST / "index.html").read_text(encoding="utf-8")
        m = re.search(r"/assets/(index-[^\"']+\.js)", html)
        return {"build": m.group(1) if m else "dev"}
    except Exception:
        return {"build": "dev"}


@app.get("/api/ops/recent")
def ops_recent(project_id: int, limit: int = 50):
    """Recent timeline edits (user + AI), newest first — lets an assistant see
    what the user has been doing on the timeline."""
    from sqlmodel import Session
    from app.db.database import engine
    from app.services import command_api
    with Session(engine) as session:
        return command_api.get_recent_operations(project_id, session, limit)


@app.get("/api/health")
def health(request: Request):
    return {
        "status": "ok", "app": "KyChaPoGaS",
        "terminal_enabled": terminal_allowed(request.client.host if request.client else None),
    }


# ── Terminal proxy (so the app works on a single port in production) ──────────
# The embedded terminal connects to /terminal-health and /ws/terminal on the same
# origin. In dev these are proxied by Vite; in production FastAPI forwards them to
# the node-pty terminal server.

@app.get("/terminal-health")
async def terminal_health(request: Request):
    if not terminal_allowed(request.client.host if request.client else None):
        return JSONResponse({"status": "disabled"}, status_code=503)
    try:
        async with httpx.AsyncClient(timeout=3.0) as c:
            r = await c.get(f"http://{TERMINAL_HOST}:{TERMINAL_PORT}/health")
            return Response(content=r.content, status_code=r.status_code,
                            media_type=r.headers.get("content-type", "application/json"))
    except Exception:
        return JSONResponse({"status": "down"}, status_code=503)


@app.websocket("/ws/terminal")
async def ws_terminal(client: WebSocket):
    import websockets

    await client.accept()
    if not terminal_allowed(client.client.host if client.client else None):
        await client.close(code=1008)   # policy violation — terminal not allowed for this IP
        return
    qs = client.scope.get("query_string", b"").decode()
    upstream_url = f"ws://{TERMINAL_HOST}:{TERMINAL_PORT}/ws/terminal" + (f"?{qs}" if qs else "")
    try:
        async with websockets.connect(upstream_url, max_size=None) as upstream:
            async def client_to_upstream():
                try:
                    while True:
                        msg = await client.receive()
                        if msg.get("type") == "websocket.disconnect":
                            break
                        if msg.get("text") is not None:
                            await upstream.send(msg["text"])
                        elif msg.get("bytes") is not None:
                            await upstream.send(msg["bytes"])
                except Exception:
                    pass

            async def upstream_to_client():
                try:
                    async for data in upstream:
                        if isinstance(data, (bytes, bytearray)):
                            await client.send_bytes(data)
                        else:
                            await client.send_text(data)
                except Exception:
                    pass

            await asyncio.gather(client_to_upstream(), upstream_to_client())
    except Exception as e:
        log.info(f"terminal proxy ended: {e}")
    finally:
        try:
            await client.close()
        except Exception:
            pass


# ── Realtime collaboration (presence) ────────────────────────────────────────

@app.websocket("/ws/collab")
async def ws_collab(ws: WebSocket):
    from urllib.parse import parse_qs
    from app.services.collab import collab, Member

    await ws.accept()
    qs = parse_qs(ws.scope.get("query_string", b"").decode())
    try:
        project_id = int(qs.get("project_id", ["0"])[0])
    except ValueError:
        await ws.close()
        return
    client_id = qs.get("id", [""])[0] or f"c{id(ws)}"
    user = {
        "id": client_id,
        "name": (qs.get("name", ["Guest"])[0] or "Guest")[:40],
        "color": qs.get("color", ["#888"])[0][:9],
    }
    member = Member(client_id=client_id, ws=ws, user=user)

    others = await collab.connect(project_id, member)
    await ws.send_json({"type": "roster", "you": user, "users": others})
    await collab.broadcast(project_id, {"type": "join", "user": user}, exclude=client_id)

    try:
        while True:
            msg = await ws.receive_json()
            if msg.get("type") == "presence":
                presence = {
                    "frame": msg.get("frame"),
                    "selected_clip_id": msg.get("selected_clip_id"),
                    "editing_clip_id": msg.get("editing_clip_id"),
                    "cursor": msg.get("cursor"),
                }
                collab.update_presence(project_id, client_id, presence)
                await collab.broadcast(
                    project_id,
                    {"type": "presence", "id": client_id, "user": user, "presence": presence},
                    exclude=client_id,
                )
            elif msg.get("type") == "edit":
                # A timeline mutation was committed by this client. Tell others to
                # re-sync from the server (SQLite is the source of truth).
                await collab.broadcast(
                    project_id,
                    {"type": "edit", "by": user.get("name")},
                    exclude=client_id,
                )
    except Exception:
        pass
    finally:
        await collab.disconnect(project_id, client_id)
        await collab.broadcast(project_id, {"type": "leave", "id": client_id})


# ── Serve the built frontend (production single-port deployment) ─────────────
# Registered LAST so /api/* and the terminal routes take precedence. When the
# frontend hasn't been built (dev), this is skipped and Vite serves the UI.
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
    log.info(f"Serving built frontend from {FRONTEND_DIST}")
else:
    log.info("frontend/dist not found — run `npm run build` for single-port serving")
