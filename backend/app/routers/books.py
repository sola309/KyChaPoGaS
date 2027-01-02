"""
/api/books — 本(同人誌)の制作。画面はアプリの 📖 本 のタブ(frontend/src/components/Book/BookStudio.tsx)。

本は 1 冊 1 フォルダ(backend/data/books/<名前>/: book.yaml・章の .md・img/・out/・.history/)。DB は使わない。
組版のエンジン(tools/book-kit/engine/)をそのまま配り、画面のプレビューも PDF の書き出しも同じページを開く。
書き出しは tools/book-kit/render.py をサブプロセスで走らせる(このプロセスでは Chromium を動かさない)。
住所の形と記法は tools/book-kit/README.md。
"""
from __future__ import annotations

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
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

router = APIRouter(prefix="/books", tags=["books"])

REPO = Path(__file__).resolve().parent.parent.parent.parent
KIT = REPO / "tools" / "book-kit"
ENGINE = KIT / "engine"
TEMPLATE = KIT / "template"
RENDER = KIT / "render.py"
BOOKS = REPO / "backend" / "data" / "books"
FONTS = REPO / "backend" / "data" / "fonts"
KIT_FONTS = FONTS / "book-kit"   # Chromium むけに直したフォント。先に探す

SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")
MD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,60}\.md$")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
MAX_IMAGE = 50 * 2**20
OUT_EXT = {".pdf", ".png", ".json", ".log"}
TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".md": "text/markdown; charset=utf-8", ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".otf": "font/otf", ".ttf": "font/ttf", ".woff2": "font/woff2", ".pdf": "application/pdf",
    ".log": "text/plain; charset=utf-8",
}

_procs: dict[str, subprocess.Popen] = {}   # このプロセスが始めた書き出し(終わったら poll で回収する)


# ---- 小さい道具 ----
def _book(slug: str) -> Path:
    d = BOOKS / slug
    if not SLUG.match(slug) or slug == "kit" or not (d / "book.yaml").is_file():
        raise HTTPException(404, "本がありません")
    return d


def _under(root: Path, path: str) -> Path | None:
    """root の下の実在するファイルだけを返す(上の階層へは出さない)"""
    root = root.resolve()
    p = (root / path).resolve()
    return p if root in p.parents and p.is_file() else None


def _send(p: Path, cache: str) -> FileResponse:
    return FileResponse(p, media_type=TYPES.get(p.suffix.lower(), "application/octet-stream"), headers={"Cache-Control": cache})


def _load(d: Path) -> tuple[dict | None, str | None]:
    """book.yaml を読む。(設定, 誤りの説明)"""
    try:
        return _check_yaml((d / "book.yaml").read_text(encoding="utf-8")), None
    except HTTPException as e:
        return None, str(e.detail)


def _check_yaml(text: str) -> dict:
    try:
        cfg = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise HTTPException(422, f"book.yaml が読めません: {e}")
    if not isinstance(cfg, dict):
        raise HTTPException(422, "book.yaml は「キー: 値」の形で書きます")
    if not isinstance(cfg.get("sections"), list) or not all(isinstance(s, dict) for s in cfg["sections"]):
        raise HTTPException(422, "book.yaml の sections は「- {type: …}」の並びで書きます")
    return cfg


def _md_title(f: Path) -> str | None:
    try:
        with f.open(encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("# "):
                    return line[2:].strip()
    except OSError:
        pass
    return None


def _stamp(f: Path) -> str:
    return str(f.stat().st_mtime_ns)


def _write(f: Path, text: str) -> None:
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(f)


def _keep(d: Path, f: Path) -> str:
    """書き換える前の版を .history/<ファイル名>/<日時><拡張子> に残す"""
    folder = d / ".history" / f.name
    folder.mkdir(parents=True, exist_ok=True)
    stem, n = time.strftime("%Y%m%d_%H%M%S"), 0
    while (dst := folder / f"{stem}{f'_{n}' if n else ''}{f.suffix}").exists():
        n += 1
    shutil.copy2(f, dst)
    return str(dst.relative_to(d))


def _save(d: Path, f: Path, text: str) -> str | None:
    """中身が変わるときだけ、前の版を残してから書く。残した場所を返す"""
    kept = None
    if f.is_file():
        if f.read_text(encoding="utf-8") == text:
            return None
        kept = _keep(d, f)
    _write(f, text)
    return kept


def _read_json(f: Path):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---- 目次(book.yaml の sections)----
def _section_lines(sections: list[dict]) -> list[str]:
    dump = lambda s: yaml.safe_dump(s, default_flow_style=True, allow_unicode=True, sort_keys=False, width=1000).strip()
    return ["sections:"] + [f"  - {dump(s)}" for s in sections]


def _save_sections(d: Path, sections: list[dict]) -> dict:
    """sections だけを書き換える。book.yaml のコメントとほかの行はそのまま残す"""
    f = d / "book.yaml"
    text = f.read_text(encoding="utf-8")
    old = _check_yaml(text)
    lines = text.split("\n")
    key = re.compile(r"^[^\s#-][^#]*:")   # 行の頭から始まるキー
    start = next((i for i, l in enumerate(lines) if re.match(r"^sections\s*:", l)), None)
    if start is None:
        new = text.rstrip("\n") + "\n\n" + "\n".join(_section_lines(sections)) + "\n"
    else:
        end = next((i for i in range(start + 1, len(lines)) if key.match(lines[i])), len(lines))
        while end > start + 1 and (not lines[end - 1].strip() or lines[end - 1].startswith("#")):
            end -= 1   # 次のキーの前の空行とコメントは、次のキーの物として残す
        new = "\n".join(lines[:start] + _section_lines(sections) + lines[end:])
    kept_comments = True
    try:
        got = yaml.safe_load(new)
        same = isinstance(got, dict) and got.get("sections") == sections and {k: v for k, v in got.items() if k != "sections"} == {k: v for k, v in old.items() if k != "sections"}
    except yaml.YAMLError:
        same = False
    if not same:   # 行の入れ替えでは書けない形だった。全体を書き直す(コメントは消える。前の版は .history にある)
        new = yaml.safe_dump({**old, "sections": sections}, allow_unicode=True, sort_keys=False, width=1000)
        kept_comments = False
    return {"history": _save(d, f, new), "comments_kept": kept_comments}


# ---- 書き出しの様子 ----
def _alive(pid) -> bool:
    try:
        return b"render.py" in Path(f"/proc/{int(pid)}/cmdline").read_bytes()
    except (OSError, TypeError, ValueError):
        return False


def _render_state(d: Path) -> dict:
    out = d / "out"
    p = _procs.get(d.name)
    if p is not None and p.poll() is not None:
        _procs.pop(d.name, None)
    status = _read_json(out / "status.json")
    starting = bool(status) and status.get("pid") is None and time.time() - (status.get("started") or 0) < 15
    if status and status.get("state") == "running" and not starting and not _alive(status.get("pid")):
        status = {**status, "state": "failed", "ok": False, "error": "書き出しが途中で止まりました"}
    rep = _read_json(out / "report.json")
    report = None
    if rep:
        keys = ("title", "total_pages", "checks", "problems", "floats", "files", "proofs", "png", "rendered", "chromium")
        report = {k: rep.get(k) for k in keys}
        report["first_page"] = rep["pages"][0]["no"] if rep.get("pages") else None
        report["last_page"] = rep["pages"][-1]["no"] if rep.get("pages") else None
    sources = [d / "book.yaml", *d.glob("*.md"), *(d / "img").glob("*")]
    newest = max((f.stat().st_mtime for f in sources if f.is_file()), default=0)
    log = ""
    if status and status.get("state") == "failed" and (out / "render.log").is_file():
        log = (out / "render.log").read_text(encoding="utf-8", errors="replace")[-2000:]
    return {"status": status, "report": report, "stale": bool(report) and newest > (report.get("rendered") or 0), "log": log}


def _images(d: Path) -> list[dict]:
    items = []
    for f in sorted((d / "img").glob("*")):
        if not f.is_file() or f.suffix.lower() not in IMAGE_EXT:
            continue
        item = {"name": f.name, "path": f"img/{f.name}", "size": f.stat().st_size, "w": None, "h": None}
        if f.suffix.lower() != ".svg":
            try:
                from PIL import Image
                with Image.open(f) as im:
                    item["w"], item["h"] = im.size
            except Exception:
                pass
        items.append(item)
    return items


def _detail(d: Path) -> dict:
    cfg, err = _load(d)
    sections, used = [], set()
    for raw in (cfg or {}).get("sections", []):
        src = raw.get("src")
        item = {"type": raw.get("type"), "src": src, "title": raw.get("title"), "exists": None, "raw": raw}
        if isinstance(src, str):
            used.add(src)
            item["exists"] = MD.match(src) is not None and (d / src).is_file()
            if item["exists"] and not item["title"]:
                item["title"] = _md_title(d / src)
        sections.append(item)
    loose = [{"src": f.name, "title": _md_title(f)} for f in sorted(d.glob("*.md")) if f.name not in used]
    c = cfg or {}
    return {
        "slug": d.name, "title": c.get("title") or d.name, "subtitle": c.get("subtitle") or "", "yaml_error": err,
        "folder": str(d.relative_to(REPO)),
        "trim_mm": c.get("trim_mm"), "bleed_mm": c.get("bleed_mm"), "binding": c.get("binding"), "binding_type": c.get("binding_type"),
        "sections": sections, "loose": loose, "images": _images(d), "render": _render_state(d),
    }


# ---- エンジンと原稿を配る(プレビューの iframe と render.py が同じ形の住所で読む)----
@router.get("/kit/engine/{path:path}")
def kit_engine(path: str):
    p = _under(ENGINE, path)
    if not p:
        raise HTTPException(404, "not found")
    # 直したエンジンがすぐ画面に出るように、毎回確かめさせる
    return _send(p, "no-cache")


@router.get("/kit/fonts/{path:path}")
def kit_font(path: str):
    p = _under(KIT_FONTS, path) or _under(FONTS, path)
    if not p or p.suffix.lower() not in (".otf", ".ttf", ".woff2"):
        raise HTTPException(404, "not found")
    return _send(p, "public, max-age=86400")


@router.get("/kit/b/{slug}/book.json")
def kit_book_json(slug: str):
    # book.yaml は開くたびに読み直す(直してすぐ画面で見られるように)
    cfg = _check_yaml((_book(slug) / "book.yaml").read_text(encoding="utf-8"))
    return JSONResponse(json.loads(json.dumps(cfg, ensure_ascii=False, default=str)), headers={"Cache-Control": "no-store"})


@router.get("/kit/b/{slug}/{path:path}")
def kit_book_file(slug: str, path: str):
    d = _book(slug)
    parts = Path(path).parts
    p = _under(d, path)
    if not p or not parts or parts[0] == "out" or any(x.startswith(".") for x in parts) or p.suffix.lower() not in IMAGE_EXT | {".md"}:
        raise HTTPException(404, "not found")
    return _send(p, "no-store")


# ---- 本 ----
class BookCreate(BaseModel):
    slug: str
    title: str = ""


@router.get("/")
def list_books():
    books = []
    for d in sorted(BOOKS.iterdir()) if BOOKS.is_dir() else []:
        if not (SLUG.match(d.name) and d.name != "kit" and (d / "book.yaml").is_file()):
            continue
        cfg, _ = _load(d)
        rep = _read_json(d / "out" / "report.json") or {}
        books.append({
            "slug": d.name, "title": (cfg or {}).get("title") or d.name, "subtitle": (cfg or {}).get("subtitle") or "",
            "mtime": max(f.stat().st_mtime for f in [d / "book.yaml", *d.glob("*.md")]),
            "pages": rep.get("total_pages"), "has_pdf": (d / "out" / "book.pdf").is_file(),
        })
    return books


@router.post("/")
def create_book(body: BookCreate):
    slug = body.slug.strip()
    if not SLUG.match(slug) or slug == "kit":
        raise HTTPException(422, "フォルダ名は半角の英数字と - _ で 40 字まで(先頭は英数字)")
    d = BOOKS / slug
    if d.exists():
        raise HTTPException(409, f"同じ名前のフォルダがもうあります: {slug}")
    title = " ".join(body.title.split()) or slug
    (d / "img").mkdir(parents=True)
    for f in sorted(TEMPLATE.iterdir()):
        if f.is_file():
            text = f.read_text(encoding="utf-8")
            if f.name == "book.yaml":   # JSON の文字列は YAML の文字列としても読める
                text = text.replace("{{title}}", json.dumps(title, ensure_ascii=False))
            (d / f.name).write_text(text, encoding="utf-8")
    for f in sorted((TEMPLATE / "img").glob("*")):
        if f.is_file():
            shutil.copy2(f, d / "img" / f.name)
    return _detail(d)


@router.get("/{slug}")
def get_book(slug: str):
    return _detail(_book(slug))


# ---- 原稿と設定(book.yaml・章の .md)----
class FileSave(BaseModel):
    path: str
    text: str
    base_mtime: str | None = None   # 開いたときの mtime。今と違えば、ほかで書き換えられている


def _editable(d: Path, path: str) -> Path:
    if path != "book.yaml" and not MD.match(path):
        raise HTTPException(422, "開けるのは book.yaml と章の .md だけです")
    return d / path


@router.get("/{slug}/file")
def read_file(slug: str, path: str):
    f = _editable(_book(slug), path)
    if not f.is_file():
        raise HTTPException(404, f"ファイルがありません: {path}")
    return {"path": path, "text": f.read_text(encoding="utf-8"), "mtime": _stamp(f)}


@router.put("/{slug}/file")
def save_file(slug: str, body: FileSave):
    d = _book(slug)
    f = _editable(d, body.path)
    if body.path == "book.yaml":
        _check_yaml(body.text)   # 読めない設定は置かない(置くとプレビューも書き出しも止まる)
    if f.is_file() and body.base_mtime and body.base_mtime != _stamp(f):
        raise HTTPException(409, f"{body.path} はほかの所で書き換えられています。開き直してから保存してください")
    kept = _save(d, f, body.text)
    return {"path": body.path, "mtime": _stamp(f), "history": kept}


class ChapterCreate(BaseModel):
    title: str = ""


@router.post("/{slug}/chapters")
def add_chapter(slug: str, body: ChapterCreate):
    """章の原稿を作り、奥付の前に入れる"""
    d = _book(slug)
    cfg = _check_yaml((d / "book.yaml").read_text(encoding="utf-8"))
    n = 1
    while (d / f"ch{n:02d}.md").exists():
        n += 1
    name = f"ch{n:02d}.md"
    title = " ".join(body.title.split()) or "新しい章"
    (d / name).write_text(f"# {title}\n\n", encoding="utf-8")
    sections = list(cfg["sections"])
    at = next((i for i, s in enumerate(sections) if s.get("type") == "colophon"), len(sections))
    sections.insert(at, {"type": "chapter", "src": name})
    return {"src": name, **_save_sections(d, sections)}


class SectionsSave(BaseModel):
    sections: list[dict]


@router.put("/{slug}/sections")
def save_sections(slug: str, body: SectionsSave):
    """並べ替え・本から外す・入れ直す。外しても原稿のファイルは残る"""
    d = _book(slug)
    for s in body.sections:
        if not isinstance(s.get("type"), str):
            raise HTTPException(422, "sections の各行には type が要ります")
        if "src" in s and not (isinstance(s["src"], str) and MD.match(s["src"]) and (d / s["src"]).is_file()):
            raise HTTPException(422, f"原稿がありません: {s.get('src')}")
    return _save_sections(d, body.sections)


# ---- 画像 ----
@router.post("/{slug}/images")
async def upload_image(slug: str, file: UploadFile = File(...)):
    d = _book(slug)
    name = re.sub(r"[^\w.-]", "_", Path(file.filename or "").name).lstrip("._")[-80:]
    if Path(name).suffix.lower() not in IMAGE_EXT or not Path(name).stem:
        raise HTTPException(422, "画像は png・jpg・webp・svg です")
    dst = d / "img" / name
    if dst.exists():   # 上書きしない(原稿がその絵を指しているかもしれない)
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
    return next(i for i in _images(d) if i["name"] == name)


# ---- 書き出し(PDF・校正画像・点検)----
class RenderStart(BaseModel):
    png: bool = False   # 600dpi グレーの PNG も出す


@router.post("/{slug}/render")
def start_render(slug: str, body: RenderStart):
    d = _book(slug)
    _check_yaml((d / "book.yaml").read_text(encoding="utf-8"))
    if (_render_state(d)["status"] or {}).get("state") == "running":
        raise HTTPException(409, "書き出しの最中です")
    out = d / "out"
    out.mkdir(exist_ok=True)
    cmd = [sys.executable, str(RENDER), str(d), "--out", str(out), "--status", str(out / "status.json")] + (["--png"] if body.png else [])
    # render.py が自分で書き始めるまでのあいだ、前の刷りの「終わり」を読ませない(pid は render.py が入れる)
    status = {"state": "running", "step": "始めています", "pid": None, "started": time.time(), "finished": None, "ok": None, "error": None}
    _write(out / "status.json", json.dumps(status, ensure_ascii=False))
    try:
        with (out / "render.log").open("wb") as log:
            _procs[d.name] = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=REPO, start_new_session=True,
                                              env={**os.environ, "PYTHONUNBUFFERED": "1"})
    except OSError as e:
        _write(out / "status.json", json.dumps({**status, "state": "failed", "ok": False, "finished": time.time(), "error": str(e)}, ensure_ascii=False))
        raise HTTPException(500, f"書き出しを始められません: {e}")
    return _render_state(d)


@router.get("/{slug}/render")
def render_state(slug: str):
    return _render_state(_book(slug))


@router.get("/{slug}/out/{path:path}")
def out_file(slug: str, path: str, download: bool = False):
    d = _book(slug)
    p = _under(d / "out", path)
    # raw.pdf は整える前の PDF(点検で比べるための物)。入稿用と紛れるので出さない
    if not p or p.suffix.lower() not in OUT_EXT or p.name == "raw.pdf" or any(x.startswith(("_", ".")) for x in Path(path).parts):
        raise HTTPException(404, "まだ書き出していません")
    if download:
        return FileResponse(p, media_type=TYPES.get(p.suffix.lower()), filename=f"{slug}_{p.name}", headers={"Cache-Control": "no-store"})
    return _send(p, "no-cache")
