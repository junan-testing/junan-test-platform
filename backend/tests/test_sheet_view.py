"""Excel 表格视图：逐行保存/并发版本/导入校验/模板。"""
import io

import openpyxl

from app.excel_io import API_FIELDS, API_HEADERS, UI_FIELDS, UI_HEADERS
from core.models import OperationLog


def _xlsx(headers, fields, rows, sheet="Sheet1"):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = sheet
    ws.append(headers); ws.append(fields)
    for r in rows:
        ws.append([r.get(f) for f in fields])
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


def _api_case(client, title="原标题"):
    r = client.post("/api/cases/api/create", json={"fields": {
        "feature": "登录", "story": "正常登录", "title": title,
        "method": "post", "path": "/auth/login", "is_true": True}})
    assert r.status_code == 200, r.text
    return r.json()


def test_sheet_save_good_row_first_bad_row_red(client):
    a = _api_case(client, "好行")
    b = _api_case(client, "坏行")
    r = client.post("/api/cases/api/sheet-save", json={"rows": [
        {"id": a["id"], "version": a["version"],
         "fields": {"title": "改后标题", "method": "get"}},
        {"id": b["id"], "version": b["version"],
         "fields": {"title": "", "method": "fly"}},
    ]})
    assert r.status_code == 200, r.text
    data = r.json()
    assert [c["id"] for c in data["saved"]] == [a["id"]]
    assert data["saved"][0]["fields"]["title"] == "改后标题"
    assert data["saved"][0]["version"] == a["version"] + 1
    assert {e["field"] for e in data["errors"]} == {"title", "method"}
    cases = {c["id"]: c for c in client.get("/api/cases/api").json()}
    assert cases[b["id"]]["fields"]["title"] == "坏行"  # 错行不入库
    # 单元格级操作日志
    log = OperationLog.objects.filter(action="sheet_update").latest("id")
    assert "title" in log.detail and "改后标题" in log.detail


def test_sheet_save_version_conflict(client):
    a = _api_case(client)
    ok = client.post("/api/cases/api/sheet-save", json={"rows": [
        {"id": a["id"], "version": a["version"], "fields": {"title": "第一次"}}]})
    assert ok.json()["saved"]
    stale = client.post("/api/cases/api/sheet-save", json={"rows": [
        {"id": a["id"], "version": a["version"], "fields": {"title": "旧版本覆盖"}}]})
    data = stale.json()
    assert not data["saved"]
    assert data["errors"][0]["field"] == "version"
    assert "刷新" in data["errors"][0]["message"]
    assert client.get("/api/cases/api").json()[0]["fields"]["title"] == "第一次"


def test_sheet_save_ui_steps_delete_renumber_keyword(client):
    r = client.post("/api/cases/ui/create", json={"fields": {
        "feature": "仓库", "story": "新增", "title": "创建仓库", "is_true": True,
        "steps": [
            {"fields": {"step_num": 1, "step_name": "登录", "keyword": "login"}},
            {"fields": {"step_num": 2, "step_name": "点菜单", "keyword": "click",
                        "by": "xpath", "value": "//span"}},
            {"fields": {"step_num": 3, "step_name": "断言", "keyword": "assert_text",
                        "by": "xpath", "value": "//div", "data": "成功"}},
        ]}})
    case = r.json()
    bad = client.post("/api/cases/ui/sheet-save", json={"rows": [
        {"id": case["id"], "version": case["version"], "fields": {},
         "steps": [{"id": case["steps"][1]["id"],
                    "fields": {"keyword": "no_such"}}]}]})
    assert bad.json()["errors"][0]["field"] == "keyword"
    ok = client.post("/api/cases/ui/sheet-save", json={"rows": [
        {"id": case["id"], "version": case["version"], "fields": {"title": "新标题"},
         "deleted_step_ids": [case["steps"][1]["id"]],
         "steps": [{"id": case["steps"][2]["id"],
                    "fields": {"step_name": "断言成功"}}]}]})
    saved = ok.json()["saved"][0]
    assert saved["fields"]["title"] == "新标题"
    assert [s["fields"]["step_num"] for s in saved["steps"]] == [1, 2]
    assert saved["steps"][1]["fields"]["step_name"] == "断言成功"


def test_import_id_empty_generated_and_row_validation(client):
    data = _xlsx(API_HEADERS, API_FIELDS, [
        {"feature": "登录", "story": "正常登录", "title": "无编号导入",
         "method": "post", "path": "/auth/login", "is_true": "是"},
        {"id": "bad_1", "feature": "", "title": "缺模块",
         "method": "fly", "path": "", "is_true": "也许"},
        {"id": "dup_1", "feature": "登录", "title": "重复一",
         "method": "get", "path": "/a", "is_true": True},
        {"id": "dup_1", "feature": "登录", "title": "重复二",
         "method": "get", "path": "/b", "is_true": True},
    ])
    r = client.post("/api/import", files={"file": ("a.xlsx", data)})
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["imported"]["api"] == 2  # 好行先导入
    cols = {(e["row"], e["col"]) for e in result["errors"]}
    assert (4, "feature") in cols and (4, "method") in cols
    assert (4, "path") in cols and (4, "is_true") in cols
    assert (6, "id") in cols
    cases = client.get("/api/cases/api").json()
    generated = [c for c in cases if c["fields"]["title"] == "无编号导入"][0]
    assert generated["case_uid"].startswith("login_")
    assert generated["fields"]["is_true"] is True


def test_import_header_incomplete_located(client):
    wb = openpyxl.Workbook(); ws = wb.active
    ws.append(API_HEADERS[:-2]); ws.append(API_FIELDS[:-2])
    buf = io.BytesIO(); wb.save(buf)
    r = client.post("/api/import", files={"file": ("a.xlsx", buf.getvalue())})
    errors = r.json()["errors"]
    assert errors and errors[0]["row"] == 2 and "表头" in errors[0]["message"]


def test_template_has_example_and_guide(client):
    for kind, fields in (("api", API_FIELDS), ("ui", UI_FIELDS)):
        data = client.get(f"/api/template/{kind}").content
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        assert "填写说明" in wb.sheetnames
        rows = list(wb["Sheet1"].iter_rows(values_only=True))
        assert list(rows[1][:len(fields)]) == fields
        assert rows[2][3]  # 示例行标题非空
        if kind == "api":
            assert "断言模版" in wb.sheetnames
        wb.close()


def test_sheet_save_readonly_denied(client):
    from core.models import ProjectMember
    from tests.conftest import make_user
    a = _api_case(client)
    pid = client.project.id
    user, readonly = make_user("sheet_ro", role="readonly")
    ProjectMember.objects.create(project=client.project, user=user,
                                 role="readonly")
    r = readonly.post("/api/cases/api/sheet-save", json={
        "project_id": pid,
        "rows": [{"id": a["id"], "version": a["version"],
                  "fields": {"title": "越权改"}}]})
    assert r.status_code in (401, 403)
    assert client.get("/api/cases/api").json()[0]["fields"]["title"] == "原标题"


def test_sheet_save_complex_fields(client):
    """点格编辑复杂字段（断言/提取/请求头）贴格填写后保存，编号不可改。"""
    a = _api_case(client, "复杂字段")
    r = client.post("/api/cases/api/sheet-save", json={"rows": [
        {"id": a["id"], "version": a["version"], "fields": {
            "id": "hacked_0001", "check": "code", "expected": "200",
            "jsonExData": "{'token': '$.data.token'}",
            "headers": "{'Authorization': 'Bearer {{token}}'}"}}]})
    assert r.status_code == 200, r.text
    saved = r.json()["saved"][0]
    assert saved["fields"]["check"] == "code"
    assert saved["fields"]["expected"] == "200"
    assert "token" in saved["fields"]["jsonExData"]
    assert saved["fields"]["id"] == a["case_uid"]
