#!/usr/bin/env python3
"""プロジェクトのまとめ(folder)と並びを当てる(2027-01-01 sola OK・48 と 44 は 1/1 夕方に案を直した = sola の確認待ち)。API 経由・folder だけ変える。
  python3 organize_projects.py <API の頭>          … 変わる物を出すだけ
  python3 organize_projects.py <API の頭> --run    … 当てる。前の状態は history/folders_before.json(戻すための控え)
"""
import json, sys, urllib.request
from pathlib import Path
base = sys.argv[1].rstrip("/")
DONE, DEV, HOLD = "✅ 完成", "🧪 開発・試験", "⏸ 保留"
WANT = {**{i: DONE for i in (29, 31, 32, 33, 39, 41, 46, 48)}, **{i: DEV for i in (35, 36, 37, 38, 42)}, 40: None, 44: HOLD}
ORDER = {DONE: [48, 46, 39, 41, 33, 32, 31, 29]}


def call(method, path, body=None):
    r = urllib.request.Request(base + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"}, method=method)
    return json.load(urllib.request.urlopen(r, timeout=30))


now = {p["id"]: p for p in call("GET", "/projects/")}
diff = [i for i in WANT if now[i].get("folder") != WANT[i]]
for i in diff:
    print(i, now[i]["name"], ":", now[i].get("folder"), "→", WANT[i])
if "--run" in sys.argv:
    h = Path(__file__).parent / "history"
    h.mkdir(exist_ok=True)
    if "127.0.0.1:8021" not in base:
        (h / "folders_before.json").write_text(json.dumps({"folders": {i: p.get("folder") for i, p in now.items()}, "layout": call("GET", "/projects/layout")}, ensure_ascii=False, indent=1))
    for i in diff:
        call("PATCH", f"/projects/{i}", {"folder": WANT[i]})
    rest = [f for f in dict.fromkeys(p.get("folder") for p in now.values()) if f and f not in (DONE, DEV, HOLD, "開発")]
    rest.sort(key=lambda f: ("半日" not in f, "イラスト" not in f, "ライブラリ" not in f))
    call("PUT", "/projects/layout", {"folders": [HOLD, DONE, *[f for f in rest if "ライブラリ" not in f and "アーカイブ" not in f], DEV, *[f for f in rest if "ライブラリ" in f], *[f for f in rest if "アーカイブ" in f]], "order": ORDER})
    print("当てた", len(diff))
