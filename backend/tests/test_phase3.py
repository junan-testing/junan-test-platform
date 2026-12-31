"""Phase 3: suites, schedules, variables, mock, batch, import conflicts,
multi-project, backup, redis tool, trend, operation logs, CI trigger,
old-DB migration, Excel round-trip still lossless."""
import io
import json
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import openpyxl
import pytest

from core import views as main_mod  # noqa: E402
from app.excel_io import API_FIELDS, API_HEADERS  # noqa: E402
from core.views import run_due_schedules  # noqa: E402
from core.models import Schedule  # noqa: E402
from app.scheduler import next_run, parse_cron  # noqa: E402




def wait_run(client, run_id, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] == "finished":
            return run
        time.sleep(0.05)
    raise AssertionError("run did not finish")


class EchoHandler(BaseHTTPRequestHandler):
    def _reply(self):
        body = json.dumps({"code": 200, "token": "tok-9",
                           "path": self.path}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    do_GET = _reply
    do_POST = _reply
    def log_message(self, *a):
        pass


@pytest.fixture()
def echo_server():
    server = HTTPServer(("127.0.0.1", 0), EchoHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def make_api_case(client, uid, feature="登录", story="正常", path="/a", **extra):
    fields = {"id": uid, "feature": feature, "story": story, "title": f"用例{uid}",
              "method": "get", "path": path, "check": "code", "expected": 200,
              "is_true": True}
    fields.update(extra)
    r = client.post("/api/cases/api", json={"fields": fields, **extra.pop("_kw", {})}
                    if "_kw" in extra else {"fields": fields})
    assert r.status_code == 200, r.text
    return r.json()


def make_env(client, base_url, name="test", **kw):
    r = client.post("/api/environments", json={"name": name, "base_url": base_url, **kw})
    assert r.status_code == 200, r.text
    return r.json()


# --- 12 套件 -------------------------------------------------------------------
def test_suite_crud_and_run_by_feature(client, echo_server):
    make_env(client, echo_server)
    make_api_case(client, "s1", feature="登录", path="/login",
                  jsonExData='{"token":"token"}')
    make_api_case(client, "s2", feature="登录", story="异常", path="/login2")
    make_api_case(client, "s3", feature="商品", path="/goods")
    suite = client.post("/api/suites", json={
        "name": "登录套件", "kind": "api", "env_name": "test",
        "features": ["登录"]}).json()
    assert suite["resolved_api_count"] == 2
    run = client.post(f"/api/suites/{suite['id']}/run", json={}).json()
    run = wait_run(client, run["id"])
    assert run["passed"] == 2 and run["suite_id"] == suite["id"]
    assert run["trigger"] == "suite"
    assert run["extracted_vars"].get("token") == "tok-9"
    # 勾选 + 场景组合、更新、删除
    cases = client.get("/api/cases/api").json()
    goods = [c for c in cases if c["fields"]["title"] == "用例s3"][0]
    suite2 = client.post("/api/suites", json={
        "name": "组合", "kind": "api", "stories": ["异常"],
        "api_case_ids": [goods["id"]]}).json()
    assert suite2["resolved_api_count"] == 2
    upd = client.put(f"/api/suites/{suite2['id']}", json={
        "name": "组合改", "kind": "api", "api_case_ids": [goods["id"]]}).json()
    assert upd["name"] == "组合改" and upd["resolved_api_count"] == 1
    assert client.delete(f"/api/suites/{suite2['id']}").json()["ok"]
    # 空套件如实报错不假执行
    empty = client.post("/api/suites", json={"name": "空", "kind": "api"}).json()
    assert client.post(f"/api/suites/{empty['id']}/run", json={}).status_code == 422


# --- 13 定时任务 -----------------------------------------------------------------
def test_cron_parser_and_next_run():
    assert parse_cron("0 9 * * 1-5")[1] == {9}
    nxt = next_run("*/15 * * * *", after=datetime(2026, 12, 29, 10, 7))
    local = nxt.astimezone()
    assert (local.hour, local.minute) == (10, 15)
    nxt = next_run("0 9 * * 1", after=datetime(2026, 12, 29, 10, 0))  # 周二 -> 下周一
    assert nxt.astimezone().weekday() == 0
    with pytest.raises(ValueError):
        parse_cron("61 * * * *")
    with pytest.raises(ValueError):
        parse_cron("* * * *")


def test_schedule_crud_and_due_trigger(client, echo_server):
    make_env(client, echo_server)
    make_api_case(client, "sch1", is_true=False)  # 跳过执行，不发请求
    suite = client.post("/api/suites", json={
        "name": "定时套件", "kind": "api", "features": ["登录"]}).json()
    bad = client.post("/api/schedules", json={"suite_id": suite["id"],
                                              "cron_expr": "bad cron"})
    assert bad.status_code == 422
    sch = client.post("/api/schedules", json={
        "suite_id": suite["id"], "cron_expr": "0 9 * * 1-5", "enabled": True}).json()
    assert sch["enabled"] and sch["next_run_at"]
    # 停用后不展示下次执行
    off = client.put(f"/api/schedules/{sch['id']}", json={
        "suite_id": suite["id"], "cron_expr": "0 9 * * 1-5", "enabled": False}).json()
    assert off["next_run_at"] is None
    assert run_due_schedules() == []
    # 启用并把下次执行拨到过去，直接调用到期检查应触发并推进下次时间
    client.put(f"/api/schedules/{sch['id']}", json={
        "suite_id": suite["id"], "cron_expr": "*/5 * * * *", "enabled": True})
    Schedule.objects.filter(id=sch["id"]).update(
        next_run_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    triggered = run_due_schedules()
    assert len(triggered) == 1
    run = wait_run(client, triggered[0])
    assert run["trigger"] == "schedule" and run["skipped"] == 1
    after = client.get("/api/schedules").json()[0]
    assert after["last_run_id"] == triggered[0] and after["next_run_at"]
    assert client.delete(f"/api/schedules/{sch['id']}").json()["ok"]


# --- 14 变量 ---------------------------------------------------------------------
def test_global_variables_injected_and_latest_extracted(client, echo_server):
    make_env(client, echo_server)
    v = client.post("/api/variables", json={"name": "base_path", "value": "/from-var",
                                            "description": "路径前缀"}).json()
    secret = client.post("/api/variables", json={
        "name": "api_key", "value": "real-secret", "is_secret": True}).json()
    assert secret["value"] == "******"
    assert client.post("/api/variables", json={"name": "1bad"}).status_code == 422
    assert client.post("/api/variables", json={"name": "base_path"}).status_code == 409
    make_api_case(client, "v1", path="{{base_path}}",
                  headers='{"x-key":"{{api_key}}"}',
                  jsonExData='{"token":"token"}')
    run = client.post("/api/runs", json={"case_ids": [], "env_name": "test"}).json()
    run = wait_run(client, run["id"])
    assert run["passed"] == 1, run["log"]
    latest = client.get("/api/variables/latest-extracted").json()
    assert latest["run_id"] == run["id"]
    assert latest["variables"]["token"] == "tok-9"
    # secret 更新时 ****** 表示不修改
    upd = client.put(f"/api/variables/{secret['id']}", json={
        "name": "api_key", "value": "******", "is_secret": True}).json()
    assert upd["value"] == "******"
    assert client.delete(f"/api/variables/{v['id']}").json()["ok"]


# --- 15 Mock ---------------------------------------------------------------------
def test_mock_rules_and_endpoint(client):
    rule = client.post("/api/mock-rules", json={
        "name": "用户详情", "method": "GET", "path": "/user/{id}",
        "status_code": 201, "headers": {"x-mock": "yes"},
        "body": '{"code": 200, "name": "mock用户"}'}).json()
    r = client.get("/mock/user/42")
    assert r.status_code == 201 and r.json()["name"] == "mock用户"
    assert r.headers["x-mock"] == "yes"
    assert client.post("/mock/user/42").status_code == 404  # 方法不匹配
    client.post("/api/mock-rules", json={
        "method": "ANY", "path": "/order/*", "body": "plain-text"})
    r = client.get("/mock/order/1/items")
    assert r.status_code == 200 and r.text == "plain-text"
    assert client.get("/mock/nope").status_code == 404
    # 停用后不匹配
    client.put(f"/api/mock-rules/{rule['id']}", json={
        "method": "GET", "path": "/user/{id}", "body": "{}", "enabled": False})
    assert client.get("/mock/user/42").status_code == 404
    assert client.delete(f"/api/mock-rules/{rule['id']}").json()["ok"]
    # builtin 解析：is_mock 用例指向内置 Mock（按项目）
    from types import SimpleNamespace
    env = SimpleNamespace(mock_url="builtin")
    resolved = main_mod._resolve_env(env, 7)
    assert resolved.mock_url.endswith("/mock/p/7")


# --- 17 批量操作 ------------------------------------------------------------------
def test_batch_copy_delete_enable_disable(client):
    a = make_api_case(client, "b1")
    b = make_api_case(client, "b2")
    clone = client.post(f"/api/cases/api/{a['id']}/copy").json()
    assert clone["case_uid"] == "login_0003" and clone["fields"]["id"] == "login_0003"  # 复制也系统自增
    clone2 = client.post(f"/api/cases/api/{a['id']}/copy").json()
    assert clone2["case_uid"] == "login_0004"
    r = client.post("/api/cases/api/batch", json={
        "ids": [a["id"], b["id"]], "action": "disable"}).json()
    assert r["count"] == 2
    cases = {c["case_uid"]: c for c in client.get("/api/cases/api").json()}
    assert cases[a["case_uid"]]["fields"]["is_true"] is False
    client.post("/api/cases/api/batch", json={"ids": [a["id"]], "action": "enable"})
    cases = {c["case_uid"]: c for c in client.get("/api/cases/api").json()}
    assert cases[a["case_uid"]]["fields"]["is_true"] is True
    client.post("/api/cases/api/batch", json={
        "ids": [clone["id"], clone2["id"]], "action": "delete"})
    assert len(client.get("/api/cases/api").json()) == 2
    # UI 复制带步骤
    ui = client.post("/api/cases/ui", json={"fields": {
        "id": "u1", "feature": "模块", "story": "场景", "title": "UI用例",
        "is_true": True, "steps": [{"step_num": 1, "step_name": "打开",
                                    "keyword": "open", "by": "", "value": "/",
                                    "data": "", "index": None}]}}).json()
    ui_clone = client.post(f"/api/cases/ui/{ui['id']}/copy").json()
    assert ui_clone["case_uid"] == "case_0002" and len(ui_clone["steps"]) == 1
    assert client.post("/api/cases/api/batch",
                       json={"ids": [], "action": "delete"}).status_code == 422


# --- 18 导入冲突 ------------------------------------------------------------------
def _api_xlsx(rows):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Sheet1"
    ws.append(API_HEADERS); ws.append(API_FIELDS)
    for row in rows:
        ws.append([row.get(f) for f in API_FIELDS])
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


def test_import_conflict_modes(client):
    data = _api_xlsx([{"id": "c1", "feature": "模块", "story": "场景", "order": 1,
                       "title": "原标题", "method": "get", "path": "/a",
                       "is_true": True}])
    r = client.post("/api/import", files={"file": ("a.xlsx", data)})
    assert r.status_code == 200 and r.json()["imported"]["api"] == 1
    data2 = _api_xlsx([
        {"id": "c1", "feature": "模块", "story": "场景", "order": 1,
         "title": "新标题", "method": "get", "path": "/a", "is_true": True},
        {"id": "c2", "feature": "模块", "story": "场景", "order": 2,
         "title": "另一条", "method": "get", "path": "/b", "is_true": True}])
    # 默认报错：409、整批不导入、原数据不变
    r = client.post("/api/import", files={"file": ("a.xlsx", data2)})
    assert r.status_code == 409
    assert r.json()["conflicts"][0]["case_uid"] == "c1"
    cases = client.get("/api/cases/api").json()
    assert len(cases) == 1 and cases[0]["fields"]["title"] == "原标题"
    # 跳过：冲突行跳过，新行导入
    r = client.post("/api/import?conflict=skip", files={"file": ("a.xlsx", data2)})
    assert r.json()["skipped"] == 1 and r.json()["imported"]["api"] == 1
    cases = {c["case_uid"]: c for c in client.get("/api/cases/api").json()}
    assert cases["c1"]["fields"]["title"] == "原标题" and "c2" in cases
    # 覆盖
    r = client.post("/api/import?conflict=overwrite", files={"file": ("a.xlsx", data2)})
    assert r.json()["overwritten"] == 2
    cases = {c["case_uid"]: c for c in client.get("/api/cases/api").json()}
    assert cases["c1"]["fields"]["title"] == "新标题"


def test_excel_round_trip_still_lossless(client):
    data = _api_xlsx([
        {"id": "r1", "feature": "模块A", "story": "场景1", "order": 1,
         "title": "往返", "method": "post", "path": "/x", "reruns": 2,
         "is_mock": False, "is_true": True},
        {"id": 1002, "feature": "模块B", "story": "场景2", "order": 2,
         "title": "数字编号", "method": "get", "path": "/y",
         "expected": 200, "is_true": False}])
    client.post("/api/import", files={"file": ("a.xlsx", data)})
    exported = client.get("/api/export/api").content
    def cells(raw):
        wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
        rows = [[(type(c).__name__, c) for c in row]
                for row in wb["Sheet1"].iter_rows(values_only=True)]
        wb.close()
        while rows and all(v is None for _, v in rows[-1]):
            rows.pop()
        return rows
    assert cells(exported) == cells(data)


# --- 20 多项目 ---------------------------------------------------------------------
def test_multi_project_isolation(client, echo_server):
    make_env(client, echo_server)
    make_api_case(client, "p1")
    proj = client.post("/api/projects", json={"name": "项目二"}).json()
    assert client.post("/api/projects", json={"name": "项目二"}).status_code == 409
    # 项目二同名环境、同编号用例互不冲突
    make_env(client, echo_server, project_id=proj["id"])
    r = client.post("/api/cases/api", json={
        "fields": {"id": "p1", "feature": "登录", "story": "正常", "title": "二的用例",
                   "method": "get", "path": "/a", "is_true": True},
        "project_id": proj["id"]})
    assert r.status_code == 200, r.text
    assert len(client.get("/api/cases/api").json()) == 1
    assert len(client.get(f"/api/cases/api?project_id={proj['id']}").json()) == 1
    assert client.get(f"/api/cases/api?project_id={proj['id']}").json()[0][
        "fields"]["title"] == "二的用例"
    assert len(client.get(f"/api/environments?project_id={proj['id']}").json()) == 1
    # 套件按项目隔离
    client.post("/api/suites", json={"name": "二套件", "kind": "api",
                                     "project_id": proj["id"]})
    assert client.get("/api/suites").json() == []
    assert len(client.get(f"/api/suites?project_id={proj['id']}").json()) == 1
    # 非空项目不可删；默认项目不可删
    assert client.delete(f"/api/projects/{proj['id']}").status_code == 409
    default = client.get("/api/projects").json()[0]
    assert client.delete(f"/api/projects/{default['id']}").status_code == 409
    empty = client.post("/api/projects", json={"name": "空项目"}).json()
    assert client.delete(f"/api/projects/{empty['id']}").json()["ok"]


# --- 23 备份/恢复 -------------------------------------------------------------------
def test_backup_export_import(client, echo_server):
    make_env(client, echo_server, db_host="db.example", db_password="real-pw")
    case = make_api_case(client, "bk1")
    client.post("/api/variables", json={"name": "plain", "value": "v1"})
    client.post("/api/variables", json={"name": "sec", "value": "s3cret",
                                        "is_secret": True})
    client.post("/api/suites", json={"name": "备份套件", "kind": "api",
                                     "api_case_ids": [case["id"]]})
    client.post("/api/mock-rules", json={"method": "GET", "path": "/m",
                                         "body": '{"code":200}'})
    backup = client.get("/api/backup/export").json()
    text = json.dumps(backup, ensure_ascii=False)
    assert "real-pw" not in text and "s3cret" not in text  # 脱敏
    # 恢复为新项目
    r = client.post("/api/backup/import", json={"backup": backup}).json()
    assert r["restored"][0]["api_cases"] == 1
    assert any("脱敏" in w for w in r["warnings"])
    new_pid = r["restored"][0]["project_id"]
    assert len(client.get(f"/api/cases/api?project_id={new_pid}").json()) == 1
    suites = client.get(f"/api/suites?project_id={new_pid}").json()
    assert suites[0]["resolved_api_count"] == 1  # 套件勾选按 uid 重映射
    assert len(client.get(f"/api/mock-rules?project_id={new_pid}").json()) == 1
    variables = {v["name"]: v for v in
                 client.get(f"/api/variables?project_id={new_pid}").json()}
    assert variables["plain"]["value"] == "v1"
    # 覆盖恢复同名项目
    r = client.post("/api/backup/import",
                    json={"backup": backup, "mode": "overwrite"}).json()
    assert r["restored"][0]["name"] == "默认项目"
    assert len(client.get("/api/cases/api").json()) == 1
    assert client.post("/api/backup/import",
                       json={"backup": {"format": "x"}}).status_code == 422


# --- 8 Redis 工具 -------------------------------------------------------------------
class FakeRedis:
    def ping(self):
        return True
    def info(self, section):
        return {"redis_version": "7.2.0"}
    def scan_iter(self, match="*", count=100):
        return iter(["user:1", "user:2", "counter"])
    def type(self, key):
        return "string" if key != "counter" else "hash"
    def ttl(self, key):
        return 3600
    def get(self, key):
        return "value-of-" + key


def test_redis_tool_with_fake_client(client, monkeypatch):
    r = client.post("/api/tools/redis/test").json()
    assert r["ok"] is False and "未配置" in r["message"]
    cfg = client.put("/api/tools/redis-config", json={
        "redis_host": "127.0.0.1", "redis_port": 6379, "redis_db": 0,
        "redis_password": "redis-pw"}).json()
    assert cfg["redis_password"] == "******"
    monkeypatch.setattr(main_mod, "REDIS_CLIENT_FACTORY", lambda config: FakeRedis())
    r = client.post("/api/tools/redis/test").json()
    assert r["ok"] and r["redis_version"] == "7.2.0"
    r = client.post("/api/tools/redis/keys", json={"pattern": "user:*"}).json()
    assert r["ok"] and len(r["keys"]) == 3
    assert r["keys"][0]["value_preview"] == "value-of-user:1"
    # 连接失败如实报错且不泄密码
    def boom(config):
        raise ConnectionError("refused redis-pw")
    monkeypatch.setattr(main_mod, "REDIS_CLIENT_FACTORY", boom)
    r = client.post("/api/tools/redis/test").json()
    assert r["ok"] is False and "redis-pw" not in r["message"]


# --- 11 趋势 + 19 操作日志 ------------------------------------------------------------
def test_trend_and_operation_logs(client, echo_server):
    make_env(client, echo_server)
    case = make_api_case(client, "t1")
    client.put(f"/api/cases/api/{case['id']}",
               json={"fields": {"title": "改名"}})
    for _ in range(2):
        run = client.post("/api/runs", json={"case_ids": [case["id"]],
                                             "env_name": "test"}).json()
        wait_run(client, run["id"])
    dash = client.get("/api/dashboard").json()
    assert len(dash["trend"]) == 2
    assert dash["trend"][0]["pass_rate"] == 100.0
    assert dash["trend"][0]["duration_ms"] is not None
    logs = client.get("/api/operation-logs").json()
    actions = {(log["entity_type"], log["action"]) for log in logs}
    assert ("api_case", "create") in actions
    assert ("api_case", "update") in actions
    assert ("environment", "create") in actions
    only_cases = client.get("/api/operation-logs?entity_type=api_case").json()
    assert all(log["entity_type"] == "api_case" for log in only_cases)


# --- 22 CI 触发 ---------------------------------------------------------------------
def test_ci_trigger(client, echo_server):
    make_env(client, echo_server)
    make_api_case(client, "ci1")
    suite = client.post("/api/suites", json={
        "name": "CI套件", "kind": "api", "features": ["登录"]}).json()
    # 未生成 token
    assert client.post("/api/ci/run", json={"suite_id": suite["id"]}).status_code == 403
    gen = client.post("/api/tools/ci-token/generate").json()
    token = gen["token"]
    status = client.get("/api/tools/ci-token").json()
    assert status["configured"] and token not in json.dumps(status)
    assert client.post("/api/ci/run", json={"suite_id": suite["id"]},
                       headers={"X-CI-Token": "wrong"}).status_code == 401
    r = client.post("/api/ci/run", json={"suite_id": suite["id"]},
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    run = wait_run(client, r.json()["run_id"])
    assert run["trigger"] == "ci" and run["passed"] == 1
    client.delete("/api/tools/ci-token")
    assert client.post("/api/ci/run", json={"suite_id": suite["id"]},
                       headers={"X-CI-Token": token}).status_code == 403


# --- 20 旧库自动迁移 -------------------------------------------------------------------
def test_old_db_migration(tmp_path):
    """FastAPI 二期旧库（旧表结构）用 migrate 接入 Django：
    缺表缺列自动补齐（含三期与多用户表），旧数据无损。"""
    import subprocess
    import sys
    db_path = tmp_path / "old.db"
    conn = sqlite3.connect(db_path)
    conn.executescript("""
    CREATE TABLE projects (id INTEGER PRIMARY KEY, name VARCHAR(120) UNIQUE,
        sheet_order JSON, extra_sheets JSON);
    CREATE TABLE api_cases (id INTEGER PRIMARY KEY, project_id INTEGER,
        case_uid VARCHAR(120), sheet VARCHAR(120), row_order INTEGER,
        fields JSON, raw JSON, edited JSON);
    CREATE TABLE ui_cases (id INTEGER PRIMARY KEY, project_id INTEGER,
        case_uid VARCHAR(120), sheet VARCHAR(120), row_order INTEGER,
        fields JSON, raw JSON, edited JSON);
    CREATE TABLE ui_steps (id INTEGER PRIMARY KEY, case_id INTEGER,
        row_order INTEGER, fields JSON, raw JSON, edited JSON);
    CREATE TABLE environments (id INTEGER PRIMARY KEY, name VARCHAR(60) UNIQUE,
        base_url VARCHAR(300), mock_url VARCHAR(300), db_host VARCHAR(200),
        db_port INTEGER, db_name VARCHAR(120), db_user VARCHAR(120),
        db_password VARCHAR(200));
    CREATE TABLE runs (id INTEGER PRIMARY KEY, kind VARCHAR(20), env_name VARCHAR(60),
        status VARCHAR(20), total INTEGER, passed INTEGER, failed INTEGER,
        skipped INTEGER, log TEXT, concurrency INTEGER, warning TEXT,
        notification_log TEXT, created_at TIMESTAMP, finished_at TIMESTAMP);
    CREATE TABLE run_results (id INTEGER PRIMARY KEY, run_id INTEGER,
        case_uid VARCHAR(120), title VARCHAR(300), status VARCHAR(20),
        duration_ms INTEGER, detail TEXT, seq INTEGER, steps JSON,
        screenshot VARCHAR(300));
    CREATE TABLE notify_config (id INTEGER PRIMARY KEY,
        dingtalk_enabled BOOLEAN, dingtalk_webhook VARCHAR(500),
        dingtalk_secret VARCHAR(200), wechat_enabled BOOLEAN,
        wechat_webhook VARCHAR(500), email_enabled BOOLEAN, smtp_host VARCHAR(200),
        smtp_port INTEGER, smtp_user VARCHAR(200), smtp_password VARCHAR(200),
        smtp_use_ssl BOOLEAN, smtp_use_tls BOOLEAN, email_from VARCHAR(200),
        email_recipients VARCHAR(500), report_link VARCHAR(500));
    INSERT INTO projects VALUES (1, '默认项目', '[]', '[]');
    INSERT INTO api_cases VALUES (1, 1, 'old1', 'Sheet1', 3,
        '{"id":"old1","title":"旧用例"}', '{"cells":{}}', '[]');
    INSERT INTO environments VALUES (1, 'test', 'http://old', '', '', 3306, '', '', '');
    INSERT INTO runs VALUES (1, 'api', 'test', 'finished', 1, 1, 0, 0, '', 1, '', '',
        '2026-12-28 10:00:00', '2026-12-28 10:00:01');
    """)
    conn.commit(); conn.close()
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}",
           "DISABLE_SCHEDULER": "1"}
    backend = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [sys.executable, "manage.py", "migrate", "--noinput"],
        cwd=backend, env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    conn = sqlite3.connect(db_path)
    title = conn.execute(
        "SELECT json_extract(fields, '$.title') FROM api_cases").fetchone()[0]
    assert title == "旧用例"
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"suites", "schedules", "global_variables", "mock_rules",
            "operation_logs", "platform_config", "user_profiles",
            "project_members", "api_tokens", "auth_user"} <= tables
    env_cols = {r[1] for r in conn.execute("PRAGMA table_info(environments)")}
    assert "project_id" in env_cols
    conn.close()
