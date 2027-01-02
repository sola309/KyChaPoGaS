#!/usr/bin/env python3
"""刷り上がった PDF(render.py の book_gray.pdf や表紙の cover.pdf)に、トンボ(日本式)を付けた入稿用の PDF を作る。

サンライズは「トンボがなかったり間違ったトンボが付いている場合、作業に支障をきたす可能性があります」(12/19)。
ねこのしっぽはトンボ不要なので、render.py の出力(トンボなし)はそのまま残し、この道具で別のファイルにする。

  add_marks.py IN.pdf OUT.pdf --trim 182x257 [--bleed 3] [--margin 12] [--fold 182,186.1]

IN は Chromium のままの PDF(render.py の raw.pdf・make_cover.py の cover_raw.pdf)を渡す(12/23)。gs が書いた PDF
(book_gray.pdf など)を gs にもう一度通すと、取り出す字がずれる(カタカナが 2 字ずれた)。gs は 1 回だけ通す。

- 紙 = 塗り足しの外にさらに --margin(mm)を足した大きさ。絵は動かさず、余白のぶん内側へずらすだけ。
- コーナートンボ = 四隅に、仕上がり線(内)と塗り足しの線(外)の 2 本ずつ。塗り足しの外から外側へ伸ばす。
- センタートンボ = 4 辺の真ん中に十字。
- --fold = 表紙の背の折り目(仕上がりの左端からの mm)。天と地に短い線を足す。
- 線はスミ 100%・0.1mm。TrimBox・BleedBox も新しい位置に付け直す。
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PT = 72 / 25.4
LINE_MM = 0.1      # 線の太さ
REACH_MM = 10.0    # トンボの線の長さ(塗り足しの外から)
CROSS_MM = 4.0     # センタートンボの十字の横棒の半分


def pdf_size(pdf):
    out = subprocess.run(["pdfinfo", str(pdf)], check=True, capture_output=True, text=True).stdout
    w, h = re.search(r"Page size:\s+([\d.]+) x ([\d.]+) pts", out).groups()
    return float(w), float(h), int(re.search(r"^Pages:\s+(\d+)", out, re.M).group(1))


def marks_ps(tw, th, b, m, folds, dy=0.0):
    """トンボを描く PostScript(単位 pt・原点 = 新しい紙の左下)。"""
    x0, y0 = m + b, m + b              # 仕上がりの左下
    x1, y1 = x0 + tw, y0 + th          # 仕上がりの右上
    r, c = REACH_MM * PT, CROSS_MM * PT
    seg = []

    def line(ax, ay, bx, by):
        seg.append(f"{ax:.3f} {ay:.3f} moveto {bx:.3f} {by:.3f} lineto")

    for cx, sx in ((x0, -1), (x1, 1)):          # 左右
        for cy, sy in ((y0, -1), (y1, 1)):      # 天地
            for k in (0, b):                    # 内 = 仕上がり線・外 = 塗り足しの線
                # 横の線(天地の位置 cy+sy*k)を左右の外へ
                line(cx + sx * b, cy + sy * k, cx + sx * (b + r), cy + sy * k)
                # 縦の線(左右の位置 cx+sx*k)を天地の外へ
                line(cx + sx * k, cy + sy * b, cx + sx * k, cy + sy * (b + r))
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    for sy, cy in ((-1, y0), (1, y1)):          # 天地のセンター
        line(mx, cy + sy * b, mx, cy + sy * (b + r))
        line(mx - c, cy + sy * (b + r * 0.6), mx + c, cy + sy * (b + r * 0.6))
    for sx, cx in ((-1, x0), (1, x1)):          # 左右のセンター
        line(cx + sx * b, my, cx + sx * (b + r), my)
        line(cx + sx * (b + r * 0.6), my - c, cx + sx * (b + r * 0.6), my + c)
    for f in folds:                             # 表紙の背の折り目
        fx = x0 + f * PT
        for sy, cy in ((-1, y0), (1, y1)):
            line(fx, cy + sy * b, fx, cy + sy * (b + r * 0.6))
    # EndPage で描く線は PageOffset のぶんずれる(pdfmark の枠はずれない)ので、描く前に戻す
    return ("gsave %.3f %.3f translate 0 setgray %.3f setlinewidth 0 setlinecap newpath " % (-m, -(m - dy), LINE_MM * PT)
            + " ".join(seg) + " stroke grestore")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path)
    ap.add_argument("--trim", required=True, help="仕上がりの大きさ mm(例 182x257・表紙は 368.1x257)")
    ap.add_argument("--bleed", type=float, default=3.0)
    ap.add_argument("--margin", type=float, default=12.0, help="塗り足しの外に足す余白 mm")
    ap.add_argument("--fold", default="", help="背の折り目 = 仕上がりの左端からの mm(カンマ区切り)")
    ap.add_argument("--gray", action="store_true", help="グレースケールのまま書く(本文 1 色刷り)")
    a = ap.parse_args()

    tw, th = (float(v) * PT for v in a.trim.lower().split("x"))
    b, m = a.bleed * PT, a.margin * PT
    W, H = tw + 2 * (b + m), th + 2 * (b + m)
    sw, sh, n = pdf_size(a.src)
    # Chromium のままの PDF(raw.pdf・cover_raw.pdf)は紙が少し大きく、余りは右と下にある → 下の余り dy だけ絵を下げて切る(render.py の gs_pdf と同じ)
    dy = sh - (th + 2 * b)
    if abs(sw - (tw + 2 * b)) > 1.5 or not -0.5 < dy < 1.5:
        raise SystemExit(f"元の紙 {sw:.2f}×{sh:.2f}pt が 仕上がり+塗り足し {tw + 2 * b:.2f}×{th + 2 * b:.2f}pt と合いません")
    folds = [float(v) for v in a.fold.split(",") if v.strip()]

    boxes = (f"[ /TrimBox [{m + b:.3f} {m + b:.3f} {m + b + tw:.3f} {m + b + th:.3f}] "
             f"/BleedBox [{m:.3f} {m:.3f} {W - m:.3f} {H - m:.3f}] /PAGE pdfmark")
    ps = (f"<</PageOffset [{m:.3f} {m - dy:.3f}] /EndPage {{0 eq {{pop {marks_ps(tw, th, b, m, folds, dy)} {boxes} true}} "
          f"{{pop false}} ifelse}}>> setpagedevice")
    gs = ["gs", "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.4",
          "-dAutoRotatePages=/None", "-dPreserveAnnots=false",   # 表紙は横長なので回させない
          "-dEmbedAllFonts=true", "-dSubsetFonts=true",
          "-dDownsampleColorImages=false", "-dDownsampleGrayImages=false", "-dDownsampleMonoImages=false",
          "-dAutoFilterColorImages=false", "-dAutoFilterGrayImages=false",
          "-dColorImageFilter=/FlateEncode", "-dGrayImageFilter=/FlateEncode"]
    if a.gray:
        gs += ["-sColorConversionStrategy=Gray", "-dProcessColorModel=/DeviceGray"]
    gs += ["-dFIXEDMEDIA", f"-dDEVICEWIDTHPOINTS={W:.3f}", f"-dDEVICEHEIGHTPOINTS={H:.3f}",
           f"-sOutputFile={a.dst}", "-c", ps, "-f", str(a.src)]
    # gs が書いた PDF の字の対応表には、下 1 バイトの境目をまたぐ行(<3BFF> <3CFF> <30E1> など)がある。そのまま gs に
    # もう一度通すと字がずれる(カタカナが 2 字ずれた・12/23)→ 写しの対応表を render.py の fix_tounicode で整えてから通す
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import render as kit
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.pdf"
        shutil.copy2(a.src, src)
        kit.fix_tounicode(src)
        gs[-1] = str(src)
        r = subprocess.run(gs, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr)
    print(f"{a.dst}  {n} ページ・紙 {W / PT:.1f}×{H / PT:.1f}mm(仕上がり {tw / PT:.1f}×{th / PT:.1f}・塗り足し {a.bleed}・余白 {a.margin})")
    if r.stderr.strip():
        print("gs:", r.stderr.strip())


if __name__ == "__main__":
    main()
