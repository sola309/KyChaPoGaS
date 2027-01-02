"""
/api/sites — HP(sola309.com)の編集と公開。画面はアプリの 🌐 HP のタブ(frontend/src/components/Site/SiteStudio.tsx)。

サイトは 1 つ 1 フォルダ(backend/data/sites/<名前>/: site.yaml・posts/*.md・pages/*.md・img/・out/・publish_repo/・.history/)。DB は使わない。
ページを組むのは tools/site-kit/render.py(画面のプレビューも書き出しも同じ部品 = render_all)。
書き出し(out/)と公開(GitHub Pages への push)は tools/site-kit/ の道具をサブプロセスで走らせる。同時に 1 つだけ。
公開は 2 段: POST /publish/plan で「変わる物の一覧」と指紋を見せ、POST /publish に同じ指紋を付けたときだけ送る。
公開は sola の機器(埋め込みのターミナルと同じ ADMIN_TERMINAL_IPS)とこの機体からだけ。
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import unquote

import yaml
from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

router = APIRouter(prefix="/sites", tags=["sites"])

REPO = Path(__file__).resolve().parent.parent.parent.parent
KIT = REPO / "tools" / "site-kit"
SITES = REPO / "backend" / "data" / "sites"
PY = sys.executable

SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")
POST_MD = re.compile(r"^posts/[\w.-]{1,80}\.md$")
PAGE_MD = re.compile(r"^pages/[\w.-]{1,40}\.md$")
POST_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"}
MAX_IMAGE = 20 * 2**20
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
         ".gif": "image/gif", ".xml": "application/xml", ".txt": "text/plain; charset=utf-8"}
_LOOPBACK = {"127.0.0.1", "::1", "localhost", None, ""}
_lock = threading.Lock()       # 書き出しと公開は同時に 1 つだけ
_last: dict[str, dict] = {}    # サイトごとの最後の公開の結果(このプロセスの間だけ)


def _render():
    """tools/site-kit/render.py を読み込む(書き換わったら読み直す)"""
    f = KIT / "render.py"
    m = sys.modules.get("_site_render")
    if m is None or getattr(m, "_mtime", None) != f.stat().st_mtime_ns:
        spec = importlib.util.spec_from_file_location("_site_render", f)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m._mtime = f.stat().st_mtime_ns
        sys.modules["_site_render"] = m
    return m


# ---- 小さい道具(📖 同人誌 の books.py と同じ形)----
def _site(slug: str) -> Path:
    d = SITES / slug
    if not SLUG.match(slug) or not (d / "site.yaml").is_file():
        raise HTTPException(404, "サイトがありません")
    return d


def _stamp(f: Path) -> str:
    return str(f.stat().st_mtime_ns)


def _write(f: Path, text: str) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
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
    kept = None
    if f.is_file():
        if f.read_text(encoding="utf-8") == text:
            return None
        kept = _keep(d, f)
    _write(f, text)
    return kept


def _editable(d: Path, path: str) -> Path:
    if path != "site.yaml" and not POST_MD.match(path) and not PAGE_MD.match(path):
        raise HTTPException(422, "開けるのは site.yaml と posts/・pages/ の .md だけです")
    return d / path


def _check_yaml(text: str) -> dict:
    try:
        cfg = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise HTTPException(422, f"site.yaml が読めません: {e}")
    if not isinstance(cfg, dict):
        raise HTTPException(422, "site.yaml は「キー: 値」の形で書きます")
    for k in ("site", "profile", "hero", "links", "series", "kychapogas"):
        if k not in cfg:
            raise HTTPException(422, f"site.yaml に {k}: がありません(ホームが組めなくなります)")
    return cfg


def _front(text: str) -> tuple[dict, str]:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}, text
    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        fm = {}
    return (fm if isinstance(fm, dict) else {}), text[m.end():]


def _check_post(text: str, d: Path, path: str) -> None:
    fm, _ = _front(text)
    for k in ("title", "date", "path"):
        if not fm.get(k):
            raise HTTPException(422, f"記事の頭(front matter)に {k} がありません")
    if not str(fm["path"]).startswith("/"):
        raise HTTPException(422, "住所(path)は / から書きます(例 /ブログ/making-call-my-name)")
    for f in sorted((d / "posts").glob("*.md")):   # 同じ住所の記事が 2 つあると片方が消える
        if f"posts/{f.name}" == path:
            continue
        other, _ = _front(f.read_text(encoding="utf-8"))
        if other.get("path") == fm["path"]:
            raise HTTPException(409, f"同じ住所の記事がもうあります: {f.name}")


def _images(d: Path) -> list[dict]:
    out = []
    for f in sorted((d / "img").iterdir()) if (d / "img").is_dir() else []:
        if f.is_file() and f.suffix.lower() in IMAGE_EXT:
            w = h = None
            try:
                from PIL import Image
                with Image.open(f) as im:
                    w, h = im.size
            except Exception:  # noqa: BLE001
                pass
            out.append({"name": f.name, "path": f"img/{f.name}", "size": f.stat().st_size, "w": w, "h": h})
    return out


def _mtime(d: Path) -> float:
    fs = [d / "site.yaml", *(d / "posts").glob("*.md"), *(d / "pages").glob("*.md")]
    return max(f.stat().st_mtime for f in fs if f.is_file())


def _detail(d: Path) -> dict:
    posts = []
    for f in sorted((d / "posts").glob("*.md")):
        fm, body = _front(f.read_text(encoding="utf-8"))
        posts.append({"file": f"posts/{f.name}", "title": str(fm.get("title") or f.stem), "date": str(fm.get("date") or ""),
                      "path": str(fm.get("path") or ""), "tags": [str(t) for t in fm.get("tags") or []], "draft": bool(fm.get("draft")),
                      "thumb": fm.get("thumb"), "chars": len(body)})
    posts.sort(key=lambda x: x["date"], reverse=True)
    pages = [{"file": f"pages/{f.name}", "title": str(_front(f.read_text(encoding="utf-8"))[0].get("title") or f.stem),
              "path": str(_front(f.read_text(encoding="utf-8"))[0].get("path") or "")} for f in sorted((d / "pages").glob("*.md"))]
    yaml_error = None
    try:
        cfg = _check_yaml((d / "site.yaml").read_text(encoding="utf-8"))
    except HTTPException as e:
        cfg, yaml_error = {}, str(e.detail)
    out = d / "out" / "index.html"
    return {"slug": d.name, "title": (cfg.get("site") or {}).get("title") or d.name, "url": (cfg.get("site") or {}).get("url") or "",
            "folder": str(d.relative_to(REPO)), "yaml_error": yaml_error, "posts": posts, "pages": pages, "images": _images(d),
            "mtime": _mtime(d), "built": out.stat().st_mtime if out.is_file() else None, "last_publish": _last.get(d.name)}


# ---- サイト ----
@router.get("/")
def list_sites():
    return [{"slug": d.name, "title": _detail(d)["title"], "mtime": _mtime(d)}
            for d in sorted(SITES.iterdir()) if SITES.is_dir() and SLUG.match(d.name) and (d / "site.yaml").is_file()]


@router.get("/{slug}")
def get_site(slug: str):
    return _detail(_site(slug))


# ---- 原稿(site.yaml・記事・ページ)----
class FileSave(BaseModel):
    path: str
    text: str
    base_mtime: str | None = None


@router.get("/{slug}/file")
def read_file(slug: str, path: str):
    f = _editable(_site(slug), path)
    if not f.is_file():
        raise HTTPException(404, f"ファイルがありません: {path}")
    return {"path": path, "text": f.read_text(encoding="utf-8"), "mtime": _stamp(f)}


@router.put("/{slug}/file")
def save_file(slug: str, body: FileSave):
    d = _site(slug)
    f = _editable(d, body.path)
    if body.path == "site.yaml":
        _check_yaml(body.text)
    elif POST_MD.match(body.path):
        _check_post(body.text, d, body.path)
    if f.is_file() and body.base_mtime and body.base_mtime != _stamp(f):
        raise HTTPException(409, f"{body.path} はほかの所で書き換えられています。開き直してから保存してください")
    kept = _save(d, f, body.text)
    return {"path": body.path, "mtime": _stamp(f), "history": kept}


class PostCreate(BaseModel):
    title: str
    slug: str            # 住所の終わり(英小文字・数字・-)。住所 = /ブログ/<slug>
    date: str = ""       # 2026/12/31 の形。空なら今日


@router.post("/{slug}/posts")
def create_post(slug: str, body: PostCreate):
    d = _site(slug)
    s = body.slug.strip()
    if not POST_SLUG.match(s):
        raise HTTPException(422, "住所の終わりは半角の英小文字・数字・- で 60 字まで(例 making-call-my-name)")
    date = body.date.strip() or time.strftime("%Y/%m/%d")
    if not re.fullmatch(r"\d{4}/\d{2}/\d{2}", date):
        raise HTTPException(422, "日付は 2026/12/31 の形で書きます")
    f = d / "posts" / f"{date.replace('/', '')}_{s}.md"
    if f.exists():
        raise HTTPException(409, f"同じ名前の記事がもうあります: {f.name}")
    title = " ".join(body.title.split()) or s
    text = (f"---\ntitle: {json.dumps(title, ensure_ascii=False)}\ndate: \"{date}\"\npath: \"/ブログ/{s}\"\n"
            f"tags: []\ndraft: true\n---\n\n本文をここに書きます。\n")
    _check_post(text, d, f"posts/{f.name}")
    _write(f, text)
    return {"file": f"posts/{f.name}", **_detail(d)}


@router.post("/{slug}/images")
async def upload_image(slug: str, file: UploadFile = File(...)):
    d = _site(slug)
    name = re.sub(r"[^\w.-]", "_", Path(file.filename or "").name).lstrip("._")[-80:]
    if Path(name).suffix.lower() not in IMAGE_EXT or not Path(name).stem:
        raise HTTPException(422, "画像は png・jpg・webp・svg・gif です")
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
        raise HTTPException(413, "画像は 20MB までです(HP が重くなるので、縮めてから入れてください)")
    tmp.replace(dst)
    return next(i for i in _images(d) if i["name"] == name)


# ---- プレビュー(書き出しと同じ HTML。住所は /api/sites/<名前>/view/… に読み替える)----
def _rebase(html: str, slug: str) -> str:
    base = f"/api/sites/{slug}/view/"
    html = re.sub(r'(href|src)="/(?!/)', lambda m: f'{m.group(1)}="{base}', html)
    return re.sub(r"url\(/(?!/)", f"url({base}", html)


def _pages(d: Path, overrides: dict | None = None) -> dict:
    try:
        _, docs = _render().render_all(d, overrides, drafts=True)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001  原稿の誤りで組めないときは、その旨を出す
        raise HTTPException(422, f"ページを組めませんでした: {type(e).__name__}: {e}")
    return docs


class PreviewBody(BaseModel):
    path: str                      # 見たいページの住所(/ブログ/… など)
    drafts: dict[str, str] = {}    # 保存前の中身 {"posts/x.md": "…"}


@router.post("/{slug}/preview")
def preview(slug: str, body: PreviewBody):
    d = _site(slug)
    for k in body.drafts:
        _editable(d, k)
    docs = _pages(d, body.drafts)
    doc = docs.get(body.path.rstrip("/") or "/") or docs["404"]
    return {"html": _rebase(doc, slug), "paths": [p for p in docs if p != "404"]}


@router.get("/{slug}/view/{path:path}")
def view(slug: str, path: str):
    d = _site(slug)
    rel = unquote(path)
    if rel.startswith("assets/"):
        f = KIT / "engine" / rel[len("assets/"):]
        if f.is_file() and f.resolve().parent == (KIT / "engine").resolve():
            return FileResponse(f, media_type=TYPES.get(f.suffix.lower()), headers={"Cache-Control": "no-store"})
        raise HTTPException(404, "not found")
    if rel.startswith("img/"):
        root = (d / "img").resolve()
        f = (d / rel).resolve()
        if f == root / "favicon.png" and not f.is_file():
            f = (d / "img" / "p01_01.png").resolve()
        if root in f.parents and f.is_file():
            return FileResponse(f, media_type=TYPES.get(f.suffix.lower(), "application/octet-stream"), headers={"Cache-Control": "no-store"})
        raise HTTPException(404, "not found")
    docs = _pages(d)
    doc = docs.get("/" + rel.strip("/")) if rel.strip("/") else docs["/"]
    return HTMLResponse(_rebase(doc or docs["404"], slug), status_code=200 if doc else 404, headers={"Cache-Control": "no-store"})


# ---- 点検(中のリンク・画像・載せてはいけない物)----
@router.get("/{slug}/check")
def check(slug: str):
    """公開に出るページ(下書きを除く)だけを組み、その中のリンクと画像を調べる。下書きの記事へのリンクは「公開すると行き先がない」"""
    d = _site(slug)
    try:
        _, docs = _render().render_all(d, None, drafts=False)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"ページを組めませんでした: {type(e).__name__}: {e}")
    drafted = {p for p in _pages(d) if p != "404"} - set(docs)
    problems = []
    known = {p for p in docs if p != "404"}
    for p, doc in docs.items():
        if p == "404":
            continue
        for m in re.finditer(r'(?:href|src)="(/[^"#?]*)"', doc):
            u = unquote(m.group(1))
            if u.startswith("/assets/") or u == "/img/favicon.png":
                continue
            if u.startswith("/img/"):
                if not (d / u.lstrip("/")).is_file():
                    problems.append({"page": p, "what": "画像がない", "detail": u})
            elif u.rstrip("/") in drafted:
                problems.append({"page": p, "what": "下書きの記事へのリンク(公開すると行き先がない。先にその記事を公開する)", "detail": u})
            elif u.rstrip("/") not in known and u != "/":
                problems.append({"page": p, "what": "中のリンクの行き先がない", "detail": u})
    for f in (d / "img").iterdir() if (d / "img").is_dir() else []:
        if f.is_file() and f.stat().st_size > 2 * 2**20:
            problems.append({"page": "img/", "what": "画像が重い(2MB 超)", "detail": f"{f.name} {f.stat().st_size / 2**20:.1f}MB"})
    drafts = [p["file"] for p in _detail(d)["posts"] if p["draft"]]
    return {"problems": problems, "pages": len(known), "drafts": drafts}


# ---- 書き出しと公開 ----
def _run(args: list[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run([PY, *args], cwd=REPO, capture_output=True, text=True, timeout=timeout,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def _build(d: Path) -> str:
    r = _run([str(KIT / "render.py"), str(d)], 180)
    if r.returncode != 0:
        raise HTTPException(500, f"書き出しに失敗しました: {(r.stderr or r.stdout).strip()[-800:]}")
    return r.stdout.strip()


def _plan(d: Path, push: bool = False, expect: str = "", message: str = "") -> dict:
    args = [str(KIT / "publish.py"), str(d), "--json"]
    if push:
        args += ["--push", "--expect", expect, "-m", message or "HP を更新"]
    r = _run(args, 300)
    line = (r.stdout.strip().splitlines() or [""])[-1]
    try:
        return json.loads(line)
    except json.JSONDecodeError:
        raise HTTPException(500, f"公開の道具が答えませんでした: {(r.stderr or r.stdout).strip()[-800:]}")


@router.post("/{slug}/render")
def render(slug: str):
    d = _site(slug)
    if not _lock.acquire(blocking=False):
        raise HTTPException(409, "書き出しか公開がもう走っています")
    try:
        return {"log": _build(d), **_detail(d)}
    finally:
        _lock.release()


@router.post("/{slug}/publish/plan")
def publish_plan(slug: str):
    """書き出してから、送ると何が変わるかを見る(何も送らない)"""
    d = _site(slug)
    if not _lock.acquire(blocking=False):
        raise HTTPException(409, "書き出しか公開がもう走っています")
    try:
        _build(d)
        return _plan(d)
    finally:
        _lock.release()


class PublishBody(BaseModel):
    fingerprint: str
    message: str = ""


def _allowed(request: Request) -> bool:
    """埋め込みのターミナルと同じ決まり(main.py の terminal_allowed): ADMIN_TERMINAL_IPS があれば、その機器とこの機体だけ"""
    admin = {ip.strip() for ip in os.getenv("ADMIN_TERMINAL_IPS", "").split(",") if ip.strip()}
    ip = request.client.host if request.client else None
    return not admin or ip in admin or ip in _LOOPBACK


@router.post("/{slug}/publish")
def publish(slug: str, body: PublishBody, request: Request):
    """plan で見せた一覧と同じ指紋のときだけ送る。書き出しはし直さない(見せた out/ のまま送る)"""
    d = _site(slug)
    if not _allowed(request):
        raise HTTPException(403, "公開はこの機体と sola の機器からだけできます")
    if not re.fullmatch(r"[0-9a-f]{16}", body.fingerprint):
        raise HTTPException(422, "先に「公開する」で変わる物の一覧を出してください")
    if not _lock.acquire(blocking=False):
        raise HTTPException(409, "書き出しか公開がもう走っています")
    try:
        res = _plan(d, push=True, expect=body.fingerprint, message=" ".join(body.message.split())[:120])
        res["at"] = time.time()
        _last[slug] = res
        return res
    finally:
        _lock.release()


@router.get("/{slug}/publish/verify")
def publish_verify(slug: str, path: str = "/"):
    """公開した住所を開いて、書き出した物と同じ中身が出ているかを見る(GitHub Pages は 1 分ほどで入れ替わる)"""
    d = _site(slug)
    import httpx
    url = (_detail(d)["url"] or "").rstrip("/")
    rel = path.strip("/")
    local = d / "out" / rel / "index.html" if rel else d / "out" / "index.html"
    try:
        r = httpx.get(url + "/" + rel + ("/" if rel else ""), timeout=15, follow_redirects=True, headers={"Cache-Control": "no-cache"})
    except httpx.HTTPError as e:
        return {"url": url, "status": None, "same": False, "error": str(e)}
    same = local.is_file() and r.status_code == 200 and r.text == local.read_text(encoding="utf-8")
    return {"url": str(r.url), "status": r.status_code, "same": same}


@router.get("/{slug}/history")
def publish_history(slug: str):
    d = _site(slug)
    work = d / "publish_repo"
    if not (work / ".git").is_dir():
        return []
    r = subprocess.run(["git", "log", "-20", "--format=%h%x09%cI%x09%s"], cwd=work, capture_output=True, text=True)
    return [dict(zip(("commit", "at", "message"), l.split("\t", 2))) for l in r.stdout.splitlines() if l.count("\t") >= 2]
