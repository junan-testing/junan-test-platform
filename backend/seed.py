"""Import the two real KDT Excel files + example environments. Usage:
   python seed.py [api_xlsx] [ui_xlsx]"""
import sys
from pathlib import Path
from app.excel_io import parse_workbook
from app.main import project
from app.models import ApiCase, Environment, SessionLocal, UiCase, UiStep, init_db

API_XLSX = sys.argv[1] if len(sys.argv) > 1 else "../kdt-to-ddt-analysis/kdt-excel-pytest/data/测试用例完整版.xlsx"
UI_XLSX = sys.argv[2] if len(sys.argv) > 2 else "../kdt-to-ddt-analysis/kdt-ui-auto-framework/data/wms_UI自动化用例.xlsx"

def main():
    init_db(); db = SessionLocal(); p = project(db)
    for path in (API_XLSX, UI_XLSX):
        parsed = parse_workbook(Path(path).read_bytes())
        p.sheet_order = list(dict.fromkeys((p.sheet_order or []) + parsed["sheet_order"]))
        extra = {e["name"]: e for e in (p.extra_sheets or [])}
        for e in parsed["extra_sheets"]: extra[e["name"]] = e
        p.extra_sheets = list(extra.values())
        for item in parsed["api_cases"]:
            if not db.query(ApiCase).filter_by(case_uid=item["case_uid"]).first():
                db.add(ApiCase(project_id=p.id, **item))
        for item in parsed["ui_cases"]:
            steps = item.pop("steps")
            if not db.query(UiCase).filter_by(case_uid=item["case_uid"]).first():
                c = UiCase(project_id=p.id, **item); db.add(c); db.flush()
                for s in steps: db.add(UiStep(case_id=c.id, **s))
        print(path, "errors:", parsed["errors"])
    for name, base, mock in [("test", "http://127.0.0.1:5173", "http://127.0.0.1:5000"),
                             ("staging", "https://staging.example.com", ""),
                             ("prod", "https://example.com", "")]:
        if not db.query(Environment).filter_by(name=name).first():
            db.add(Environment(name=name, base_url=base, mock_url=mock, db_host="127.0.0.1",
                               db_name="example_db", db_user="your-db-user", db_password=""))
    db.commit(); print("seed done")

if __name__ == "__main__":
    main()
