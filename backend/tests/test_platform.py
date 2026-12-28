import io, json, os, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import openpyxl
import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_platform.db"
from app.main import app  # noqa: E402
from app.models import Base, engine  # noqa: E402

SRC = Path(__file__).resolve().parents[3] / "kdt-to-ddt-analysis"
API_XLSX = SRC / "kdt-excel-pytest/data/测试用例完整版.xlsx"
UI_XLSX = SRC / "kdt-ui-auto-framework/data/wms_UI自动化用例.xlsx"

@pytest.fixture()
def client():
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    with TestClient(app) as c:
        yield c

def import_file(client, path):
    with open(path, "rb") as f:
        r = client.post("/api/import", files={"file": (path.name, f)})
    assert r.status_code == 200, r.text
    return r.json()

def sheet_cells(data: bytes, sheet: str):
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    ws = wb[sheet]
    rows = [[(type(c).__name__, c) for c in row] for row in ws.iter_rows(values_only=True)]
    wb.close()
    # trim trailing all-None rows/cols for comparison
    while rows and all(v is None for _, v in rows[-1]): rows.pop()
    return rows

@pytest.mark.parametrize("path,kind,sheets", [
    (API_XLSX, "api", ["Sheet1"]),
    (UI_XLSX, "ui", ["仓库-库区", "物料分类", "物料管理"]),
])
def test_excel_round_trip(client, path, kind, sheets):
    result = import_file(client, path)
    assert result["errors"] == []
    exported = client.get(f"/api/export/{kind}").content
    original = path.read_bytes()
    for sheet in sheets:
        assert sheet_cells(exported, sheet) == sheet_cells(original, sheet), sheet

def test_import_validation_errors(client, tmp_path):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Sheet1"
    from app.excel_io import UI_FIELDS, UI_HEADERS
    ws.append(UI_HEADERS); ws.append(UI_FIELDS)
    ws.append(["dup_1", "模块", "场景", "标题", 1, "步骤", "click", "xpath", "//a", None, None, True])
    ws.append(["dup_1", "模块", "场景", "标题2", 1, "步骤", "no_such_keyword", "xpath", "//a", None, None, "yes"])
    buf = io.BytesIO(); wb.save(buf)
    r = client.post("/api/import", files={"file": ("bad.xlsx", buf.getvalue())})
    errors = r.json()["errors"]
    assert errors and all({"sheet", "row", "col", "message"} <= set(e) for e in errors)
    assert any(e["row"] == 4 for e in errors)

def test_api_case_crud(client):
    import_file(client, API_XLSX)
    cases = client.get("/api/cases/api").json()
    assert len(cases) == 8
    target = cases[1]
    r = client.put(f"/api/cases/api/{target['id']}",
                   json={"fields": {"feature": "登录模块", "story": "正常登录", "title": "改后标题"}})
    assert r.status_code == 200
    assert r.json()["fields"]["feature"] == "登录模块"
    assert r.json()["fields"]["story"] == "正常登录"
    exported = client.get("/api/export/api").content
    rows = sheet_cells(exported, "Sheet1")
    assert ("str", "改后标题") in rows[3]  # edited field overrides raw on export

class MockHandler(BaseHTTPRequestHandler):
    def _reply(self):
        body = json.dumps({"code": 200, "token": "tok-123", "data": {"name": "小米"}}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    do_GET = _reply; do_POST = _reply
    def log_message(self, *a): pass

def test_execution_against_mock(client):
    server = HTTPServer(("127.0.0.1", 0), MockHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        client.post("/api/environments", json={"name": "test",
                    "base_url": f"http://127.0.0.1:{server.server_port}"})
        created = client.post("/api/cases/api", json={"fields": {
            "id": 9001, "feature": "登录", "story": "登录", "title": "mock 登录",
            "method": "post", "path": "/auth/login", "check": "code", "expected": 200,
            "jsonExData": '{"token":"token"}', "is_true": True}}).json()
        created2 = client.post("/api/cases/api", json={"fields": {
            "id": 9002, "feature": "商品", "story": "品牌", "title": "带 token 查询",
            "method": "get", "path": "/brand", "headers": '{"x-auth-token":"{{token}}"}',
            "check": '{"status_code":200,"code":200}', "is_true": True}}).json()
        run = client.post("/api/runs", json={"case_ids": [created["id"], created2["id"]],
                                             "env_name": "test"}).json()
        for _ in range(50):
            run = client.get(f"/api/runs/{run['id']}").json()
            if run["status"] == "finished": break
            time.sleep(0.1)
        assert run["passed"] == 2 and run["failed"] == 0, run["log"]
        assert "提取 token" in run["log"]
    finally:
        server.shutdown()

def test_db_test_failure_and_keywords(client):
    r = client.post("/api/environments", json={
        "name": "bad-db", "base_url": "", "mock_url": "",
        "db_host": "nonexistent.invalid", "db_port": 3306,
        "db_name": "example_db", "db_user": "your-db-user", "db_password": "your-db-password"})
    assert r.status_code == 200, r.text
    env_id = r.json()["id"]
    assert r.json()["db_password"] == "******"
    r = client.post(f"/api/environments/{env_id}/db-test")
    assert r.status_code == 200, r.text  # 连接失败返回失败信息，不是 500
    body = r.json()
    assert body["ok"] is False and "连接失败" in body["message"]
    assert "your-db-password" not in body["message"]
    assert client.post("/api/environments/99999/db-test").status_code == 404

    r = client.get("/api/tools/keywords")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 33
    groups = {g["group"]: [k["name"] for k in g["keywords"]] for g in data["groups"]}
    assert set(groups) == {"基础", "断言", "业务"}
    assert "assert_text" in groups["断言"] and "login" in groups["业务"]
    assert "find" in groups["基础"] and "locate" in groups["基础"]
