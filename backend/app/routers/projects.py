from pathlib import Path
import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select
from datetime import datetime

from app.db.database import get_session
from app.models import Project, ProjectCreate, ProjectRead

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("/", response_model=list[ProjectRead])
def list_projects(session: Session = Depends(get_session)):
    return session.exec(select(Project)).all()


@router.post("/", response_model=ProjectRead, status_code=201)
def create_project(data: ProjectCreate, session: Session = Depends(get_session)):
    project = Project.model_validate(data)
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


# ── 一覧の並び(まとめの順・中の順)。全員で共通 ──
# "/{project_id}" より先に置く(後ろだと "layout" が番号として読まれて 422 になる)
_LAYOUT = Path(__file__).resolve().parent.parent.parent / "data" / "project_layout.json"


class ProjectLayout(BaseModel):
    folders: list[str] = []
    order: dict[str, list[int]] = {}     # folder 名("" = 進行中)→ project の番号


@router.get("/layout", response_model=ProjectLayout)
def get_layout():
    return json.loads(_LAYOUT.read_text(encoding="utf-8")) if _LAYOUT.exists() else ProjectLayout()


@router.put("/layout", response_model=ProjectLayout)
def put_layout(body: ProjectLayout):
    tmp = _LAYOUT.with_suffix(".tmp")
    tmp.write_text(body.model_dump_json(indent=1), encoding="utf-8")
    tmp.replace(_LAYOUT)
    return body


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(project_id: int, session: Session = Depends(get_session)):
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(project_id: int, data: dict, session: Session = Depends(get_session)):
    """name/description/folder等の部分更新。folder=nullでフォルダから出す。"""
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    allowed = {"name", "description", "folder", "fps", "width", "height"}
    for k, v in data.items():
        if k in allowed:
            setattr(project, k, v)
    project.updated_at = datetime.utcnow()
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: int, session: Session = Depends(get_session)):
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    session.delete(project)
    session.commit()


# ── export / import (.kycha.zip) ─────────────────────────────────────────────

from fastapi import UploadFile, File
from fastapi.responses import FileResponse


@router.post("/{project_id}/export")
def export_project_ep(project_id: int):
    """プロジェクト一式を .kycha.zip に書き出す(assets/コメント/mad-kit同梱)。"""
    from app.services.project_archive import export_project
    out = export_project(project_id)
    return {"file": out.name, "size_bytes": out.stat().st_size,
            "download": f"/api/projects/export/download/{out.name}"}


@router.get("/export/download/{name}")
def download_export(name: str):
    from app.services.project_archive import EXPORTS
    p = (EXPORTS / name).resolve()
    if not str(p).startswith(str(EXPORTS.resolve())) or not p.exists():
        raise HTTPException(status_code=404, detail="not found")
    return FileResponse(p, filename=name, media_type="application/zip")


@router.post("/import", status_code=201)
async def import_project_ep(file: UploadFile = File(...)):
    """アーカイブ(.kycha.zip)から新規プロジェクトとして復元する。IDは振り直される。"""
    from app.services.project_archive import import_project, EXPORTS
    EXPORTS.mkdir(parents=True, exist_ok=True)
    tmp = EXPORTS / f"_upload_{file.filename}"
    with tmp.open("wb") as f:
        while chunk := await file.read(1 << 20):
            f.write(chunk)
    try:
        pid = import_project(tmp)
    finally:
        tmp.unlink(missing_ok=True)
    return {"project_id": pid}

# ── 📖 制作バイブル ───────────────────────────────────────────────────────────
# プロジェクト単位の制作知識(キャスト名簿・画作りルール等)を1つのJSONで保持する。
# シーン/カット意図はタイムラインのピン(attrs_json)側に住み、ここには置かない。
# ユーザーが意図を書き、Claudeがプロンプト設計時に読む・議論の結果を書き戻す、の双方向を想定。
_BIBLE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "bible"


def _bible_path(project_id: int) -> Path:
    _BIBLE_DIR.mkdir(parents=True, exist_ok=True)
    return _BIBLE_DIR / f"{project_id}.json"


@router.get("/{project_id}/bible")
def get_bible(project_id: int):
    p = _bible_path(project_id)
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


_UNIT_PROMPTS = Path(__file__).resolve().parents[3] / "docs/anipafe2026-unit-prompts.json"


@router.get("/{project_id}/unit-prompt/{unit_id}")
def get_unit_prompt(project_id: int, unit_id: str):
    """生成単位のプロンプト全文(プレースホルダ展開後 = H3へ実際に渡る文面)。

    展開ロジックは scripts/submit_unit.py の1箇所に置き、ここは
    scripts/seed_units.py が書き出した結果を返すだけにする(二重実装で
    ズレるのを避ける)。単位を開いたときだけ取りに来る = タイムライン
    読み込みを重くしない。
    """
    if not _UNIT_PROMPTS.exists():
        raise HTTPException(404, "unit prompts not generated yet")
    data = json.loads(_UNIT_PROMPTS.read_text(encoding="utf-8"))
    if unit_id not in data:
        raise HTTPException(404, f"unknown unit {unit_id}")
    return data[unit_id]


@router.put("/{project_id}/bible")
def put_bible(project_id: int, body: dict):
    _bible_path(project_id).write_text(
        json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
    return body
