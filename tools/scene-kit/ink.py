"""カラーのアニメ絵を漫画の原稿風にする(線 = XDoG、階調 = 白 / 網点 2 段 / ベタ、差し色 = 色相で選んだ所だけ 1〜2 色)。
静止画も動画のコマも同じ関数で通す。網点は画面に固定(コマごとに動かない)。
usage: manga_filter.py img <in> <out> [--spot pink,red] [--pitch 7] [--dark]
       manga_filter.py vid <in.mp4> <out.mp4> [同じ]"""
import sys, subprocess, numpy as np, cv2

INK = np.array([26, 18, 21], np.float32)        # BGR
PAPER = np.array([230, 240, 244], np.float32)
SPOTS = {  # 名前: (色相の範囲 OpenCV 0-179 のリスト, 彩度の下限, 刷り色 BGR)
    'pink': ([(150, 179), (0, 6)], 0.22, (170, 120, 255)),
    'red': ([(166, 179), (0, 9)], 0.40, (60, 40, 215)),
    'pinkall': ([(150, 179), (0, 6)], 0.18, (170, 120, 255)),   # 桃の髪の影まで拾う(その子しか映らない絵・動画むけ。紫の髪の子がいると混ざる)
    'violet': ([(125, 150)], 0.25, (160, 90, 130)),
    'gold': ([(15, 32)], 0.40, (70, 180, 240)),
    'blue': ([(95, 125)], 0.30, (220, 150, 90)),
}

def xdog(g, sigma=0.9, k=1.6, p=22.0, eps=0.012, phi=60.0):
    a = cv2.GaussianBlur(g, (0, 0), sigma); b = cv2.GaussianBlur(g, (0, 0), sigma * k)
    d = (1 + p) * a - p * b
    return np.where(d >= eps + g.mean() * 0 + 0.5 * 0, 1.0, 1.0 + np.tanh(phi * (d - eps - 0.5 * 0))).clip(0, 1) if False else _xdog(a, b, p, eps, phi)

def _xdog(a, b, p, eps, phi):
    d = a - b                              # 線 = 局所的に暗い所(DoG が負)
    e = np.where(d > -eps, 1.0, 1.0 + np.tanh(phi * (d + eps)))
    return e.clip(0, 1)

def dots(h, w, pitch, angle=45.0):
    """0〜1 のしきい値の網(円い点)。値が小さい所から黒くなる"""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = np.deg2rad(angle); u = (xx * np.cos(t) + yy * np.sin(t)) / pitch; v = (-xx * np.sin(t) + yy * np.cos(t)) / pitch
    return (0.5 + 0.25 * (np.cos(2 * np.pi * u) + np.cos(2 * np.pi * v))).astype(np.float32)   # 0..1、点の中心 = 1

_cache = {}
def manga(bgr, spot=(), pitch=7.0, dark=False, alpha=None, lines=1.0, tone_mode='dots', norm=None):
    h, w = bgr.shape[:2]; f = bgr.astype(np.float32) / 255
    g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
    gs = cv2.bilateralFilter(g, 7, 0.08, 5)
    # 明るさをならす(紙の白とベタが出るように 2〜98% を広げる)
    lo, hi = norm if norm else (np.percentile(gs, 3), np.percentile(gs, 97)); gn = ((gs - lo) / max(1e-3, hi - lo)).clip(0, 1)
    key = (h, w, round(pitch, 2))
    if key not in _cache: _cache.clear(); _cache[key] = dots(h, w, pitch)
    D = _cache[key]
    # 階調: gn>0.70 白 / 0.70〜0.22 網点(濃さ = 暗さ)/ <0.22 ベタ
    cover = ((0.78 - gn) / 0.64).clip(0, 1) * 0.94           # 点の面積率(暗い所は点がつながってほぼ黒)
    tone = (D > (1 - cover)).astype(np.float32)               # 1 = 黒い点
    tone = cv2.GaussianBlur(tone, (0, 0), 0.6)
    beta = (gn < 0.11).astype(np.float32); beta = cv2.GaussianBlur(beta, (0, 0), 0.8)
    line = 1 - _xdog(cv2.GaussianBlur(gs, (0, 0), 0.8), cv2.GaussianBlur(gs, (0, 0), 1.7), 0, 0.012, 90.0)
    if tone_mode == 'flat':   # 網点なし(3D で動かす・動画用): 影を 2 段の平らな灰色に。境目はなだらかにして毎コマの揺れを目立たせない
        g1 = cv2.GaussianBlur(((0.62 - gn) / 0.06).clip(0, 1), (0, 0), 1.0) * 0.30
        g2 = cv2.GaussianBlur(((0.36 - gn) / 0.06).clip(0, 1), (0, 0), 1.0) * 0.32
        tone_ink = g1 + g2
        beta = cv2.GaussianBlur(((0.14 - gn) / 0.05).clip(0, 1), (0, 0), 0.8)
        ink = np.maximum.reduce([tone_ink, beta, line * lines]).clip(0, 1)
    else:
        ink = np.maximum.reduce([tone * (1 - (gn > 0.76)), beta, line * lines]).clip(0, 1)
    out = PAPER[None, None] * (1 - ink[..., None]) + INK[None, None] * ink[..., None]
    if spot:
        hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV); H, S, V = hsv[..., 0] / 2, hsv[..., 1], hsv[..., 2]
        for name in spot:
            rng, smin, col = SPOTS[name]; m = np.zeros((h, w), np.float32)
            for a, b in rng: m = np.maximum(m, ((H >= a) & (H <= b)).astype(np.float32))
            vmin = {'pink': 0.62, 'gold': 0.55, 'pinkall': 0.36}.get(name, 0.30)
            m *= ((S - smin) / 0.12).clip(0, 1) * ((V - vmin) / 0.12).clip(0, 1)
            m = cv2.GaussianBlur(m, (0, 0), 1.2)
            # 2 色刷り: 紙に色を乗算で刷り、線と黒はその上に残す。色の濃さは元の明るさで 2 段
            c = np.array(col, np.float32)[None, None] / 255
            strength = (0.62 + 0.30 * cv2.GaussianBlur((gs < np.percentile(gs[m > 0.5], 35) if (m > 0.5).sum() > 50 else gs < 0).astype(np.float32), (0, 0), 1.0))[..., None] * m[..., None]
            base = PAPER[None, None] / 255 * (1 - strength) + c * strength
            hard = np.maximum(beta * (1 - m), line * lines)[..., None]
            out = np.where(m[..., None] > 0.02, (base * (1 - hard) + INK[None, None] / 255 * hard) * 255, out)
    out = out.clip(0, 255).astype(np.uint8)
    if alpha is not None: out = np.dstack([out, alpha])
    return out

def args():
    o = dict(spot=(), pitch=7.0, tone_mode='dots'); a = sys.argv[4:]
    while a:
        k = a.pop(0)
        if k == '--spot': o['spot'] = tuple(x for x in a.pop(0).split(',') if x)
        elif k == '--pitch': o['pitch'] = float(a.pop(0))
        elif k == '--dark': o['dark'] = True
        elif k == '--tone': o['tone_mode'] = a.pop(0)
    return o

if __name__ == '__main__':
    mode, src, dst = sys.argv[1:4]; o = args()
    if mode == 'img':
        im = cv2.imread(src, cv2.IMREAD_UNCHANGED); al = im[..., 3] if im.ndim == 3 and im.shape[2] == 4 else None
        cv2.imwrite(dst, manga(im[..., :3], alpha=al, **o), [cv2.IMWRITE_JPEG_QUALITY, 95])
    else:
        cap = cv2.VideoCapture(src); w, h = int(cap.get(3)), int(cap.get(4)); fps = cap.get(5)
        # 明るさの基準は動画全体で 1 つ(コマごとに変えると全体が明滅する)
        nfr = int(cap.get(7)); smp = []
        for i in range(0, max(1, nfr), max(1, nfr // 12)):
            cap.set(1, i); ok, fr = cap.read()
            if ok: smp.append(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255)
        o['norm'] = (float(np.percentile(np.stack(smp), 3)), float(np.percentile(np.stack(smp), 97))); cap.set(1, 0)
        p = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{w}x{h}', '-r', str(fps), '-i', '-', '-c:v', 'libx264', '-crf', '14', '-pix_fmt', 'yuv420p',
                              '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', dst], stdin=subprocess.PIPE)
        while True:
            ok, fr = cap.read()
            if not ok: break
            p.stdin.write(manga(fr, **o).tobytes())
        p.stdin.close(); p.wait()


# ---------------------------------------------------------------- 目だけの差し色(11/23: 色の強調は目だけに)
# 髪と瞳が同じ色相の子(あの子)は色相だけでは分けられないので、アニメ顔の検出で顔を見つけ、その目の帯の中の「小さく閉じた色の塊」だけを瞳とする。
CASCADE = __import__('os').environ.get('KCPG_ANIMEFACE_CASCADE', 'lbpcascade_animeface.xml')
_casc = None
def faces(bgr):
    global _casc
    if _casc is None: _casc = cv2.CascadeClassifier(CASCADE)
    g = cv2.equalizeHist(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
    return [tuple(int(v) for v in r) for r in _casc.detectMultiScale(g, 1.05, 4, minSize=(36, 36))]

def track_faces(frames, gap=14, smooth=2):
    """コマの列 → コマごとの顔の箱のリスト。検出が抜けたコマは前後から補い(gap コマまで)、箱の揺れをならす"""
    tracks = []      # それぞれ {コマ: 箱}
    for i, fr in enumerate(frames):
        for b in faces(fr):
            cx, cy = b[0] + b[2] / 2, b[1] + b[3] / 2; best = None
            for t in tracks:
                j = max(t); 
                if i - j > gap or j == i: continue
                p = t[j]; d = np.hypot(cx - p[0] - p[2] / 2, cy - p[1] - p[3] / 2)
                if d < 0.6 * max(p[2], b[2]) and 0.6 < b[2] / p[2] < 1.6 and (best is None or d < best[0]): best = (d, t)
            if best: best[1][i] = b
            else: tracks.append({i: b})
    n = i + 1; out = [[] for _ in range(n)]
    for tid, t in enumerate(tracks):
        ks = sorted(t)
        if len(ks) < 4: continue          # 一瞬だけの誤検出は捨てる
        arr = np.array([np.interp(np.arange(ks[0], ks[-1] + 1), ks, [t[k][c] for k in ks]) for c in range(4)]).T
        if smooth:
            pad = np.pad(arr, ((smooth, smooth), (0, 0)), mode='edge'); ker = np.ones(2 * smooth + 1) / (2 * smooth + 1)
            arr = np.stack([np.convolve(pad[:, c], ker, mode='valid') for c in range(4)], axis=1)
        for k, b in zip(range(ks[0], ks[-1] + 1), arr): out[k].append((*b, tid))
    return out

EYE_HUES = {'pink': [(152, 179), (0, 9)], 'gold': [(10, 34)]}
def eye_mask(bgr, boxes, hues=('pink',), smin=0.42, vmin=0.16, vmax=0.80):
    """瞳だけのマスク(0〜1)。boxes = 顔の箱。目の帯の中で、帯の縁に触れない小さな色の塊だけを残す(髪は帯の外へつながるので落ちる)"""
    h, w = bgr.shape[:2]; m = np.zeros((h, w), np.float32)
    if not boxes: return m
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV); H = hsv[..., 0].astype(np.int32); S = hsv[..., 1] / 255.0; V = hsv[..., 2] / 255.0
    hm = np.zeros((h, w), bool)
    for name in hues:
        for a, b in EYE_HUES[name]: hm |= (H >= a) & (H <= b)
    base = hm & (V <= vmax)      # 瞳 = 濃くて鮮やか(髪・頬の赤みは明るく薄いので落ちる)
    for (x, y, bw, bh, *_) in boxes:
        x0, x1 = int(max(0, x + 0.09 * bw)), int(min(w, x + 0.91 * bw)); y0, y1 = int(max(0, y + 0.18 * bh)), int(min(h, y + 0.72 * bh))
        if x1 - x0 < 8 or y1 - y0 < 4: continue
        best = None
        for sm, vm in ((smin, vmin), (smin + 0.12, vmin), (smin, vmin + 0.08), (smin + 0.12, vmin + 0.08), (smin + 0.24, vmin), (smin + 0.24, vmin + 0.08)):      # 髪の色が瞳に近いと瞳が髪とつながって落ちる → 彩度の敷居を上げて切り離す。2 つ取れた最初の敷居を使う
            sub = (base[y0:y1, x0:x1] & (S[y0:y1, x0:x1] >= sm) & (V[y0:y1, x0:x1] >= vm)).astype(np.uint8)
            k = max(1, int(round(bw / 120)))
            sub = cv2.morphologyEx(sub, cv2.MORPH_OPEN, np.ones((k, k), np.uint8)) if k > 1 else sub
            kc = max(1, int(round(bw / 90)))
            if kc > 1: sub = cv2.morphologyEx(sub, cv2.MORPH_CLOSE, np.ones((kc, kc), np.uint8))      # ハイライトで割れた瞳をつなぐ
            n, lab, st, _ = cv2.connectedComponentsWithStats(sub, 8)
            good = []
            for c in range(1, n):
                cx, cy, cw, ch, ar = st[c]
                if cx <= 0 or cy <= 0 or cx + cw >= sub.shape[1] or cy + ch >= sub.shape[0]: continue      # 帯の縁に触れる = 髪
                if ar < max(4, 0.0006 * bw * bh) or ar > 0.07 * bw * bh or cw > 0.42 * bw: continue
                if cy + ch / 2 > 0.80 * sub.shape[0]: continue      # 帯の下の端 = 口
                one = (lab == c).astype(np.uint8); cs, _ = cv2.findContours(one, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                if cv2.contourArea(cv2.convexHull(np.vstack(cs))) > 2.4 * ar + 12: continue      # いびつな塊 = 髪の影
                good.append((ar, c, cx + cw / 2, cy + ch / 2))
            good.sort(reverse=True); good = good[:6]
            keep = np.zeros_like(sub); nk = 0
            pairs = [(p[0] + q[0], p[1], q[1]) for i, p in enumerate(good) for q in good[i + 1:]      # 瞳の組 = 同じ高さで横に並ぶ 2 つ(髪の影・口は組にならない)
                     if abs(p[3] - q[3]) < 0.12 * bh and 0.22 * bw < abs(p[2] - q[2]) < 0.62 * bw and q[0] >= 0.25 * p[0]]
            if pairs:
                _, c1, c2 = max(pairs); keep[(lab == c1) | (lab == c2)] = 1; nk = 2
            elif good:
                keep[lab == good[0][1]] = 1; nk = 1          # 横顔など片目だけ
            if best is None or nk > best[0]: best = (nk, keep)
            if nk == 2: break
        keep = best[1]
        if keep.any():
            cs, _ = cv2.findContours(keep, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c in cs: cv2.drawContours(keep, [cv2.convexHull(c)], -1, 1, -1)      # ハイライト・瞳孔の穴を埋める
            m[y0:y1, x0:x1] = np.maximum(m[y0:y1, x0:x1], keep)
    return cv2.GaussianBlur(m, (0, 0), 0.9)

GOLD_H = 23      # OpenCV の色相(0〜179)。金 = 約 46°
def eye_print(out, bgr, m, gold=0.0, line=None, boost=1.25):
    """線画 out(BGR uint8)の瞳の所だけに元の色を刷る。gold(0〜1)で瞳の色相を金へ寄せる(明るい金色・ハイライトは残す)"""
    if m.max() <= 0.02: return out
    f = cv2.bilateralFilter(bgr, 5, 30, 3)
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[..., 1] = (hsv[..., 1] * boost).clip(0, 255)
    col = cv2.cvtColor(hsv.clip(0, 255).astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
    if gold > 0:
        g = hsv.copy(); g[..., 0] = GOLD_H; v = g[..., 2] / 255; g[..., 2] = (v ** 0.5 * 255).clip(0, 255); g[..., 1] = (g[..., 1] * 0.95 + 30).clip(0, 255)
        gc = cv2.cvtColor(g.clip(0, 255).astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
        col = col * (1 - gold) + gc * gold
    a = m[..., None]
    return (out[..., :3].astype(np.float32) * (1 - a) + col * a).clip(0, 255).astype(np.uint8)


def eye_masks(frames, boxes, hues=('pink',), win=3, N=160):
    """コマの列の瞳マスク。顔の箱にそろえた座標で前後 win コマの中央値を取り、1 コマだけの抜け・誤検出をならす。
    閉じた目に色が乗らないよう、そのコマのゆるい色の条件(色相+彩度)と重ねる"""
    n = len(frames); raw = [eye_mask(f, b, hues) for f, b in zip(frames, boxes)]
    norm = {}       # (tid, コマ) → 箱の中のマスク N×N
    for k in range(n):
        for (x, y, bw, bh, tid) in boxes[k]:
            M = np.float32([[N / bw, 0, -x * N / bw], [0, N / bh, -y * N / bh]])
            norm[(tid, k)] = cv2.warpAffine(raw[k], M, (N, N), flags=cv2.INTER_LINEAR)
    out = []
    for k in range(n):
        f = frames[k]; h, w = f.shape[:2]; m = np.zeros((h, w), np.float32)
        hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV); H = hsv[..., 0].astype(np.int32); hm = np.zeros((h, w), bool)
        for name in hues:
            for a, b in EYE_HUES[name]: hm |= (H >= a) & (H <= b)
        loose = cv2.dilate((hm & (hsv[..., 1] >= 0.34 * 255) & (hsv[..., 2] >= 0.14 * 255) & (hsv[..., 2] <= 0.86 * 255)).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32)
        for (x, y, bw, bh, tid) in boxes[k]:
            st = [norm[(tid, j)] for j in range(k - win, k + win + 1) if (tid, j) in norm]
            med = np.median(np.stack(st), axis=0) if len(st) >= 3 else norm[(tid, k)]
            M = np.float32([[bw / N, 0, x], [0, bh / N, y]])
            m = np.maximum(m, cv2.warpAffine(med.astype(np.float32), M, (w, h), flags=cv2.INTER_LINEAR))
        out.append(cv2.GaussianBlur(m * loose, (0, 0), 0.8))
    return out
