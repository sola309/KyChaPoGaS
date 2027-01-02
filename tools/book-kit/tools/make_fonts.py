#!/usr/bin/env python3
"""book-kit: PDF に Type 3 でなく普通の字として埋め込まれるように、フォントを TrueType の静的フォントに直す。

Chromium(Skia)の PDF 書き出しは、CFF の OpenType(Noto Sans JP の .otf)と可変フォント(Josefin Sans)を
Type 3 に落とす。Type 3 は印刷所によっては受け付けないので、TrueType の輪郭・太さ 1 つのフォントに直した物を
backend/data/fonts/book-kit/ に作り、本の組版はそちらを使う。元のフォント(backend/data/fonts)は書き換えない。

直した物は元と別の名前(BK Gothic・BK Display)にする。OFL では、手を入れた版に元の予約名を使えないため。
PDF への埋め込みは OFL で許されているが、直したフォントのファイルそのものは配らない。

使い方(repo の直下で):
  backend/.venv/bin/python tools/book-kit/tools/make_fonts.py [--force]
"""
import argparse
import sys
import time
from pathlib import Path

from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from fontTools.varLib.instancer import instantiateVariableFont

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[2] / "backend" / "data" / "fonts"
OUT = SRC / "book-kit"

# (元のファイル, 新しい family, style, 太さ)
CFF = [
    ("NotoSansJP-Regular.otf", "BK Gothic", "Regular", 400),
    ("NotoSansJP-Medium.otf", "BK Gothic", "Medium", 500),
    ("NotoSansJP-Bold.otf", "BK Gothic", "Bold", 700),
    ("NotoSansJP-Black.otf", "BK Gothic", "Black", 900),
]
VAR = ("JosefinSans[wght].ttf", "BK Display",
       [("Light", 300), ("Regular", 400), ("Medium", 500), ("SemiBold", 600), ("Bold", 700)])


def rename(font, family, style, weight):
    name = font["name"]
    for i in (1, 2, 3, 4, 6, 16, 17, 21, 22, 25):
        name.removeNames(nameID=i)
    full, ps = f"{family} {style}", f"{family.replace(' ', '')}-{style}"
    rows = {1: full, 2: "Regular", 3: f"book-kit:{ps}", 4: full, 6: ps, 16: family, 17: style}
    for i, s in rows.items():
        name.setName(s, i, 3, 1, 0x409)
        name.setName(s, i, 1, 0, 0)
    font["OS/2"].usWeightClass = weight
    if "DSIG" in font:          # 中身を変えたので、元の署名は外す
        del font["DSIG"]


def cff_to_ttf(font, max_err=1.0):
    """CFF の 3 次の曲線を TrueType の 2 次の曲線に直す(誤差は 1/1000 em まで)。字の番号と送り幅は変えない。"""
    assert font.sfntVersion == "OTTO" and "CFF " in font
    order = font.getGlyphOrder()
    glyphset = font.getGlyphSet()
    glyphs = {}
    for g in order:
        pen = TTGlyphPen(glyphset)
        glyphset[g].draw(Cu2QuPen(pen, max_err, reverse_direction=True))
        glyphs[g] = pen.glyph()
    font["loca"] = newTable("loca")
    font["glyf"] = glyf = newTable("glyf")
    glyf.glyphOrder = order
    glyf.glyphs = glyphs
    del font["CFF "]
    if "VORG" in font:
        del font["VORG"]
    glyf.compile(font)
    hmtx = font["hmtx"]
    for g, glyph in glyphs.items():
        if hasattr(glyph, "xMin"):
            hmtx[g] = (hmtx[g][0], glyph.xMin)
    font["maxp"] = maxp = newTable("maxp")
    maxp.tableVersion = 0x00010000
    maxp.maxZones = 1
    maxp.maxTwilightPoints = maxp.maxStorage = maxp.maxFunctionDefs = maxp.maxInstructionDefs = 0
    maxp.maxStackElements = maxp.maxSizeOfInstructions = 0
    maxp.maxComponentElements = max(len(getattr(g, "components", [])) for g in glyphs.values())
    maxp.compile(font)
    post = font["post"]
    post.formatType = 3.0       # 字の名前は持たない(1.7 万字ぶんは入りきらない)
    post.extraNames, post.mapping, post.glyphOrder = [], {}, order
    font.sfntVersion = "\000\001\000\000"


def fix_text_map(font):
    """PDF から字を読み取ったとき(検索・コピー)に化ける割り当てを外す。見た目は変わらない。

    Chromium は PDF の字の対応表(ToUnicode)に、その字に割り当たった一番小さい文字コードを書く。Noto Sans JP は
    ・制御文字(U+0000〜U+001F)を空白と同じ字に → 空白が U+0001 になる
    ・部首の文字(U+2E80〜U+2FDF)を漢字と同じ字に → 「行」が部首の「⾏」(U+2F8F)になる
    ので、漢字と重なる部首と制御文字の割り当てを外す。"""
    best = font.getBestCmap()
    kanji = {g for c, g in best.items() if c >= 0x3400}
    drop = {c for c, g in best.items() if c < 0x20 or (0x2E80 <= c <= 0x2FDF and g in kanji)}
    for sub in font["cmap"].tables:
        if sub.isUnicode():
            for c in drop & set(sub.cmap):
                del sub.cmap[c]
    return drop


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="できている物も作り直す")
    a = ap.parse_args()
    OUT.mkdir(exist_ok=True)

    for src, family, style, weight in CFF:
        dst = OUT / f"{family.replace(' ', '')}-{style}.ttf"
        if dst.exists() and not a.force:
            print("ある:", dst.name)
            continue
        t = time.time()
        font = TTFont(SRC / src)
        n = len(font.getGlyphOrder())
        cff_to_ttf(font)
        fix_text_map(font)
        rename(font, family, style, weight)
        font.save(dst)
        print(f"{src} → {dst.name}  {n} 字  {dst.stat().st_size / 1e6:.1f}MB  {time.time() - t:.0f} 秒", flush=True)

    src, family, styles = VAR
    for style, weight in styles:
        dst = OUT / f"{family.replace(' ', '')}-{style}.ttf"
        if dst.exists() and not a.force:
            print("ある:", dst.name)
            continue
        font = instantiateVariableFont(TTFont(SRC / src), {"wght": weight})
        rename(font, family, style, weight)
        font.save(dst)
        print(f"{src} wght={weight} → {dst.name}  {dst.stat().st_size / 1e3:.0f}KB", flush=True)

    # 確かめ: 輪郭が TrueType・可変の表がない・字の数と送り幅(字の番号の順)と字の割り当て(制御文字と部首のほか)が元と同じ
    bad = 0
    widths = lambda f: [f["hmtx"][g][0] for g in f.getGlyphOrder()]
    gids = lambda f: {u: f.getGlyphID(g) for u, g in f.getBestCmap().items() if u >= 0x20 and not 0x2E80 <= u <= 0x2FDF}
    for src, fam, style, _ in CFF:
        a0, b0 = TTFont(SRC / src), TTFont(OUT / f"{fam.replace(' ', '')}-{style}.ttf")
        same = widths(a0) == widths(b0) and gids(a0) == gids(b0)
        ok = "glyf" in b0 and "CFF " not in b0 and same and min(b0.getBestCmap()) >= 0x20
        bad += not ok
        print(("○ " if ok else "× ") + f"{fam} {style}: glyf・{len(widths(b0))} 字・送り幅と字の割り当ては元と同じ = {same}")
    for style, _ in styles:
        b0 = TTFont(OUT / f"{family.replace(' ', '')}-{style}.ttf")
        ok = "glyf" in b0 and not any(t in b0 for t in ("fvar", "gvar", "HVAR", "avar"))
        bad += not ok
        print(("○ " if ok else "× ") + f"{family} {style}: glyf・可変の表なし・{str(b0['name'].getDebugName(6))}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
