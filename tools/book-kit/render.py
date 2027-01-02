#!/usr/bin/env python3
"""book-kit: 本のフォルダ(book.yaml と原稿)から、入稿用の PDF・PNG と点検の報告を作る。

アプリの 📖 本 のタブ(backend/app/routers/books.py)がこの道具をサブプロセスで呼ぶ。手でも走らせられる。

使い方(repo の直下で):
  backend/.venv/bin/python tools/book-kit/render.py backend/data/books/<本>
      [--out DIR]      出力先(既定: <本のフォルダ>/out)
      [--png]          600dpi グレーの PNG も出す(PNG 入稿用)
      [--status FILE]  進み具合を JSON で書く(アプリが読む)
      [--serve PORT]   書き出さず、画面のプレビューだけ立てる(http://127.0.0.1:PORT/?guides=1&view=spread)

作る物:
  raw.pdf           Chromium が組んだまま(紙が少し大きい。途中の物。字の対応表 ToUnicode だけ規格どおりに直す)
  book.pdf          正本(RGB・フォント埋め込み・紙は正確な大きさ・仕上がり枠 TrimBox つき)
  book_gray.pdf     グレースケール(本文 1 色刷りの入稿用)
  book_outline.pdf  グレースケール + 字をすべてアウトライン化
  png/003.png …     600dpi グレー(--png のとき。名前はページ番号)
  proof/            見開きの校正画像(仕上がり線 = 赤・安全線 = 青・ノド = 灰)
  report.json       点検の結果

画面のプレビューと PDF は同じ engine/page.html を開く(見た目が 1 つ)。PNG は PDF から作る。
住所の形はアプリと同じ: …/kit/engine/・…/kit/fonts/・…/kit/b/<本>/(アプリでは頭に /api/books が付く)。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import yaml

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "engine"
REPO = HERE.parents[1]
FONTS = REPO / "backend" / "data" / "fonts"
KIT_FONTS = FONTS / "book-kit"   # Chromium むけに直したフォント(tools/make_fonts.py)。配らない
PT = 72 / 25.4

TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".md": "text/markdown; charset=utf-8", ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".otf": "font/otf", ".ttf": "font/ttf", ".woff2": "font/woff2",
}


# ---- 配る(エンジン・本のフォルダ・フォントを 1 つの住所にまとめる)----
def make_handler(book: Path):
    # フォントは Chromium むけに直した物(KIT_FONTS)を先に見て、なければ元のフォント
    here = f"/kit/b/{book.name}/"
    roots = (("/kit/engine/", ENGINE.resolve()), (here, book.resolve()),
             ("/kit/fonts/", KIT_FONTS.resolve()), ("/kit/fonts/", FONTS.resolve()))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body=b"", ctype="text/plain; charset=utf-8", extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlsplit(self.path)
            path = unquote(url.path)
            if path == "/":
                q = f"?book={quote(book.name)}" + ("&" + url.query if url.query else "")
                return self._send(302, extra={"Location": "/kit/engine/page.html" + q})
            if path == here + "book.json":
                # book.yaml は開くたびに読み直す(直してすぐ画面で見られるように)
                cfg = yaml.safe_load((book / "book.yaml").read_text(encoding="utf-8"))
                return self._send(200, json.dumps(cfg, ensure_ascii=False, default=str).encode(), TYPES[".json"])
            for prefix, root in roots:
                if path.startswith(prefix):
                    f = (root / path[len(prefix):]).resolve()
                    if root in f.parents and f.is_file():
                        return self._send(200, f.read_bytes(), TYPES.get(f.suffix.lower(), "application/octet-stream"))
            self._send(404, b"not found")

    return Handler


def start_server(book: Path, port: int = 0):
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(book))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# ---- 進み具合(アプリが読む)----
class Status:
    def __init__(self, path):
        self.path = Path(path) if path else None
        self.data = {"state": "running", "step": "", "pid": os.getpid(), "started": time.time(), "finished": None, "ok": None, "error": None}

    def write(self, **kw):
        self.data.update(kw)
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def step(self, name):
        self.write(step=name)


# ---- 組む ----
def build_pdf(url: str, pdf: Path):
    from playwright.sync_api import sync_playwright

    logs = []
    with sync_playwright() as p:
        # ヒンティングを切り、画面と刷りで字の幅が同じになるようにする(行の折り返しがずれない)
        browser = p.chromium.launch(args=["--font-render-hinting=none"])
        page = browser.new_page(viewport={"width": 1280, "height": 1000}, device_scale_factor=2)
        page.on("console", lambda m: logs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.on("response", lambda r: logs.append(f"http {r.status}: {r.url}") if r.status >= 400 else None)
        page.emulate_media(media="print")
        page.goto(url, wait_until="load")
        page.wait_for_function("window.BookKit && (BookKit.ready || BookKit.error)", timeout=120_000)
        err = page.evaluate("BookKit.error")
        if err:
            browser.close()
            raise SystemExit("エンジンが止まりました:\n" + err + "\n" + "\n".join(logs))
        report = page.evaluate("BookKit.report")
        page.pdf(path=str(pdf), prefer_css_page_size=True, print_background=True)
        version = browser.version
        browser.close()
    return report, logs, version


# ---- 確かめる ----
def run(cmd, err=None):
    r = subprocess.run([str(c) for c in cmd], check=True, capture_output=True)
    if err is not None:
        err.extend(t for t in r.stderr.decode("utf-8", "replace").splitlines() if t.strip())
    return r.stdout.decode("utf-8", "replace")


def pdf_pages(pdf):
    out = run(["pdfinfo", "-f", 1, "-l", 9999, pdf])
    n = int(re.search(r"^Pages:\s+(\d+)", out, re.M).group(1))
    sizes = [(float(a), float(b)) for a, b in re.findall(r"^Page\s+\d+ size:\s+([\d.]+) x ([\d.]+) pts", out, re.M)]
    return n, sizes


def pdf_boxes(pdf, key):
    out = run(["pdfinfo", "-box", "-f", 1, "-l", 9999, pdf])
    return [tuple(float(v) for v in m) for m in re.findall(rf"^Page\s+\d+ {key}:\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", out, re.M)]


FONT_ROW = re.compile(
    r"^(?P<name>.*?)\s+(?P<type>CID Type 0C \(OT\)|CID TrueType \(OT\)|CID Type 0C|CID Type 0|CID TrueType|"
    r"Type 1C \(OT\)|TrueType \(OT\)|Type 1C|Type 1|Type 3|TrueType)\s+(?P<enc>.*?)\s+"
    r"(?P<emb>yes|no)\s+(?P<sub>yes|no)\s+(?P<uni>yes|no)\s+\d+\s+\d+\s*$")


def pdf_fonts(pdf):
    rows = []
    for line in run(["pdffonts", pdf]).splitlines()[2:]:
        m = FONT_ROW.match(line)
        if m:
            rows.append({"name": m["name"].strip(), "type": m["type"], "embedded": m["emb"] == "yes", "subset": m["sub"] == "yes"})
        elif line.strip():
            rows.append({"name": line.strip(), "type": "?", "embedded": False, "subset": False})
    return rows


def squash(s):
    # 大文字と小文字は区別しない(CSS の text-transform で、画面の字と PDF の字が食い違うため)
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).lower()


def pdf_text(pdf):
    """ページごとの字(照らし合わせ用に詰めた物)と、字の中に混じった制御文字の数。"""
    raw = run(["pdftotext", "-raw", pdf, "-"])
    return [squash(t) for t in raw.split("\f")], len(re.findall(r"[\x00-\x08\x0b\x0e-\x1f]", raw))


def check_breaks(report, texts):
    """エンジンが画面で数えた「各ページで最初・最後に始まる段落」が、PDF でも同じページにあるか。"""
    bad, n = [], 0
    for i, p in enumerate(report["pages"]):
        here = texts[i] if i < len(texts) else ""
        for key in ("head", "tail"):
            t = p.get(key)
            if not t:
                continue
            t = squash(t)
            n += 1
            if t not in here:
                bad.append(f"p.{p['no']} の{'頭' if key == 'head' else '終わり'}の段落「{t}」が PDF のそのページにない")
        t = p.get("head")
        if t and i > 0 and report["pages"][i - 1]["kind"] == p["kind"] and squash(t) in texts[i - 1]:
            bad.append(f"p.{p['no']} の頭の段落「{squash(t)}」が PDF では前のページにある")
    return n, bad


GS = ["gs", "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.4",
      "-dAutoRotatePages=/None", "-dPreserveAnnots=false",   # 目次・注のリンクは刷り物に要らないので落とす
      # 画面の写しの細い字をつぶさない: 間引かない・JPEG にしない
      "-dDownsampleColorImages=false", "-dDownsampleGrayImages=false", "-dDownsampleMonoImages=false",
      "-dAutoFilterColorImages=false", "-dAutoFilterGrayImages=false",
      "-dColorImageFilter=/FlateEncode", "-dGrayImageFilter=/FlateEncode"]
GS_GRAY = ["-sColorConversionStrategy=Gray", "-dProcessColorModel=/DeviceGray"]


def _split_bfrange(lo, hi, dst):
    """bfrange の 1 行を、元の字コードと行き先の下 1 バイトが境目(FF → 00)をまたがない行に分ける。"""
    out = []
    while lo <= hi:
        n = min(hi - lo, 0xFF - (lo & 0xFF), 0xFF - (dst & 0xFF))
        out.append((lo, lo + n, dst))
        lo, dst = lo + n + 1, dst + n + 1
    return out


def fix_tounicode(pdf: Path):
    """Chromium の PDF の字の対応表(ToUnicode)を、規格どおりに読んでも同じ字になるよう書き直す(その場で上書き)。

    Skia は bfrange の行き先を、下 1 バイトの境目をまたいで書く(<1971> <1972> <66FF> = 替・最)。
    規格では行き先の下 1 バイトだけを足すので、gs はこれを 替・昀(U+6600)と読み、book.pdf から取り出す字が化ける。
    またぐ行だけを境目で分ける。字の形・並び・絵は変えない。分けた行の数を返す。"""
    import zlib

    data = pdf.read_bytes()
    xref_at = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
    tail = data[xref_at:]
    if not tail.startswith(b"xref"):
        return 0  # 相互参照が表でない PDF(xref ストリーム)は扱わない
    trailer_at = tail.index(b"trailer")
    table, pos = [], tail.index(b"\n") + 1  # [(最初の番号, [20 バイトの行, …])]
    while pos < trailer_at:
        eol = tail.index(b"\n", pos)
        first, count = map(int, tail[pos:eol].split())
        rows = [tail[eol + 1 + 20 * i: eol + 21 + 20 * i] for i in range(count)]
        table.append((first, rows))
        pos = eol + 1 + 20 * count
    offsets = {first + i: int(r[:10]) for first, rows in table for i, r in enumerate(rows) if r[17:18] == b"n"}

    row_re = re.compile(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]{4})>")

    def block(m):
        lines = [t for t in m.group(1).splitlines() if t.strip()]
        rows = [row_re.fullmatch(t.strip()) for t in lines]
        if not all(rows):
            return m.group(0), 0  # 配列や 2 字以上の行き先がある範囲はそのまま
        out, fixed = [], 0
        for r in rows:
            lo, hi, dst = r.groups()
            parts = _split_bfrange(int(lo, 16), int(hi, 16), int(dst, 16))
            fixed += len(parts) > 1
            out += [b"<%0*X> <%0*X> <%04X>" % (len(lo), a, len(lo), z, d) for a, z, d in parts]
        if not fixed:
            return m.group(0), 0
        return b"\n".join(b"%d beginbfrange\n%s\nendbfrange" % (len(out[i:i + 100]), b"\n".join(out[i:i + 100]))
                          for i in range(0, len(out), 100)), fixed

    edits, total = [], 0
    for num in sorted({int(n) for n in re.findall(rb"/ToUnicode (\d+) 0 R", data)}):
        start = offsets[num]
        head = re.compile(rb"%d 0 obj\s*<<(.*?)>>\s*stream\r?\n" % num, re.S).match(data, start)
        if not head or b"/FlateDecode" not in head.group(1):
            continue
        length = int(re.search(rb"/Length (\d+)", head.group(1)).group(1))
        cmap, fixed = zlib.decompress(data[head.end():head.end() + length]), 0
        pieces, last = [], 0
        for m in re.finditer(rb"\d+ beginbfrange(.*?)endbfrange", cmap, re.S):
            text, n = block(m)
            pieces += [cmap[last:m.start()], text]
            last, fixed = m.end(), fixed + n
        if not fixed:
            continue
        body = zlib.compress(b"".join(pieces) + cmap[last:], 9)
        d = re.sub(rb"/Length \d+", b"/Length %d" % len(body), head.group(1))
        end = data.index(b"endobj", head.end() + length) + len(b"endobj")
        edits.append((start, end, b"%d 0 obj\n<<%s>> stream\n%s\nendstream\nendobj" % (num, d, body)))
        total += fixed
    if not edits:
        return 0

    out, last, shift = bytearray(), 0, []
    for start, end, chunk in sorted(edits):
        out += data[last:start] + chunk
        shift.append((start, len(chunk) - (end - start)))
        last = end
    out += data[last:xref_at]
    moved = lambda o: o + sum(dl for s, dl in shift if s < o)
    xref = bytearray(b"xref\n")
    for first, rows in table:
        xref += b"%d %d\n" % (first, len(rows))
        xref += b"".join(b"%010d%s" % (moved(int(r[:10])), r[10:]) if r[17:18] == b"n" else r for r in rows)
    trailer = tail[trailer_at:]
    trailer = trailer[:trailer.rindex(b"startxref")] + b"startxref\n%d\n%%%%EOF\n" % len(out)
    pdf.write_bytes(bytes(out + xref + trailer))
    return total


def gs_pdf(src, dst, page_mm, bleed_mm, extra=(), err=None):
    """gs で書き直す。紙を正確な大きさにして、仕上がり枠(TrimBox)と塗り足し枠(BleedBox)を全ページに付ける。

    Chromium は紙を少し大きく書き出す(188×263mm が 533.04×745.92pt。正しくは 532.91×745.51pt)。
    左上から組むので余りは右と下にある。PDF の原点は左下なので、下の余りのぶんだけ絵を下げて切り落とす。"""
    w, h = (mm * PT for mm in page_mm)
    b = bleed_mm * PT
    dy = pdf_pages(src)[1][0][1] - h
    boxes = f"[ /TrimBox [{b:.3f} {b:.3f} {w - b:.3f} {h - b:.3f}] /BleedBox [0 0 {w:.3f} {h:.3f}] /PAGE pdfmark"
    # 枠はページを出す直前(EndPage の理由 0 = showpage)に付ける。BeginPage だと最後のページの後にも 1 回呼ばれてしまう
    ps = f"<</PageOffset [0 {-dy:.3f}] /EndPage {{0 eq {{pop {boxes} true}} {{pop false}} ifelse}}>> setpagedevice"
    run(GS + list(extra) + ["-dFIXEDMEDIA", f"-dDEVICEWIDTHPOINTS={w:.3f}", f"-dDEVICEHEIGHTPOINTS={h:.3f}",
                            f"-sOutputFile={dst}", "-c", ps, "-f", src], err)


def picture_diff(a_pdf, b_pdf, tmp: Path, dpi=100):
    """2 つの PDF を画像にして、左上をそろえて比べる(後処理で絵が動いたり変わったりしていないか)。0〜255 の平均の差。"""
    import numpy as np
    from PIL import Image

    tmp.mkdir(parents=True, exist_ok=True)
    for k, f in (("a", a_pdf), ("b", b_pdf)):
        run(["pdftoppm", "-r", dpi, "-gray", "-png", f, tmp / k])
    worst = 0.0
    for fa, fb in zip(numbered(tmp, "a"), numbered(tmp, "b")):
        a, b = (np.asarray(Image.open(f)).astype(float) for f in (fa, fb))
        h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
        worst = max(worst, float(np.abs(a[:h, :w] - b[:h, :w]).mean()))
    shutil.rmtree(tmp)
    return worst


def is_gray(pdf, tmp: Path):
    """低い解像度でカラーのまま画像にして、色が残っていないか見る(字・線・塗り・画像をまとめて)。"""
    import numpy as np
    from PIL import Image

    tmp.mkdir(parents=True, exist_ok=True)
    run(["pdftoppm", "-r", 40, "-png", pdf, tmp / "g"])
    worst = 0
    for f in tmp.glob("g-*.png"):
        a = np.asarray(Image.open(f).convert("RGB")).astype(int)
        worst = max(worst, int(np.abs(a[..., 0] - a[..., 1]).max()), int(np.abs(a[..., 1] - a[..., 2]).max()))
    shutil.rmtree(tmp)
    return worst


def numbered(folder: Path, stem: str):
    return sorted(folder.glob(stem + "-*.png"), key=lambda f: int(f.stem.rsplit("-", 1)[1]))


# ---- 見開きの校正画像 ----
def proofs(pdf, out: Path, report, dpi=110, folder="proof"):
    from PIL import Image, ImageDraw, ImageFont

    k = dpi / 110   # 帯・字・線は 110dpi のときの大きさを基準に、解像度に合わせて伸ばす
    tmp = out / "_pp"
    tmp.mkdir(parents=True, exist_ok=True)
    run(["pdftoppm", "-r", dpi, "-png", pdf, tmp / "p"])
    files = numbered(tmp, "p")
    g = report["geometry"]
    px = lambda mm: round(mm / 25.4 * dpi)
    bleed, safe = px(g["bleed"]), px(5)
    imgs = {p["no"]: Image.open(f).convert("RGB") for p, f in zip(report["pages"], files)}
    kinds = {p["no"]: p["kind"] for p in report["pages"]}
    W, H = next(iter(imgs.values())).size
    half = W - bleed
    bar, pad, lw = round(44 * k), round(18 * k), max(1, round(k))
    font = ImageFont.truetype(str(FONTS / "NotoSansJP-Medium.otf"), round(20 * k))
    names = {"title": "扉", "toc": "目次", "chapter": "本文", "colophon": "奥付", "blank": "白"}
    left_binding = report["binding"] == "left"
    first, last = min(imgs), max(imgs)
    spreads, made = [], ["all_spreads.png"]
    n = first - (first % 2)   # 見開きは(偶数, 奇数)の組
    while n <= last:
        # 左綴じ(横書き)は偶数ページが左。右綴じ(縦書き)は偶数ページが右
        pair = (n, n + 1) if left_binding else (n + 1, n)
        sp = Image.new("RGB", (half * 2, H + bar), (60, 62, 66))
        d = ImageDraw.Draw(sp)
        for side, no in enumerate(pair):
            x0 = side * half
            if no in imgs:
                im = imgs[no]
                # ノド側の塗り足しだけ落として、真ん中で合わせる
                sp.paste(im.crop((0, 0, half, H)) if side == 0 else im.crop((bleed, 0, W, H)), (x0, bar))
                label = f"p.{no}  {names.get(kinds[no], kinds[no])}"
            else:
                d.rectangle((x0, bar, x0 + half - 1, bar + H - 1), fill=(150, 152, 156))
                label = "表 2(表紙の裏)" if no == 2 else "表 3(裏表紙の裏)" if no == last + 1 else "(本文の外)"
            tw = d.textlength(label, font=font)
            d.text((x0 + (half - tw) / 2, round(9 * k)), label, font=font, fill=(240, 240, 240))
            # 仕上がり線(赤)と安全線(青・仕上がりから 5mm)。ノド側は真ん中の線
            tx0, tx1 = (x0 + bleed, x0 + half) if side == 0 else (x0, x0 + half - bleed)
            ty0, ty1 = bar + bleed, bar + H - bleed
            d.rectangle((tx0, ty0, tx1 - 1, ty1 - 1), outline=(255, 0, 80), width=lw)
            d.rectangle((tx0 + safe, ty0 + safe, tx1 - 1 - safe, ty1 - 1 - safe), outline=(0, 150, 255), width=lw)
        d.line((half, bar, half, bar + H), fill=(120, 120, 120), width=lw)
        name = f"spread_{pair[0]:03d}_{pair[1]:03d}.png"
        (out / folder).mkdir(parents=True, exist_ok=True)
        sp.save(out / folder / name)
        spreads.append(sp)
        made.append(name)
        n += 2
    sheet = Image.new("RGB", (half * 2 + pad * 2, sum(s.height + pad for s in spreads) + pad), (36, 37, 40))
    y = pad
    for s in spreads:
        sheet.paste(s, (pad, y))
        y += s.height + pad
    sheet.save(out / folder / "all_spreads.png")
    shutil.rmtree(tmp)
    return made


def sweep(folder: Path, keep, stale: Path):
    """前の刷りの残り(今回の刷りにない PNG)を、消さずに _stale/ へ移す。入稿のフォルダに古いページを混ぜないため"""
    moved = []
    for f in sorted(folder.glob("*.png")):
        if f.name not in keep:
            stale.mkdir(parents=True, exist_ok=True)
            f.replace(stale / f"{folder.name}_{f.name}")
            moved.append(f"{folder.name}/{f.name}")
    return moved


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("book", type=Path, help="book.yaml のあるフォルダ")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--png", action="store_true", help="600dpi グレーの PNG も出す")
    ap.add_argument("--status", type=Path, metavar="FILE", help="進み具合を JSON で書く")
    ap.add_argument("--serve", type=int, metavar="PORT", help="画面のプレビューだけ立てる")
    a = ap.parse_args()
    book = a.book.resolve()
    if not (book / "book.yaml").is_file():
        raise SystemExit(f"book.yaml がありません: {book}")

    if a.serve is not None:
        srv = start_server(book, a.serve)
        print(f"プレビュー: http://127.0.0.1:{srv.server_address[1]}/?guides=1&view=spread  (Ctrl+C で止める)")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            return

    out = (a.out or book / "out").resolve()
    out.mkdir(parents=True, exist_ok=True)
    st = Status(a.status)
    st.step("組む(Chromium)")
    try:
        ok = render(book, out, a.png, st)
    except BaseException as e:   # 止まった理由をアプリに見せてから、そのまま止まる
        st.write(state="failed", ok=False, finished=time.time(), error=str(e) or type(e).__name__)
        raise
    st.write(state="done", step="", ok=ok, finished=time.time())
    sys.exit(0 if ok else 1)


def render(book: Path, out: Path, want_png: bool, st: Status):
    srv = start_server(book)
    url = f"http://127.0.0.1:{srv.server_address[1]}/kit/engine/page.html?book={quote(book.name)}"
    raw, pdf, gray, outline = out / "raw.pdf", out / "book.pdf", out / "book_gray.pdf", out / "book_outline.pdf"
    try:
        report, logs, version = build_pdf(url, raw)
    finally:
        srv.shutdown()

    st.step("PDF を整える(Ghostscript)")
    page_mm, bleed = report["page_mm"], report["geometry"]["bleed"]
    fix_tounicode(raw)
    gs_logs = []
    gs_pdf(raw, pdf, page_mm, bleed, err=gs_logs)
    # グレー版・アウトライン版も Chromium の PDF から作る。gs が書いた book.pdf を gs にもう一度通すと、gs の書いた
    # 字の対応表(bfrange <3BFF> <3CFF> <30E1> のような行)を読み違え、取り出す字がずれる(カタカナが 2 字ずれた・12/23)
    gs_pdf(raw, gray, page_mm, bleed, GS_GRAY, gs_logs)
    gs_pdf(raw, outline, page_mm, bleed, GS_GRAY + ["-dNoOutputFonts"], gs_logs)
    made = (pdf, gray, outline)

    st.step("点検")
    checks = []
    add = lambda name, ok, detail: checks.append({"name": name, "ok": bool(ok), "detail": detail})

    n, _ = pdf_pages(pdf)
    add("ページ数(画面 = PDF)", n == report["total_pages"] == pdf_pages(raw)[0], f"画面 {report['total_pages']} / PDF {n}")
    want = [mm * PT for mm in page_mm]
    off = max(max(abs(w - want[0]), abs(h - want[1])) for f in made for w, h in pdf_pages(f)[1])
    w0, h0 = pdf_pages(raw)[1][0]
    add("紙の大きさ", off < 0.02, f"{page_mm[0]}×{page_mm[1]}mm = {want[0]:.2f}×{want[1]:.2f}pt・ずれ最大 {off:.3f}pt(Chromium のままでは {w0:.2f}×{h0:.2f}pt)")
    b = bleed * PT
    trim = (b, b, want[0] - b, want[1] - b)
    boxes = [t for f in made for t in pdf_boxes(f, "TrimBox")]
    ok = len(boxes) == n * len(made) and all(max(abs(x - y) for x, y in zip(t, trim)) < 0.02 for t in boxes)
    add("仕上がり枠(TrimBox)", ok, f"3 つの PDF の全ページ・{trim[0]:.2f} {trim[1]:.2f} {trim[2]:.2f} {trim[3]:.2f}pt" if ok else f"付いていないページがある({len(boxes)} / {n * len(made)})")
    d = picture_diff(raw, pdf, out / "_d")
    add("後処理で絵が変わっていない", d < 0.5, f"Chromium のままの PDF との差 平均 {d:.3f} / 255")

    fonts = pdf_fonts(pdf)
    not_emb = [f["name"] for f in fonts if not f["embedded"]]
    type3 = [f["name"] for f in fonts if f["type"] == "Type 3"]
    type3_raw = sum(f["type"] == "Type 3" for f in pdf_fonts(raw))
    add("フォントの埋め込み", not not_emb, f"{len(fonts)} 個すべて埋め込み" if not not_emb else "埋め込みなし: " + ", ".join(not_emb))
    add("Type 3 フォントなし", not type3 and not type3_raw,
        "なし" if not type3 and not type3_raw else f"{len(type3)} 個・Chromium のままでは {type3_raw} 個(印刷所によっては不可 → アウトライン版を使う)")

    texts, ctrl = pdf_text(pdf)
    k, bad = check_breaks(report, texts)
    add("ページ送り(画面 = PDF)", not bad, f"{k} か所を照らして一致" if not bad else " / ".join(bad))
    add("PDF の字が読み取れる", not ctrl, "制御文字なし" if not ctrl else f"制御文字が {ctrl} 個(フォントの字の割り当てのせいで、検索・コピーの字が化ける)")

    add("グレー版に色がない", (c := is_gray(gray, out / "_g")) == 0, f"RGB の差 最大 {c}")
    add("グレー版のページ数", pdf_pages(gray)[0] == n, f"{pdf_pages(gray)[0]}")
    add("アウトライン版にフォントがない", not (of := pdf_fonts(outline)), f"残り {len(of)} 個")

    stale, swept = out / "_stale" / time.strftime("%Y%m%d_%H%M%S"), []
    if want_png:
        st.step("PNG(600dpi)")
        png = out / "png"
        png.mkdir(exist_ok=True)
        run(["pdftoppm", "-r", 600, "-gray", "-png", gray, png / "_p"])
        from PIL import Image
        dims = set()
        for p, f in zip(report["pages"], numbered(png, "_p")):
            dims.add(Image.open(f).size)
            f.replace(png / f"{p['no']:03d}.png")
        wpx = [round(mm / 25.4 * 600) for mm in report["page_mm"]]
        ok = all(abs(w - wpx[0]) <= 1 and abs(h - wpx[1]) <= 1 for w, h in dims)
        add("PNG の大きさ(600dpi)", ok, " ".join(f"{w}×{h}" for w, h in sorted(dims)) + f"(めやす {wpx[0]}×{wpx[1]})")
        swept += sweep(png, {f"{p['no']:03d}.png" for p in report["pages"]}, stale)

    st.step("校正画像")
    spreads = proofs(pdf, out, report)
    swept += sweep(out / "proof", set(spreads), stale)

    errs = [p for p in report["problems"] if p["level"] == "error"]
    warns = [p for p in report["problems"] if p["level"] != "error"]
    add("エンジンの点検(はみ出し・図・注)", not errs, f"誤り {len(errs)}・注意 {len(warns)}")
    add("ブラウザの記録", not logs, "なし" if not logs else " / ".join(logs[:5]))
    add("Ghostscript の記録", not gs_logs, "なし" if not gs_logs else " / ".join(sorted(set(gs_logs))[:5]))

    report.update(checks=checks, pdf_fonts=fonts, chromium=version, logs=logs, gs_logs=gs_logs,
                  files={f.name: f.stat().st_size for f in made}, proofs=spreads, png=bool(want_png), rendered=time.time())
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    g = report["geometry"]
    print(f"== {report['title']} ==  Chromium {version}")
    print(f"版面 {g['tbw']}×{g['tbh']}mm  天 {g['top']} ノド {g['inner']} 小口 {g['outer']} 地 {g['bottom']}mm  本文 {g['fs']}Q / 行送り {g['lh']}Q")
    print(f"{n} ページ(p.{report['pages'][0]['no']}〜p.{report['pages'][-1]['no']})・見開き {len(spreads) - 1} 枚")
    for c in report["chapters"]:
        print(f"  p.{c['start']:>3} {c['type']:8} {c['pages']} ページ  {c['title'] or ''}")
    for c in checks:
        print(("  ○ " if c["ok"] else "  × ") + c["name"] + ": " + c["detail"])
    for p in report["problems"]:
        print(f"  [{p['level']}] p.{p.get('page', '-')} {p['what']}: {p['detail']}")
    for f in report.get("floats", []):
        print(f"  [送り込み] p.{f.get('page', '-')} の下の空き {f['gap_before_mm']}mm → {f['gap_after_mm']}mm: 次のページへ送られた「{f['block']}」の前へ、後ろの {f['moved']} つを動かした")
    if swept:
        print(f"  [片づけ] 前の刷りの残り {len(swept)} つを {stale.relative_to(out)}/ へ移した: " + " ".join(swept))
    for f in made:
        print(f"  {f.name}  {f.stat().st_size / 1024:.0f} KB")
    print("出力:", out)
    return all(c["ok"] for c in checks)


if __name__ == "__main__":
    main()
