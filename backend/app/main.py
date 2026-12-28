import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session
from .excel_io import API_FIELDS, KEYWORD_INFO, UI_FIELDS, build_workbook, parse_workbook, template_workbook
from .models import ApiCase, Environment, Project, Run, RunResult, UiCase, UiStep, get_db, init_db, SessionLocal
from .runner import run_api_case

from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(_app):
    init_db(); yield

app = FastAPI(title="自动化测试平台", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

def project(db, name="默认项目"):
    p = db.query(Project).filter_by(name=name).first()
    if not p:
        p = Project(name=name); db.add(p); db.commit(); db.refresh(p)
    return p

def api_out(c):
    return {"id": c.id, "case_uid": c.case_uid, "sheet": c.sheet, "fields": c.fields}
def ui_out(c):
    return {"id": c.id, "case_uid": c.case_uid, "sheet": c.sheet, "fields": c.fields,
            "steps": [{"id": s.id, "fields": s.fields} for s in c.steps]}
def env_out(e):
    return {"id": e.id, "name": e.name, "base_url": e.base_url, "mock_url": e.mock_url,
            "db_host": e.db_host, "db_port": e.db_port, "db_name": e.db_name, "db_user": e.db_user,
            "db_password": "******" if e.db_password else ""}

@app.get("/api/health")
def health():
    return {"ok": True}

@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db)):
    api_n = db.query(ApiCase).count(); ui_n = db.query(UiCase).count()
    steps = db.query(UiStep).count()
    runs = db.query(Run).order_by(Run.id.desc()).limit(7).all()
    latest = runs[0] if runs else None
    return {"api_cases": api_n, "ui_cases": ui_n, "ui_steps": steps,
            "latest_run": run_out(latest) if latest else None,
            "recent_runs": [run_out(r) for r in runs]}

@app.get("/api/cases/api")
def list_api(q: str = "", feature: str = "", db: Session = Depends(get_db)):
    cases = db.query(ApiCase).order_by(ApiCase.sheet, ApiCase.row_order).all()
    out = []
    for c in cases:
        f = c.fields
        if feature and f.get("feature") != feature: continue
        if q and q not in str(f.get("title", "")) + str(f.get("path", "")) + str(f.get("feature", "")): continue
        out.append(api_out(c))
    return out

@app.get("/api/cases/ui")
def list_ui(q: str = "", sheet: str = "", db: Session = Depends(get_db)):
    cases = db.query(UiCase).order_by(UiCase.sheet, UiCase.row_order).all()
    return [ui_out(c) for c in cases
            if (not sheet or c.sheet == sheet) and (not q or q in str(c.fields.get("title", "")))]

class CaseUpdate(BaseModel):
    fields: dict

@app.put("/api/cases/api/{case_id}")
def update_api(case_id: int, body: CaseUpdate, db: Session = Depends(get_db)):
    c = db.get(ApiCase, case_id)
    if not c: raise HTTPException(404, "用例不存在")
    edited = set(c.edited or [])
    new_fields = dict(c.fields)
    for k, v in body.fields.items():
        if k in API_FIELDS and new_fields.get(k) != v:
            new_fields[k] = v; edited.add(k)
    c.fields = new_fields; c.edited = sorted(edited)
    if "id" in body.fields: c.case_uid = str(body.fields["id"])
    db.commit(); return api_out(c)

@app.post("/api/cases/api")
def create_api(body: CaseUpdate, db: Session = Depends(get_db)):
    p = project(db)
    fields = {f: body.fields.get(f) for f in API_FIELDS}
    c = ApiCase(project_id=p.id, case_uid=str(fields.get("id") or ""), sheet="Sheet1",
                row_order=10000 + db.query(ApiCase).count(), fields=fields,
                raw={"cells": {}, "header_row": []}, edited=[f for f in API_FIELDS if fields.get(f) is not None])
    db.add(c); db.commit(); db.refresh(c); return api_out(c)

@app.put("/api/cases/ui/{case_id}")
def update_ui(case_id: int, body: CaseUpdate, db: Session = Depends(get_db)):
    c = db.get(UiCase, case_id)
    if not c: raise HTTPException(404, "用例不存在")
    edited = set(c.edited or []); new_fields = dict(c.fields)
    for k in ("id", "feature", "story", "title", "is_true"):
        if k in body.fields and new_fields.get(k) != body.fields[k]:
            new_fields[k] = body.fields[k]; edited.add(k)
    c.fields = new_fields; c.edited = sorted(edited)
    for step_data in body.fields.get("steps", []):
        s = db.get(UiStep, step_data.get("id")) if step_data.get("id") else None
        if s and s.case_id == c.id:
            se = set(s.edited or []); sf = dict(s.fields)
            for k, v in step_data.get("fields", {}).items():
                if sf.get(k) != v: sf[k] = v; se.add(k)
            s.fields = sf; s.edited = sorted(se)
    db.commit(); db.refresh(c); return ui_out(c)

@app.post("/api/cases/ui")
def create_ui(body: CaseUpdate, db: Session = Depends(get_db)):
    p = project(db); f = body.fields
    c = UiCase(project_id=p.id, case_uid=str(f.get("id") or ""), sheet=f.get("sheet") or "Sheet1",
               row_order=10000 + db.query(UiCase).count(),
               fields={k: f.get(k) for k in ("id", "feature", "story", "title", "is_true")},
               raw={"cells": {}, "header_row": []}, edited=["id", "feature", "story", "title", "is_true"])
    db.add(c); db.flush()
    for i, s in enumerate(f.get("steps", [])):
        sf = {k: s.get(k) for k in ("step_num", "step_name", "keyword", "by", "value", "data", "index")}
        db.add(UiStep(case_id=c.id, row_order=10000 + i, fields=sf, raw={"cells": {}}, edited=list(sf.keys())))
    db.commit(); db.refresh(c); return ui_out(c)

@app.post("/api/import")
async def import_excel(file: UploadFile = File(...), db: Session = Depends(get_db)):
    parsed = parse_workbook(await file.read())
    p = project(db)
    if parsed["sheet_order"]:
        merged = list(p.sheet_order or [])
        for s in parsed["sheet_order"]:
            if s not in merged: merged.append(s)
        p.sheet_order = merged
    if parsed["extra_sheets"]:
        extra = {e["name"]: e for e in (p.extra_sheets or [])}
        for e in parsed["extra_sheets"]: extra[e["name"]] = e
        p.extra_sheets = list(extra.values())
    imported = {"api": 0, "ui": 0}
    for item in parsed["api_cases"]:
        existing = db.query(ApiCase).filter_by(case_uid=item["case_uid"]).first()
        if existing:
            existing.fields, existing.raw, existing.edited = item["fields"], item["raw"], []
            existing.sheet, existing.row_order = item["sheet"], item["row_order"]
        else:
            db.add(ApiCase(project_id=p.id, **item))
        imported["api"] += 1
    for item in parsed["ui_cases"]:
        steps = item.pop("steps")
        existing = db.query(UiCase).filter_by(case_uid=item["case_uid"]).first()
        if existing:
            existing.fields, existing.raw, existing.edited = item["fields"], item["raw"], []
            existing.sheet, existing.row_order = item["sheet"], item["row_order"]
            for s in list(existing.steps): db.delete(s)
            db.flush(); target = existing
        else:
            target = UiCase(project_id=p.id, **item); db.add(target); db.flush()
        for s in steps:
            db.add(UiStep(case_id=target.id, **s))
        imported["ui"] += 1
    db.commit()
    return {"kind": parsed["kind"], "imported": imported, "errors": parsed["errors"],
            "sheets": parsed["sheet_order"]}

def _export(kind, db):
    p = project(db)
    if kind == "api":
        cases = [{"sheet": c.sheet, "row_order": c.row_order, "fields": c.fields, "raw": c.raw, "edited": c.edited}
                 for c in db.query(ApiCase).all()]
    else:
        cases = [{"sheet": c.sheet, "row_order": c.row_order, "fields": c.fields, "raw": c.raw, "edited": c.edited,
                  "steps": [{"row_order": s.row_order, "fields": s.fields, "raw": s.raw, "edited": s.edited} for s in c.steps]}
                 for c in db.query(UiCase).all()]
    data = build_workbook(kind, cases, p.extra_sheets, p.sheet_order)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{kind}_cases.xlsx"'})

@app.get("/api/export/{kind}")
def export_excel(kind: str, db: Session = Depends(get_db)):
    if kind not in ("api", "ui"): raise HTTPException(404, "kind 只能是 api/ui")
    return _export(kind, db)

@app.get("/api/template/{kind}")
def template(kind: str):
    if kind not in ("api", "ui"): raise HTTPException(404, "kind 只能是 api/ui")
    return Response(template_workbook(kind),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{kind}_template.xlsx"'})

class EnvIn(BaseModel):
    name: str; base_url: str = ""; mock_url: str = ""; db_host: str = ""
    db_port: int = 3306; db_name: str = ""; db_user: str = ""; db_password: str = ""

@app.get("/api/environments")
def list_env(db: Session = Depends(get_db)):
    return [env_out(e) for e in db.query(Environment).order_by(Environment.id).all()]

@app.post("/api/environments")
def create_env(body: EnvIn, db: Session = Depends(get_db)):
    e = db.query(Environment).filter_by(name=body.name).first() or Environment(name=body.name)
    for k, v in body.model_dump().items():
        if k == "db_password" and v == "******": continue
        setattr(e, k, v)
    db.add(e); db.commit(); db.refresh(e); return env_out(e)

@app.post("/api/environments/{env_id}/db-test")
def db_test(env_id: int, db: Session = Depends(get_db)):
    """尝试连接该环境的 MySQL，返回成功/失败原因；密码不回显、不写日志。"""
    e = db.get(Environment, env_id)
    if not e: raise HTTPException(404, "环境不存在")
    if not e.db_host:
        return {"ok": False, "message": "未配置数据库主机"}
    try:
        import pymysql
        conn = pymysql.connect(host=e.db_host, port=e.db_port or 3306,
                               user=e.db_user or "", password=e.db_password or "",
                               database=e.db_name or None, connect_timeout=5)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT VERSION()")
                version = cur.fetchone()[0]
        finally:
            conn.close()
        return {"ok": True, "message": f"连接成功，MySQL {version}"}
    except Exception as exc:  # 连接失败如实报错，不抛 500
        return {"ok": False, "message": f"连接失败：{exc}"}

@app.get("/api/tools/keywords")
def tools_keywords():
    groups: dict[str, list] = {}
    for name, (group, desc) in KEYWORD_INFO.items():
        groups.setdefault(group, []).append({"name": name, "description": desc})
    return {"total": len(KEYWORD_INFO),
            "groups": [{"group": g, "keywords": groups[g]} for g in ("基础", "断言", "业务") if g in groups]}

def run_out(r):
    if not r: return None
    return {"id": r.id, "kind": r.kind, "env_name": r.env_name, "status": r.status,
            "total": r.total, "passed": r.passed, "failed": r.failed, "skipped": r.skipped,
            "log": r.log, "created_at": r.created_at.isoformat() if r.created_at else None,
            "results": [{"case_uid": x.case_uid, "title": x.title, "status": x.status,
                         "duration_ms": x.duration_ms, "detail": x.detail} for x in r.results]}

class RunIn(BaseModel):
    case_ids: list[int] = []
    env_name: str = "test"

def _execute(run_id, case_ids, env_name):
    db = SessionLocal()
    try:
        run = db.get(Run, run_id)
        env = db.query(Environment).filter_by(name=env_name).first() or Environment(name=env_name)
        cases = db.query(ApiCase).filter(ApiCase.id.in_(case_ids)).all() if case_ids else db.query(ApiCase).all()
        cases.sort(key=lambda c: (str(c.fields.get("order") or 0), c.row_order))
        variables, lines = {}, []
        for c in cases:
            try:
                status, ms, detail = run_api_case(c.fields, env, variables)
            except Exception as exc:
                status, ms, detail = "failed", 0, [f"执行异常: {exc}"]
            run.total += 1
            setattr(run, status if status in ("passed", "failed", "skipped") else "failed",
                    getattr(run, status if status in ("passed", "failed", "skipped") else "failed") + 1)
            title = str(c.fields.get("title") or c.case_uid)
            lines.append(f"[{status}] {c.fields.get('feature','')} / {title}")
            lines.extend("  " + d for d in detail)
            db.add(RunResult(run_id=run.id, case_uid=c.case_uid, title=title, status=status,
                             duration_ms=ms, detail="\n".join(detail)))
            run.log = "\n".join(lines); db.commit()
        run.status = "finished"; run.finished_at = datetime.now(timezone.utc); db.commit()
    finally:
        db.close()

@app.post("/api/runs")
def create_run(body: RunIn, db: Session = Depends(get_db)):
    run = Run(kind="api", env_name=body.env_name); db.add(run); db.commit(); db.refresh(run)
    threading.Thread(target=_execute, args=(run.id, body.case_ids, body.env_name), daemon=True).start()
    return run_out(run)

@app.get("/api/runs")
def list_runs(db: Session = Depends(get_db)):
    return [run_out(r) for r in db.query(Run).order_by(Run.id.desc()).limit(50).all()]

@app.get("/api/runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db)):
    r = db.get(Run, run_id)
    if not r: raise HTTPException(404, "执行记录不存在")
    return run_out(r)

# 单服务部署：前端构建产物存在时由后端托管（Render 等公网部署用），本地开发走 Vite 代理不受影响
_static_dir = Path(os.environ.get("STATIC_DIR", Path(__file__).resolve().parent.parent / "static"))
if _static_dir.is_dir():
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=str(_static_dir), html=True), name="static")
