"""
/api/comments — 版へのコメント(非同期の演出指示キュー).

A comment pins an instruction to a moment in a project: frame/time, the version
(通し) it was written against, an optional region on the picture, optional shot /
object path (Shot Editor). The user drops comments while reviewing; the AI agent
works through open ones and replies. Storage is one JSONL per project:
backend/data/comments/<project_id>.jsonl (one line per comment; later lines with
the same id override earlier ones — append-only). 版の登録は <pid>.versions.json、
書いた時のコマの絵は stills/<pid>/<id>.jpg.

状態: draft(下書き)→ open(未対応)→ doing → resolved(直した)→ ok / again(まだ)
      ほかに wontfix(見送り)・discarded(捨てた下書き。一覧に出さない)
"""
from __future__ import annotations

import fcntl
import json
import logging
import subprocess
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.db.database import get_session
from app.models import Asset, Clip, Project

log = logging.getLogger("comments")
router = APIRouter(prefix="/comments", tags=["comments"])
DIR = Path(__file__).resolve().parent.parent.parent / "data" / "comments"
STATUSES = {"draft", "open", "doing", "resolved", "ok", "again", "wontfix", "discarded"}


def _path(pid: int) -> Path:
    DIR.mkdir(parents=True, exist_ok=True)
    return DIR / f"{pid}.jsonl"


def _load(pid: int) -> dict[int, dict]:
    out: dict[int, dict] = {}
    p = _path(pid)
    if p.exists():
        for line in p.read_text().splitlines():
            if line.strip():
                e = json.loads(line)
                out[e["id"]] = e
    return out


def _append(pid: int, entry: dict) -> None:
    with _path(pid).open("a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


@contextmanager
def _locked(pid: int):
    """番号の決定と追記をひとまとめにする(同時に書いて番号が重なると、片方が上書きで消える)。"""
    with _path(pid).with_suffix(".lock").open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ── 版 ────────────────────────────────────────────────────────────────────────

class Version(BaseModel):
    label: str
    track_id: int
    clip_id: int
    asset_id: int


def _versions_path(pid: int) -> Path:
    DIR.mkdir(parents=True, exist_ok=True)
    return DIR / f"{pid}.versions.json"


def _versions(pid: int) -> list[dict]:
    p = _versions_path(pid)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


@router.get("/{pid}/versions")
def list_versions(pid: int):
    """登録した順(古い → 新しい)。"""
    return _versions(pid)


@router.post("/{pid}/versions", status_code=201)
def add_version(pid: int, v: Version):
    """通しを「版」として登録する。同じ clip は名前・素材を書き換える。"""
    with _locked(pid):
        items = _versions(pid)
        old = next((x for x in items if x["clip_id"] == v.clip_id), None)
        if any(x["label"] == v.label and x is not old for x in items):
            raise HTTPException(409, f"版の名前 {v.label} はもうあります")
        entry = {**v.model_dump(), "ts": old["ts"] if old else _now()}
        items = [entry if x is old else x for x in items] if old else [*items, entry]
        tmp = _versions_path(pid).with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_versions_path(pid))
    return entry


# ── コマの絵 ──────────────────────────────────────────────────────────────────

def _still_path(pid: int, cid: int) -> Path:
    return DIR / "stills" / str(pid) / f"{cid}.jpg"


def _make_still(pid: int, cid: int, src: str, t: float, still_image: bool) -> None:
    import imageio_ffmpeg
    dest = _still_path(pid, cid)
    dest.parent.mkdir(parents=True, exist_ok=True)
    seek = [] if still_image else ["-ss", f"{max(0.0, t):.4f}"]
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", *seek, "-i", src,
                        "-frames:v", "1", "-vf", "scale=960:-2", "-q:v", "4", str(dest)],
                       capture_output=True, text=True)
    if r.returncode or not dest.exists():
        log.warning("コメント %s/%s の絵を作れない: %s", pid, cid, r.stderr[-300:])


# ── コメント ──────────────────────────────────────────────────────────────────

class Region(BaseModel):
    """絵の上の範囲(画面に対する 0〜1)"""
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)


class CommentCreate(BaseModel):
    text: str
    t_sec: float | None = None         # frame があれば省ける
    frame: int | None = None
    frame_end: int | None = None
    region: Region | None = None
    version: str | None = None         # 版の名前(登録した label)
    track_id: int | None = None
    clip_id: int | None = None
    asset_id: int | None = None
    shot_id: str | None = None
    object_path: str | None = None
    author: str = "user"
    status: str = "open"
    prev_id: int | None = None         # 同じ所への前の注文
    reply: str | None = None
    fixed_in: str | None = None        # 直した版の名前
    ts: str | None = None              # 取り込み: 言われた時刻
    source: dict | None = None         # 取り込み元。source.key が同じ物は二度入れない


class CommentUpdate(BaseModel):
    status: str | None = None
    reply: str | None = None           # agent's answer / what was done
    text: str | None = None
    fixed_in: str | None = None
    prev_id: int | None = None


def _check_status(s: str | None) -> None:
    if s is not None and s not in STATUSES:
        raise HTTPException(422, f"知らない状態: {s}")


@router.get("/{pid}")
def list_comments(pid: int, status: str | None = None):
    items = sorted(_load(pid).values(), key=lambda e: e["t_sec"])
    if status:
        return [e for e in items if e.get("status") == status]
    return [e for e in items if e.get("status") != "discarded"]


@router.post("/{pid}", status_code=201)
def add_comment(pid: int, c: CommentCreate, bg: BackgroundTasks, session: Session = Depends(get_session)):
    _check_status(c.status)
    if not c.text.strip():
        raise HTTPException(422, "コメントが空です")
    data = c.model_dump()
    project = session.get(Project, pid)
    fps = project.fps if project else 24.0
    if c.t_sec is None:
        if c.frame is None:
            raise HTTPException(422, "frame か t_sec が要ります")
        data["t_sec"] = round(c.frame / fps, 3)
    data["ts"] = c.ts or _now()
    key = (c.source or {}).get("key")
    with _locked(pid):
        items = _load(pid)
        if key:
            same = next((e for e in items.values() if (e.get("source") or {}).get("key") == key), None)
            if same:
                return same
        if c.prev_id is not None:
            prev = items.get(c.prev_id)
            if not prev:
                raise HTTPException(404, f"comment {c.prev_id} not found")
            if prev.get("status") == "resolved":
                _append(pid, {**prev, "status": "again"})
        entry = {"id": max(items.keys(), default=0) + 1, **data}
        _append(pid, entry)
    clip = session.get(Clip, c.clip_id) if c.clip_id else None
    asset = session.get(Asset, c.asset_id) if c.asset_id else None
    if clip and asset and c.frame is not None:
        # コマの真ん中より半コマ手前を指すと、ffmpeg は「その時刻以後の最初のコマ」= 目当てのコマを返す
        t = (c.frame - clip.start_frame - 0.5) * (clip.speed or 1.0) / fps + clip.asset_in_frame / fps
        bg.add_task(_make_still, pid, entry["id"], asset.proxy_path or asset.file_path, t,
                    asset.asset_type == "image")
    return entry


@router.post("/{pid}/submit")
def submit_drafts(pid: int):
    """下書きをまとめて渡す(draft → open)。"""
    with _locked(pid):
        out = []
        for e in sorted(_load(pid).values(), key=lambda e: e["t_sec"]):
            if e.get("status") == "draft":
                e = {**e, "status": "open", "submitted_ts": _now()}
                _append(pid, e)
                out.append(e)
    return out


@router.patch("/{pid}/{cid}")
def update_comment(pid: int, cid: int, u: CommentUpdate):
    _check_status(u.status)
    with _locked(pid):
        items = _load(pid)
        if cid not in items:
            raise HTTPException(404, f"comment {cid} not found")
        e = {**items[cid], **u.model_dump(exclude_none=True)}
        if u.reply is not None:
            e["replied_ts"] = _now()
        _append(pid, e)
    return e


@router.get("/{pid}/{cid}/still")
def get_still(pid: int, cid: int):
    p = _still_path(pid, cid)
    if not p.exists():
        raise HTTPException(404, "絵はありません")
    return FileResponse(p, media_type="image/jpeg")
