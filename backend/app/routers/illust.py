"""
/api/illust — イベントイラスト(年賀状など季節の 1 枚絵)の蓄積。画面は 🎴 イラスト のタブ(frontend/src/components/Illust/IllustStudio.tsx)。

1 枚 1 フォルダ(outputs/event-illust/<日付>_<名前>/: meta.json・kansei.jpg|png・parts/・history/)。DB は使わない。
消す API は無い。絵を差し替えると前の絵と meta は history/<日時>/ に残る。
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import time
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image
from pydantic import BaseModel

router = APIRouter(prefix="/illust", tags=["illust"])

REPO = Path(__file__).resolve().parent.parent.parent.parent
ROOT = REPO / "outputs" / "event-illust"

SLUG = re.compile(r"^\d{4}-\d{2}-\d{2}_[A-Za-z0-9_-]{1,40}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml", ".pdf": "application/pdf"}
FORMATS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
MAX_IMAGE = 50 * 2**20


def _dir(slug: str) -> Path:
    d = ROOT / slug
    if not SLUG.match(slug) or not (d / "meta.json").is_file():
        raise HTTPException(404, "イラストがありません")
    return d


def _meta(d: Path) -> dict:
    try:
        m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d: Path, m: dict) -> None:
    t = d / ".meta.json.tmp"
    t.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(t, d / "meta.json")


def _files(d: Path, sub: str) -> list[dict]:
    p = d / sub
    return [{"path": f.relative_to(d).as_posix(), "name": f.name, "size": f.stat().st_size}
            for f in sorted(p.iterdir()) if f.is_file() and f.suffix.lower() in TYPES] if p.is_dir() else []


def _item(d: Path) -> dict:
    m = _meta(d)
    h = d / "history"
    vers = []
    for v in sorted((x for x in h.iterdir() if x.is_dir()), reverse=True) if h.is_dir() else []:
        img = next((f for f in sorted(v.iterdir()) if f.stem == "kansei" and f.suffix.lower() in TYPES), None)
        vers.append({"name": v.name, "path": img.relative_to(d).as_posix() if img else None, "note": _meta(v).get("history_note", "")})
    img = d / str(m.get("image") or "")
    return {**m, "slug": d.name, "date": str(m.get("date") or d.name[:10]), "event": m.get("event") or d.name[11:], "title": m.get("title") or "",
            "stamp": img.stat().st_mtime_ns // 10**6 if m.get("image") and img.is_file() else 0,
            "parts": _files(d, "parts"), "versions": vers}


@router.get("/")
def items():
    if not ROOT.is_dir():
        return []
    return sorted((_item(d) for d in ROOT.iterdir() if SLUG.match(d.name) and (d / "meta.json").is_file()), key=lambda x: x["date"], reverse=True)


@router.get("/{slug}/file")
def file(slug: str, path: str, thumb: int = 0):
    d = _dir(slug).resolve()
    f = (d / path).resolve()
    if d not in f.parents or not f.is_file() or f.suffix.lower() not in TYPES or any(p.startswith(".") for p in f.relative_to(d).parts):
        raise HTTPException(404, "ファイルがありません")
    if thumb and f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
        t = d / ".thumb" / (f.relative_to(d).as_posix().replace("/", "__") + ".webp")
        if not t.is_file() or t.stat().st_mtime < f.stat().st_mtime:
            t.parent.mkdir(exist_ok=True)
            im = Image.open(f)
            im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
            im.thumbnail((640, 640))
            tmp = t.with_suffix(f".{os.getpid()}.{time.time_ns()}.tmp")
            im.save(tmp, "WEBP", quality=86)
            os.replace(tmp, t)
        f = t
    return FileResponse(f, media_type=TYPES[f.suffix.lower()], headers={"Cache-Control": "no-cache"})


async def _image(up: UploadFile) -> tuple[bytes, str, list[int]]:
    b = await up.read(MAX_IMAGE + 1)
    if len(b) > MAX_IMAGE:
        raise HTTPException(413, "画像は 50MB まで")
    try:
        im = Image.open(io.BytesIO(b))
        im.verify()
    except Exception:
        raise HTTPException(400, "画像として読めません") from None
    if im.format not in FORMATS:
        raise HTTPException(400, "PNG・JPEG・WebP を選んでください")
    return b, FORMATS[im.format], list(im.size)


@router.post("/", status_code=201)
async def create(date: str = Form(...), event: str = Form(...), title: str = Form(""), character: str = Form(""), note: str = Form(""), image: UploadFile = File(...)):
    try:
        time.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, "日付は 2027-01-01 の形で") from None
    if not DATE.match(date) or not event.strip():
        raise HTTPException(400, "日付とイベントの名前が要ります")
    b, ext, size = await _image(image)
    d = ROOT / f"{date}_{time.strftime('%H%M%S')}"
    try:
        d.mkdir(parents=True)
    except FileExistsError:
        raise HTTPException(409, "少し待ってからもう一度") from None
    (d / f"kansei{ext}").write_bytes(b)
    _write(d, {"date": date, "event": event.strip(), "title": title.strip(), "image": f"kansei{ext}", "size": size, "character": character.strip(), "note": note.strip()})
    return _item(d)


class MetaPatch(BaseModel):
    event: str | None = None
    title: str | None = None
    character: str | None = None
    note: str | None = None


@router.patch("/{slug}")
def patch(slug: str, body: MetaPatch):
    d = _dir(slug)
    ch = {k: v.strip() for k, v in body.model_dump(exclude_none=True).items()}
    if "event" in ch and not ch["event"]:
        raise HTTPException(400, "イベントの名前が要ります")
    _write(d, {**_meta(d), **ch})
    return _item(d)


@router.post("/{slug}/image")
async def replace(slug: str, image: UploadFile = File(...), note: str = Form("")):
    """絵を差し替える。前の絵と meta は history/<日時>/ に残す(note = 前の版の覚え書き)"""
    d = _dir(slug)
    b, ext, size = await _image(image)
    m = _meta(d)
    v = d / "history" / time.strftime("%Y%m%d_%H%M%S")
    try:
        v.mkdir(parents=True)
    except FileExistsError:
        raise HTTPException(409, "少し待ってからもう一度") from None
    for f in d.glob("kansei.*"):
        shutil.move(str(f), v / f.name)
    _write(v, {**m, "history_note": note.strip()})
    (d / f"kansei{ext}").write_bytes(b)
    _write(d, {**m, "image": f"kansei{ext}", "size": size})
    return _item(d)
