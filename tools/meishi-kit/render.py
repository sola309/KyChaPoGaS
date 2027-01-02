#!/usr/bin/env python3
"""meishi-kit — 名刺を書き出す(入稿の PDF・見本の絵・点検)。🪪 名刺 のタブの「PDF を書き出す」と同じ物。

使い方(repo の直下で):
  backend/.venv/bin/python tools/meishi-kit/render.py backend/data/meishi/<名前>

中身は <名前>/card.yaml(字・絵・行・QR)と img/。書き出し先は <名前>/out/:
  card_97x61_2p.pdf      入稿用(塗り足し 3mm・表裏 2 ページ・TrimBox/BleedBox つき・トンボなし・RGB)
  card_97x61_front.pdf / card_97x61_back.pdf   片面ずつ(表裏を別のファイルで求める印刷所むけ)
  card_91x55_2p.pdf      塗り足しなし(確かめ用)
  look_1.png・look_2.png 仕上がりの見本(300dpi)/ proof_1.png・proof_2.png 赤 = 仕上がり・青 = 安全域
  report.json            点検の結果
PDF の作りは book-kit と同じ(Chromium → 字の対応表の直し → gs で紙の大きさと TrimBox。gs は 1 回だけ)。
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import time
from pathlib import Path

import yaml

KIT = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT))
sys.path.insert(0, str(KIT.parent / "book-kit"))
import card as C  # noqa: E402
import render as bk  # noqa: E402  book-kit の render(fix_tounicode・gs_pdf・pdf_fonts・run を使う。写して直さない)

VARIANTS = [("card_97x61_2p", 3, ["front", "back"]), ("card_97x61_front", 3, ["front"]),
            ("card_97x61_back", 3, ["back"]), ("card_91x55_2p", 0, ["front", "back"])]
QR_DPI = (600, 300, 198)


def status(out: Path, state: str, step: str = "", error: str = ""):
    (out / "status.json").write_text(json.dumps({"state": state, "step": step, "error": error, "t": time.time()}, ensure_ascii=False), encoding="utf-8")


def load(card: Path) -> dict:
    c = yaml.safe_load((card / "card.yaml").read_text(encoding="utf-8"))
    if not isinstance(c, dict) or "front" not in c or "back" not in c:
        raise ValueError("card.yaml に front: と back: が要ります")
    return c


def check(out: Path, c: dict) -> list[dict]:
    checks = []

    def add(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
    for name, bleed, sides in VARIANTS:
        pdf = out / f"{name}.pdf"
        n, sizes = bk.pdf_pages(pdf)
        want = ((C.W + 2 * bleed) * bk.PT, (C.H + 2 * bleed) * bk.PT)
        okp = n == len(sides) and all(abs(a - want[0]) < 0.05 and abs(b - want[1]) < 0.05 for a, b in sizes)
        add(f"{name}: 紙の大きさ", okp, f"{n} ページ・{sizes[0][0] / bk.PT:.2f}×{sizes[0][1] / bk.PT:.2f}mm")
    main = out / "card_97x61_2p.pdf"
    trim = bk.pdf_boxes(main, "TrimBox")
    add("仕上がり枠(TrimBox)", len(trim) == 2 and all(abs(t[2] - t[0] - C.W * bk.PT) < 0.05 for t in trim),
        f"{len(trim)} ページ・{(trim[0][2] - trim[0][0]) / bk.PT:.2f}×{(trim[0][3] - trim[0][1]) / bk.PT:.2f}mm" if trim else "なし")
    fonts = bk.pdf_fonts(main)
    add("フォントの埋め込み", fonts and all(f["embedded"] for f in fonts), f"{len(fonts)} 個・" + "・".join(sorted({f['name'].split('+')[-1] for f in fonts})))
    t3 = [f for f in fonts if f["type"] == "Type 3"]
    add("Type 3 のフォントなし", not t3, "なし" if not t3 else "・".join(f["name"] for f in t3))
    # 画像の解像度(PDF の中の絵の ppi の最小)
    rows = bk.run(["pdfimages", "-list", main]).splitlines()[2:]
    ppis = [int(r.split()[12]) for r in rows if len(r.split()) > 13 and r.split()[12].isdigit()]
    add("絵の解像度(350ppi 以上)", not ppis or min(ppis) >= 350, f"最小 {min(ppis)}ppi・{len(ppis)} 枚" if ppis else "絵なし")
    # QR が読めるか(表のページを何段かの解像度の絵にして、OpenCV で読む)
    import cv2
    url = c["front"]["qr"]["url"]
    tmp = out / "_work" / "qr"
    tmp.mkdir(parents=True, exist_ok=True)
    res = []
    for dpi in QR_DPI:
        bk.run(["pdftoppm", "-r", dpi, "-f", 1, "-l", 1, "-png", main, tmp / f"q{dpi}"])
        img = cv2.imread(str(next(tmp.glob(f"q{dpi}*.png"))))
        val, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
        res.append((dpi, val == url))
        for f in tmp.glob(f"q{dpi}*.png"):
            f.unlink()
    add("QR が読める", all(ok for _, ok in res), "・".join(f"{d}dpi {'○' if ok else '×'}" for d, ok in res) + f"(行き先 {url})")
    return checks


def render(card: Path) -> dict:
    from playwright.sync_api import sync_playwright
    from PIL import Image, ImageDraw
    out = card / "out"
    work = out / "_work"
    work.mkdir(parents=True, exist_ok=True)
    status(out, "running", "組んでいます")
    c = load(card)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        for name, bleed, sides in VARIANTS:
            src = work / f"{name}.html"
            src.write_text(C.page_html(bleed, sides, c, card), encoding="utf-8")
            page.goto(src.as_uri(), wait_until="load")
            page.evaluate("document.fonts.ready")
            page.pdf(path=str(work / f"{name}.raw.pdf"), prefer_css_page_size=True, print_background=True)
        b.close()
    status(out, "running", "PDF を整えています")
    for name, bleed, sides in VARIANTS:
        raw = work / f"{name}.raw.pdf"
        bk.fix_tounicode(raw)
        bk.gs_pdf(raw, out / f"{name}.pdf", (C.W + 2 * bleed, C.H + 2 * bleed), bleed)
    status(out, "running", "見本の絵と点検")
    tmp = work / "proof"
    tmp.mkdir(exist_ok=True)
    for f in tmp.glob("*.png"):
        f.unlink()
    bk.run(["pdftoppm", "-r", 300, "-png", out / "card_97x61_2p.pdf", tmp / "p"])
    px = lambda mm: round(mm / 25.4 * 300)
    for i, f in enumerate(sorted(tmp.glob("p-*.png")), 1):
        im = Image.open(f).convert("RGB")
        im.crop((px(3), px(3), px(94), px(58))).save(out / f"look_{i}.png")
        d = ImageDraw.Draw(im)
        d.rectangle([px(3), px(3), px(94), px(58)], outline=(255, 0, 0), width=2)
        d.rectangle([px(3 + C.SAFE), px(3 + C.SAFE), px(94 - C.SAFE), px(58 - C.SAFE)], outline=(0, 160, 255), width=2)
        im.save(out / f"proof_{i}.png")
    checks = check(out, c)
    files = {f.name: f.stat().st_size for f in out.iterdir() if f.suffix in (".pdf", ".png")}
    rep = {"rendered": time.time(), "checks": checks, "files": files, "title": c.get("title", card.name)}
    (out / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    status(out, "done")
    return rep


if __name__ == "__main__":
    card = Path(sys.argv[1]).resolve()
    try:
        rep = render(card)
    except Exception as e:  # noqa: BLE001
        (card / "out").mkdir(parents=True, exist_ok=True)
        status(card / "out", "failed", "", f"{type(e).__name__}: {e}")
        raise
    bad = [x for x in rep["checks"] if not x["ok"]]
    for x in rep["checks"]:
        print("○" if x["ok"] else "×", x["name"], "—", x["detail"])
    print("書き出した →", card / "out", "(点検 × あり)" if bad else "(点検はすべて ○)")
