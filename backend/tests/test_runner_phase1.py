"""Phase-1 tests: SQL assert/extract, reruns, file upload, debug, slow ranking.

DB access is faked by injecting a connect factory into the runner, so no
real MySQL is needed; HTTP goes to a local throwaway server.
"""
import json, os, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from core.models import Run, RunResult  # noqa: E402
from app.runner import run_api_case, run_api_case_detailed  # noqa: E402




class Handler(BaseHTTPRequestHandler):
    hits = {}
    bodies = {}

    def _reply(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        Handler.bodies[self.path] = (self.headers.get("Content-Type", ""), body)
        Handler.hits[self.path] = Handler.hits.get(self.path, 0) + 1
        if self.path == "/flaky" and Handler.hits[self.path] < 3:
            payload, code = {"code": 500}, 500
        elif self.path == "/slow":
            time.sleep(0.05)
            payload, code = {"code": 200}, 200
        else:
            payload, code = {"code": 200, "token": "tok-123"}, 200
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers(); self.wfile.write(data)

    do_GET = _reply; do_POST = _reply
    def log_message(self, *a): pass


@pytest.fixture()
def server():
    Handler.hits, Handler.bodies = {}, {}
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def env(base_url="", **kw):
    defaults = dict(name="test", base_url=base_url, mock_url="", db_host="db.example",
                    db_port=3306, db_name="example_db", db_user="your-db-user",
                    db_password="your-db-password")
    defaults.update(kw)
    return SimpleNamespace(**defaults)


class FakeCursor:
    def __init__(self, rows):
        self.rows, self.description, self.rowcount, self._row = rows, None, 0, None

    def __enter__(self): return self
    def __exit__(self, *a): pass

    def execute(self, sql):
        self._row = self.rows.get(sql)
        if sql.strip().lower().startswith(("insert", "update", "delete")):
            self.description, self.rowcount = None, 2
        else:
            self.description = [("col",)]

    def fetchone(self): return self._row


class FakeConn:
    def __init__(self, rows): self.rows = rows
    def cursor(self): return FakeCursor(self.rows)
    def close(self): pass


def fake_connect(rows):
    def connect(**kwargs):
        assert kwargs["host"] == "db.example"
        return FakeConn(rows)
    return connect


def base_case(**kw):
    case = {"method": "get", "path": "/ok", "check": "code", "expected": 200,
            "is_true": True}
    case.update(kw)
    return case


# --- 2. 数据库断言 / 提取 ---

def test_sql_single_assert_pass_and_fail(server):
    rows = {"select name from store where code='c1';": {"name": "测试仓库1"}}
    case = base_case(sql_check="select name from store where code='c1';",
                     sql_expected="测试仓库1")
    status, _, log = run_api_case(case, env(server), {}, db_connect=fake_connect(rows))
    assert status == "passed", log
    assert any("数据库断言" in line for line in log)

    case["sql_expected"] = "别的仓库"
    status, _, log = run_api_case(case, env(server), {}, db_connect=fake_connect(rows))
    assert status == "failed"
    assert any("不在实际结果" in line for line in log)


def test_sql_tuple_multi_assert(server):
    rows = {"select name from store;": {"name": "测试仓库4"},
            "select create_by from logs;": {"create_by": "系统管理员"}}
    case = base_case(
        sql_check='("select name from store;","select create_by from logs;")',
        sql_expected='("测试仓库4","系统管理员")')
    status, _, log = run_api_case(case, env(server), {}, db_connect=fake_connect(rows))
    assert status == "passed", log
    assert any("数据库断言[2/2]" in line for line in log)

    case["sql_expected"] = '("测试仓库4",)'  # 条数不一致如实失败
    status, _, log = run_api_case(case, env(server), {}, db_connect=fake_connect(rows))
    assert status == "failed" and any("条数不一致" in line for line in log)


def test_sql_cleanup_write_assert(server):
    case = base_case(sql_check="delete from store where code='tmp';",
                     sql_expected="2")
    status, _, log = run_api_case(case, env(server), {}, db_connect=fake_connect({}))
    assert status == "passed", log
    assert any("affected_rows" in line for line in log)


def test_sql_no_db_config_fails_honestly(server):
    case = base_case(sql_check="select 1;", sql_expected="1")
    status, _, log = run_api_case(case, env(server, db_host=""), {})
    assert status == "failed"
    assert any("未配置数据库主机" in line for line in log)


def test_sql_connect_failure_fails_without_password(server):
    def bad_connect(**kwargs):
        raise RuntimeError("cannot connect, password=your-db-password rejected")
    case = base_case(sql_check="select 1;", sql_expected="1")
    status, _, log = run_api_case(case, env(server), {}, db_connect=bad_connect)
    assert status == "failed"
    joined = "\n".join(log)
    assert "数据库连接失败" in joined
    assert "your-db-password" not in joined  # 密钥脱敏


def test_sql_incomplete_config_fails(server):
    case = base_case(sql_check="select 1;")  # 缺 sql_expected
    status, _, log = run_api_case(case, env(server), {}, db_connect=fake_connect({}))
    assert status == "failed" and any("配置不完整" in line for line in log)


def test_sql_extract_into_variables(server):
    rows = {"select id, name from store;": {"id": 7, "name": "测试仓库"}}
    variables = {}
    case = base_case(sqlExData='{"store": "select id, name from store;"}')
    status, _, log = run_api_case(case, env(server), variables,
                                  db_connect=fake_connect(rows))
    assert status == "passed", log
    assert variables["store"] == {"id": 7, "name": "测试仓库"}


def test_sql_extract_no_db_fails(server):
    case = base_case(sqlExData='{"store": "select 1;"}')
    status, _, log = run_api_case(case, env(server, db_host=""), {})
    assert status == "failed" and any("SQL 提取 store 未执行" in line for line in log)


# --- 5. 失败重试 ---

def test_reruns_until_pass(server):
    case = base_case(path="/flaky", reruns=3)
    result = run_api_case_detailed(case, env(server), {})
    assert result["status"] == "passed"
    assert result["attempts"] == 3
    joined = "\n".join(result["log"])
    assert "第 1 次尝试" in joined and "第 3 次尝试" in joined
    assert joined.count("准备重试") == 2


def test_reruns_exhausted_still_failed(server):
    case = base_case(path="/flaky", reruns=1)
    result = run_api_case_detailed(case, env(server), {})
    assert result["status"] == "failed" and result["attempts"] == 2


def test_no_rerun_when_passing_first_time(server):
    result = run_api_case_detailed(base_case(reruns=3), env(server), {})
    assert result["status"] == "passed" and result["attempts"] == 1


# --- 4. 文件上传 ---

def test_file_upload_multipart(server, tmp_path):
    upload = tmp_path / "hello.txt"
    upload.write_text("upload-content-123", encoding="utf-8")
    case = base_case(method="post", path="/upload",
                     files=json.dumps({"file": str(upload)}))
    status, _, log = run_api_case(case, env(server), {})
    assert status == "passed", log
    content_type, body = Handler.bodies["/upload"]
    assert content_type.startswith("multipart/form-data")
    assert b"upload-content-123" in body and b"hello.txt" in body


def test_file_upload_missing_path_fails(server, tmp_path):
    missing = str(tmp_path / "nope.txt")
    case = base_case(method="post", path="/upload",
                     files=json.dumps({"file": missing}))
    status, _, log = run_api_case(case, env(server), {})
    assert status == "failed"
    assert any("上传文件不存在" in line and missing in line for line in log)
    assert "/upload" not in Handler.bodies  # 未发出请求


# --- 16. 单条调试 ---

def test_debug_endpoint_no_run_record(client, server):
    client.post("/api/environments", json={"name": "test", "base_url": server})
    r = client.post("/api/cases/api/debug", json={
        "env_name": "test",
        "fields": {"method": "post", "path": "/login", "check": "code",
                   "expected": 200, "jsonExData": '{"token":"token"}',
                   "is_true": False, "reruns": 3}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "passed"  # is_true=False 也执行（试运行）
    assert body["status_code"] == 200
    assert body["response"]["token"] == "tok-123"
    assert body["extracted"] == {"token": "tok-123"}
    assert body["failures"] == [] and body["attempts"] == 1
    assert client.get("/api/runs").json() == []  # 不建执行记录


def test_debug_endpoint_assert_failure_and_missing_env(client, server):
    client.post("/api/environments", json={"name": "test", "base_url": server})
    r = client.post("/api/cases/api/debug", json={
        "env_name": "test",
        "fields": {"method": "get", "path": "/ok", "check": "code", "expected": 201}})
    body = r.json()
    assert body["status"] == "failed" and body["failures"]
    assert client.post("/api/cases/api/debug", json={
        "env_name": "no-such-env", "fields": {}}).status_code == 404


# --- 7. 慢接口排行 ---

def test_dashboard_slow_cases(client):
    run = Run.objects.create(kind="api", env_name="test", status="finished", total=3)
    for uid, title, ms in [("1", "快接口", 30), ("2", "慢接口", 900), ("3", "中接口", 200)]:
        RunResult.objects.create(run=run, case_uid=uid, title=title,
                                 status="passed", duration_ms=ms, detail="")
    slow = client.get("/api/dashboard").json()["slow_cases"]
    assert [x["title"] for x in slow] == ["慢接口", "中接口", "快接口"]
    assert slow[0]["duration_ms"] == 900 and slow[0]["run_id"] == run.id


def test_run_records_duration(client, server):
    client.post("/api/environments", json={"name": "test", "base_url": server})
    created = client.post("/api/cases/api", json={"fields": {
        "id": 7001, "feature": "性能", "story": "慢接口", "title": "慢接口用例",
        "method": "get", "path": "/slow", "check": "code", "expected": 200,
        "is_true": True}}).json()
    run = client.post("/api/runs", json={"case_ids": [created["id"]],
                                         "env_name": "test"}).json()
    for _ in range(50):
        run = client.get(f"/api/runs/{run['id']}").json()
        if run["status"] == "finished":
            break
        time.sleep(0.1)
    assert run["passed"] == 1, run["log"]
    assert run["results"][0]["duration_ms"] >= 50
