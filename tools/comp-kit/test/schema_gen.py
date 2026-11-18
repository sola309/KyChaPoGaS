# schema.json を作る(編集画面がフォームを組むための一覧)。直すときはここを直して作り直す
import json
def N(label, default, mn=None, mx=None, step=None, anim=True, **kw):
    d = {"type": "number", "label": label, "default": default}
    if mn is not None: d["min"] = mn
    if mx is not None: d["max"] = mx
    if step is not None: d["step"] = step
    d["animatable"] = anim; d.update(kw); return d
def P(label, default=100, mn=0, mx=100, **kw): return {"type": "percent", "label": label, "default": default, "min": mn, "max": mx, "step": 1, "animatable": True, **kw}
def A(label, default=0, **kw): return {"type": "angle", "label": label, "default": default, "min": -360, "max": 360, "step": 1, "animatable": True, **kw}
def C(label, default, **kw): return {"type": "color", "label": label, "default": default, "animatable": True, **kw}
def B(label, default=False, **kw): return {"type": "bool", "label": label, "default": default, "animatable": False, **kw}
def S(label, default, options, **kw): return {"type": "select", "label": label, "default": default, "options": [{"value": v, "label": l} for v, l in options], "animatable": False, **kw}
def V2(label, default, **kw): return {"type": "vec2", "label": label, "default": default, "animatable": True, **kw}
def V3(label, default, **kw): return {"type": "vec3", "label": label, "default": default, "animatable": True, **kw}
def T(label, default="", **kw): return {"type": "text", "label": label, "default": default, "animatable": False, **kw}
CX = lambda: N("中心 X", 0, -4000, 4000, 1)
CY = lambda: N("中心 Y", 0, -4000, 4000, 1)
FE = lambda: N("境目のぼかし", 0, 0, 500, 1)
BLEND5 = [("normal", "通常"), ("add", "加算"), ("multiply", "乗算"), ("screen", "スクリーン"), ("overlay", "オーバーレイ"), ("subtract", "減算"), ("lighten", "比較(明)"), ("darken", "比較(暗)"), ("difference", "差分")]
SHAPES_M = [("rect", "四角形"), ("ellipse", "円"), ("diamond", "ひし形"), ("triangle", "三角形"), ("pentagon", "五角形"), ("hexagon", "六角形"), ("star", "星")]

E = {}
def fx(type, label, group, params, cheap): E[type] = {"label": label, "group": group, "cheap": cheap, "params": params}
G1, G2, G3, G4, G5, G6, G7 = "切る・隠す", "位置・並べる", "色", "縁・影", "ぼかし・光", "ゆがみ", "合成"
# --- 切る・隠す(シェーダで済む) ---
fx("clip_line", "斜めクリッピング", G1, {"cx": CX(), "cy": CY(), "angle": A("角度"), "width": N("幅(0 = 片側 / 正 = 帯を残す / 負 = 帯を消す)", 0, -4000, 4000, 1), "feather": FE(), "invert": B("反転"), "feather_mode": S("ぼかしの付き方", "center", [("center", "境目をまん中に(直線)"), ("inside", "内側だけ(境目で 0・cos カーブ。AviUtl の帯)")])}, True)
fx("crop", "クリッピング(上下左右)", G1, {"top": N("上", 0, 0, 4000, 1), "bottom": N("下", 0, 0, 4000, 1), "left": N("左", 0, 0, 4000, 1), "right": N("右", 0, 0, 4000, 1), "feather": FE(), "recenter": B("中心の位置を変更")}, True)
fx("blinds", "斜めブラインド", G1, {"ratio": P("残す割合", 50), "pitch": N("縞の幅", 100, 1, 2000, 1), "angle": A("角度", 40), "stagger": P("時間差", 0, 0, 400), "feather": FE(), "phase": N("ずらし", 0, -2000, 2000, 1)}, True)
fx("clip_sector", "扇クリッピング", G1, {"start": A("基準角"), "sweep": A("拡張角(消す範囲)", 90), "cx": CX(), "cy": CY(), "feather": FE(), "keep": B("扇形のほうを残す")}, True)
fx("radial_wipe", "扇形ワイプ(残す)", G1, {"start": A("開始角"), "sweep": A("見せる範囲", 360), "cx": CX(), "cy": CY(), "feather": FE()}, True)
fx("iris", "アイリス", G1, {"progress": P("開きぐあい", 100), "shape": S("形", "circle", [("circle", "円"), ("rect", "四角"), ("diamond", "ひし形"), ("star", "星"), ("polygon", "多角形")]), "sides": N("頂点の数", 5, 3, 24, 1, False), "inner": N("星の内径", 0.5, 0.05, 1, 0.01, False), "cx": CX(), "cy": CY(), "feather": FE(), "invert": B("反転")}, True)
fx("wipe", "ワイプ", G1, {"progress": P("進みぐあい", 0), "angle": A("角度", 90), "feather": FE(),
                          "teeth_height": N("ギザギザの高さ(0 = まっすぐ。CC Jaws)", 0, 0, 1000, 1, optional=True), "teeth_width": N("ギザギザの歯の幅", 40, 1, 2000, 1, optional=True)}, True)
fx("mask_shape", "マスク(図形)", G1, {"shape": S("形", "ellipse", SHAPES_M), "x": CX(), "y": CY(), "size": N("サイズ", 200, 0, 8000, 1), "aspect": N("縦横比", 0, -100, 100, 1), "rotation": A("回転"), "feather": FE(), "radius": N("角丸", 0, 0, 2000, 1), "expansion": N("広げる", 0, -500, 500, 1), "invert": B("反転"), "opacity": P("強さ")}, True)
fx("mask_image", "マスク(画像)", G1, {"asset_id": N("画像の素材", None, anim=False, asset="image"), "x": CX(), "y": CY(), "size": N("サイズ(長辺。0 = 元の大きさ)", 0, 0, 8000, 1), "rotation": A("回転"), "aspect": N("縦横比", 0, -100, 100, 1), "feather": FE(), "invert": B("反転"), "channel": S("使う成分", "auto", [("auto", "自動"), ("alpha", "アルファ"), ("luma", "輝度")]), "opacity": P("強さ")}, True)
fx("opacity", "透明度", G1, {"amount": P("不透明度")}, True)
# --- 位置・並べる ---
fx("offset", "座標・拡大率・回転・透明度(足し算)", G2, {"position": V3("位置に足す", [0, 0, 0]), "scale": P("拡大率に掛ける", 100, 0, 1000), "rotation": A("回転に足す"), "opacity": P("不透明度に掛ける")}, True)
fx("flip", "反転", G2, {"h": B("左右", True), "v": B("上下"), "luma": B("輝度反転"), "hue": B("色相反転"), "alpha": B("透明度反転")}, True)
fx("repeat", "並べる(画像ループ・一方向・円形)", G2, {"mode": S("並べ方", "grid", [("grid", "格子"), ("line", "一列"), ("circle", "円形"), ("random", "ばらまく")]), "count_x": N("個数 X(一列・円形の個数)", 3, 1, 256, 1), "count_y": N("個数 Y", 3, 1, 256, 1),
    "gap_x": P("間隔 X(幅に対する %。一列では px)", 100, 0, 1000), "gap_y": P("間隔 Y(高さに対する %)", 100, 0, 1000), "spacing_x": N("すき間 X(px)", 0, -2000, 2000, 1), "spacing_y": N("すき間 Y(px)", 0, -2000, 2000, 1),
    "stagger_rows": B("1 行おきに半分ずらす"), "scroll_x": N("流す X", 0, -100000, 100000, 1), "scroll_y": N("流す Y", 0, -100000, 100000, 1), "mirror": B("1 個おきに裏返す"),
    "angle": A("角度(一列の向き・円形の開始角)", 90), "radius": N("半径(円形)", 200, 0, 8000, 1), "sweep": A("範囲(円形)", 360), "rotate": B("中心を向ける(円形)", True), "both": B("両方向(一列)"),
    "area_x": N("ばらまく範囲 幅(ばらまく)", 400, 0, 16000, 1), "area_y": N("ばらまく範囲 高さ(ばらまく)", 400, 0, 16000, 1), "seed": N("乱数の種(ばらまく)", 1, 0, 99999, 1, False),
    "random_rotation": A("回転のばらつき ±(ばらまく)", 0), "scale_min": P("拡大率 最小(ばらまく)", 100, 0, 1000), "scale_max": P("拡大率 最大(ばらまく)", 100, 0, 1000),
    "spin": N("回る速さ ± 度/秒(ばらまく)", 0, 0, 3600, 1), "drift_x": N("流れる速さ X ± px/秒(ばらまく)", 0, 0, 10000, 1), "drift_y": N("流れる速さ Y ± px/秒(ばらまく)", 0, 0, 10000, 1),
    "copy_scale": P("1 個ずつの拡大率(円形)", 100, 0, 1000), "copy_rotation": A("1 個ずつの回転(円形)", 0)}, True)
# --- 色(シェーダで済む) ---
fx("fill", "単色化", G3, {"color": C("色", "#ffffff"), "amount": P("強さ"), "keep_luma": B("輝度を保持")}, True)
fx("tint", "色味を付ける", G3, {"color": C("色", "#ffb347"), "amount": P("強さ")}, True)
fx("color", "色調補正", G3, {"brightness": N("明るさ", 0, -100, 100, 1), "contrast": N("コントラスト", 0, -100, 200, 1), "saturation": N("彩度", 0, -100, 200, 1), "hue": A("色相"), "luminance": P("輝度", 100, 0, 400), "gamma": P("ガンマ", 100, 10, 400)}, True)
fx("grayscale", "グレースケール", G3, {"amount": P("強さ")}, True)
fx("duotone", "2 色化", G3, {"dark": C("暗部の色", "#000000"), "light": C("明部の色", "#ffffff"), "gamma": P("ガンマ", 100, 10, 400), "amount": P("強さ"), "gray": S("明るさの取り方", "", [("", "輝度"), ("max", "RGB の最大値")])}, True)
fx("threshold", "2 値化", G3, {"level": N("しきい値", 128, 0, 255, 1), "light": C("明部の色", "#ffffff"), "dark": C("暗部の色", "#000000"), "softness": N("なめらかさ", 0, 0, 128, 1), "amount": P("強さ")}, True)
fx("bleach_bypass", "ブリーチバイパス(銀残し)", G3, {"amount": P("強度"), "saturation": P("彩度", 70, 0, 200), "gamma": P("ガンマ", 120, 10, 400)}, True)
fx("invert", "色の反転", G3, {"amount": P("強さ"), "luma_only": B("輝度だけ")}, True)
fx("levels", "レベル補正", G3, {"in_black": N("入力 黒", 0, 0, 255, 1), "in_white": N("入力 白", 255, 0, 255, 1), "gamma": N("ガンマ", 1, 0.1, 5, 0.01), "out_black": N("出力 黒", 0, 0, 255, 1), "out_white": N("出力 白", 255, 0, 255, 1)}, True)
fx("gradient_map", "グラデーションマップ", G3, {"colors": {"type": "colors", "label": "色(暗 → 明、2〜4 色)", "default": ["#000000", "#ffffff"], "animatable": False}, "amount": P("強さ")}, True)
fx("posterize", "ポスタリゼーション", G3, {"levels": N("階調の数", 4, 2, 32, 1)}, True)
fx("palette", "減色(決めた色だけにする)", G3, {"colors": {"type": "colors", "label": "使う色(2〜32 色)", "default": ["#000000", "#ffffff", "#ff3355", "#33cc66", "#2244ff", "#ffd23f"], "animatable": False}, "amount": P("強さ")}, False)
fx("chroma_key", "クロマキー", G3, {"color": C("抜く色", "#00ff00"), "hue_range": N("色相範囲", 24, 0, 256, 1), "sat_range": N("彩度範囲", 96, 0, 256, 1), "edge": N("境界補正", 1, 0, 5, 1), "spill": P("色かぶりを抑える", 0)}, True)
fx("luma_key", "ルミナンスキー", G3, {"threshold": N("しきい値", 128, 0, 255, 1), "softness": N("なめらかさ", 10, 0, 128, 1), "invert": B("明るい所を抜く")}, True)
fx("vignette", "周辺減光", G3, {"amount": P("強さ", 50), "radius": P("半径", 50), "softness": P("ぼかし", 50), "color": C("色", "#000000")}, True)
fx("flash", "フラッシュ", G3, {"amount": P("強さ", 50), "color": C("色", "#ffffff")}, True)
fx("lightleak", "光もれ", G3, {"color": C("色", "#ffb060"), "x": CX(), "y": CY(), "radius": N("大きさ", 500, 1, 8000, 1), "amount": P("強さ", 60), "angle": A("向き"), "stretch": N("のび", 1, 0.05, 10, 0.05)}, True)
fx("gradient_overlay", "グラデーション", G3, {"color": C("開始色", "#ffffff"), "color2": C("終了色", "#000000"), "shape": S("形", "linear", [("linear", "線"), ("radial", "円")]), "angle": A("角度"), "cx": CX(), "cy": CY(), "width": N("幅(0 = レイヤーの大きさ)", 0, 0, 8000, 1), "amount": P("強さ"), "blend": S("合成", "normal", BLEND5)}, True)
fx("border", "枠", G3, {"width": N("太さ", 4, 0, 500, 1), "color": C("色", "#ffffff"), "position": S("位置", "inside", [("inside", "内側"), ("center", "中央"), ("outside", "外側")]), "opacity": P("不透明度")}, True)
fx("noise", "ノイズ", G3, {"amount": N("量", 10, 0, 100, 1), "seed": N("種", 0, 0, 9999, 1, False), "color": B("色つき"), "animated": B("コマごとに変える", True)}, True)
fx("overlay_source", "画像・動画・コンポジションの合成", G7, {"asset_id": N("素材", None, anim=False, asset="any"), "mode": S("重ね方", "over", [("over", "上に重ねる"), ("under", "下に敷く"), ("replace_color", "色だけ置き換える"), ("luma_to_alpha", "輝度をアルファに"), ("atop", "絵のある所にだけ重ねる")]), "x": CX(), "y": CY(), "scale": P("拡大率", 100, 0, 1000), "opacity": P("不透明度"), "start": N("再生位置(コマ)", 0, 0, 1000000, 1, False), "speed": N("再生速度", 1, 0, 16, 0.01, False), "tile": B("敷きつめる"), "fit": B("レイヤーの大きさに合わせる"),
    "anchor": S("位置の基準", "center", [("center", "中心どうし"), ("top_left", "箱の左上に素材の左上")])}, True)
# --- 縁・影(RT を使う) ---
fx("stroke_outline", "縁取り", G4, {"width": N("サイズ", 4, 0, 200, 1), "color": C("色", "#000000"), "blur": N("ぼかし", 0, 0, 200, 1), "position": S("位置", "outer", [("outer", "外側"), ("inner", "内側"), ("center", "中央")]), "opacity": P("不透明度"), "only": B("縁だけ")}, False)
fx("drop_shadow", "シャドー", G4, {"distance": N("距離", 12, 0, 1000, 1), "angle": A("角度", 135), "blur": N("拡散", 12, 0, 300, 1), "color": C("色", "#000000"), "opacity": P("濃さ", 60)}, False)
fx("inner_shadow", "内側シャドー", G4, {"distance": N("距離", 6, 0, 500, 1), "angle": A("角度", 135), "blur": N("拡散", 12, 0, 300, 1), "color": C("色", "#000000"), "opacity": P("濃さ", 60),
    "x": N("ずれ X(書くと 距離・角度 より優先)", None, -500, 500, 1, optional=True), "y": N("ずれ Y(書くと 距離・角度 より優先)", None, -500, 500, 1, optional=True)}, False)
fx("long_shadow", "ロングシャドー", G4, {"length": N("長さ", 100, 0, 2000, 1), "angle": A("角度", 135), "color": C("色", "#000000"), "opacity": P("濃さ", 50), "fade": P("先を薄く", 0)}, False)
fx("trace_outline", "輪郭追跡", G4, {"progress": P("描画度"), "width": N("線幅", 8, 1, 100, 1), "start": P("開始点", 0), "threshold": N("閾値", 128, 1, 254, 1), "color": C("色", "#ffffff"), "only_line": B("輪郭のみ"),
    "dash_period": P("破線の周期(1 周に対する %。0 = 実線)", 0), "dash_gap": P("破線のすき間(%。周期より小さく)", 0),
    "dash_sides": N("道のりで刻む: 正多角形の角の数(0 = 角度で刻む。円は 0 のままでよい)", 0, 0, 64, 1, False), "dash_vertex": A("道のりで刻む: 角のひとつの向き(真上から時計回り)", 0, animatable=False),
    "dash_path": {"type": "numbers", "label": "道のりで刻む: 中心から輪郭までの距離の並び(真上から時計回りに等間隔。8 個以上)", "default": None, "animatable": False, "optional": True},
    "dash_start": A("道のりの始まりの向き(dash_sides / dash_path のとき)", 0), "dash_reverse": B("反時計回りに進む(dash_sides / dash_path のとき)")}, False)
fx("brush_ink", "筆文字ふう(太さのむら・縁のゆれ・かすれ)", G4, {"weight": N("太らせる(負で細らせる)", 0, -20, 40, 0.1), "unevenness": N("太さのむら ±", 2, 0, 40, 0.1), "uneven_size": N("むらの大きさ", 40, 1, 2000, 1),
    "roughness": N("縁のゆれ", 1.5, 0, 60, 0.1), "rough_size": N("ゆれの細かさ", 8, 0.5, 500, 0.5), "dry": P("かすれ", 0), "dry_angle": A("筆の向き(90 = 横、180 = 縦)", 90), "dry_length": N("かすれの筋の長さ", 120, 1, 4000, 1),
    "dry_size": N("かすれの筋の太さ", 4, 0.5, 200, 0.5), "softness": P("縁のやわらかさ", 3, 0, 45), "seed": N("種", 1, 0, 9999, 1, False)}, False)
fx("feather", "縁をぼかす", G4, {"radius": N("幅", 10, 0, 300, 1)}, False)
# --- ぼかし・光 ---
fx("blur", "ぼかし", G5, {"radius": N("範囲", 10, 0, 500, 1)}, False)
fx("directional_blur", "方向ブラー", G5, {"length": N("範囲", 40, 0, 1000, 1), "angle": A("角度", 90)}, False)
fx("radial_blur", "放射ブラー", G5, {"amount": N("範囲", 20, 0, 200, 1), "mode": S("種類", "zoom", [("zoom", "ズーム"), ("spin", "回転")]), "cx": CX(), "cy": CY()}, False)
fx("glow", "グロー", G5, {"radius": N("拡散", 20, 0, 300, 1), "strength": N("強さ", 1, 0, 5, 0.05), "threshold": P("しきい値", 50), "variant": S("種類", "", [("", "グロー(足し算)"), ("diffuse", "拡散光(ぼかしとの明るいほうへ寄せる)")])}, False)
fx("lens_flare", "レンズフレア(光を足す)", G5, {"cx": CX(), "cy": CY(), "radius": N("にじみの大きさ", 100, 0.5, 4000, 1), "streak_length": N("光芒の長さ(片側)", 600, 0, 8000, 1), "streak_width": N("光芒の太さ", 6, 0.2, 500, 0.5),
    "rays": N("光芒の本数(中心を通る線の数。0 = なし)", 1, 0, 8, 1), "angle": A("光芒の向き", 90), "spin": N("光芒の回る速さ(度/秒)", 0, -3600, 3600, 1), "intensity": P("強さ", 100, 0, 400), "core": P("芯の白", 100, 0, 400),
    "ring": P("輪", 0, 0, 200), "color": C("光の色", "#9999ff"), "flicker": P("ちらつき", 0)}, False)
fx("sharpen", "シャープ", G5, {"amount": P("強さ", 50, 0, 400)}, False)
fx("vignette_blur", "周辺ボケ光量", G5, {"amount": P("周辺の暗さ", 60), "blur": N("周辺のぼかし", 8, 0, 200, 0.5), "radius": P("効き始める位置", 50, 0, 200), "softness": P("効ききるまでの幅", 50, 0, 200),
    "color_shift": N("周辺の色ずれ", 0, 0, 100, 0.5), "color": C("暗くする色", "#000000"), "cx": CX(), "cy": CY(),
    "shape": S("形", "box", [("box", "箱の縦横比のだ円"), ("circle", "正円")]), "ramp": S("変わり方", "smooth", [("smooth", "なめらか"), ("linear", "まっすぐ")]),
    "brightness": P("周辺の明るさ(100 = そのまま)", 100, 0, 200)}, False)
# --- ゆがみ ---
fx("wave", "波(ラスター)", G6, {"amp": N("振幅", 10, 0, 500, 1), "freq": N("山の数", 4, 0, 100, 0.1), "speed": N("速さ", 1, -20, 20, 0.1), "phase": N("位相", 0, -10, 10, 0.01)}, False)
fx("raster", "ラスター(波長で指定)", G6, {"amp": N("振幅", 10, 0, 500, 1), "wavelength": N("波長", 200, 2, 4000, 1), "speed": N("速さ", 1, -20, 20, 0.1), "vertical": B("縦")}, False)
fx("turbulent_displace", "乱流ゆがみ", G6, {"amount": N("量", 20, 0, 500, 1), "size": N("大きさ", 100, 2, 2000, 1), "seed": N("種", 1, 0, 9999, 1, False), "evolution": N("変化", 0, 0, 1000, 0.01), "octaves": N("細かさ", 2, 1, 4, 1, False)}, False)
fx("mosaic", "モザイク", G6, {"size": N("サイズ", 16, 1, 500, 1)}, False)
fx("halftone", "ハーフトーン", G6, {"size": N("サイズ", 8, 2, 200, 1), "min": P("トーン小", 0, 0, 200), "max": P("トーン大", 100, 0, 200), "angle": A("回転", 45), "fg": C("点の色", "#000000"), "bg": C("地の色", "#ffffff00"), "stagger": B("段違い"), "self_mask": B("自分自身で型抜き", True), "use_color": B("元の色で点を打つ"), "invert": B("明暗を逆に")}, False)
fx("rgb_shift", "色ずれ", G6, {"amount": N("ずれ幅", 4, 0, 200, 1), "angle": A("角度", 90)}, False)
fx("glitch", "グリッチ", G6, {"amount": N("ずれ幅", 40, 0, 500, 1), "block": N("帯の高さ", 24, 1, 500, 1), "rate": P("乱れる割合", 35), "rgb_shift": N("色ずれ", 6, 0, 100, 1), "seed": N("種", 1, 0, 9999, 1, False), "speed": N("1 秒あたりの変化", 30, 0, 120, 1, False)}, False)
fx("mirror", "ミラー", G6, {"angle": A("角度", 90), "cx": CX(), "cy": CY()}, False)
fx("polar", "極座標変換", G6, {"invert": B("逆変換"),
    "fit": S("半径の基準", "", [("", "短い辺の半分(円の外は透明)"), ("cover", "対角の半分(四隅まで埋める)"), ("width", "幅の半分"), ("height", "高さの半分")]),
    "inner": S("中心に来る端", "", [("", "絵の下の端"), ("top", "絵の上の端")]), "center_width": N("中心の穴(px)", 0, 0, 2000, 1), "scale": P("半径の拡大率", 100, 1, 1000),
    "rotation": A("回転"), "swirl": N("渦巻(外周でのずれ。度)", 0, -3600, 3600, 1), "cx": CX(), "cy": CY(), "clamp": B("半径の外は端の色を伸ばす")}, False)
fx("rough_edges", "ラフエッジ(縁をちぎる)", G6, {"amount": N("ずらす量", 20, 0, 1000, 1), "size": N("ノイズの大きさ", 60, 1, 2000, 1), "threshold": P("アルファを切り直す位置(0 = 切り直さない)", 50, 0, 98), "softness": P("切り口のやわらかさ", 5, 0, 50),
    "seed": N("種", 0, 0, 9999, 1, False), "evolution": N("変化", 0, 0, 1000, 0.01), "octaves": N("細かさ", 3, 1, 4, 1, False)}, False)
fx("block_noise", "ブロックノイズ(四角い区画をずらす)", G6, {"amount": P("効く割合(区画の数に掛ける)", 100), "count": V2("区画の数(最小・最大)", [5, 15]), "width": V2("区画の幅(最小・最大)", [300, 500]), "height": V2("区画の高さ(最小・最大)", [10, 100]),
    "shift_x": V2("ずれ X(最小・最大)", [-30, 30]), "shift_y": V2("ずれ Y(最小・最大)", [-30, 30]), "seed": N("種", 1, 0, 9999, 1, False), "speed": N("1 秒あたりの切り替え(0 = 止める)", 30, 0, 120, 1, False)}, False)
fx("refract", "ガラスの屈折(調整レイヤーに掛けると下の絵がゆがむ)", G6, {"kind": S("種類", "lens", [("lens", "レンズ(だ円の中をふくらませる)"), ("frost", "すりガラス")]), "amount": N("強さ(レンズ = ふくらみ %、すりガラス = 乱れ px)", 35, -300, 95, 1),
    "radius": N("レンズの半径(書かなければ箱いっぱい)", None, 1, 4000, 1, optional=True), "radius_y": N("レンズの縦の半径", None, 1, 4000, 1, optional=True), "cx": CX(), "cy": CY(),
    "aberration": P("色ずれ", 0), "highlight": P("映り込みの白(レンズ)", 0, 0, 200), "shade": P("縁の暗さ(レンズ)", 0), "size": N("乱れの大きさ(すりガラス)", 6, 0.5, 500, 0.5), "seed": N("種(すりガラス)", 1, 0, 9999, 1, False),
    "tint": C("ガラスの色", "#ffffff"), "tint_amount": P("色の濃さ", 0)}, False)
ALIASES = {"clip": "crop", "tile": "repeat", "binarize": "threshold", "outline": "stroke_outline", "mask": "mask_shape", "gradient": "gradient_overlay"}

# ---------- レイヤーの種類 ----------
PAT_KINDS = [("stripes", "しま"), ("checker", "市松"), ("dots", "水玉"), ("grid", "格子"), ("hex", "亀甲"), ("triangles", "三角"), ("uroko", "鱗"), ("yagasuri", "矢絣"), ("asanoha", "麻の葉"), ("seigaiha", "青海波"), ("shippo", "七宝"), ("kagome", "籠目"), ("halftone", "網点"), ("rays", "集中線"), ("concentric", "同心円"), ("waves", "波"), ("noise", "ノイズ"), ("grain", "紙の粒"), ("zigzag", "山形"), ("gradient", "グラデーション")]
def pattern_params(group="模様"):
    g = {"group": group}
    return {"kind": S("模様", "stripes", PAT_KINDS, **g), "colors": {"type": "colors", "label": "色(1〜4 色)", "default": ["#f4a7b9", "#ffffff"], "animatable": False, **g},
            "size": N("大きさ", 40, 1, 2000, 1, **g), "angle": A("角度", **g), "offset": V2("ずらし(動かすと流れる)", [0, 0], **g), "line_width": N("線の太さ", 0, 0, 500, 0.5, **g), "softness": N("境目のぼかし", 0, 0, 200, 0.5, **g),
            "ratio": N("比率(模様ごとの意味)", 0.5, 0, 4, 0.01, optional=True, **g), "stagger": B("段違い(水玉・網点)", optional=True, **g), "slope": N("傾き(矢絣)", 1, 0, 4, 0.01, optional=True, **g),
            "rings": N("輪の数(青海波)", 3, 1, 12, 1, optional=True, **g), "count": N("本数(集中線)", 24, 2, 400, 1, optional=True, **g), "jitter": N("ばらつき(集中線)", 0, 0, 1, 0.01, optional=True, **g), "inner": N("内側の半径(集中線)", 0, 0, 4000, 1, optional=True, **g),
            "amplitude": N("振幅(波・山形)", 20, 0, 1000, 1, optional=True, **g), "wavelength": N("波長(波)", 160, 1, 4000, 1, optional=True, **g), "contrast": N("コントラスト(ノイズ)", 1.5, 0, 10, 0.1, optional=True, **g), "seed": N("種", 1, 0, 9999, 1, False, optional=True, **g),
            "grad_angle": A("網点の勾配の向き", 180, optional=True, **g), "grad_length": N("網点の勾配の長さ", 1080, 1, 8000, 1, optional=True, **g), "dot_min": P("網点 最小", 0, 0, 200, optional=True, **g), "dot_max": P("網点 最大", 100, 0, 200, optional=True, **g)}
FILL = lambda label, default, g: {"type": "fill", "label": label, "default": default, "animatable": True, "group": g, "accepts": ["color", "gradient", "pattern", "none"]}
SHAPE_KINDS = [("rect", "四角形"), ("ellipse", "円"), ("polygon", "多角形"), ("star", "星"), ("line", "線"), ("path", "パス"), ("arc", "円弧"), ("pie", "扇形"), ("ring", "輪"), ("arrow", "矢印"), ("chevron", "矢じり"), ("cross", "十字"), ("heart", "ハート"), ("flower", "花"), ("petal", "花びら"), ("burst", "爆発"), ("bubble", "吹き出し")]
g = lambda name: {"group": name}
LT = {}
# 画像・動画・連番の「N px に合わせる」(素材の画素数を知らなくてよい。transform.scale はその上に掛かる)
FIT = lambda: {"fit": {"type": "object", "label": "大きさを合わせる(px。片方だけ = 縦横比どおり)", "default": None, "animatable": False, "optional": True, "group": "大きさ", "fields": {
    "width": N("幅 px", None, 1, 16000, 1, optional=True), "height": N("高さ px", None, 1, 16000, 1, optional=True),
    "mode": S("合わせ方(幅も高さも無し = 画面に)", "contain", [("contain", "収める(全体が見える)"), ("cover", "覆う(はみ出しは切る)"), ("stretch", "引きのばす(縦横比を無視)")])}}}
LT["image"] = {"label": "画像", "icon": "🖼️", "source": {"asset_id": N("素材", None, anim=False, asset="image", **g("素材")), **FIT()}, "default_source": {"asset_id": None}, "default_layer": {}}
LT["video"] = {"label": "動画", "icon": "🎞️", "source": {"asset_id": N("素材", None, anim=False, asset="video", **g("素材")), "loop": B("繰り返す", **g("素材")), **FIT()}, "default_source": {"asset_id": None}, "default_layer": {"start": 0, "speed": 1}}
LT["sequence"] = {"label": "連番画像", "icon": "🎬", "source": {"sequence": {"type": "object", "label": "連番({asset_ids:[...]} か {url_pattern, start, count, fps})", "default": {"asset_ids": []}, "animatable": False, "group": "素材"}, "loop": B("繰り返す", **g("素材")), **FIT()}, "default_source": {"sequence": {"asset_ids": []}}, "default_layer": {}}
LT["solid"] = {"label": "平面", "icon": "⬛", "source": {"color": C("色", "#ffffff", **g("塗り")), "width": N("幅(省略 = 画面)", None, 1, 8000, 1, optional=True, **g("大きさ")), "height": N("高さ", None, 1, 8000, 1, optional=True, **g("大きさ")), "fill": FILL("塗り(グラデーション・模様)", None, "塗り") | {"optional": True}}, "default_source": {"color": "#ffffff"}, "default_layer": {}}
LT["pattern"] = {"label": "模様", "icon": "🎴", "source": {**pattern_params(), "width": N("幅(省略 = 画面)", None, 1, 16000, 1, optional=True, **g("大きさ")), "height": N("高さ", None, 1, 16000, 1, optional=True, **g("大きさ")),
    "cols": N("横の升目の数(幅 = 大きさ × 個数。市松など)", None, 1, 1000, 1, False, optional=True, **g("大きさ")), "rows": N("縦の升目の数", None, 1, 1000, 1, False, optional=True, **g("大きさ")),
    "origin": S("模様の原点", "center", [("center", "箱の中心"), ("top_left", "箱の左上")], optional=True, **g("大きさ"))}, "default_source": {"kind": "yagasuri", "colors": ["#e65163", "#f6a5b0"], "size": 80}, "default_layer": {}}
LT["shape"] = {"label": "シェイプ", "icon": "🔷", "source": {"kind": S("形", "rect", SHAPE_KINDS, **g("形")), "width": N("幅", 300, 0, 8000, 1, **g("形")), "height": N("高さ", 300, 0, 8000, 1, **g("形")), "radius": N("角丸", 0, 0, 2000, 1, **g("形")),
    "sides": N("頂点の数", 5, 3, 64, 1, optional=True, **g("形")), "inner": N("内径の比(星・輪)", 0.5, 0, 1, 0.01, optional=True, **g("形")), "start": A("開始角(円弧・扇・輪)", 0, optional=True, **g("形")), "end": A("終了角", 360, optional=True, **g("形")),
    "thickness": N("太さの比(矢じり・十字)", 0.4, 0.02, 1, 0.01, optional=True, **g("形")), "head": N("矢の頭の比", 0.4, 0.02, 1, 0.01, optional=True, **g("形")), "shaft": N("矢の軸の比", 0.4, 0.01, 1, 0.01, optional=True, **g("形")), "petals": N("花びらの数", 5, 3, 24, 1, optional=True, **g("形")),
    "jitter": N("ばらつき(爆発)", 0.2, 0, 1, 0.01, optional=True, **g("形")), "seed": N("種", 1, 0, 9999, 1, False, optional=True, **g("形")), "points": {"type": "points", "label": "頂点(線・パス)", "default": [[-100, 0], [100, 0]], "animatable": True, "optional": True, "group": "形"},
    "closed": B("閉じる(パス)", optional=True, **g("形")), "morph_to": {"type": "points", "label": "変形先の頂点", "default": None, "animatable": False, "optional": True, "group": "形"}, "morph": P("変形の割合", 0, optional=True, **g("形")),
    "subpaths": {"type": "json", "label": "複合パス(穴・離れた部分。[{points, closed}])", "default": None, "animatable": False, "optional": True, "group": "形"},
    "fill_rule": S("重なりの塗り方(複合パス)", "nonzero", [("nonzero", "向きで決める(AE と同じ)"), ("evenodd", "重なるたびに反転")], optional=True, **g("形")),
    "fill": FILL("塗り", "#ffffff", "塗り"), "stroke": {"type": "fill", "label": "線の色", "default": None, "animatable": True, "group": "線", "accepts": ["color", "gradient", "none"]}, "stroke_width": N("線の太さ", 0, 0, 500, 0.5, **g("線")),
    "stroke_in_box": B("線の外側までを箱にする(crop・マスクの基準。AviUtl の図形と同じ)", optional=True, **g("線")),
    "cap": S("線の端", "butt", [("butt", "切り落とし"), ("round", "丸"), ("square", "四角")], **g("線")), "join": S("角", "round", [("round", "丸"), ("miter", "とがり"), ("bevel", "面取り")], **g("線")),
    "trim": V2("描く範囲 %(始・終)", [0, 100], **g("線")), "trim_offset": P("描く範囲のずらし", 0, -100, 100, **g("線")), "trim_fill": B("塗りも描く範囲で削る(両端をまっすぐ結ぶ。AE のパスのトリミング)", optional=True, **g("線")), "dash": {"type": "vec2", "label": "破線(線・すき間)", "default": None, "animatable": False, "optional": True, "group": "線"}, "dash_offset": N("破線のずらし", 0, -10000, 10000, 1, **g("線"))},
    "default_source": {"kind": "rect", "width": 300, "height": 300, "fill": "#e65163"}, "default_layer": {}}
LT["text"] = {"label": "テキスト", "icon": "🔤", "source": {"text": T("文字", "テキスト", multiline=True, **g("文字")), "font": T("書体", "Noto Sans JP", font=True, **g("文字")), "weight": N("太さ", 700, 100, 900, 100, False, **g("文字")), "italic": B("斜体", **g("文字")), "size": N("サイズ", 96, 1, 2000, 1, **g("文字")),
    "tracking": N("字間", 0, -200, 500, 0.5, **g("文字")), "leading": N("行送り(0 = 自動)", 0, 0, 2000, 1, **g("文字")), "align": S("そろえ", "center", [("left", "左"), ("center", "中央"), ("right", "右")], **g("組み")),
    "valign": S("基準点(縦)", None, [(None, "(箱の中心)"), ("top", "上"), ("middle", "中"), ("bottom", "下")], optional=True, **g("組み")), "writing": S("書字方向", "horizontal", [("horizontal", "横書き"), ("vertical", "縦書き")], **g("組み")),
    "vertical_latin": S("縦書きの英数字", "rotate", [("rotate", "横に寝かせる"), ("upright", "立てる")], optional=True, **g("組み")), "wrap_width": N("折り返す幅(0 = なし)", 0, 0, 8000, 1, False, **g("組み")),
    "fill": FILL("塗り", "#ffffff", "塗り"), "stroke": C("縁の色", None, optional=True, **g("縁")), "stroke_width": N("縁の太さ", 0, 0, 200, 0.5, **g("縁")), "stroke_over": B("縁を塗りの上に", **g("縁")),
    "strokes": {"type": "list", "label": "外側の縁(二重縁取り)", "default": [], "animatable": False, "optional": True, "group": "縁", "item": {"color": C("色", "#000000"), "width": N("太さ", 4, 0, 200, 0.5)}},
    "shadow": {"type": "object", "label": "影", "default": None, "animatable": False, "optional": True, "group": "影", "fields": {"color": C("色", "#000000"), "x": N("X", 4, -500, 500, 1), "y": N("Y", 4, -500, 500, 1), "blur": N("ぼかし", 0, 0, 200, 1), "opacity": P("濃さ")}},
    "plate": {"type": "object", "label": "座布団", "default": None, "animatable": False, "optional": True, "group": "座布団", "fields": {"color": C("色", "#000000"), "opacity": P("不透明度"), "padding": V2("余白", [24, 10]), "radius": N("角丸", 0, 0, 500, 1), "stroke": C("枠の色", None), "stroke_width": N("枠の太さ", 0, 0, 100, 0.5)}},
    "counter": {"type": "object", "label": "カウンター", "default": None, "animatable": False, "optional": True, "group": "カウンター", "fields": {"value": N("値", 0, -1e15, 1e15, 1), "start": N("初期値(value が無いとき)", 0, -1e15, 1e15, 1, False), "rate": N("1 秒あたりの増分", 1, -1e9, 1e9, 0.01, False), "decimals": N("小数の桁", 0, 0, 10, 1, False), "pad": N("ゼロ埋めの桁", 0, 0, 20, 1, False),
        "prefix": T("前に付ける文字"), "suffix": T("後ろに付ける文字"), "separator": B("3 桁区切り"), "format": T("形式(number / timecode / hh:mm:ss / mm:ss / mm:ss.cc / ####.##.## のようなひな形)", "number"), "fixed_width": B("数字を等幅に", True), "scramble": P("数字を回す割合", 0)}},
    "visible_chars": N("見せる文字数(タイプライター)", None, 0, 100000, 0.1, optional=True, **g("アニメ")),
    "arc": {"type": "object", "label": "円周に沿わせる", "default": None, "animatable": False, "optional": True, "group": "円周", "fields": {"radius": N("半径(負 = 下側)", 300, -8000, 8000, 1), "start": A("位置"), "sweep": A("等間隔に配る範囲(省略 = 字幅どおり)", None),
        "deg_per_px": N("px あたりの角度(度。書くと「字幅 ÷ 半径」の代わりに「文字の横位置 × これ」)", None, -10, 10, 0.001, optional=True)}},
    "per_char": {"type": "object", "label": "文字ごとアニメ", "default": None, "animatable": False, "optional": True, "group": "アニメ", "fields": {"unit": S("単位", "char", [("char", "文字"), ("word", "単語"), ("line", "行")]), "hide_outside": B("順番の前後は描かない"), "stagger": N("間隔(コマ)", 2, 0, 600, 0.1, False), "duration": N("時間(コマ)", 12, 0.1, 600, 0.1, False),
        "order": S("登場順", "forward", [("forward", "前から"), ("backward", "後ろから"), ("center", "内側から"), ("edges", "外側から"), ("random", "ランダム")]), "e": T("イージング", "easeOut"), "at": N("開始(レイヤーの頭からのコマ)", 0, 0, 100000, 1, False),
        "ranks": {"type": "numbers", "label": "順番の表(i 文字目が何番目に出るか。書くと登場順より優先)", "default": None, "animatable": False, "optional": True},
        "sequence": {"type": "numbers", "label": "出る順に並べた文字の番号(0 始まり。ranks の逆の書き方)", "default": None, "animatable": False, "optional": True},
        "from": {"type": "object", "label": "始まりの姿", "fields": {"position": V3("位置", [0, 40, 0]), "scale": V2("拡大率", [100, 100]), "rotation": A("回転"), "opacity": P("不透明度", 0)}},
        "out": {"type": "object", "label": "退場(文字ごと)", "default": None, "animatable": False, "optional": True, "fields": {
            "stagger": N("間隔(コマ)", 2, 0, 600, 0.1, False), "duration": N("時間(コマ)", 12, 0.1, 600, 0.1, False),
            "order": S("退場順", "forward", [("forward", "前から"), ("backward", "後ろから"), ("center", "内側から"), ("edges", "外側から"), ("random", "ランダム")]), "e": T("イージング", "easeIn", easing=True),
            "at": N("開始(レイヤーの頭からのコマ。省略 = 最後の文字がレイヤーの終わりで消え終わる)", None, 0, 100000, 1, False, optional=True),
            "to": {"type": "object", "label": "終わりの姿", "fields": {"position": V3("位置", [0, -40, 0]), "scale": V2("拡大率", [100, 100]), "rotation": A("回転"), "opacity": P("不透明度", 0)}}}},
        "random": {"type": "object", "label": "文字ごとの乱れ", "fields": {"position": V3("位置", [0, 0, 0]), "rotation": A("回転"), "scale": P("拡大率", 0, 0, 500), "opacity": P("不透明度", 0), "seed": N("種", 1, 0, 9999, 1, False), "amount": P("量")}}}},
    "runs": {"type": "list", "label": "文の途中の書体・サイズ替え", "default": None, "animatable": False, "optional": True, "group": "文字", "item": {"text": T("文字"), "font": T("書体", None, font=True), "size": N("サイズ", None, 1, 2000, 1, False), "weight": N("太さ", None, 100, 900, 100, False), "fill": C("色", None), "baseline_shift": N("上下のずれ", 0, -1000, 1000, 1, False)}}},
    "default_source": {"text": "テキスト", "font": "Noto Sans JP", "weight": 700, "size": 96, "fill": "#ffffff"}, "default_layer": {}}
LT["comp"] = {"label": "コンポジション", "icon": "🧩", "source": {"comp_id": N("コンポジション", None, anim=False, asset="comp", **g("素材")), "loop": B("繰り返す", **g("素材")),
    "transparent": B("子の背景色を塗らない(下のレイヤーが透ける)", optional=True, **g("素材"))}, "default_source": {"comp_id": None}, "default_layer": {"start": 0, "speed": 1}}
LT["null"] = {"label": "ヌル(親)", "icon": "✛", "source": {}, "default_source": {}, "default_layer": {}}
LT["group"] = {"label": "グループ制御", "icon": "🗂️", "source": {}, "default_source": {}, "default_layer": {"scope": 1}}
LT["camera"] = {"label": "カメラ", "icon": "🎥", "source": {"zoom": N("距離(zoom。AviUtl は 1024)", None, 1, 100000, 1, optional=True, **g("レンズ")), "fov": N("水平画角(zoom が無いとき)", 39.6, 1, 170, 0.1, **g("レンズ")), "ortho": B("平行投影", **g("レンズ")), "target": V3("注視点", None, optional=True, **g("向き")),
    "target_layer": T("注視するレイヤーの id", None, optional=True, layer=True, **g("向き")),
    "targets": {"type": "layers", "label": "注視するレイヤーの列(target_index で順に移る)", "default": None, "animatable": False, "optional": True, "group": "向き"},
    "target_index": N("注視する相手の番号(0 始まり。小数で途中)", 0, 0, 1000, 0.01, optional=True, when={"targets": ["*"]}, **g("向き")), "zbuffer": B("奥行きで並べ替える", True, **g("向き")),
    "dof": {"type": "object", "label": "被写界深度", "default": None, "animatable": False, "optional": True, "group": "被写界深度", "fields": {"focus_distance": N("ピントの距離(0 = zoom)", 0, 0, 100000, 1), "aperture": N("ぼけの強さ", 20, 0, 500, 1), "max_blur": N("ぼけの上限", 60, 0, 300, 1, False)}}},
    "default_source": {"zoom": 1024}, "default_layer": {}}
LT["model"] = {"label": "3D モデル", "icon": "🧊", "source": {"asset_id": N("素材(GLB)", None, anim=False, asset="model", **g("素材")), "height": N("高さ", 540, 1, 8000, 1, **g("素材"))}, "default_source": {"asset_id": None}, "default_layer": {}}
_VJ = lambda label: {"type": "json", "label": label, "default": None, "animatable": False, "optional": True}
# ---- model の VRM(人型モデル)。source.vrm を書いたときだけ vrm.js(+ three-vrm)で読む。ポーズの書き方はマネキンと同じ ----
_VP = [("stand", "立つ"), ("a_pose", "A ポーズ"), ("t_pose", "T ポーズ"), ("idle", "立ちの揺れ"), ("walk", "歩く"), ("run", "走る"), ("wave", "手を振る"), ("sit", "座る"), ("hand_on_hip", "手を腰に"), ("peace", "ピース"), ("lean_forward", "前かがみ"), ("cheer", "両手を上げる")]
LT["model"]["source"]["light"] = {"type": "object", "label": "光", "default": None, "animatable": False, "optional": True, "group": "光", "fields": {
    "intensity": N("主光(GLB の既定 2.5 / VRM の既定 1 = テクスチャの色そのまま)", None, 0, 20, 0.01, optional=True), "ambient": N("環境光(GLB の既定 1.6 / VRM の既定 0)", None, 0, 20, 0.01, optional=True),
    "color": C("色", "#ffffff"), "direction": V3("光の来る方向(文書の座標。既定は左上手前)", None, optional=True)}}
LT["model"]["source"]["vrm"] = {"type": "object", "label": "VRM(人型モデル。書くと VRM として読む)", "default": None, "animatable": False, "optional": True, "group": "VRM", "fields": {
    "preset": S("ポーズ(マネキンと同じ 12 種)", "stand", _VP), "phase": N("位相(0〜1 で 1 周。歩き・手振りなど)", 0, -1000, 1000, 0.001),
    "preset_b": S("混ぜる相手のポーズ", None, _VP, optional=True), "phase_b": N("混ぜる相手の位相", None, -1000, 1000, 0.001, optional=True), "preset_mix": N("混ぜる割合(0 = ポーズ、1 = 相手)", 0, 0, 1, 0.001),
    "pose": _VJ("関節の角度(度)の上書き {関節: [a, b, c] | 数}。マネキンと同じ関節名(root spine chest neck head shoulder_l/r elbow_l/r wrist_l/r hip_l/r knee_l/r ankle_l/r)と offset・hand_l/r(mitt fist open peace point)。どの数もキーフレームにできる。pony_1〜3 は無い(髪は揺れ物が動かす)"),
    "bones": _VJ("人型ボーンの名前でじかに足す回転 {leftShoulder: [x, y, z] …}(度・XYZ。正面 = +z・本人の左 = +x)。指 1 本ずつ・つま先・肩など"),
    "ground": B("いちばん低い足を地面に付ける(省略 = 歩き・走りだけ)", False, optional=True),
    "arm_open": N("下ろした腕を少し開く(度。服に腕が埋まるのを避ける。0 = マネキンと同じ角度)", 10, -30, 60, 0.1),
    "grip_l": N("左手の握り(0 = 開く 〜 1 = 握る。書くと hand_l より優先)", None, 0, 1, 0.01, optional=True), "grip_r": N("右手の握り", None, 0, 1, 0.01, optional=True),
    "expressions": _VJ("表情 {名前: 重み 0〜1}。VRM 0.x の名前(A I U E O Blink Joy Angry Sorrow Fun Blink_L …)も 1.0 の名前(aa happy …)も、モデル独自の名前(JawOpen など。頭の BlendShape. は省ける)も書ける。重みはキーフレームにできる"),
    "auto_blink": _VJ("自動まばたき: true か {interval: 秒(既定 3.4), duration: 秒(既定 0.24), seed}。puppet と同じ式(コマだけで決まる)"),
    "spring": _VJ("揺れ物(髪・服): false で止める / {warmup: 秒(既定 1。何秒前の静止から回し直すか), stiffness: 倍率, drag: 倍率, gravity: 足す量, wind: [x, y, z](重力に足す一定の力。文書の座標・x 正 = 右・y 正 = 下・z 正 = 奥)か [{force, bones}, …], wind_bones: 骨の名前の一部(その骨だけに風), turn_inertia: 0〜1(レイヤーの回転が髪を振る強さ。既定 1)}"),
    "outline": _VJ("輪郭線: false で消す / 数 = 太さの倍率 / {width: 倍率, color, all: true(モデルが輪郭線なしにしている素材にも付ける)}"),
    "shade": _VJ("影の段(省略 = モデルの設定): {color: 影の色(テクスチャに掛ける), shift: 境目の位置 −1〜1, toony: 境目の硬さ 0〜1}"),
    "origin": S("原点", "feet", [("feet", "足もと(マネキンと同じ)"), ("center", "箱の中心(GLB と同じ)")])}}
LT["model"]["source"]["shadow"] = {"type": "object", "label": "床に落ちる影(VRM のとき。足もとの高さの見えない床に落とす)", "default": None, "animatable": False, "optional": True, "group": "VRM", "when": {"vrm": ["*"]}, "fields": {
    "opacity": N("濃さ", 0.35, 0, 1, 0.01), "color": C("色", "#000000"), "blur": N("ぼかし", 3, 0, 20, 0.1, False), "area": N("影を計算する範囲(px。省略 = 高さの 3 倍)", None, 10, 20000, 1, False, optional=True), "floor_size": N("床の広さ(m)", 12, 0.1, 200, 0.1, False)}}
# ---- puppet(パーツ分解した立ち絵を格子メッシュの変形で動かす)。エンジンは puppet.js ----
LT["puppet"] = {"label": "パペット(立ち絵のリグ)", "icon": "🎭", "source": {
    "puppet_id": T("パペットの id(/api/puppet/ の一覧にあるもの)", None, puppet=True, **g("素材")),
    "crop": {"type": "numbers", "label": "映す範囲 [左, 上, 右, 下](パペットのキャンバスの px。省略 = 全体)", "default": None, "animatable": False, "optional": True, "group": "素材"},
    "hide": {"type": "json", "label": "隠すパーツの名前の列(例 [\"handwear\"])", "default": None, "animatable": False, "optional": True, "group": "素材"},
    "blink": N("まばたき(0 = 開 〜 1 = 閉)", 0, 0, 1, 0.01, **g("目")), "auto_blink": B("自動まばたき", **g("目")),
    "blink_interval": N("自動まばたきの間隔(秒)", 3.4, 0.4, 20, 0.1, optional=True, when={"auto_blink": [True]}, **g("目")),
    "blink_seed": N("自動まばたきの種", 1, 0, 9999, 1, False, optional=True, when={"auto_blink": [True]}, **g("目")),
    "look": V2("視線(-1〜1。瞳だけ動く)", [0, 0], **g("目")), "brow": N("眉(-1 = 下げる 〜 1 = 上げる)", 0, -1, 1, 0.01, **g("目")),
    "mouth": N("口の開き(0〜1)", 0, 0, 1, 0.01, **g("口")),
    "vowel": S("母音(描き差分のあるパペットだけ)", "a", [("a", "あ"), ("i", "い"), ("u", "う"), ("e", "え"), ("o", "お")], optional=True, **g("口")),
    "head_turn": N("首ふり(-1 = 左 〜 1 = 右。円筒ワープ)", 0, -1, 1, 0.01, **g("頭")), "head_tilt": A("首のかしげ(度)", 0, **g("頭")),
    "head_nod": N("うなずき(-1 = 上 〜 1 = 下)", 0, -1, 1, 0.01, **g("頭")), "head_shift": V2("頭のずらし(px)", [0, 0], **g("頭")),
    "body_lean": A("体の傾き(度。足元が軸)", 0, **g("体")),
    "breath": N("呼吸の強さ(0 = なし)", 1, 0, 5, 0.05, **g("体")), "breath_period": N("呼吸の周期(秒)", 4, 0.3, 20, 0.1, optional=True, **g("体")),
    "sway": N("髪・布のゆれの強さ(0 = なし)", 1, 0, 5, 0.05, **g("ゆれ")), "wind": N("風(-1 = 左へ 〜 1 = 右へなびく)", 0, -2, 2, 0.01, **g("ゆれ")),
    "sway_speed": N("ゆれの速さ(倍。キーを打たず定数で)", 1, 0, 5, 0.05, False, optional=True, **g("ゆれ")),
    "sway_lag": N("毛先の遅れ(秒)", 0.16, 0, 1, 0.01, False, optional=True, **g("ゆれ")), "sway_seed": N("ゆれの種", 0, 0, 9999, 1, False, optional=True, **g("ゆれ")),
    # 腕・脚のボーン(パペットに bones.json / bones.png があるときだけ効く。tools/pose-kit/make_bones.py で作る)
    "pose_preset": S("姿勢のプリセット(マネキンと同じ名前。ボーンつきのパペットだけ)", "stand", [(x, x) for x in ["stand", "a_pose", "t_pose", "idle", "walk", "run", "wave", "sit", "hand_on_hip", "peace", "lean_forward", "cheer"]], optional=True, animatable=True, **g("ボーン")),
    "pose_phase": N("プリセットの位相(0〜1 で 1 周。walk・wave のくり返し)", 0, -1000, 1000, 0.01, optional=True, **g("ボーン")),
    "pose_amount": N("プリセットの効き(0 = 立ち姿 〜 1)", 1, 0, 1, 0.01, optional=True, **g("ボーン")),
    "pose_ground": B("足先を地面の高さに保つ(walk・run は書かなくても有効)", optional=True, **g("ボーン")),
    "pose": {"type": "object", "label": "関節の角度(度。腕・脚は正 = 外へ開く、waist・neck は正 = 時計回り。[角度, 長さの倍率] も可)", "default": None, "animatable": False, "optional": True, "group": "ボーン", "fields": {
        **{j: A(lab, 0) for j, lab in [("waist", "腰(上半身)"), ("neck", "首"), ("shoulder_l", "肩 左(画面の右)"), ("shoulder_r", "肩 右"), ("elbow_l", "ひじ 左"), ("elbow_r", "ひじ 右"), ("wrist_l", "手首 左"), ("wrist_r", "手首 右"),
                                       ("hip_l", "股 左"), ("hip_r", "股 右"), ("knee_l", "ひざ 左"), ("knee_r", "ひざ 右"), ("ankle_l", "足首 左"), ("ankle_r", "足首 右")]}}}},
    "default_source": {"puppet_id": None}, "default_layer": {}}
# ---- mesh(手続きの 3D: 箱・球・回転体・押し出し・立体文字・管・破片、その複製)。エンジンは mesh3d.js ----
def WG(d, *kinds): d["when"] = {"geometry": list(kinds)}; return d
JS = lambda label, default=None, **kw: {"type": "json", "label": label, "default": default, "animatable": False, "optional": True, **kw}
GEOS = [("box", "箱"), ("plane", "板"), ("sphere", "球"), ("cylinder", "円柱"), ("cone", "円すい"), ("torus", "ドーナツ"), ("ring", "輪(平ら)"), ("lathe", "回転体(profile)"), ("extrude", "押し出し(shape / points)"), ("text", "立体文字"),
        ("tube", "管(path)"), ("shards", "破片(割れる板)"), ("icosahedron", "20 面体"), ("octahedron", "8 面体"), ("dodecahedron", "12 面体"), ("tetrahedron", "4 面体"), ("group", "まとめ(children)"), ("mannequin", "マネキン(関節つきの人形)")]
POLY = ("icosahedron", "octahedron", "dodecahedron", "tetrahedron")
MESH_SHAPES = [(x, x) for x in ["star", "heart", "petal", "flower", "polygon", "hexagon", "pentagon", "triangle", "rect", "rounded_rect", "ellipse", "ring", "burst", "arrow", "cross", "chevron", "bubble", "pie"]]
AXES = [("y", "y(縦の軸)"), ("x", "x(横の軸)"), ("z", "z(奥行きの軸)")]
MESH_TEX = {"type": "object", "label": "貼る絵", "default": None, "animatable": False, "optional": True, "fields": {
    "asset_id": N("画像の素材", None, anim=False, asset="image"), "comp_id": N("コンポジション", None, anim=False, asset="comp"), "url": T("URL(素材の代わり)", None, optional=True),
    "frame": N("子のコマ(固定。省略 = レイヤーの時刻)", None, 0, 10000000, 1, optional=True), "start": N("子の開始コマ", 0, -10000000, 10000000, 1, optional=True), "speed": N("子の再生速度", 1, -16, 16, 0.01, optional=True),
    "loop": B("子を繰り返す", optional=True), "transparent": B("子の背景色を塗らない", optional=True)}}
MESH_MAT = {
    "type": S("種類", "standard", [("standard", "標準(光・映り込み)"), ("basic", "光なし(色・絵そのまま)"), ("emissive", "発光(色 × 強さ)"), ("glass", "ガラス"), ("toon", "トゥーン(段々の陰)"), ("shadow", "影だけ受ける(透明な床)"), ("depth", "深度(near = 白 → far = 黒。制御用の映像)")]),
    "color": C("色", "#ffffff"), "opacity": N("不透明度(0〜1。省略 = 1、ガラス 0.25、影 0.4)", 1, 0, 1, 0.01, optional=True),
    "metalness": N("金属らしさ", 0, 0, 1, 0.01), "roughness": N("粗さ(省略 = 0.5、ガラス 0.05)", 0.5, 0, 1, 0.01, optional=True),
    "emissive": C("自分で光る色", "#000000"), "emissive_intensity": N("光る強さ", 1, 0, 20, 0.05), "env_intensity": N("映り込みの強さ", 1, 0, 10, 0.05), "clearcoat": N("クリア塗装", 0, 0, 1, 0.01),
    "side": S("描く面", "", [("", "自動(板・開いた形は両面)"), ("front", "表"), ("back", "裏"), ("double", "両面")], optional=True), "flat": B("面ごとに平らな陰(カット面)"), "wireframe": B("ワイヤーフレーム"),
    "transparent": B("半透明として描く(透過 PNG を貼るとき)", optional=True), "alpha_test": N("この値より薄い所は描かない(切り抜き)", 0, 0, 1, 0.01), "toon_steps": N("陰の段数(トゥーン)", 3, 2, 16, 1, False),
    "texture": MESH_TEX, "texture_repeat": V2("絵の繰り返し", [1, 1]), "texture_offset": V2("絵のずれ(0〜1)", [0, 0]),
    "near": N("深度: 白になる距離(カメラから。px)", 0, 0, 1000000, 1, optional=True), "far": N("深度: 黒になる距離(px)", 2000, 0, 1000000, 1, optional=True)}
MESH_PATH = {"type": "object", "label": "道(管・道に沿った押し出し・複製の along)", "default": None, "animatable": False, "optional": True, "fields": {
    "type": S("種類", "helix", [("helix", "らせん"), ("circle", "円"), ("line", "直線"), ("points", "点の列")]), "radius": N("半径", 300, 0, 20000, 1), "radius_end": N("終わりの半径(らせん)", None, 0, 20000, 1, optional=True),
    "turns": N("巻き数(らせん)", 3, -100, 100, 0.01), "height": N("高さ(らせん。正 = 上へ進む)", 400, -20000, 20000, 1), "axis": S("軸", "y", AXES), "start": A("開始角"), "arc": A("範囲(円)", 360),
    "from": V3("始点(直線)", [-200, 0, 0]), "to": V3("終点(直線)", [200, 0, 0]), "points": JS("点 [[x,y,z],…](点の列)"), "closed": B("閉じる(点の列)"), "curve": S("つなぎ方(点の列)", "catmullrom", [("catmullrom", "なめらか"), ("linear", "折れ線")]),
    "tension": N("曲がりの強さ(なめらか)", 0.5, 0, 1, 0.01, False)}}
MESH_PATH_OBJ = {**MESH_PATH, "fields": {**MESH_PATH["fields"],
    "up": {**V3("帯の向きを固定(押し出しの道。断面の縦がこの向き。らせんなら軸の向き = ねじれない帯)", [0, -1, 0]), "default": None, "optional": True, "animatable": False}}}   # オブジェクトの道だけ(複製の along の道には効かない)
MESH_INST = {"type": "object", "label": "複製(3D の粒・並び)", "default": None, "animatable": False, "optional": True, "fields": {
    "count": N("個数", 100, 1, 20000, 1, False), "seed": N("種", 1, 0, 99999, 1, False),
    "layout": S("最初の並び", "box", [("box", "箱の中にばらまく"), ("sphere", "球の中にばらまく"), ("grid", "格子"), ("ring", "円周"), ("along", "道(path)に沿って"), ("point", "1 点")]),
    "area": V3("範囲(箱)", [600, 600, 600]), "grid": V3("個数(格子 x・y・z)", None, optional=True, animatable=False), "spacing": V3("間隔(格子)", [100, 100, 100]), "radius": N("半径(球・円周)", 300, 0, 20000, 1), "surface": B("球の表面だけ"),
    "axis": S("軸(円周)", "y", AXES), "start": A("開始角(円周)"), "arc": A("範囲(円周)", 360), "offset": N("並びをずらす(円周・道。1 = 1 周)", 0, -100, 100, 0.001), "align": B("並びの向きに合わせて回す(円周・道)", True), "path": MESH_PATH,
    "scale": V2("大きさの幅(最小・最大の倍率)", [1, 1]), "rotation": V3("回転", [0, 0, 0]), "rotation_random": V3("回転のばらつき(±度)", [0, 0, 0]),
    "velocity": V3("速さ(px/秒)", [0, 0, 0]), "velocity_random": V3("速さのばらつき(±)", [0, 0, 0]), "radial": V2("中心から外への速さ(最小・最大)", [0, 0]), "gravity": V3("重力(px/秒²)", [0, 0, 0]), "drag": N("空気の抵抗(1/秒)", 0, 0, 20, 0.05),
    "spin": V3("回る速さ(度/秒)", [0, 0, 0]), "spin_random": V3("回る速さのばらつき(±)", [0, 0, 0]),
    "sway": {"type": "object", "label": "ゆらゆら", "default": None, "animatable": False, "optional": True, "fields": {"amp": V3("幅(px)", [30, 0, 0]), "freq": N("1 秒あたりの回数", 0.5, 0, 30, 0.01)}},
    "lifetime": N("寿命(秒。0 = ずっと)", 0, 0, 600, 0.05), "lifetime_random": N("寿命のばらつき", 0, 0, 0.95, 0.01), "loop": B("寿命が尽きたら生まれ直す"), "prewarm": B("最初から途中の姿で始める(loop)", True),
    "emit_duration": N("生まれる時刻をばらす幅(秒。省略 = loop なら寿命、ほかは 0)", None, 0, 600, 0.05, optional=True), "colors": {"type": "colors", "label": "色(1 個ごとに選ぶ。マテリアルの色に掛かる)", "default": None, "animatable": False, "optional": True},
    "fade_in": N("現れる時間(秒)", 0, 0, 60, 0.05), "fade_out": N("消える時間(秒。寿命の終わり)", 0, 0, 60, 0.05), "fade_mode": S("現れ方・消え方", "opacity", [("opacity", "不透明度"), ("scale", "大きさ"), ("both", "両方")]),
    "time_offset": N("時刻をずらす(秒)", 0, -600, 600, 0.05)}}
MESH_OBJ = {
    "geometry": S("形", "box", GEOS), "position": V3("位置(レイヤーの原点から)", [0, 0, 0]), "rotation": V3("回転(X・Y・Z)", [0, 0, 0]), "scale": V3("拡大(倍率。1 = 等倍)", [1, 1, 1]), "visible": B("表示", True),
    "size": WG(V3("大きさ(箱 = 幅・高さ・奥行き / 板・押し出し・破片 = 幅・高さ)", [200, 200, 200]), "box", "plane", "extrude", "shards"),
    "radius": WG(N("半径", 100, 0, 20000, 1), "sphere", "cylinder", "cone", "torus", *POLY), "radius_top": WG(N("上の半径", None, 0, 20000, 1, optional=True), "cylinder"), "radius_bottom": WG(N("下の半径", None, 0, 20000, 1, optional=True), "cylinder"),
    "height": WG(N("高さ", 200, 0, 20000, 1), "cylinder", "cone"), "open_ended": WG(B("ふた無し"), "cylinder", "cone"), "tube": WG(N("管の太さ(半径)", 20, 0.1, 5000, 0.1), "torus", "tube"),
    "inner": WG(N("内側の半径", 60, 0, 20000, 1), "ring"), "outer": WG(N("外側の半径", 120, 0, 20000, 1), "ring"), "arc": WG(A("範囲(度)", 360), "torus", "ring", "lathe"), "start": WG(A("開始角(上から時計回り)"), "torus", "ring"),
    "detail": WG(N("細かさ(0 = 角ばった宝石)", 0, 0, 5, 1, False), *POLY), "segments": N("分割数(省略 = 形ごとの既定)", None, 1, 1024, 1, False, optional=True), "radial_segments": WG(N("断面の分割数", None, 3, 256, 1, False, optional=True), "torus", "tube"),
    "profile": WG(JS("断面 [[半径, y],…](回転体。y は下が正)"), "lathe"), "smooth": WG(N("断面をなめらかに(点の間を何分割するか。0 = 折れ線)", 0, 0, 32, 1, False), "lathe"),
    "shape": WG(S("形(押し出し)", "star", MESH_SHAPES), "extrude"), "shape_sides": WG(N("角の数(多角形・星)", None, 3, 64, 1, False, optional=True), "extrude"), "shape_inner": WG(N("内側の割合(星・輪)", None, 0, 1, 0.01, False, optional=True), "extrude"),
    "shape_radius": WG(N("角丸(四角・多角形)", None, 0, 2000, 1, False, optional=True), "extrude"), "points": WG(JS("頂点 [[x,y],…](shape の代わり。y は下が正)"), "extrude"), "holes": WG(JS("穴 [[[x,y],…],…]"), "extrude"),
    "depth": WG(N("厚み", 40, 0, 5000, 1), "extrude", "text", "shards"),
    "bevel": WG({"type": "object", "label": "面取り", "default": None, "animatable": False, "optional": True, "fields": {"size": N("幅(外へ太る)", 4, 0, 500, 0.5, False), "thickness": N("奥行き(省略 = 幅と同じ)", None, 0, 500, 0.5, False, optional=True), "segments": N("段数", 3, 1, 16, 1, False), "offset": N("輪郭をずらす(負 = 太らせない)", 0, -500, 500, 0.5, False)}}, "extrude", "text"),
    "smooth_angle": WG(N("この角度までの折れ目はなめらかに", 40, 0, 180, 1, False), "extrude", "text"),
    "text": WG(T("文字", "文字"), "text"), "font": WG(T("書体", "Noto Sans JP", font=True), "text"), "weight": WG(N("太さ", 700, 100, 900, 100, False), "text"), "italic": WG(B("斜体"), "text"), "font_size": WG(N("文字の大きさ", 200, 1, 4000, 1), "text"),
    "tracking": WG(N("字間(px)", 0, -500, 2000, 1), "text"), "leading": WG(N("行送り(文字の大きさに対する倍率)", 1.2, 0.1, 10, 0.01), "text"), "align": WG(S("行揃え", "center", [("center", "中央"), ("left", "左"), ("right", "右")]), "text"),
    "path": MESH_PATH_OBJ,
    "count": WG(N("破片の数(およそ)", 120, 1, 6000, 1, False), "shards"), "seed": WG(N("種", 1, 0, 99999, 1, False), "shards"), "cut": WG(S("割り方", "voronoi", [("voronoi", "不ぞろいな多角形"), ("triangles", "三角"), ("grid", "四角の升")]), "shards"), "jitter": WG(N("不ぞろいさ", 1, 0, 1, 0.01, False), "shards"),
    "progress": WG(N("割れ具合(0 = 元の板、1 = 飛び散った)", 0, 0, 1, 0.001), "shards"), "stagger": WG(S("割れていく順", "none", [("none", "一斉"), ("left_to_right", "左から"), ("right_to_left", "右から"), ("top_to_bottom", "上から"), ("bottom_to_top", "下から"), ("center_out", "中心から"), ("edges_in", "外側から"), ("random", "ばらばら")]), "shards"),
    "stagger_amount": WG(N("順番の時間差(0 = 一斉、大きいほど順々)", 0.5, 0, 0.95, 0.01), "shards"), "direction": WG(V3("全体が流れる先(px)", [0, 0, 0]), "shards"), "spread": WG(N("飛び散る距離(px)", 600, -20000, 20000, 1), "shards"), "spread_z": WG(N("奥行きの散り(px。省略 = 距離の半分)", None, 0, 20000, 1, optional=True), "shards"),
    "origin": WG(V2("飛び散る中心", [0, 0]), "shards"), "spin": WG(N("回る角度(度)", 240, 0, 7200, 1), "shards"), "gravity": WG(V3("落ちる量(px。割れ具合の 2 乗に比例)", [0, 0, 0]), "shards"), "scale_end": WG(N("終わりの大きさ(倍率)", 1, 0, 10, 0.01), "shards"),
    "fade": WG(N("終わりに消える割合(0 = 消えない)", 0, 0, 1, 0.01), "shards"),
    "material": {"type": "object", "label": "マテリアル", "fields": MESH_MAT},
    "faces": {"type": "list", "label": "面ごとのマテリアル(箱 = 右・左・上・下・手前・奥 / 押し出し・文字 = 表裏・側面 / 円柱 = 側面・上・下)", "default": None, "animatable": False, "optional": True, "item": MESH_MAT},
    # マネキン(関節つきの人形。mesh3d.js の buildMannequin)。原点 = 両足の間の地面、rotation 0 でこちら向き
    "style": WG(S("作り", "mannequin", [("mannequin", "丸みのある筒と球"), ("stick", "細い棒(棒人形)"), ("openpose", "OpenPose の色分けした骨(制御用の映像)")]), "mannequin"),
    "body": WG({"type": "object", "label": "体格", "fields": {"height": N("身長(px)", 600, 1, 20000, 1), "heads": N("頭身", 6.5, 2, 12, 0.1), "thickness": N("太さ(倍率)", 1, 0.05, 10, 0.01), "shoulder": N("肩幅(倍率)", 1, 0.2, 4, 0.01),
        "hip": N("腰幅(倍率)", 1, 0.2, 4, 0.01), "arm_length": N("腕の長さ(倍率)", 1, 0.2, 3, 0.01), "leg_length": N("脚の長さ(倍率)", 1, 0.3, 1.4, 0.01)}}, "mannequin"),
    "colors": WG({"type": "object", "label": "色", "fields": {"skin": C("肌", "#f6d9c8"), "top": C("服の上", "#d8d8de"), "bottom": C("服の下", "#5a6278"), "hair": C("髪", "#b5334f"), "shoes": C("靴", "#3a3036"), "ribbon": C("リボン", "#1c1a1e"), "eyes": C("目", "#7a1f2c"),
        "skirt": C("スカート(省略 = 服の下)", None, optional=True), "sleeves": C("袖(省略 = 服の上)", None, optional=True), "pants": C("ズボン・腰(省略 = 服の下)", None, optional=True), "socks": C("靴下(省略 = 靴)", None, optional=True), "guide": C("顔の当たり線(省略 = 肌より少し濃い色)", None, optional=True)}}, "mannequin"),
    "outfit": WG({"type": "object", "label": "服", "fields": {"sleeves": N("袖の長さ(0 = なし、1 = 手首まで)", 1, 0, 1, 0.01), "pants": N("ズボンの長さ(0 = なし、1 = 足首まで)", 0.2, 0, 1, 0.01), "skirt": N("スカートの長さ(0 = なし。1 = ももの長さ)", 0, 0, 2, 0.01),
        "skirt_flare": N("スカートの広がり", 0.6, 0, 4, 0.01), "socks": N("靴下の長さ(1 = ひざまで、2 = ももの上まで)", 0, 0, 2, 0.01), "boots": N("ブーツの長さ(1 = ひざまで)", 0, 0, 1, 0.01)}}, "mannequin"),
    "hair": WG({"type": "object", "label": "髪", "fields": {"style": S("髪型", "none", [("none", "なし"), ("short", "短い(頭をおおうだけ)"), ("ponytail", "ポニーテール(3 節で揺らせる)")]), "length": N("ポニーテールの長さ(身長に対する割合)", 0.42, 0.01, 2, 0.01),
        "thickness": N("ポニーテールの太さ(倍率)", 1, 0.1, 5, 0.01), "bangs": B("前髪・横の房", True), "ribbon": B("リボン(ポニーテールの根元)", True)}}, "mannequin"),
    "face": WG(B("目を描く(切る = のっぺらぼう)", True), "mannequin"), "face_guide": WG(B("顔の当たり線(ごく薄い十字: 顔の中心線と目の高さ)"), "mannequin"),
    "outline": WG({"type": "object", "label": "輪郭線(裏返しの殻)", "default": None, "animatable": False, "optional": True, "fields": {"width": N("太さ(px)", 3, 0, 100, 0.1), "color": C("色", "#2a1a20")}}, "mannequin"),
    "face_points": WG(B("OpenPose の骨: 鼻・目の点を描く(後ろ姿では切る)", True, optional=True), "mannequin"), "line_width": WG(N("OpenPose の骨: 線の太さ(半径 px。省略 = 身長の 1.1%)", None, 0, 1000, 0.1, optional=True), "mannequin"),
    "self_light": WG(N("自分で光る割合(暗い場面でも色が見える)", 0, 0, 4, 0.01), "mannequin"),
    "preset": WG(S("ポーズ(プリセット)", "stand", [("stand", "立つ"), ("a_pose", "A の字"), ("t_pose", "T の字"), ("idle", "立って小さく揺れる(phase)"), ("walk", "歩く(phase)"), ("run", "走る(phase)"), ("wave", "手を振る(phase)"), ("sit", "座る"),
        ("hand_on_hip", "手を腰に"), ("peace", "ピース"), ("lean_forward", "前かがみ"), ("cheer", "両手を上げる")]), "mannequin"),
    "phase": WG(N("位相(0〜1 で 1 周。歩き・手振りなど)", 0, -1000, 1000, 0.001), "mannequin"),
    "preset_b": WG(S("混ぜる相手のポーズ", "", [("", "(なし)"), ("stand", "立つ"), ("a_pose", "A の字"), ("t_pose", "T の字"), ("idle", "立って小さく揺れる"), ("walk", "歩く"), ("run", "走る"), ("wave", "手を振る"), ("sit", "座る"),
        ("hand_on_hip", "手を腰に"), ("peace", "ピース"), ("lean_forward", "前かがみ"), ("cheer", "両手を上げる")]), "mannequin"),
    "phase_b": WG(N("混ぜる相手の位相(省略 = 位相と同じ)", None, -1000, 1000, 0.001, optional=True), "mannequin"),
    "preset_mix": WG(N("混ぜる割合(0 = ポーズ、1 = 相手)", 0, 0, 1, 0.001), "mannequin"),
    "pose": WG(JS("関節の角度(度)の上書き {関節: [a, b, c] | 数}。関節 = root spine chest neck head shoulder_l/r elbow_l/r wrist_l/r hip_l/r knee_l/r ankle_l/r pony_1〜3、ほかに offset(身長に対する割合)・hand_l/r(mitt fist open peace point)。どの数もキーフレームにできる"), "mannequin"),
    "ground": WG(B("いちばん低い足を地面に付ける(省略 = 歩き・走りだけ)", False, optional=True), "mannequin"),
    "instances": MESH_INST, "cast_shadow": B("影を落とす", True), "receive_shadow": B("影を受ける", True), "render_order": N("描く順(半透明の重なり。大きいほどあと)", 0, -100, 100, 1, False)}
LT["mesh"] = {"label": "3D オブジェクト", "icon": "💎", "source": {
    "unlit": B("光を使わない(色・絵そのまま)", **g("光")), "light.ambient": N("環境光", 0.6, 0, 10, 0.05, **g("光")), "light.intensity": N("主光の強さ", 2, 0, 20, 0.05, **g("光")), "light.color": C("主光の色", "#ffffff", **g("光")),
    "light.direction": V3("主光の来る方向(x 負 = 左、y 負 = 上、z 負 = 手前)", [-0.5, -1, -1], **g("光")), "light.shadows": B("影を落とす", **g("光")), "light.shadow_area": N("影を計算する範囲(px。省略 = 画面の長辺 × 1.2)", None, 10, 40000, 1, optional=True, **g("光")),
    "light.shadow_opacity": N("影の濃さ", 1, 0, 1, 0.01, **g("光")),
    "light.points": {"type": "list", "label": "点の光", "default": None, "animatable": False, "optional": True, "group": "光", "item": {"position": V3("位置(レイヤーの原点から)", [0, -300, -300]), "color": C("色", "#ffffff"), "intensity": N("強さ", 1, 0, 50, 0.05), "distance": N("届く距離(0 = どこまでも)", 0, 0, 40000, 1)}},
    "env": S("映り込みの環境", "studio", [("studio", "スタジオ(明るい面つき)"), ("soft", "やわらかい白"), ("sunset", "夕焼け"), ("night", "夜"), ("none", "なし")], **g("映り込み")), "env_intensity": N("映り込みの強さ", 1, 0, 10, 0.05, **g("映り込み")), "env_rotation": A("環境を回す", **g("映り込み")),
    "objects": {"type": "list", "label": "オブジェクト", "default": None, "animatable": False, "group": "オブジェクト", "item": MESH_OBJ}},
    "default_source": {"light": {"shadows": False}, "objects": [{"geometry": "box", "size": [300, 300, 300], "rotation": [20, 30, 0], "material": {"color": "#4f9dff", "roughness": 0.4}}]}, "default_layer": {}}
PRE = [("", "(なし)"), ("petals", "花びら"), ("confetti", "紙吹雪"), ("snow", "雪"), ("sparks", "火花"), ("dust", "ちり")]
LT["particles"] = {"label": "粒子", "icon": "✨", "source": {"seed": N("種", 1, 0, 99999, 1, False, **g("粒子")), **{"emitter." + k: v for k, v in {
    "preset": S("出来合い", "", PRE, optional=True, **g("粒子")), "sprite": S("粒の絵", "soft", [(x, x) for x in ["soft", "circle", "square", "rect", "star", "spark", "petal", "heart", "flower"]], **g("粒子")), "blend": S("重ね方", "add", [("add", "加算"), ("normal", "通常")], **g("粒子")),
    "position": V3("出る場所", [0, 0, 0], **g("出かた")), "emit": S("出る形", "box", [("box", "箱"), ("circle", "円"), ("line", "線"), ("point", "点")], **g("出かた")), "area": V3("出る範囲", [0, 0, 0], **g("出かた")), "rate": N("1 秒あたりの数", 30, 0, 2000, 1, **g("出かた")), "burst": N("最初に一斉に出す数", 0, 0, 6000, 1, False, **g("出かた")),
    "life": N("寿命(秒)", 1.5, 0.05, 60, 0.05, **g("出かた")), "life_random": N("寿命のばらつき", 0, 0, 1, 0.01, **g("出かた")), "speed": N("速さ", 200, 0, 5000, 1, **g("動き")), "speed_random": N("速さのばらつき", 0.3, 0, 1, 0.01, **g("動き")), "direction": A("向き", **g("動き")), "spread": A("広がり", 360, **g("動き")),
    "gravity": V3("重力", [0, 0, 0], **g("動き")), "wind": V3("風", [0, 0, 0], **g("動き")), "drag": N("抵抗", 0, 0, 20, 0.05, **g("動き")), "z_speed": N("奥行きの速さ", 0, 0, 5000, 1, **g("動き")), "spin": N("回転(度/秒)", 0, -3600, 3600, 1, **g("動き")), "flutter": N("ひらひら(度/秒)", 0, 0, 3600, 1, **g("動き")),
    "size": V2("大きさ(始・終)", [16, 0], **g("見た目")), "size_random": N("大きさのばらつき", 0.3, 0, 1, 0.01, **g("見た目")), "opacity": V2("不透明度(始・終)", [100, 0], **g("見た目")), "color": C("色", "#ffffff", **g("見た目"))}.items()}},
    "default_source": {"seed": 1, "emitter": {"preset": "petals", "position": [0, -600, 0], "area": [1920, 40, 0]}}, "default_layer": {}}
LT["adjustment"] = {"label": "調整レイヤー", "icon": "🎚️", "source": {}, "default_source": {}, "default_layer": {"effects": [{"type": "color", "params": {"contrast": 10}}]}}

TR_TYPES = [("fade", "フェード"), ("slide", "スライド"), ("wipe", "ワイプ"), ("blinds", "ブラインド"), ("iris", "アイリス"), ("radial", "扇形"), ("zoom", "ズーム"), ("flip", "フリップ"), ("blur", "ぼかし"), ("clip", "クリッピング")]
def tr(prefix, lab):
    gg = g(lab)
    return {prefix + ".type": S("種類", "fade", TR_TYPES, **gg), prefix + ".duration": N("長さ(コマ)", 15, 1, 600, 1, False, **gg), prefix + ".e": T("イージング", "easeOut" if prefix.endswith("in") else "easeIn", easing=True, **gg),
            prefix + ".direction": S("向き(スライド)", "left", [("left", "左から"), ("right", "右から"), ("up", "上から"), ("down", "下から")], optional=True, **gg), prefix + ".distance": N("距離(スライド)", 300, 0, 8000, 1, False, optional=True, **gg),
            prefix + ".angle": A("角度(ワイプ・ブラインド)", 90, optional=True, **gg), prefix + ".pitch": N("縞の幅(ブラインド)", 100, 1, 2000, 1, False, optional=True, **gg), prefix + ".shape": S("形(アイリス)", "circle", [("circle", "円"), ("rect", "四角"), ("diamond", "ひし形"), ("star", "星")], optional=True, **gg),
            prefix + ".from": P("始まりの拡大率(ズーム)", 0, 0, 1000, optional=True, **gg), prefix + ".radius": N("ぼかしの大きさ", 40, 0, 500, 1, False, optional=True, **gg), prefix + ".side": S("隠れている側(クリッピング)", "bottom", [("top", "上"), ("bottom", "下"), ("left", "左"), ("right", "右")], optional=True, **gg), prefix + ".feather": N("境目のぼかし", 0, 0, 500, 1, False, optional=True, **gg)}
RG = g("複製")
COMMON = {
    "transform.position": V3("位置", [960, 540, 0], group="変形"), "transform.anchor": V3("アンカー", [0, 0, 0], group="変形"), "transform.scale": V2("拡大率", [100, 100], group="変形"), "transform.rotation": V3("回転(X・Y・Z)", [0, 0, 0], group="変形"), "transform.opacity": P("不透明度", group="変形"),
    "in": N("開始コマ", 0, 0, 10000000, 1, False, group="時間"), "out": N("終了コマ(含まない)", 150, 0, 10000000, 1, False, group="時間"), "start": N("素材の開始コマ", 0, -10000000, 10000000, 1, False, group="時間", types=["video", "comp", "sequence"]), "speed": N("再生速度", 1, -16, 16, 0.01, False, group="時間", types=["video", "comp", "sequence"]),
    "time_remap": N("タイムリマップ(素材のコマ)", None, 0, 10000000, 1, optional=True, group="時間", types=["video", "comp", "sequence"]), "freeze": N("止めるコマ", None, 0, 10000000, 1, optional=True, group="時間", types=["video", "comp", "sequence"]), "reverse": B("逆再生", group="時間", types=["video", "comp", "sequence"]), "loop": B("繰り返す", group="時間", types=["video", "comp", "sequence"]),
    "posterize_time": N("コマ打ち(1 秒あたりのコマ数。0 = なし)", 0, 0, 120, 1, group="時間"),
    "raster_scale": N("描き出す倍率(0 = 自動。カメラの寄り・親の comp での拡大で粗く見える所に 1.5〜4)", 0, 0, 8, 0.25, False, optional=True, group="表示"),
    "visible": B("表示", True, group="表示"), "locked": B("ロック", group="表示"), "solo": B("ソロ", group="表示"), "guide": B("下絵(書き出しに出さない)", group="表示"),
    "blend": {"type": "select", "label": "合成モード", "default": "normal", "options": "blend_modes", "animatable": False, "group": "合成"}, "three_d": B("3D レイヤー", group="3D"), "billboard": B("いつもカメラを向く", group="3D"), "double_sided": B("裏面も描く", True, group="3D"),
    "motion_blur": B("モーションブラー", group="合成"), "parent": T("親レイヤー", None, layer=True, optional=True, group="変形"), "clip_to": T("このレイヤーの形で切り抜く(相手も映る)", None, layer=True, optional=True, group="合成"),
    "matte.layer": T("トラックマット", None, layer=True, optional=True, group="合成"), "matte.absent": S("マット元が表示区間の外のとき", "hide", [("hide", "何も見えない"), ("show", "切らずに全部見える")], optional=True, group="合成"), "matte.mode": S("マットの種類", "alpha", [("alpha", "アルファ"), ("alpha_inv", "アルファ反転"), ("luma", "ルミナンス"), ("luma_inv", "ルミナンス反転")], optional=True, group="合成"), "matte.keep_source": B("マット元も映す", optional=True, group="合成"),
    "scope": {"type": "scope", "label": "効かせる範囲(数 = 下の N 層・0 = 下すべて / レイヤー id の配列)", "default": 0, "min": 0, "max": 1000, "step": 1, "animatable": False, "accepts": ["number", "layers"], "group": "グループ・カメラ", "types": ["group", "camera"], "optional": True}, "snapshot": B("画面を 1 枚の絵として動かす(フレームバッファ)", group="調整レイヤー", types=["adjustment"]),
    "repeater.count": N("個数(書かなければ 1 = 複製なし)", 3, 0, 4096, 1, **RG), "repeater.mode": S("並べ方", "linear", [("linear", "一方向"), ("grid", "格子"), ("radial", "円形"), ("random", "ランダム")], **RG), "repeater.offset.position": V3("1 個ごとのずれ", [100, 0, 0], **RG), "repeater.offset.rotation": A("1 個ごとの回転", **RG),
    "repeater.offset.scale": P("1 個ごとの拡大率", 100, 0, 400, **RG), "repeater.offset.opacity": P("1 個ごとの不透明度", **RG), "repeater.time_offset": N("1 個ごとの時間差(コマ)", 0, -600, 600, 0.5, False, **RG), "repeater.order": S("重なり順", "back", [("back", "あとの複製が手前"), ("front", "最初が手前")], **RG),
    "repeater.grid.cols": N("列の数(格子)", 4, 1, 256, 1, **RG, optional=True), "repeater.grid.gap": V2("すき間(格子)", [0, 0], **RG, optional=True), "repeater.grid.stagger": B("1 行おきに半分ずらす", **RG, optional=True),
    "repeater.radial.radius": N("半径(円形)", 300, 0, 8000, 1, **RG, optional=True), "repeater.radial.start_angle": A("開始角(円形)", **RG, optional=True), "repeater.radial.sweep": A("範囲(円形)", 360, **RG, optional=True), "repeater.radial.face_center": B("中心を向ける", **RG, optional=True),
    "repeater.random.area": V3("範囲(ランダム)", [1920, 1080, 0], **RG, optional=True), "repeater.random.seed": N("種", 1, 0, 99999, 1, False, **RG, optional=True), "repeater.random.rotation": A("回転のばらつき", **RG, optional=True), "repeater.random.scale_range": V2("拡大率の範囲 %", [100, 100], **RG, optional=True, animatable=False),
    **tr("transition_in", "登場"), **tr("transition_out", "退場"),
}
MASK = {"shape": S("形", "rect", [("rect", "四角形"), ("rounded_rect", "角丸"), ("ellipse", "円"), ("polygon", "多角形(points)"), ("path", "パス(points・ベジェ)"), ("star", "星"), ("heart", "ハート"), ("flower", "花")]), "x": N("X(箱の左上から)", 0, -8000, 8000, 1), "y": N("Y", 0, -8000, 8000, 1), "w": N("幅", None, 0, 8000, 1), "h": N("高さ", None, 0, 8000, 1),
        "radius": N("角丸", 0, 0, 2000, 1), "feather": FE(), "expansion": N("広げる", 0, -500, 500, 1), "invert": B("反転"), "opacity": P("強さ")}
BLENDS = [("normal", "通常"), ("add", "加算"), ("screen", "スクリーン"), ("multiply", "乗算"), ("overlay", "オーバーレイ"), ("lighten", "比較(明)"), ("darken", "比較(暗)"), ("difference", "差分"), ("subtract", "減算"), ("exclusion", "除外"), ("hard_light", "ハードライト"), ("soft_light", "ソフトライト"), ("color_dodge", "覆い焼き"), ("color_burn", "焼き込み"), ("linear_burn", "焼き込みリニア"), ("luminosity", "輝度"), ("color", "カラー(色差)"), ("hue", "色相"), ("saturation", "彩度")]
EAS = [("linear", "直線"), ("hold", "瞬間移動")]
jn = {"Quad": "2 次", "Cubic": "3 次", "Quart": "4 次", "Quint": "5 次", "Sine": "サイン", "Expo": "指数", "Circ": "円", "Elastic": "ばね", "Back": "行きすぎ", "Bounce": "はずみ"}
for k, j in jn.items():
    for d, dj in (("in", "加速"), ("out", "減速"), ("inOut", "加速+減速"), ("outIn", "減速+加速")): EAS.append((d + k, f"{j} {dj}"))
# 動きの気持ちよさのプリセット(props.js の FEEL_PRESETS。docs/motion-feel.md)
EAS += [("snap", "★ スナップ(すぐ最高速 → 長い余韻。= outCirc)"), ("snapHard", "★ 鋭いスナップ(= outExpo)"), ("whipIn", "★ ため → 最後が最高速(切り替わりへ。= inCirc)"), ("whipInHard", "★ 強いため(= inExpo)"),
        ("pass", "★ 止まらず通り過ぎる(= inOutQuad)"), ("settle", "★ 少し行き過ぎて戻る(6%)"), ("overshoot", "★ 行き過ぎて戻る(10%)"), ("pop", "★ 大きく行き過ぎて戻る(20%)"), ("spring", "★ ばねで 2 回ゆれる"),
        ("accelDecel", "★ AviUtl の加減速移動")]
EAS += [("easeIn", "(旧)加速"), ("easeOut", "(旧)減速"), ("easeInOut", "(旧)加速+減速"), ("easeInCubic", "(旧)3 次 加速"), ("easeOutCubic", "(旧)3 次 減速"), ("easeInOutCubic", "(旧)3 次 加速+減速"), ("easeInBack", "(旧)行きすぎ 加速"), ("easeOutBack", "(旧)行きすぎ 減速"), ("easeOutElastic", "(旧)ばね"), ("easeOutBounce", "(旧)はずみ"), ("easeInBounce", "(旧)はずみ 加速"), ("easeInExpo", "(旧)指数 加速"), ("easeOutExpo", "(旧)指数 減速")]
def kf(*keys): return {"k": [{"f": f, "v": v, **({"e": e} if e else {})} for f, v, e in keys], "relative": True}
PRESETS = {"layer": [
    {"id": "in_fade", "label": "フェードイン", "group": "登場", "apply": {"transition_in": {"type": "fade", "duration": 15}}},
    {"id": "in_slide_up", "label": "下から飛び込む", "group": "登場", "apply": {"effects+": [{"type": "offset", "params": {"position": kf((0, [0, 1000, 0], "outCirc"), (30, [0, 0, 0], None)), "opacity": kf((0, 0, None), (8, 100, None))}}]}},
    {"id": "in_blinds", "label": "斜めブラインドで開く", "group": "登場", "apply": {"transition_in": {"type": "blinds", "pitch": 120, "angle": 40, "stagger": 100, "duration": 24, "e": "inOutQuad"}}},
    {"id": "in_clip_down", "label": "上から開く(クリッピング)", "group": "登場", "apply": {"transition_in": {"type": "clip", "side": "bottom", "duration": 24, "e": "inOutExpo"}}},
    {"id": "in_iris", "label": "円で開く", "group": "登場", "apply": {"transition_in": {"type": "iris", "shape": "circle", "duration": 20, "e": "outCirc"}}},
    {"id": "in_zoom_back", "label": "はずんで出る", "group": "登場", "apply": {"transition_in": {"type": "zoom", "from": 0, "duration": 16, "e": "outBack"}}},
    {"id": "feel_snap_in", "label": "★ スナップで入る(1 拍 = 24 コマ・拍の頭で動き出す)", "group": "気持ちよさ", "apply": {"effects+": [{"type": "offset", "params": {"position": kf((0, [900, 0, 0], "snap"), (24, [0, 0, 0], None))}}]}},
    {"id": "feel_overshoot_in", "label": "★ 行き過ぎて戻る登場(14 コマ)", "group": "気持ちよさ", "apply": {"effects+": [{"type": "offset", "params": {"scale": kf((0, [0, 0], "overshoot"), (14, [100, 100], None))}}]}},
    {"id": "feel_pop_in", "label": "★ はずんで出て、ゆっくり育つ", "group": "気持ちよさ", "apply": {"effects+": [{"type": "offset", "params": {"scale": {"k": [{"f": 0, "v": [0, 0], "e": "pop"}, {"f": 12, "v": [100, 100]}, {"f": "out", "v": [108, 108]}], "relative": True}}}]}},
    {"id": "feel_whip_out", "label": "★ ためて飛び去る(切り替わりへ勢いを渡す・18 コマ)", "group": "気持ちよさ", "apply": {"transition_out": {"type": "slide", "direction": "left", "distance": 2200, "duration": 18, "e": "whipIn"}}},
    {"id": "feel_in_hold_out", "label": "★ 入り 12 → 止め → 抜け 12(減速で入り、加速で抜ける。outQuad → inQuad の組)", "group": "気持ちよさ", "apply": {"effects+": [{"type": "offset", "params": {"position": kf((0, [600, 0, 0], "outQuad"), (12, [0, 0, 0], None))}}], "transition_out": {"type": "slide", "direction": "left", "distance": 600, "duration": 12, "e": "inQuad"}}},
    {"id": "feel_drift_hold", "label": "★ 止めのあいだも止めない(着地後に 1 コマ 0.3px で流す)", "group": "気持ちよさ", "apply": {"effects+": [{"type": "offset", "params": {"position": {"k": [{"f": 0, "v": [0, 0, 0]}, {"f": "out", "v": [-36, 0, 0]}], "relative": True}}}]}},
    {"id": "out_fade", "label": "フェードアウト", "group": "退場", "apply": {"transition_out": {"type": "fade", "duration": 15}}},
    {"id": "out_slide", "label": "上へ飛び去る", "group": "退場", "apply": {"transition_out": {"type": "slide", "direction": "up", "distance": 1200, "duration": 16, "e": "inCirc"}}},
    {"id": "drift", "label": "ゆっくり流れる(位置の足し算)", "group": "動き", "apply": {"effects+": [{"type": "offset", "params": {"position": {"k": [{"f": 0, "v": [0, 112, 0]}, {"f": "out", "v": [0, 0, 0]}], "relative": True}}}]}},
    {"id": "band", "label": "斜めの帯にする", "group": "形", "apply": {"effects+": [{"type": "clip_line", "params": {"angle": 90, "width": 200}}, {"type": "clip_line", "params": {"angle": 38, "width": 760}}]}},
    {"id": "arrowhead", "label": "矢じりの列(縦の帯 + 斜めブラインド)", "group": "形", "apply": {"effects+": [{"type": "clip_line", "params": {"angle": 90, "width": 63}}, {"type": "blinds", "params": {"ratio": 50, "pitch": 344, "angle": 40}}]}},
    {"id": "wiggle", "label": "手ぶれ", "group": "動き", "apply": {"effects+": [{"type": "offset", "params": {"position": {"v": [0, 0, 0], "wiggle": {"freq": 2, "amp": [12, 12, 0], "seed": 1}}}}]}},
    {"id": "cascade", "label": "時間差で並べる", "group": "複製", "apply": {"repeater": {"count": 8, "mode": "linear", "offset": {"position": [80, 0, 0]}, "time_offset": 3}}},
    {"id": "halftone_bw", "label": "白黒の網点", "group": "色", "apply": {"effects+": [{"type": "grayscale", "params": {}}, {"type": "halftone", "params": {"size": 8, "fg": "#333333", "bg": "#e9e4e2", "self_mask": False}}]}},
    {"id": "sticker", "label": "白フチ + 影(シール風)", "group": "縁", "apply": {"effects+": [{"type": "stroke_outline", "params": {"width": 10, "color": "#ffffff"}}, {"type": "drop_shadow", "params": {"distance": 12, "angle": 135, "blur": 0, "color": "#2b2230", "opacity": 85}}]}},
], "text": [
    {"id": "ta_up", "label": "1 文字ずつ下から(TA 標準登場)", "group": "登場", "apply": {"source.per_char": {"stagger": 3, "duration": 22, "from": {"position": [0, 250, 0], "opacity": 0}, "e": {"pow": 2}}}},
    {"id": "ta_side", "label": "1 文字ずつ横から", "group": "登場", "apply": {"source.per_char": {"stagger": 2, "duration": 18, "from": {"position": [50, 0, 0], "opacity": 0}, "e": {"pow": 5}}}},
    {"id": "pop_word", "label": "単語ごとにはずむ", "group": "登場", "apply": {"source.per_char": {"unit": "word", "stagger": 6, "duration": 18, "from": {"scale": [0, 0], "opacity": 0}, "e": "outBack"}}},
    {"id": "typewriter", "label": "タイプライター", "group": "登場", "apply": {"source.visible_chars": {"k": [{"f": 0, "v": 0}, {"f": 60, "v": 30}], "relative": True}}},
    {"id": "nameplate", "label": "縦書きの名札", "group": "見た目", "apply": {"source.writing": "vertical", "source.font": "Noto Serif JP", "source.fill": "#221914", "source.plate": {"color": "#ffffff", "padding": [18, 26], "stroke": "#221914", "stroke_width": 1.5}, "transition_in": {"type": "clip", "side": "bottom", "duration": 24, "e": "inOutExpo"}}},
    {"id": "caption", "label": "説明の帯(座布団)", "group": "見た目", "apply": {"source.fill": "#ffffff", "source.plate": {"color": "#2b2230", "padding": [26, 10], "stroke": "#7fd0d8", "stroke_width": 4}}},
    {"id": "double_stroke", "label": "二重縁取り", "group": "見た目", "apply": {"source.stroke": "#ffffff", "source.stroke_width": 6, "source.strokes": [{"color": "#3b2d59", "width": 6}]}},
    {"id": "counter_date", "label": "走る日付", "group": "カウンター", "apply": {"source.counter": {"value": {"k": [{"f": 0, "v": 201111110000}, {"f": 90, "v": 202111111111, "e": "outExpo"}], "relative": True}, "format": "####.##.##.##:##", "fixed_width": True, "scramble": {"k": [{"f": 0, "v": 100}, {"f": 100, "v": 0}], "relative": True}}}},
    {"id": "pattern_fill", "label": "模様で塗る", "group": "見た目", "apply": {"source.fill": {"pattern": {"kind": "stripes", "colors": ["#e65163", "#f6a5b0"], "size": 14, "angle": 45}}}},
]}
schema = {"version": 2, "notes": {"keyframe": "数・色・ベクトルの値は {\"k\":[{\"f\",\"v\",\"e\"}], \"loop\", \"wiggle\", \"ignore_mid\", \"interp\"} のキーフレームにできる(animatable: true のもの)。\"interp\": \"spline\" = e の無い区間をキーを通るなめらかな曲線でつなぐ(数コマおきに打ったキーが折れない)",
    "stagger": "data.stagger = [{\"layers\": [\"a\", \"b\", \"card*\"], \"step\": 3, \"order\": \"forward|backward|center|edges|random\", \"shift_in\": false}]: 並べたレイヤーの i 番目のキーフレームを i × step コマ遅らせる(ずらし)",
    "feel": "★ のイージングとプリセットは docs/motion-feel.md(手本 S の MAD の実測)から。着地・動き出しを拍に合わせるには tools/feel-kit/lint.py で確かめる",
    "optional": "optional: true の項目は、書かなければ default ではなく「無し」として扱われる(フォームでは空欄を許す)", "cheap": "effects.*.cheap = true のものはレンダーターゲットを使わない(シェーダと行列だけ)",
    "presets": "apply のキーはレイヤーの点つきの道。\"effects+\" は effects の末尾に足す。{\"relative\": true} のキーフレームは f をレイヤーの in からの相対コマとして足して使う(\"out\" はレイヤーの長さ)",
    "aliases": "effect_aliases の左の名前でも同じエフェクトとして読む"},
    "effects": E, "effect_aliases": ALIASES, "mask": MASK, "layer_types": LT, "layer_common": COMMON,
    "blend_modes": [{"value": v, "label": l} for v, l in BLENDS], "easings": [{"value": v, "label": l} for v, l in EAS], "presets": PRESETS}
def when(table, key, cond_key, values):
    if key in table: table[key]["when"] = {cond_key: values}
SH = LT["shape"]["source"]
for k, kinds in {"sides": ["polygon", "star", "burst"], "inner": ["star", "ring", "flower", "burst"], "start": ["arc", "pie", "ring"], "end": ["arc", "pie", "ring"], "thickness": ["chevron", "cross"],
                 "head": ["arrow"], "shaft": ["arrow"], "petals": ["flower"], "jitter": ["burst"], "seed": ["burst"], "points": ["line", "path"], "closed": ["path"], "morph_to": ["path"], "morph": ["path"], "subpaths": ["path"], "fill_rule": ["path"],
                 "radius": ["rect", "polygon", "star", "path", "bubble"]}.items(): when(SH, k, "kind", kinds)
PAT_WHEN = {"stagger": ["dots", "halftone"], "slope": ["yagasuri"], "rings": ["seigaiha"], "count": ["rays"], "jitter": ["rays"], "inner": ["rays"], "amplitude": ["waves", "zigzag"], "wavelength": ["waves"],
            "contrast": ["noise"], "seed": ["noise", "grain", "rays"], "grad_angle": ["halftone"], "grad_length": ["halftone"], "dot_min": ["halftone"], "dot_max": ["halftone"],
            "line_width": ["stripes", "dots", "grid", "hex", "asanoha", "seigaiha", "shippo", "kagome"], "ratio": ["stripes", "triangles", "uroko", "yagasuri", "seigaiha", "rays", "zigzag"]}
for k, kinds in PAT_WHEN.items(): when(LT["pattern"]["source"], k, "kind", kinds)
for side in ("transition_in", "transition_out"):
    for k, types in {"direction": ["slide"], "distance": ["slide"], "angle": ["wipe", "blinds"], "pitch": ["blinds"], "shape": ["iris"], "from": ["zoom"], "radius": ["blur"], "side": ["clip"],
                     "feather": ["wipe", "clip", "iris", "radial", "blinds"]}.items(): when(COMMON, f"{side}.{k}", f"{side}.type", types)
for k in list(COMMON):
    for m in ("grid", "radial", "random"):
        if k.startswith(f"repeater.{m}."): when(COMMON, k, "repeater.mode", [m])
RP = E["repeat"]["params"]
for k, modes in {"count_y": ["grid"], "gap_y": ["grid"], "spacing_x": ["grid"], "spacing_y": ["grid"], "stagger_rows": ["grid"], "scroll_x": ["grid"], "scroll_y": ["grid"], "mirror": ["grid"],
                 "angle": ["line", "circle"], "radius": ["circle"], "sweep": ["circle"], "rotate": ["circle"], "both": ["line"],
                 "area_x": ["random"], "area_y": ["random"], "seed": ["random"], "random_rotation": ["random"], "scale_min": ["random"], "scale_max": ["random"]}.items(): when(RP, k, "mode", modes)
for k, kinds in {"radius": ["lens"], "radius_y": ["lens"], "cx": ["lens"], "cy": ["lens"], "highlight": ["lens"], "shade": ["lens"], "size": ["frost"], "seed": ["frost"]}.items(): when(E["refract"]["params"], k, "kind", kinds)
when(E["iris"]["params"], "sides", "shape", ["star", "polygon"]); when(E["iris"]["params"], "inner", "shape", ["star"]); when(E["mask_shape"]["params"], "radius", "shape", ["rect"])
schema["notes"]["when"] = "when: {\"<項目名>\": [値...]} = 同じ一覧の中のその項目が、どれかの値のときだけ効く(layer_common では点つきの道そのまま。例 transition_in.type / repeater.mode)。値が * = その項目が書かれているとき。編集画面が関係ない項目を隠すための目安で、エンジンは見ない"
schema["notes"]["scope"] = "type: scope = 数(下の N 層。0 = 下すべて)か、レイヤー id の配列。type: layers = レイヤー id の配列。type: numbers = 数の配列"
import os
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'schema.json')
json.dump(schema, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(out, len(E), 'effects', len(LT), 'layer types', len(COMMON), 'common', len(EAS), 'easings')
