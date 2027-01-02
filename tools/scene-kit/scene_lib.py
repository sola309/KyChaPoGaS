"""scene-kit — 静止画MAD を「場面の旅」で組むための道具(2026-11-21、ゼロの調律_WAS で作った)。

考え方: 1 場面 = 1 コンポジション = 1 つの 3D 空間 = 1 本のカメラの旅。
絵は四角のまま貼らず、切り抜いて「物」として空間に置く。カメラは駅(注視点と距離)の表から 1 コマごとのキーにする。
  Scene       場面(カメラの旅・物・字・光・拍)→ comp の文書
  Assets      素材の下ごしらえ(切り抜き isnet-anime・CPU / 線画化 ink.py / 動画は塗り+マットの 2 本)。結果は asset_map に覚える
  place()     Shots のクリップを場面の描き出しへ差し替え(削除しない。変更前を残す)
  motion()    書き出しの動きの量・止まり・ちらつきを測る
"""
import io, json, math, os, subprocess, sys, time
import requests

API = 'http://localhost:8002'
W, H, FPS = 1344, 768, 24
D0 = (H / 2) / math.tan(math.radians(39.6 / 2))      # z=0 の面が画面いっぱいになるカメラの距離
PAPER, INK, VOID = '#f4f0e6', '#15121a', '#0b090d'
MINCHO, OLD = 'Shippori Mincho', 'Zen Old Mincho'
HERE = os.path.dirname(os.path.abspath(__file__))


def call(m, p, body=None, raw=False, **kw):
    r = requests.request(m, API + p, json=body, timeout=900, **kw); r.raise_for_status()
    return r.content if raw else r.json()


def K(*keys):
    return {'k': [dict(f=f, v=v, **({'e': e} if e else {})) for f, v, e in keys]}


EASE = {'lin': lambda t: t, 'outCirc': lambda t: math.sqrt(max(0, 1 - (t - 1) ** 2)), 'inCirc': lambda t: 1 - math.sqrt(max(0, 1 - t * t)),
        'inExpo': lambda t: 0 if t <= 0 else 2 ** (10 * (t - 1)), 'outExpo': lambda t: 1 if t >= 1 else 1 - 2 ** (-10 * t),
        'inOut': lambda t: 0.5 - 0.5 * math.cos(math.pi * t), 'inCubic': lambda t: t ** 3, 'outCubic': lambda t: 1 - (1 - t) ** 3,
        'outQuad': lambda t: 1 - (1 - t) ** 2, 'inQuad': lambda t: t * t, 'hold': lambda t: 0 if t < 1 else 1}


# ---------------------------------------------------------------- 色(YUV ↔ RGB)
# RGB → YUV を ffmpeg の既定で通すと BT.601 の係数になり、札も付かない(再生側が 709 と読むと赤・緑がずれる)。
# 読み: 札どおり(札なしは 601 とみなす = comp の描き出しの実際)。書き: BT.709・tv レンジ・accurate_rnd・札つき。
_SWS = 'flags=bicubic+accurate_rnd+full_chroma_int'
ENC709 = ['-vf', f'scale=out_color_matrix=bt709:out_range=tv:{_SWS},format=yuv420p', '-c:v', 'libx264', '-crf', '12', '-pix_fmt', 'yuv420p',
          '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv']


def video_info(src):
    j = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,r_frame_rate,nb_frames,color_space', '-of', 'json', src], capture_output=True, text=True).stdout)['streams'][0]
    n, d = j['r_frame_rate'].split('/'); return int(j['width']), int(j['height']), float(n) / float(d), int(j.get('nb_frames') or 0), j.get('color_space') or 'unknown'


def read_frames(src, max_frames=None):
    """動画を BGR の配列で 1 コマずつ返す(色の行列を明示して読む)"""
    import numpy as np
    w, h, fps, n, cs = video_info(src); mtx = 'bt709' if cs == 'bt709' else 'bt601'
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', src, '-vf', f'scale=in_color_matrix={mtx}:in_range=tv:out_range=pc:{_SWS},format=bgr24', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE)
    k = 0
    while True:
        b = p.stdout.read(w * h * 3)
        if len(b) < w * h * 3 or (max_frames and k >= max_frames): break
        yield np.frombuffer(b, np.uint8).reshape(h, w, 3); k += 1
    p.stdout.close(); p.terminate()


def write_video(dst, w, h, fps):
    return subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{w}x{h}', '-r', str(fps), '-i', '-'] + ENC709 + [dst], stdin=subprocess.PIPE)


# ---------------------------------------------------------------- 素材
class Assets:
    def __init__(self, project_id, map_path, work_dir):
        self.pid, self.path, self.work = project_id, map_path, work_dir
        os.makedirs(work_dir, exist_ok=True); self.A = json.load(open(map_path)); self._size = {}

    def __getitem__(self, k): return self.A[k]
    def __contains__(self, k): return k in self.A
    def save(self): json.dump(self.A, open(self.path, 'w'), indent=1)
    def info(self, key): return call('GET', f'/api/assets/{self.A[key]}')
    def size(self, key):
        if key not in self._size: a = self.info(key); self._size[key] = (a['width'], a['height'])
        return self._size[key]

    def upload(self, path, name):
        r = requests.post(f'{API}/api/assets/upload', data={'project_id': self.pid}, files={'file': (name, open(path, 'rb'))}); r.raise_for_status(); return r.json()['id']

    def prep(self, key, spot=(), color=False, cut=True, max_frames=None, alpha_from=None, eyes=False, gold=False):
        """key の素材を場面用にする。返り値 = 使う名前。
        静止画: <key>_cut(線画・透過)/ <key>_cutc(色のまま・透過)/ cut=False なら <key>_ink(線画・四角のまま)
        動画  : <key>_fill(線画)または元(色)+ <key>_matte(白 = 人物)→ Scene.vid() が輝度マットで抜く
        eyes = 色は瞳だけ(元の瞳の色を刷る。顔の検出で瞳を探す)。gold = 瞳を金色にした版 <key>_fillg(動画)"""
        import cv2, numpy as np
        from PIL import Image
        sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, '..', 'cutout-kit'))
        os.environ.setdefault('CUDA_VISIBLE_DEVICES', '')
        from ink import manga, track_faces, faces, eye_mask, eye_masks, eye_print
        a = self.info(key); src = a['file_path']; isvid = src.lower().endswith(('.mp4', '.mov', '.webm'))
        name = key + (('_fillg' if gold else '_fill') if isvid and not color else '_cutc' if color and cut else '_cut' if cut else '_ink')
        if isvid:
            if (color or name in self.A) and (not cut or key + '_matte' in self.A): return key if color else name
        elif name in self.A: return name
        def alpha_of(bgr):
            from cutout import cut_image
            return np.asarray(cut_image(Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)), 'isnet-anime', 'none', 1.5))[..., 3]
        if isvid:
            w, h, fps, nfr, _ = video_info(src)
            smp = [cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255 for i, fr in enumerate(read_frames(src)) if i % max(1, nfr // 12) == 0]
            norm = (float(np.percentile(np.stack(smp), 3)), float(np.percentile(np.stack(smp), 97)))
            pf = write_video(f'{self.work}/{name}.mp4', w, h, fps) if not color and name not in self.A else None
            pm = write_video(f'{self.work}/{key}_matte.mp4', w, h, fps) if cut and key + '_matte' not in self.A else None
            prev = None
            frs = list(read_frames(src, max_frames)) if (eyes and pf) else None
            ems = eye_masks(frs, track_faces(frs)) if frs else None
            for i, fr in enumerate(frs if frs else read_frames(src, max_frames)):
                if pf:
                    o = manga(fr, spot=spot, tone_mode='flat', norm=norm)
                    if eyes: o = eye_print(o, fr, ems[i], gold=1.0 if gold else 0.0)
                    pf.stdin.write(o.tobytes())
                if pm:
                    al = alpha_of(fr).astype(np.float32)
                    if prev is not None: al = 0.65 * al + 0.35 * prev      # 縁の毎コマの揺れをならす
                    prev = al; pm.stdin.write(np.repeat(al.clip(0, 255).astype(np.uint8)[..., None], 3, axis=2).tobytes())
            for p, nm, lab in ((pf, name, '線画金目' if gold else '線画'), (pm, key + '_matte', 'マット')):
                if p: p.stdin.close(); p.wait(); self.A[nm] = self.upload(f'{self.work}/{nm}.mp4', f'{lab}_{key}.mp4')
        else:
            im = cv2.imread(src, cv2.IMREAD_UNCHANGED)
            al = im[..., 3] if im.ndim == 3 and im.shape[2] == 4 else None
            bgr = im[..., :3] if im.ndim == 3 else cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
            if al is not None: bgr = (bgr.astype(np.float32) * (al[..., None] / 255.0) + 244 * (1 - al[..., None] / 255.0)).astype(np.uint8)
            rgb = bgr if color else manga(bgr, spot=spot, tone_mode='flat')
            if eyes and not color: rgb = eye_print(rgb, bgr, eye_mask(bgr, faces(bgr)), gold=1.0 if gold else 0.0)
            if cut:
                if alpha_from: al = cv2.imread(self.info(alpha_from)['file_path'], cv2.IMREAD_UNCHANGED)[..., 3]
                if al is None: al = alpha_of(bgr)
                dst = f'{self.work}/{name}.png'; cv2.imwrite(dst, np.dstack([rgb, al]))
            else:
                dst = f'{self.work}/{name}.jpg'; cv2.imwrite(dst, rgb, [cv2.IMWRITE_JPEG_QUALITY, 95])
            self.A[name] = self.upload(dst, ('切り抜き' if cut else '') + ('' if color else '線画') + f'_{key}' + os.path.splitext(dst)[1])
        self.save(); print('prep', key, '->', name, flush=True)
        return key if (isvid and color) else name


# ---------------------------------------------------------------- 場面
class Scene:
    def __init__(self, assets, name, t0, t1, bg=VOID, beats=None):
        self.A, self.name = assets, name
        self.f0, self.n = round(t0 * FPS), round(t1 * FPS) - round(t0 * FPS)
        self.bg = bg; self.path = []; self.L3 = []; self.top = []; self.under = []; self._id = 0; self.roll = []
        self.beats = [round(b * FPS) - self.f0 for b in (beats or []) if 0 <= round(b * FPS) - self.f0 < self.n]

    def T(self, sec): return round(sec * FPS) - self.f0
    def _nid(self, p): self._id += 1; return f'{p}{self._id}'

    # ---- カメラ: 駅 = (時刻[秒・曲の頭から] , x, y, 距離, その駅へ向かうイージング)。sec に 'f123' と書けば場面の中のコマ
    def station(self, sec, x, y, dist, ease='lin', z=0.0):
        f = int(sec[1:]) if isinstance(sec, str) else self.T(sec); self.path.append((f, x, y, dist, ease, z)); return self

    def cam_at(self, f):
        P = self.path
        if f <= P[0][0]: return P[0][1], P[0][2], P[0][3], P[0][5]
        for (f0, x0, y0, d0, _, z0), (f1, x1, y1, d1, e, z1) in zip(P, P[1:]):
            if f <= f1:
                t = EASE[e]((f - f0) / max(1, f1 - f0)); return x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, d0 + (d1 - d0) * t, z0 + (z1 - z0) * t
        return P[-1][1], P[-1][2], P[-1][3], P[-1][5]

    def _camera(self, sway=1.0):
        P, T = [], []
        for f in range(self.n + 1):
            x, y, d, z = self.cam_at(f); sx = (10 * math.sin(f / 31) + 5 * math.sin(f / 13 + 1)) * sway * d / 1200; sy = 7 * math.sin(f / 23 + 2) * sway * d / 1200
            P.append({'f': f, 'v': [round(x + sx * 1.6, 2), round(y + sy * 1.6, 2), round(z - d, 2)]}); T.append({'f': f, 'v': [round(x + sx, 2), round(y + sy, 2), round(z, 2)]})
        return {'id': 'cam', 'type': 'camera', 'in': 0, 'out': self.n, 'source': {'zoom': round(D0, 2), 'target': {'k': T}}, 'transform': {'position': {'k': P}}}

    # ---- 物
    def _span(self, at, out):
        a = 0 if at is None else (self.T(at) if isinstance(at, float) else at); o = self.n if out is None else (self.T(out) if isinstance(out, float) else out)
        return max(0, a), min(self.n, o)

    def _tr(self, pos, rot=None, scale=None, opacity=None, pop=None, a=0):
        t = {'position': list(pos)}
        if rot is not None: t['rotation'] = rot
        if scale is not None: t['scale'] = scale
        if pop: t['scale'] = K((a, [pop, pop], 'snap'), (a + 12, [100, 100], None))
        if opacity is not None: t['opacity'] = opacity
        return t

    def img(self, key, pos, width, at=None, out=None, blend=None, opacity=None, fx=None, rot=None, pop=None, feather=0, blur=0, flip=False, fade=0, id_=None, drift=None):
        """切り抜いた絵(または四角の絵)を空間に置く。width = 空間での幅(px)。drift = (dx, dy) 出ているあいだゆっくり流す"""
        w, h = self.A.size(key); a, o = self._span(at, out); hh = width * h / w
        fxs = []
        if flip: fxs.append({'type': 'flip', 'params': {'h': True}})
        if feather: fxs.append({'type': 'mask_shape', 'params': {'shape': 'rect', 'w': width - feather, 'h': hh - feather, 'feather': feather}})
        if blur: fxs.append({'type': 'blur', 'params': {'radius': blur}})
        tr = self._tr(pos, rot, None, opacity, pop, a)
        if drift: tr['position'] = K((a, list(pos), None), (o, [pos[0] + drift[0], pos[1] + drift[1], pos[2]], None))
        L = {'id': id_ or self._nid('img'), 'type': 'image', 'three_d': True, 'in': a, 'out': o, 'source': {'asset_id': self.A[key], 'fit': {'width': round(width, 1), 'height': round(hh, 1), 'mode': 'stretch'}},
             'transform': tr, 'effects': fxs + list(fx or [])}
        if blend: L['blend'] = blend
        if fade: L['transition_in'] = {'type': 'fade', 'duration': fade}
        self.L3.append(L); return L

    def vid(self, key, pos, width, at=None, out=None, start=0, matte=True, color=False, opacity=None, feather=0, speed=1.0, blend=None, fx=None, id_=None, remap=None, fill=None):
        """H3 の動画を空間に置く。fill = 線画の版の名前(金目の版は '_fillg')。matte = 人物だけ抜く(prep で作った <key>_matte を輝度マットに)。
        remap = [(いつ, 素材のコマ, そこへ向かうイージング), …] で時間を組み直す(緩急)。いつ = 秒(曲の頭から)か場面の中のコマ。
        素材の「弾く」コマを音の一打に合わせ、あいだは遅く流す(0.3 倍 = 3 コマ打ち)。生成は 5.17 秒より短くできないので、余りは速回しに使える"""
        a, o = self._span(at, out); hh = width * H / W; fill = key if color else key + (fill or '_fill')
        fit = {'width': round(width, 1), 'height': round(hh, 1), 'mode': 'stretch'}; id_ = id_ or self._nid('vid')
        fxs = [{'type': 'mask_shape', 'params': {'shape': 'rect', 'w': width - feather, 'h': hh - feather, 'feather': feather}}] if feather else []
        L = {'id': id_, 'type': 'video', 'three_d': True, 'in': a, 'out': o, 'start': start, 'speed': speed, 'source': {'asset_id': self.A[fill], 'fit': fit}, 'transform': self._tr(pos, opacity=opacity), 'effects': fxs + list(fx or [])}
        if blend: L['blend'] = blend
        tr = None
        if remap:
            pts = [((self.T(w) if isinstance(w, float) else int(w)), sf, e) for w, sf, e in remap]; ks = []
            for f in range(a, o + 1):
                v = pts[0][1] if f <= pts[0][0] else pts[-1][1]
                for (f0, v0, _), (f1, v1, e) in zip(pts, pts[1:]):
                    if f0 <= f <= f1: v = v0 + (v1 - v0) * EASE[e or 'lin']((f - f0) / max(1, f1 - f0)); break
                ks.append({'f': f, 'v': round(v, 2)})
            tr = {'k': ks}; L['time_remap'] = tr
        if matte:
            M = {'id': id_ + 'm', 'type': 'video', 'three_d': True, 'in': a, 'out': o, 'start': start, 'speed': speed, 'source': {'asset_id': self.A[key + '_matte'], 'fit': fit}, 'transform': self._tr(pos)}
            if tr: M['time_remap'] = tr
            L['matte'] = {'layer': id_ + 'm', 'mode': 'luma'}; self.L3.append(M)
        self.L3.append(L); return L

    def ring(self, pos, r, at=None, out=None, dash=None, sw=3, spin=20, opacity=70, color=PAPER, pop=True, fill=None, blur=0, tilt=None):
        a, o = self._span(at, out)
        rot = K((a, [tilt[0], tilt[1], 0] if tilt else [0, 0, 0], None), (o, [tilt[0], tilt[1], spin] if tilt else [0, 0, spin], None))
        L = {'id': self._nid('ring'), 'type': 'shape', 'three_d': True, 'in': a, 'out': o, 'transform': {'position': list(pos), 'rotation': rot, 'opacity': opacity},
             'source': {'kind': 'ellipse', 'width': r * 2, 'height': r * 2, 'fill': fill, 'stroke': color, 'stroke_width': sw}, 'effects': [{'type': 'blur', 'params': {'radius': blur}}] if blur else []}
        if dash: L['source']['dash'] = dash
        if pop: L['transform']['scale'] = K((a, [55, 55], 'snap'), (a + 14, [100, 100], None))
        self.L3.append(L); return L

    def glow(self, pos, w, h, color='#fff0dc', opacity=30, at=None, out=None, rot=None, id_=None):
        """やわらかい光のかたまり(ぼかしエフェクトは箱で切れるので、ぼけた楕円のマスクで作る)"""
        a, o = self._span(at, out)
        L = {'id': id_ or self._nid('glow'), 'type': 'shape', 'three_d': True, 'in': a, 'out': o, 'transform': self._tr(pos, rot, None, opacity),
             'source': {'kind': 'rect', 'width': w, 'height': h, 'fill': color}, 'effects': [{'type': 'mask_shape', 'params': {'shape': 'ellipse', 'w': w * 0.5, 'h': h * 0.5, 'feather': min(w, h) * 0.24}}]}
        self.L3.append(L); return L

    def rect(self, pos, w, h, at=None, out=None, fill=None, stroke=PAPER, sw=3, opacity=None, rot=None, draw=0, side='bottom', blur=0, e='snap', id_=None):
        a, o = self._span(at, out)
        L = {'id': id_ or self._nid('rect'), 'type': 'shape', 'three_d': True, 'in': a, 'out': o, 'transform': self._tr(pos, rot, None, opacity),
             'source': {'kind': 'rect', 'width': w, 'height': h, 'fill': fill, 'stroke': stroke, 'stroke_width': sw}, 'effects': [{'type': 'blur', 'params': {'radius': blur}}] if blur else []}
        if draw: L['transition_in'] = {'type': 'clip', 'side': side, 'duration': draw, 'e': e}
        self.L3.append(L); return L

    def word(self, t, pos, size, at=None, out=None, vertical=False, fill=PAPER, font=MINCHO, stagger=2, tracking=6, weight=800, glow=35, rot=None, opacity=None, e_out=6, outline=None):
        a, o = self._span(at, out)
        fx = [{'type': 'glow', 'params': {'radius': 14, 'amount': glow, 'color': '#fff2dc'}}] if glow else []
        if outline: fx = [{'type': 'stroke_outline', 'params': {'width': outline, 'color': INK, 'position': 'outer'}}] + fx
        L = {'id': self._nid('w'), 'type': 'text', 'three_d': True, 'in': a, 'out': o, 'transform': self._tr(pos, rot, None, opacity),
             'source': {'text': t, 'font': font, 'weight': weight, 'size': size, 'fill': fill, 'tracking': tracking, 'writing': 'vertical' if vertical else 'horizontal',
                        'per_char': {'stagger': stagger, 'duration': 9, 'order': 'forward', 'e': 'snap', 'from': {'position': [0, 30, 0], 'opacity': 0, 'scale': [150, 150]}}}, 'effects': fx}
        if e_out: L['transition_out'] = {'type': 'fade', 'duration': e_out}
        self.L3.append(L); return L

    def parts(self, pos, area, rate, at=None, out=None, preset='dust', **em):
        a, o = self._span(at, out)
        L = {'id': self._nid('pt'), 'type': 'particles', 'three_d': True, 'in': a, 'out': o, 'source': {'seed': 5 + self._id, 'emitter': {'preset': preset, 'rate': rate, 'position': list(pos), 'area': list(area), **em}}}
        self.L3.append(L); return L

    def air(self, center, span=(8000, 7000, 3600), dust=110, bokeh=10, rings=3):
        """空間のちり(奥行きの手がかり)と、遠くの大きなぼけた光"""
        self.parts(center, span, dust, preset='dust')
        if rings:   # 遠くの大きな輪(闇に骨組みを与える。カメラが動くと手前の物とずれて奥行きが出る)
            for i in range(rings):
                r = min(span[0], span[1]) * (0.22 + 0.16 * i)
                self.ring((center[0] + (i - 1) * span[0] * 0.18, center[1] + (1 - i) * span[1] * 0.12, 1500 + 500 * i), r, dash=[[90, 50], [10, 34], [160, 60]][i % 3], sw=6 + 3 * i, spin=(-1) ** i * (18 + 8 * i), opacity=13 - 2 * i, pop=False)
        if bokeh: self.parts((center[0], center[1], 900), (span[0], span[1], 600), bokeh, preset='dust', size=[70, 90], opacity=[0, 16, 16, 0], life=9, speed=6)

    # ---- 画面に貼る物(カメラの影響を受けない)
    def line(self, t, at, out, pos=None, size=30, vertical=False, fill=PAPER, opacity=88, font=MINCHO, tracking=10):
        """語りの字(台詞の短い核)。小さく、歌と別の線で物語を進める"""
        a, o = self._span(at, out); pos = pos or (W / 2, H - 92)
        self.top.append({'id': self._nid('ln'), 'type': 'text', 'in': a, 'out': o, 'transform': {'position': [pos[0], pos[1], 0], 'opacity': opacity},
                         'source': {'text': t, 'font': font, 'weight': 500, 'size': size, 'fill': fill, 'tracking': tracking, 'writing': 'vertical' if vertical else 'horizontal'},
                         'transition_in': {'type': 'blur', 'radius': 14, 'duration': 12}, 'transition_out': {'type': 'fade', 'duration': 10},
                         'effects': [{'type': 'drop_shadow', 'params': {'distance': 0, 'blur': 12, 'color': '#000000', 'opacity': 90}}]})

    def flash(self, times, amount=85, color=PAPER, dur=7):
        ks = [(0, 0, None)]
        for t in times:
            f = self.T(t) if isinstance(t, float) else t
            if f <= ks[-1][0]: f = ks[-1][0] + 1
            ks += [(max(ks[-1][0], f - 1), 0, None), (f, amount, 'snap'), (f + dur, 0, None)] if f > 0 else [(0, amount, 'snap'), (dur, 0, None)]
        ks = sorted({k[0]: k for k in ks}.values())
        self.top.append({'id': self._nid('fl'), 'type': 'solid', 'in': 0, 'out': self.n, 'blend': 'screen', 'source': {'color': color}, 'transform': {'opacity': K(*ks)}})

    def overlay(self, layer): self.top.append(layer)

    # ---- 文書
    def doc(self, vignette=46, bloom=0, grain=4, sway=1.0):
        fx = []
        if bloom: fx.append({'type': 'glow', 'params': {'radius': 26, 'amount': bloom, 'color': '#fff6e6'}})
        if vignette: fx.append({'type': 'vignette', 'params': {'amount': vignette}})
        if grain: fx.append({'type': 'noise', 'params': {'amount': grain}})
        grade = {'id': 'grade', 'type': 'adjustment', 'in': 0, 'out': self.n, 'effects': fx}
        L = self.top + [grade, self._camera(sway)] + self.L3 + self.under + [{'id': 'bg', 'type': 'solid', 'in': 0, 'out': self.n, 'source': {'color': self.bg}}]
        return {'version': 1, 'bg': self.bg, 'layers': L}

    def comp(self, **kw):
        nm = f'場面 {self.name}'; ex = [c for c in call('GET', f'/api/comps/?project_id={self.A.pid}') if c['name'] == nm]
        body = {'data': self.doc(**kw), 'duration_frames': self.n, 'fps': FPS, 'width': W, 'height': H}
        if ex: call('PATCH', f"/api/comps/{ex[0]['id']}", body); self.cid = ex[0]['id']
        else: self.cid = call('POST', '/api/comps/', {'project_id': self.A.pid, 'name': nm, **body})['id']
        return self.cid

    def thumbs(self, frames, path, cols=5, width=448):
        from PIL import Image, ImageDraw
        rows = (len(frames) + cols - 1) // cols; hh = round(width * H / W); sh = Image.new('RGB', (width * cols, hh * rows))
        for i, f in enumerate(frames):
            f = self.T(f) if isinstance(f, float) else f
            im = Image.open(io.BytesIO(call('GET', f'/api/comps/{self.cid}/thumb?frame={f}&width={width}', raw=True))).convert('RGB').resize((width, hh))
            ImageDraw.Draw(im).text((4, 4), f'{f} ({(f + self.f0) / FPS:.2f}s)', fill='#ffd040'); sh.paste(im, (width * (i % cols), hh * (i // cols)))
        sh.save(path, quality=86); return path

    def render(self, tries=3):
        for k in range(tries):      # 描き出しのブラウザの起動がまれに失敗する → やり直す
            j = call('POST', f'/api/comps/{self.cid}/render'); jid = j.get('job_id') or j.get('id'); t0 = time.time()
            while True:
                s = call('GET', f'/api/jobs/{jid}')
                if s['status'] in ('completed', 'failed', 'cancelled'): break
                time.sleep(3)
            if s['status'] == 'completed': break
            print(self.name, 'render failed, retry', k + 1, (s.get('error_msg') or '')[:80], flush=True); time.sleep(5)
        if s['status'] != 'completed': raise RuntimeError(f"{self.name}: 描き出しに失敗({(s.get('error_msg') or '')[:120]})。置かない")
        self.asset = call('GET', f'/api/comps/{self.cid}').get('rendered_asset_id')
        print(self.name, 'render', jid, s['status'], self.asset, round(time.time() - t0), 's', flush=True); return self.asset

    def place(self, track_id, before_path=None):
        """Shots のクリップのうち、この場面の時間に頭があるものを、場面の描き出しの続きのコマへ差し替える(削除しない)"""
        clips = call('GET', f'/api/clips/?track_id={track_id}'); hit = [c for c in clips if self.f0 <= c['start_frame'] < self.f0 + self.n]
        if before_path: json.dump(hit, open(before_path, 'w'), ensure_ascii=False, indent=1)
        for c in hit:
            call('PATCH', f"/api/clips/{c['id']}", {'kind': 'media', 'asset_id': self.asset, 'asset_in_frame': c['start_frame'] - self.f0,
                                                    'attrs_json': json.dumps({'scene': self.name, 'from_comp': json.loads(c.get('attrs_json') or '{}').get('comp_id')}, ensure_ascii=False)})
        print(self.name, 'placed on', len(hit), 'clips', flush=True)


def beat_ramp(t0, t1, s0, s1, grid, burst=0.62, blen=7):
    """緩急の組み直し(スピードランプ): grid(秒の列。拍・半小節の頭)の一打ごとに、その区間で進む素材の burst 割を
    最初の blen コマで一気に進め(outCubic = 弾く)、残りをゆっくり流す(漂う)。Scene.vid の remap にそのまま渡せる。
    例: 半小節 27 コマで素材 29 コマぶん進む区間 → 頭 7 コマで 18 コマ進み(2.6 倍速)、残り 20 コマで 11 コマ(0.55 倍 = 2 コマ打ち)"""
    g = [t0] + [x for x in grid if t0 + 0.05 < x < t1 - 0.05] + [t1]; out = [(float(t0), s0, None)]
    for a, b in zip(g, g[1:]):
        sa = s0 + (s1 - s0) * (a - t0) / (t1 - t0); sb = s0 + (s1 - s0) * (b - t0) / (t1 - t0); tb = min(b - 0.02, a + blen / FPS)
        out.append((float(tb), sa + (sb - sa) * burst, 'outCubic')); out.append((float(b), sb, 'lin'))
    return out


def accents(path, top=6, gap=8):
    """動画の「弾く」コマ(動きの山)と、いちばん静かなコマを返す。時間の組み直し(Scene.vid の remap)の手がかり"""
    import numpy as np
    d = motion(path); sm = np.convolve(d, np.ones(3) / 3, mode='same'); order = list(np.argsort(-sm)); peaks = []
    for i in order:
        if all(abs(i - p) >= gap for p in peaks): peaks.append(int(i))
        if len(peaks) >= top: break
    return sorted(peaks), [round(float(sm[p]), 1) for p in sorted(peaks)], [round(float(x), 1) for x in sm]


def motion(path, ss=0, t=None):
    """動きの量(コマ間の差の平均)。返り値 = コマごとの配列"""
    import numpy as np
    cmd = ['ffmpeg', '-v', 'error', '-ss', str(ss)] + (['-t', str(t)] if t else []) + ['-i', path, '-vf', 'scale=336:192,format=gray', '-f', 'rawvideo', '-']
    a = np.frombuffer(subprocess.run(cmd, capture_output=True).stdout, np.uint8).reshape(-1, 192, 336).astype(float)
    return np.abs(np.diff(a, axis=0)).mean((1, 2))
