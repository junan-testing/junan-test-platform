"""Import the two real KDT Excel files + example environments. Usage:
   python seed.py [api_xlsx] [ui_xlsx]
先跑 python manage.py migrate 建表；首次登录在前端创建管理员账号。"""
import os
import sys
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django  # noqa: E402
django.setup()

from app.excel_io import parse_workbook  # noqa: E402
from core.models import ApiCase, Environment, Project, UiCase, UiStep  # noqa: E402

API_XLSX = sys.argv[1] if len(sys.argv) > 1 else "../kdt-to-ddt-analysis/kdt-excel-pytest/data/测试用例完整版.xlsx"
UI_XLSX = sys.argv[2] if len(sys.argv) > 2 else "../kdt-to-ddt-analysis/kdt-ui-auto-framework/data/wms_UI自动化用例.xlsx"


def main():
    p, _ = Project.objects.get_or_create(name="默认项目")
    for path in (API_XLSX, UI_XLSX):
        parsed = parse_workbook(Path(path).read_bytes())
        p.sheet_order = list(dict.fromkeys((p.sheet_order or []) + parsed["sheet_order"]))
        extra = {e["name"]: e for e in (p.extra_sheets or [])}
        for e in parsed["extra_sheets"]:
            extra[e["name"]] = e
        p.extra_sheets = list(extra.values())
        p.save()
        for item in parsed["api_cases"]:
            if not ApiCase.objects.filter(project=p, case_uid=item["case_uid"]).exists():
                ApiCase.objects.create(project=p, **item)
        for item in parsed["ui_cases"]:
            steps = item.pop("steps")
            if not UiCase.objects.filter(project=p, case_uid=item["case_uid"]).exists():
                c = UiCase.objects.create(project=p, **item)
                for s in steps:
                    UiStep.objects.create(case=c, **s)
        print(path, "errors:", parsed["errors"])
    for name, base, mock in [("test", "http://127.0.0.1:5173", "http://127.0.0.1:5000"),
                             ("staging", "https://staging.example.com", ""),
                             ("prod", "https://example.com", "")]:
        Environment.objects.get_or_create(
            project=p, name=name,
            defaults={"base_url": base, "mock_url": mock, "db_host": "127.0.0.1",
                      "db_name": "example_db", "db_user": "your-db-user",
                      "db_password": ""})
    print("seed done")


if __name__ == "__main__":
    main()
