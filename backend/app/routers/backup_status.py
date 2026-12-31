"""🛟 控えの札: 毎晩の控えの結果(repo/.run/backup/{program,data,restore}.json)を読むだけ。

GET /api/backup/status
  program … プログラムの控え(git の控えのブランチ)の最後の結果 + いまの未コミット・未 push の数(60 秒ほど控え置き)
  data    … データの控え(暗号化してドライブ)の最後の結果と項目ごとの最後の控え
  restore … 最後に復元を確かめた日
色: green = 24 時間以内かつ確かめ OK / yellow = 1〜3 日 / red = 3 日を超えた・失敗・まだ無い。
書く物はない(結果のファイルは tools/backup-kit の道具だけが書く)。git も読むだけ(--no-optional-locks)。
"""
import datetime as dt
import json
import os
import subprocess
import threading
import time
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(prefix="/backup", tags=["backup"])

REPO = Path(__file__).resolve().parents[3]          # backend/app/routers → repo
STATUS_DIR = Path(os.getenv("KCPG_BACKUP_STATUS_DIR") or REPO / ".run" / "backup")
GIT_TTL = 60
CLONES = ("tools/irodori-tts-v5/", "tools/see-through-v3/")
_git = {"t": 0.0, "v": None}
_git_lock = threading.Lock()


def _read(kind: str) -> dict | None:
    try:
        return json.loads((STATUS_DIR / f"{kind}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _age_h(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        t = dt.datetime.fromisoformat(ts)
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone(dt.timedelta(hours=9)))
    return (dt.datetime.now(dt.timezone.utc) - t).total_seconds() / 3600


def _level(last_ok: str | None, latest_ok: bool | None) -> tuple[str, float | None]:
    age = _age_h(last_ok)
    if latest_ok is False or age is None or age > 72:
        return "red", age
    return ("green" if age <= 24 else "yellow"), age


def _git_now() -> dict | None:
    """いまの作業ツリーの未コミット・未 push(本物の index は書き換えない)"""
    with _git_lock:
        if _git["v"] is not None and time.time() - _git["t"] < GIT_TTL:
            return _git["v"]
        try:
            run = lambda *a: subprocess.run(["git", "-C", str(REPO), "--no-optional-locks", *a],  # noqa: E731
                                            capture_output=True, text=True, timeout=20).stdout
            mod = unt = dele = 0
            for ent in [e for e in run("status", "--porcelain=v1", "-z", "--untracked-files=all").split("\0") if e]:
                if len(ent) < 4 or ent[2] != " ":
                    continue
                xy, path = ent[:2], ent[3:]
                if xy == "??":
                    unt += 0 if path.startswith(CLONES) else 1
                elif "D" in xy:
                    dele += 1
                else:
                    mod += 1
            branch = run("symbolic-ref", "-q", "--short", "HEAD").strip() or None
            unpushed = []
            for line in run("for-each-ref", "--format=%(refname:short)\t%(upstream:short)", "refs/heads").splitlines():
                name, up = (line.split("\t") + [""])[:2]
                rng = [f"{up}..{name}"] if up else [name, "--not", "--remotes=origin"]
                n = run("rev-list", "--count", *rng).strip()
                if n.isdigit() and int(n):
                    unpushed.append({"branch": name, "upstream": up or None, "ahead": int(n)})
            v = {"branch": branch, "uncommitted": {"modified": mod, "untracked": unt, "deleted": dele},
                 "unpushed": unpushed, "checked_at": dt.datetime.now().astimezone().isoformat(timespec="seconds")}
        except (OSError, subprocess.SubprocessError):
            v = None
        _git.update(t=time.time(), v=v)
        return v


@router.get("/status")
def backup_status():
    prog, data, rest = _read("program"), _read("data"), _read("restore")
    out: dict = {"now": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "status_dir": str(STATUS_DIR)}

    p_level, p_age = _level((prog or {}).get("last_success_at"), (prog or {}).get("ok") if prog else None)
    snap = ((prog or {}).get("items") or [{}])[0]
    out["program"] = {
        "level": p_level, "age_hours": p_age, "exists": prog is not None,
        "last_success_at": (prog or {}).get("last_success_at"), "last_run_at": (prog or {}).get("finished_at"),
        "ok": (prog or {}).get("ok"), "error": (prog or {}).get("error"),
        "dest": snap.get("dest"), "commit": snap.get("commit"), "files": snap.get("files"),
        "bytes": snap.get("bytes"), "verify": snap.get("verify"),
        "excluded": len((prog or {}).get("excluded") or []),
        "secret_scan": {k: v for k, v in ((prog or {}).get("secret_scan") or {}).items() if k != "hits"}
        | {"hits": [h.get("path") for h in ((prog or {}).get("secret_scan") or {}).get("hits", [])]},
        "git_at_backup": (prog or {}).get("git"),
        "git": _git_now(),
    }

    items = []
    for it in (data or {}).get("items", []):
        lv, age = _level(it.get("last_ok_at"), it.get("ok"))
        items.append({"name": it.get("name"), "label": it.get("label"), "level": lv, "age_hours": age,
                      "last_ok_at": it.get("last_ok_at"), "time": it.get("time"), "ok": it.get("ok"),
                      "bytes": it.get("bytes"), "files": it.get("files"),
                      "transferred_bytes": it.get("transferred_bytes"), "dest": it.get("dest"),
                      "verify": it.get("verify"), "error": it.get("error")})
    d_level, d_age = _level((data or {}).get("last_success_at"), (data or {}).get("ok") if data else None)
    out["data"] = {
        "level": d_level, "age_hours": d_age, "exists": data is not None,
        "last_success_at": (data or {}).get("last_success_at"), "last_run_at": (data or {}).get("finished_at"),
        "ok": (data or {}).get("ok"), "error": (data or {}).get("error"), "remote": (data or {}).get("remote"),
        "full_verify": (data or {}).get("full_verify"), "prune": (data or {}).get("prune"), "items": items,
    }
    out["restore"] = {
        "exists": rest is not None, "last_verified_at": (rest or {}).get("last_verified_at"),
        "machine": (rest or {}).get("machine"), "ok": (rest or {}).get("ok"),
        "app_ok": (rest or {}).get("app_ok"), "summary": (rest or {}).get("summary"),
        "age_days": (lambda a: None if a is None else a / 24)(_age_h((rest or {}).get("last_verified_at"))),
    }
    return out
