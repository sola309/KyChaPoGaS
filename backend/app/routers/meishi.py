"""
/api/meishi — 名刺の制作。画面はアプリの 🪪 名刺 のタブ(frontend/src/components/Meishi/MeishiStudio.tsx)。

名刺は 1 枚 1 フォルダ(backend/data/meishi/<名前>/: card.yaml・img/・out/・versions/・.history/)。DB は使わない。
組みは tools/meishi-kit/card.py(画面のプレビューも入稿の PDF も同じ HTML)。書き出しは tools/meishi-kit/render.py を
サブプロセスで走らせる(このプロセスでは Chromium を動かさない)。
「版を残す」= card.yaml と書き出した PDF・見本を versions/<日時>_<名前>/ に写して凍らせる(入稿した物をいつでも出し直せる)。
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

router = APIRouter(prefix="/meishi", tags=["meishi"])

REPO = Path(__file__).resolve().parent.parent.parent.parent
KIT = REPO / "tools" / "meishi-kit"
MEISHI = REPO / "backend" / "data" / "meishi"
PY = sys.executable

SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
MAX_IMAGE = 50 * 2**20
OUT_EXT = {".pdf", ".png", ".json"}
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".pdf": "application/pdf",
         ".json": "application/json; charset=utf-8", ".ttf": "font/ttf", ".otf": "font/otf", ".svg": "image/svg+xml"}
_procs: dict[str, subprocess.Popen] = {}


def _card_mod():
    """tools/meishi-kit/card.py を読み込む(書き換わったら読み直す)"""
    f = KIT / "card.py"
    m = sys.modules.get("_meishi_card")
    if m is None or getattr(m, "_mtime", None) != f.stat().st_mtime_ns:
        spec = importlib.util.spec_from_file_location("_meishi_card", f)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m._mtime = f.stat().st_mtime_ns
        sys.modules["_meishi_card"] = m
    return m


# ---- 小さい道具(📖 同人誌・🌐 HP と同じ形)----
def _card(slug: str) -> Path:
    d = MEISHI / slug
    if not SLUG.match(slug) or slug == "kit" or not (d / "card.yaml").is_file():
        raise HTTPException(404, "名刺がありません")
    return d


def _stamp(f: Path) -> str:
    return str(f.stat().st_mtime_ns)


def _write(f: Path, text: str) -> None:
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(f)


def _keep(d: Path, f: Path) -> str:
    folder = d / ".history" / f.name
    folder.mkdir(parents=True, exist_ok=True)
    stem, n = time.strftime("%Y%m%d_%H%M%S"), 0
    while (dst := folder / f"{stem}{f'_{n}' if n else ''}{f.suffix}").exists():
        n += 1
    shutil.copy2(f, dst)
    return str(dst.relative_to(d))


def _check(text: str) -> dict:
    try:
        c = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise HTTPException(422, f"card.yaml が読めません: {e}")
    if not isinstance(c, dict) or not isinstance(c.get("front"), dict) or not isinstance(c.get("back"), dict):
        raise HTTPException(422, "card.yaml には front: と back: が要ります")
    for k in ("name", "role", "contacts", "qr", "preview"):
        if k not in c["front"]:
            raise HTTPException(422, f"front: に {k}: がありません")
    for k in ("title", "tracks", "years"):
        if k not in c["back"]:
            raise HTTPException(422, f"back: に {k}: がありません")
    return c


def _head_comments(text: str) -> str:
    out = []
    for line in text.splitlines():
        if line.startswith("#"):
            out.append(line)
        else:
            break
    return "\n".join(out) + ("\n" if out else "")


def _images(d: Path) -> list[dict]:
    root = d / "img"
    items = []
    for f in sorted(root.rglob("*")) if root.is_dir() else []:
        if f.is_file() and f.suffix.lower() in IMAGE_EXT:
            items.append({"path": str(f.relative_to(d)), "name": f.name, "size": f.stat().st_size})
    return items


def _read_json(f: Path):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _render_state(d: Path) -> dict:
    out = d / "out"
    st = _read_json(out / "status.json")
    p = _procs.get(d.name)
    if st and st.get("state") == "running" and p is not None and p.poll() is not None and p.returncode != 0:
        st = {"state": "failed", "step": "", "error": (p.stderr.read().decode("utf-8", "replace")[-1500:] if p.stderr else "途中で止まりました")}
    rep = _read_json(out / "report.json")
    cy = d / "card.yaml"
    stale = bool(rep) and cy.stat().st_mtime > rep.get("rendered", 0)
    return {"status": st, "report": rep, "stale": stale}


def _versions(d: Path) -> list[dict]:
    root = d / "versions"
    vs = []
    for v in sorted(root.iterdir(), reverse=True) if root.is_dir() else []:
        if v.is_dir():
            vs.append({"name": v.name, "files": sorted(f.name for f in v.iterdir() if f.is_file())})
    return vs


def _detail(d: Path) -> dict:
    text = (d / "card.yaml").read_text(encoding="utf-8")
    try:
        data, err = _check(text), None
    except HTTPException as e:
        data, err = None, str(e.detail)
    return {"slug": d.name, "title": (data or {}).get("title") or d.name, "folder": str(d.relative_to(REPO)),
            "yaml_error": err, "data": data, "mtime": _stamp(d / "card.yaml"), "images": _images(d),
            "render": _render_state(d), "versions": _versions(d)}


# ---- フォントと絵(画面のプレビュー用)----
@router.get("/kit/fonts/{name}")
def kit_font(name: str):
    C = _card_mod()
    f = C.MONO if name == C.MONO.name else (C.FONTS / name)
    if not re.fullmatch(r"[\w.-]+\.(ttf|otf)", name) or not f.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(f, media_type=TYPES[f.suffix], headers={"Cache-Control": "max-age=86400"})


@router.get("/{slug}/img/{path:path}")
def card_image(slug: str, path: str):
    d = _card(slug)
    root = (d / "img").resolve()
    f = (d / "img" / path).resolve()
    if root not in f.parents or not f.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(f, media_type=TYPES.get(f.suffix.lower(), "application/octet-stream"), headers={"Cache-Control": "no-cache"})


# ---- 名刺 ----
class CardCreate(BaseModel):
    slug: str
    title: str = ""
    copy_from: str          # この名刺の card.yaml と絵を写して始める


@router.get("/")
def list_cards():
    out = []
    for d in sorted(MEISHI.iterdir()) if MEISHI.is_dir() else []:
        if SLUG.match(d.name) and (d / "card.yaml").is_file():
            det = _detail(d)
            rep = det["render"]["report"] or {}
            out.append({"slug": d.name, "title": det["title"], "mtime": det["mtime"], "has_pdf": (d / "out" / "card_97x61_2p.pdf").is_file(),
                        "checks_ok": all(c["ok"] for c in rep.get("checks", [])) if rep else None})
    return out


@router.post("/")
def create_card(body: CardCreate):
    src = _card(body.copy_from)
    slug = body.slug.strip()
    if not SLUG.match(slug) or slug == "kit":
        raise HTTPException(422, "フォルダ名は半角の英数字と - _ で 40 字まで(先頭は英数字)")
    d = MEISHI / slug
    if d.exists():
        raise HTTPException(409, f"同じ名前のフォルダがもうあります: {slug}")
    d.mkdir(parents=True)
    shutil.copytree(src / "img", d / "img")
    text = (src / "card.yaml").read_text(encoding="utf-8")
    c = yaml.safe_load(text)
    c["title"] = " ".join(body.title.split()) or slug
    _write(d / "card.yaml", f"# 名刺の中身(🪪 名刺 のタブと tools/meishi-kit が読む)。長さは mm。\n# {src.name} から写して始めた({time.strftime('%Y-%m-%d')})\n"
           + yaml.safe_dump(c, allow_unicode=True, sort_keys=False, width=200))
    return _detail(d)


@router.get("/{slug}")
def get_card(slug: str):
    return _detail(_card(slug))


class TextSave(BaseModel):
    text: str
    base_mtime: str | None = None


class DataSave(BaseModel):
    data: dict
    base_mtime: str | None = None


def _save(d: Path, text: str, base: str | None) -> dict:
    f = d / "card.yaml"
    _check(text)
    if base and base != _stamp(f):
        raise HTTPException(409, "card.yaml はほかの所で書き換えられています。開き直してから保存してください")
    kept = None
    if f.read_text(encoding="utf-8") != text:
        kept = _keep(d, f)
        _write(f, text)
    return {"mtime": _stamp(f), "history": kept}


@router.get("/{slug}/file")
def read_yaml(slug: str):
    f = _card(slug) / "card.yaml"
    return {"text": f.read_text(encoding="utf-8"), "mtime": _stamp(f)}


@router.put("/{slug}/file")
def save_yaml(slug: str, body: TextSave):
    return _save(_card(slug), body.text, body.base_mtime)


@router.put("/{slug}/data")
def save_data(slug: str, body: DataSave):
    """画面の欄で直した中身を card.yaml に書く(頭のコメントは残す。中のコメントは消える = 前の版は .history に残る)"""
    d = _card(slug)
    old = (d / "card.yaml").read_text(encoding="utf-8")
    text = _head_comments(old) + yaml.safe_dump(body.data, allow_unicode=True, sort_keys=False, width=200)
    return _save(d, text, body.base_mtime)


@router.post("/{slug}/images")
async def upload_image(slug: str, file: UploadFile = File(...)):
    d = _card(slug)
    name = re.sub(r"[^\w.-]", "_", Path(file.filename or "").name).lstrip("._")[-80:]
    if Path(name).suffix.lower() not in IMAGE_EXT or not Path(name).stem:
        raise HTTPException(422, "画像は png・jpg・webp です")
    dst = d / "img" / name
    if dst.exists():
        raise HTTPException(409, f"同じ名前の画像がもうあります: img/{name}(名前を変えて入れてください)")
    dst.parent.mkdir(exist_ok=True)
    tmp, size = dst.with_name(dst.name + ".part"), 0
    with tmp.open("wb") as out:
        while chunk := await file.read(1 << 20):
            size += len(chunk)
            if size > MAX_IMAGE:
                break
            out.write(chunk)
    if size > MAX_IMAGE:
        tmp.unlink()
        raise HTTPException(413, "画像は 50MB までです")
    tmp.replace(dst)
    return {"path": f"img/{name}", "images": _images(d)}


# ---- プレビュー(入稿の PDF と同じ HTML。絵とフォントは /api/meishi/… から)----
class PreviewBody(BaseModel):
    data: dict | None = None      # 保存前の中身(無ければ保存してある card.yaml)
    sides: list[str] = ["front", "back"]
    bleed: float = 3.0
    guides: bool = True


@router.post("/{slug}/preview")
def preview(slug: str, body: PreviewBody):
    d = _card(slug)
    C = _card_mod()
    c = body.data if body.data is not None else yaml.safe_load((d / "card.yaml").read_text(encoding="utf-8"))
    try:
        _check(yaml.safe_dump(c, allow_unicode=True))
    except HTTPException as e:
        raise HTTPException(422, e.detail)

    def url(p: Path) -> str:
        p = Path(p).resolve()
        if p.parent == C.FONTS.resolve() or p == C.MONO.resolve():
            return f"/api/meishi/kit/fonts/{p.name}"
        try:
            rel = p.relative_to((d / "img").resolve())
        except ValueError:
            return ""
        return f"/api/meishi/{slug}/img/{rel.as_posix()}?t={int(p.stat().st_mtime) if p.exists() else 0}"
    sides = [s for s in body.sides if s in ("front", "back")] or ["front", "back"]
    try:
        html = C.page_html(max(0.0, min(3.0, body.bleed)), sides, c, d, url=url, guides=body.guides, screen=True)
    except (KeyError, TypeError, ValueError, IndexError) as e:
        raise HTTPException(422, f"名刺を組めませんでした: {type(e).__name__}: {e}")
    return {"html": html}


# ---- 書き出し(PDF・見本・点検)----
@router.post("/{slug}/render")
def start_render(slug: str):
    d = _card(slug)
    p = _procs.get(slug)
    if p is not None and p.poll() is None:
        raise HTTPException(409, "書き出しがもう走っています")
    out = d / "out"
    out.mkdir(exist_ok=True)
    (out / "status.json").write_text(json.dumps({"state": "running", "step": "始めています", "error": "", "t": time.time()}), encoding="utf-8")
    _procs[slug] = subprocess.Popen(["nice", "-n", "10", PY, str(KIT / "render.py"), str(d)], cwd=REPO,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return _render_state(d)


@router.get("/{slug}/render")
def render_state(slug: str):
    return _render_state(_card(slug))


@router.get("/{slug}/out/{path:path}")
def out_file(slug: str, path: str, download: bool = False):
    d = _card(slug)
    root = (d / "out").resolve()
    f = (d / "out" / path).resolve()
    if path.startswith("versions/"):
        root = (d / "versions").resolve()
        f = (d / path).resolve()
    if root not in f.parents or not f.is_file() or f.suffix.lower() not in OUT_EXT:
        raise HTTPException(404, "not found")
    headers = {"Cache-Control": "no-cache"}
    if download:
        return FileResponse(f, media_type=TYPES.get(f.suffix.lower()), filename=f"{slug}_{f.name}", headers=headers)
    return FileResponse(f, media_type=TYPES.get(f.suffix.lower()), headers=headers)


class VersionCreate(BaseModel):
    name: str = ""


@router.post("/{slug}/versions")
def keep_version(slug: str, body: VersionCreate):
    """いまの card.yaml と書き出した物を versions/<日時>_<名前>/ に写して凍らせる(書き出しが card.yaml より古いときは止める)"""
    d = _card(slug)
    st = _render_state(d)
    if not st["report"]:
        raise HTTPException(409, "先に「PDF を書き出す」をしてください")
    if st["stale"]:
        raise HTTPException(409, "card.yaml が書き出しより新しいので、書き出し直してから残してください")
    name = re.sub(r"[^\w-]", "_", " ".join(body.name.split()))[:40]
    v = d / "versions" / (time.strftime("%Y%m%d_%H%M") + (f"_{name}" if name else ""))
    if v.exists():
        raise HTTPException(409, f"同じ名前の版がもうあります: {v.name}")
    v.mkdir(parents=True)
    shutil.copy2(d / "card.yaml", v / "card.yaml")
    for f in (d / "out").iterdir():
        if f.is_file() and f.suffix in (".pdf", ".png", ".json") and f.name != "status.json":
            shutil.copy2(f, v / f.name)
    return _detail(d)
