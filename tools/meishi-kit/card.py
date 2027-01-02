"""meishi-kit — 名刺の作り(1 枚の HTML を、画面のプレビューにも入稿の PDF にも使う)。

中身は名刺のフォルダの card.yaml(字・絵・行・QR の行き先)。作りは 12/29 に入稿した v15
(outputs/hp-meishi/meishi-1229/render_card_v15.py)から、効いている最後の定義だけを写して、値を card.yaml に出した物。
大きさは日本の標準 91×55mm(塗り足し 3mm で 97×61mm)。長さはすべて mm、字は pt。

決まり(名刺のやりとりで分かったこと):
- 細い枠・札・クリップは、地と字を 1 つの SVG で描く(箱を重ねると Chromium の PDF で 0.1〜0.2mm ずれる)。
- フォントは book-kit の直したフォント(BK Gothic・BK Display)と DejaVu Sans Mono。用意した太さだけ使う(合成の太字は Type 3 になる)。
- フォントに無い記号(⇔ など)は使わない(別のフォントに落ちて Type 3 になる)。
"""
from __future__ import annotations

import math
import re
import subprocess
from pathlib import Path
from typing import Callable

KIT = Path(__file__).resolve().parent
REPO = KIT.parents[1]
FONTS = REPO / "backend" / "data" / "fonts" / "book-kit"
MONO = Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")
QRLIB = Path("/opt/Orca/resources/node_modules/qrcode")   # MIT の qrcode 1.5.4(読むだけで使う。何も入れない)
W, H = 91.0, 55.0

# 同人誌の表紙・名刺 v15 と同じ色
BG, PANEL, EDGE, BAR, TABS = "#0d090b", "#150f12", "#2a1f23", "#0a0708", "#120c0e"
TXT, MUTED, STAT = "#eadfe2", "#b9a9ae", "#8d7d82"
ROSE, TABON, SEL = "#d6405d", "#bf2747", "#3a1820"
LANE_A, LANE_B = "#160f12", "#1a1416"
SAFE = 3.6
PT = 0.3528  # 1pt = mm
CAP = {"MONO": 0.73, "BKD": 0.74, "BKG": 0.76}   # 字の見た目のまん中を出すための高さ(em)
TAB_NAMES = ["編集", "AI", "構成", "音楽", "LoRA", "コンパニオン", "スタジオ", "本"]

Url = Callable[[Path], str]   # ファイル → 住所(PDF のときは file://、画面のプレビューのときは /api/…)


def esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


# ---- QR ----
def qr_svg(url: str, cache: Path) -> str:
    """QR を SVG で(誤り訂正 M・余白 4 セル)。同じ住所なら cache を使う。"""
    key = cache.with_suffix(".url")
    if cache.is_file() and key.is_file() and key.read_text(encoding="utf-8") == url:
        return cache.read_text(encoding="utf-8")
    js = ("const q=require(%r);q.toString(process.argv[1],{type:'svg',errorCorrectionLevel:'M',margin:4,"
          "color:{dark:'#000000',light:'#ffffff'}}).then(s=>process.stdout.write(s)).catch(e=>{console.error(e);process.exit(1)})") % str(QRLIB)
    out = subprocess.run(["node", "-e", js, url], capture_output=True, text=True, check=True).stdout
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(out, encoding="utf-8")
    key.write_text(url, encoding="utf-8")
    return out


def qr_framed(q, pad, color, qr, r=0.6):
    """枠(color)・白い台・QR を 1 つの SVG に描く。単位 mm。"""
    vb = re.search(r'viewBox="0 0 (\d+) (\d+)"', qr).group(1)
    inner = re.sub(r"^<svg[^>]*>|</svg>\s*$", "", qr.strip())
    t = q + 2 * pad
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {t:.3f} {t:.3f}" style="width:100%;height:100%;display:block">'
            f'<rect x="0" y="0" width="{t:.3f}" height="{t:.3f}" rx="{r}" fill="{color}"/>'
            f'<rect x="{pad:.3f}" y="{pad:.3f}" width="{q:.3f}" height="{q:.3f}" fill="#fff"/>'
            f'<svg x="{pad:.3f}" y="{pad:.3f}" width="{q:.3f}" height="{q:.3f}" viewBox="0 0 {vb} {vb}" shape-rendering="crispEdges">{inner}</svg></svg>')


# ---- 部品 ----
def box(x, y, w, h, style="", inner=""):
    return f'<div style="position:absolute;left:{x:.2f}mm;top:{y:.2f}mm;width:{w:.2f}mm;height:{h:.2f}mm;{style}">{inner}</div>'


def text(x, y, s, style="", right=False):
    side = f"right:{91 - x:.2f}mm" if right else f"left:{x:.2f}mm"
    return f'<div style="position:absolute;{side};top:{y:.2f}mm;white-space:nowrap;{style}">{s}</div>'


def wordmark(size, extra=""):
    r = lambda t: f'<span style="color:{ROSE}">{t}</span>'
    return f'<span style="display:block;font:700 {size}pt/1 BKD;color:#fff;letter-spacing:-.01em;{extra}">{r("Ky")}Cha{r("Po")}Ga{r("S")}</span>'


def appbar(bleed, right_html):
    """上の帯(状態)とタブの段。地は塗り足しまで。"""
    return (box(-bleed, 7.0, 91 + 2 * bleed, 4.5, f"background:{TABS};border-bottom:.25mm solid {EDGE};")
            + box(-bleed, -bleed, 91 + 2 * bleed, 7.0 + bleed, f"background:{BAR};border-bottom:.25mm solid {EDGE};")
            + text(SAFE, 3.7, wordmark(6.4))
            + text(91 - SAFE, 4.25, right_html, f"font:500 4.3pt/1 BKD;color:{STAT};letter-spacing:.02em;", right=True))


def text_w(t, fam, size_pt, ls_em=0.0):
    """字の幅の見積もり(mm)。MONO は 0.602em・和文 1em・BKG の英数 0.56em・BKD の英数 0.55em。"""
    em = size_pt * PT
    w = 0.0
    for ch in t:
        if fam == "MONO":
            w += 0.602
        elif ord(ch) > 0x2E7F:
            w += 1.0
        elif ch == " ":
            w += 0.26
        else:
            w += 0.56 if fam == "BKG" else 0.55
        w += ls_em
    return w * em


def label(x, y, t, fam="BKG", weight=700, size=3.5, fg="#fff", bg=None, border=None, pad=0.8, h=2.4, w=None, r=0.35, ls=0.0, anchor="left"):
    """札 = 1 つの SVG(地・縁・字)。字の基線を札の高さのまん中 + 字面の半分に置く。"""
    tw = text_w(t, fam, size, ls)
    ww = w if w is not None else tw + 2 * pad
    if anchor == "center":
        x -= ww / 2
    elif anchor == "right":
        x -= ww
    base = h / 2 + CAP[fam] * size * PT / 2
    rect = ""
    if bg or border:
        bw = 0.2 if border else 0
        rect = (f'<rect x="{bw / 2:.3f}" y="{bw / 2:.3f}" width="{ww - bw:.3f}" height="{h - bw:.3f}" rx="{r}" '
                f'fill="{bg or "none"}" {f"stroke={chr(34)}{border}{chr(34)} stroke-width={chr(34)}{bw}{chr(34)}" if border else ""}/>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ww:.3f} {h:.3f}" style="width:100%;height:100%;display:block;overflow:visible">'
           f'{rect}<text x="{ww / 2:.3f}" y="{base:.3f}" text-anchor="middle" font-family="{fam}" font-weight="{weight}" '
           f'font-size="{size * PT:.3f}" letter-spacing="{ls * size * PT:.3f}" fill="{fg}">{esc(t)}</text></svg>')
    return box(x, y, ww, h, "", svg), ww


def tabrow(on, right_html=""):
    out, x = [], SAFE - 1.2
    for t in TAB_NAMES:
        html, w = label(x, 7.75, t, "BKG", 700 if t == on else 500, 4.4, "#fff" if t == on else MUTED, TABON if t == on else None, pad=1.25, h=2.95, r=0.45)
        out.append(html)
        x += w + 0.45
    if right_html:
        out.append(text(91 - SAFE, 8.5, esc(right_html), "font:400 4.6pt/1 MONO;color:#fff;", right=True))
    return "".join(out)


def panel(x, y, w, h, style="", inner=""):
    return box(x, y, w, h, f"background:{PANEL};border:.25mm solid {EDGE};border-radius:.7mm;overflow:hidden;{style}", inner)


def lanes(y0, rows, bleed, label_w=9.4):
    """タイムラインの行の地と見出し。rows = [(見出し, 高さ)]。各行の上端 y を返す。"""
    out, ys, y = [], [], y0
    for i, (lab, h) in enumerate(rows):
        out.append(box(-bleed, y, 91 + 2 * bleed, h, f"background:{LANE_A if i % 2 == 0 else LANE_B};"))
        fam = "BKD" if lab.isascii() else "BKG"
        out.append(text(SAFE, y + h / 2 - 0.75, esc(lab), f"font:500 3.7pt/1 {fam};color:{STAT};"))
        ys.append(y)
        y += h
    out.append(box(label_w + 2.6, y0, 0.2, y - y0 + bleed + 1, f"background:{EDGE};"))
    return "".join(out), ys, y


def beat_ticks(x0, x1, y, h, step=1.25):
    out, i, x = [], 0, x0
    while x <= x1:
        big = i % 4 == 0
        out.append(box(x, y + 0.25, 0.32 if big else 0.16, h - 0.5, f"background:{ROSE if big else '#5a474d'};"))
        i += 1
        x = x0 + i * step
    return "".join(out)


def svg_text(x, y_mid, t, fam, weight, size, fg, anchor="start", ls=0.0):
    """y_mid = 字面のまん中にしたい高さ(mm)。基線 = y_mid + 字面の半分。"""
    base = y_mid + CAP[fam] * size * PT / 2
    return (f'<text x="{x:.3f}" y="{base:.3f}" text-anchor="{anchor}" font-family="{fam}" font-weight="{weight}" '
            f'font-size="{size * PT:.3f}" letter-spacing="{ls * size * PT:.3f}" fill="{fg}">{esc(t)}</text>')


def svg_box(x, y, w, h, inner):
    return box(x, y, w, h, "", f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.3f} {h:.3f}" '
                                f'style="width:100%;height:100%;display:block;overflow:visible">{inner}</svg>')


def blocks(x0, y, h, widths, colors, labels=None, gap=0.3, x_end=None, lab_font=("BKG", 700, 3.4, "#f6e9ec")):
    """構成・カットの札: 地と字を 1 つの SVG に(字は左寄せ・高さのまん中)。"""
    out, x = [], x0
    fam, wt, sz, fg = lab_font
    for i, w in enumerate(widths):
        if x_end is not None and x >= x_end:
            break
        ww, hh = w - gap, h - 0.6
        lab = labels[i] if labels and i < len(labels) and labels[i] else ""
        inner = f'<rect x="0" y="0" width="{ww:.3f}" height="{hh:.3f}" rx="0.35" fill="{colors[i % len(colors)]}"/>'
        if lab:
            inner += svg_text(0.5, hh / 2, lab, fam, wt, sz, fg)
        out.append(svg_box(x, y + 0.3, ww, hh, inner))
        x += w
    return "".join(out)


def waveform(x0, x1, y, h, color, seed=1.0, bar=0.3, gap=0.2):
    out, i, x = [], 0, x0
    while x + bar <= x1:
        t = i * 0.41 + seed
        a = 0.2 + 0.8 * abs(math.sin(t) * math.cos(t * 0.29) + 0.3 * math.sin(t * 2.3)) / 1.3
        a *= 0.55 + 0.45 * abs(math.sin(i * 0.045 + seed))
        hh = max(0.2, h * min(1.0, a))
        out.append(box(x, y + (h - hh) / 2, bar, hh, f"background:{color};"))
        i += 1
        x = x0 + i * (bar + gap)
    return "".join(out)


def shots_strip(x0, x1, y, h, uris):
    """Shots の行: 杏子の絵を 1 枚ずつ並べる(同じ絵をくり返さない)。"""
    out, x = [], x0
    w = h * 16 / 9
    for uri in uris:
        if x + 1 > x1:
            break
        ww = min(w, x1 - x)
        out.append(box(x, y, ww - 0.25, h, f"background:url('{uri}') left center/{w:.2f}mm {h:.2f}mm no-repeat;border-radius:.3mm;"))
        x += w
    return "".join(out)


def playhead(x, y0, y1):
    return (box(x - 0.17, y0, 0.34, y1 - y0, "background:#f6e9ec;")
            + f'<div style="position:absolute;left:{x - 1.0:.2f}mm;top:{y0 - 0.2:.2f}mm;width:0;height:0;'
              f'border-left:1mm solid transparent;border-right:1mm solid transparent;border-top:1.4mm solid {ROSE};"></div>')


def feature_svg(x, y, w, h, room, desc):
    """機能のクリップ: 地(SEL・縁 TABON)+部屋の札(TABON)+説明。"""
    rw = text_w(room, "BKG", 3.5) + 1.5
    ph = h - 0.84
    mid = h / 2
    inner = (f'<rect x="0.1" y="0.1" width="{w - 0.2:.3f}" height="{h - 0.2:.3f}" rx="0.45" fill="{SEL}" stroke="{TABON}" stroke-width="0.2"/>'
             f'<rect x="0.42" y="0.42" width="{rw:.3f}" height="{ph:.3f}" rx="0.3" fill="{TABON}"/>'
             + svg_text(0.42 + rw / 2, mid, room, "BKG", 700, 3.5, "#fff", "middle")
             + svg_text(0.42 + rw + 0.9, mid, desc, "BKG", 500, 4.3, TXT, "start", 0.01))
    return svg_box(x, y, w, h, inner)


# ---- 表と裏 ----
def front(bleed, c: dict, card: Path, url: Url) -> str:
    """表: 比較表示(2 枚の一枚絵を左右に)+QR+クリップ情報+タイムライン。"""
    f = c["front"]
    s = [appbar(bleed, ""), tabrow(f.get("tab", "編集"), f.get("timecode", ""))]
    py, gap = 12.1, 0.5
    sw = 56.4
    fw = (sw - gap) / 2
    fh = fw * 9 / 16
    pv = f["preview"]
    s.append(box(SAFE - 0.3, py - 0.3, sw + 0.6, fh + 0.6 + 2.6, f"background:#000;border:.25mm solid {EDGE};border-radius:.6mm;"))
    for k, (side, bgc) in enumerate([("left", "rgba(10,7,8,.78)"), ("right", TABON)]):
        fx = SAFE + k * (fw + gap)
        s.append(box(fx, py, fw, fh, f"background:url('{url(card / pv[side]['img'])}') center/cover no-repeat;"))
        html, _ = label(fx + 0.8, py + 0.8, pv[side]["label"], "MONO", 400, 3.6, "#fff", bgc, pad=0.8, h=2.2)
        s.append(html)
    by = py + fh + 0.45
    s.append(text(SAFE + 0.6, by + 0.55, esc(pv.get("caption", "")), f"font:400 3.5pt/1 MONO;color:{MUTED};"))
    html, _ = label(SAFE + sw - 0.4, by + 0.1, pv.get("badge", "比較表示"), "BKG", 700, 3.6, "#fff", TABON, pad=0.9, h=2.1, anchor="right")
    s.append(html)
    qx0 = SAFE + sw + 1.0
    qw = 91 - SAFE - qx0
    qh = fh + 0.6 + 2.6
    s.append(panel(qx0, py - 0.3, qw, qh))
    qr = f["qr"]
    q, pad = float(qr.get("size_mm", 15.0)), 0.45
    qx, qy = qx0 + (qw - q) / 2, py + 0.5
    s.append(box(qx - pad, qy - pad, q + 2 * pad, q + 2 * pad, "", qr_framed(q, pad, ROSE, qr_svg(qr["url"], card / "out" / "_work" / "qr.svg"))))
    s.append(text(qx + q / 2, qy + q + 0.9, esc(qr.get("caption", "")), f"font:400 3.4pt/1 MONO;color:{MUTED};transform:translateX(-50%);"))
    iy = py - 0.3 + qh + 0.6
    ih = 10.0
    s.append(panel(SAFE - 0.3, iy, 91 - 2 * SAFE + 0.6, ih))
    s.append(text(SAFE + 1.0, iy + 0.9, "クリップ情報", f"font:500 3.6pt/1 BKG;color:{STAT};letter-spacing:.06em;"))
    s.append(text(SAFE + 0.8, iy + 3.0, esc(f["name"]), "font:700 16pt/1 BKD;color:#fff;letter-spacing:.01em;"))
    s.append(text(SAFE + float(f.get("role_x", 20.0)), iy + 5.2, esc(f["role"]), f"font:500 6pt/1 BKG;color:{TXT};letter-spacing:.04em;"))
    for k, (lab, val) in enumerate(f["contacts"][:3]):
        yy = iy + 1.25 + k * 2.75
        s.append(text(52.0, yy + 0.25, esc(lab), f"font:600 3.6pt/1 BKD;color:{ROSE};letter-spacing:.06em;"))
        s.append(text(57.4, yy, esc(val), "font:500 5.6pt/1 BKD;color:#fff;"))
    ty = iy + ih + 0.6
    lane_html, ys, yend = lanes(ty, [("beat", 1.5), ("構成", 2.2), ("カット", 2.1), ("Shots", 2.5), ("音", 2.4)], bleed)
    s.append(lane_html)
    x0, x1 = 12.6, 91 + bleed
    s.append(beat_ticks(x0, x1, ys[0], 1.5))
    secs = f["sections"]
    s.append(blocks(x0, ys[1], 2.2, [float(x[1]) for x in secs], [TABON if len(x) > 2 and x[2] else "#4a3a40" for x in secs],
                    [x[0] for x in secs], lab_font=("BKG", 700, 3.4, "#f6e9ec")))
    cw = [float(x) for x in f["cuts"]]
    s.append(blocks(x0, ys[2], 2.1, cw, ["#e3677e", "#ee98a8"], [f"C{i + 1}" if w > 3 else "" for i, w in enumerate(cw)],
                    lab_font=("BKD", 700, 3.0, "#160f12")))
    s.append(shots_strip(x0 + 0.1, x1, ys[3] + 0.25, 2.0, [url(card / p) for p in f["shots"]]))
    s.append(waveform(x0 + 0.2, x1, ys[4] + 0.3, 1.8, ROSE, seed=1.3))
    s.append(playhead(float(f.get("playhead_mm", 55.2)), ty, yend + bleed))
    return "".join(s)


def back(bleed, c: dict, card: Path, url: Url) -> str:
    """裏: 題+一行の説明/タイムライン = 期間・毎年の n 本・機能のトラック。札とクリップは SVG。"""
    b = c["back"]
    s = [appbar(bleed, ""), tabrow(b.get("tab", "構成"), b.get("timecode", ""))]
    s.append(text(SAFE + 0.1, 12.55, wordmark(11.5), ""))
    s.append(text(31.6, 12.6, esc(b["title"]), "font:900 5.7pt/1 BKG;color:#fff;letter-spacing:.02em;"))
    s.append(text(31.8, 15.55, esc(b["title_en"]), f"font:500 3.6pt/1 BKD;color:{MUTED};letter-spacing:.08em;"))
    s.append(text(91 - SAFE, 12.6, esc(b["circle"]), "font:700 5pt/1 BKG;color:#fff;letter-spacing:.06em;", right=True))
    s.append(text(91 - SAFE, 15.55, esc(b["handle"]), f"font:500 3.6pt/1 BKD;color:{MUTED};", right=True))
    s.append(box(SAFE + 0.1, 18.0, 0.5, 2.2, f"background:{ROSE};"))
    s.append(text(SAFE + 1.4, 18.25, esc(b["lead"]), f"font:500 4.5pt/1 BKG;color:{TXT};"))
    tracks = [(t["track"], [tuple(x) for x in t["clips"]]) for t in b["tracks"]]
    th = 4.0
    rows = [("期間", 2.6), ("11/11", 3.1)] + [(name, th) for name, _ in tracks]
    t0 = 21.4
    lane_html, ys, yend = lanes(t0, rows, bleed)
    s.append(lane_html)
    y0, y1 = (int(v) for v in b["years"])
    n = y1 - y0 + 1
    x0, step = 12.9, (4.62 if n == 15 else 69.3 / n)
    xe = x0 + n * step - 0.35
    play = xe + 0.17
    yb = ys[0] + 0.4
    bw, bh = xe - x0, 1.8
    inner = (f'<rect x="0" y="0" width="{bw:.3f}" height="{bh}" fill="rgba(214,64,93,.22)"/>'
             f'<rect x="0" y="0" width="0.45" height="{bh}" fill="{ROSE}"/><rect x="{bw - 0.45:.3f}" y="0" width="0.45" height="{bh}" fill="{ROSE}"/>'
             + svg_text(0.85, bh / 2, str(y0), "MONO", 400, 3.5, "#fff")
             + svg_text(bw / 2, bh / 2, b.get("period_label", ""), "BKG", 500, 3.5, TXT, "middle"))
    s.append(svg_box(x0, yb, bw, bh, inner))
    s.append(svg_box(xe + 0.6, yb, 4.5, bh, svg_text(0, bh / 2, str(y1), "MONO", 400, 3.5, "#fff")))
    yc = ys[1]
    for i in range(n):
        last = i == n - 1
        html, _ = label(x0 + i * step, yc + 0.3, str(i + 1), "BKD", 700, 3.4, "#fff" if last else "#160f12",
                        TABON if last else ['#e3677e', '#ee98a8'][i % 2], pad=0, h=2.5, w=step - 0.35)
        s.append(html)
    for k, (name, clips) in enumerate(tracks):
        y = ys[2 + k] + 0.4
        hh = th - 0.8
        widths = [text_w(r, "BKG", 3.5) + 1.6 + text_w(d, "BKG", 4.3) + 2.6 for r, d in clips]
        avail = play - 1.0 - x0 - 0.9 * (len(clips) - 1)
        scale = avail / sum(widths)
        x = x0
        for (r, d), w in zip(clips, widths):
            cw = w * scale
            s.append(feature_svg(x, y, cw, hh, r, d))
            x += cw + 0.9
    s.append(box(play - 0.17, t0, 0.34, yend + bleed - t0, "background:#f6e9ec;"))
    html, _ = label(play, t0 - 2.35, b.get("playhead_label", f"{n}年目"), "BKG", 700, 3.7, "#fff", TABON, pad=0.9, h=2.25, anchor="center")
    s.append(html)
    s.append(f'<div style="position:absolute;left:{play - 0.8:.2f}mm;top:{t0 - 0.12:.2f}mm;width:0;height:0;border-left:.8mm solid transparent;border-right:.8mm solid transparent;border-top:1mm solid {TABON};"></div>')
    return "".join(s)


def file_url(p: Path) -> str:
    return p.resolve().as_uri()


def font_css(url: Url) -> str:
    f = url
    return f"""
@font-face {{ font-family: BKG; font-weight: 400; src: url({f(FONTS / 'BKGothic-Regular.ttf')}); }}
@font-face {{ font-family: BKG; font-weight: 500; src: url({f(FONTS / 'BKGothic-Medium.ttf')}); }}
@font-face {{ font-family: BKG; font-weight: 700; src: url({f(FONTS / 'BKGothic-Bold.ttf')}); }}
@font-face {{ font-family: BKG; font-weight: 900; src: url({f(FONTS / 'BKGothic-Black.ttf')}); }}
@font-face {{ font-family: BKD; font-weight: 500; src: url({f(FONTS / 'BKDisplay-Medium.ttf')}); }}
@font-face {{ font-family: BKD; font-weight: 600; src: url({f(FONTS / 'BKDisplay-SemiBold.ttf')}); }}
@font-face {{ font-family: BKD; font-weight: 700; src: url({f(FONTS / 'BKDisplay-Bold.ttf')}); }}
@font-face {{ font-family: MONO; font-weight: 400; src: url({f(MONO)}); }}"""


def page_html(bleed: float, sides: list[str], c: dict, card: Path, url: Url = file_url, guides: bool = False, screen: bool = False) -> str:
    """1 枚の HTML。PDF のときは @page で紙の大きさ、画面のときは紙を縦に並べる(screen)。guides = 仕上がり線・安全域(画面だけ)。"""
    w, h = W + 2 * bleed, H + 2 * bleed
    guide = ""
    if guides:
        guide = (f'<div style="position:absolute;left:{bleed}mm;top:{bleed}mm;width:{W}mm;height:{H}mm;outline:.15mm solid #ff3b3b;pointer-events:none;z-index:9"></div>'
                 f'<div style="position:absolute;left:{bleed + SAFE}mm;top:{bleed + SAFE}mm;width:{W - 2 * SAFE}mm;height:{H - 2 * SAFE}mm;'
                 f'outline:.15mm dashed #39a0ff;pointer-events:none;z-index:9"></div>')
    css = font_css(url) + f"""
@page {{ size: {w}mm {h}mm; margin: 0; }}
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
html {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
.sheet {{ position: relative; width: {w}mm; height: {h}mm; overflow: hidden; break-after: page; background: {BG}; }}
.sheet:last-child {{ break-after: auto; }}
.trim {{ position: absolute; left: {bleed}mm; top: {bleed}mm; width: 91mm; height: 55mm; }}
svg {{ width: 100%; height: 100%; display: block; }}
"""
    if screen:
        css += "html { background: #5b5e63; } body { display: flex; flex-direction: column; align-items: center; gap: 8mm; padding: 6mm; } .sheet { box-shadow: 0 1mm 4mm rgba(0,0,0,.5); }"
    draw = {"front": front, "back": back}
    body = "".join(f'<div class="sheet"><div class="trim">{draw[s](bleed, c, card, url)}</div>{guide}</div>' for s in sides)
    return f'<!doctype html><html lang="ja"><meta charset="utf-8"><style>{css}</style><body>{body}</body></html>'
