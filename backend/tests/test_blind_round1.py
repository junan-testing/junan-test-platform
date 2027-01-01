"""盲审第一轮后端修复回归：extract_text / 工具校验 / 用户 / 引用 /
导入复杂字段 / 定时防重叠 / Mock 命中日志。"""
import io
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import openpyxl
import pytest

from app.excel_io import (API_FIELDS, API_HEADERS, KEYWORD_INFO, UI_FIELDS,
                          UI_HEADERS, parse_workbook)
from app.field_guide import KEYWORD_STEP_GUIDE
from app.ui_runner import StepError, UiKeywords
from core.models import (ApiCase, OperationLog, Project, Run, Schedule,
                         Suite, UiCase, UiStep)
from core.views import run_due_schedules

ENV = SimpleNamespace(name="test", base_url="http://example.test")


class _Element:
    text = "订单号 A-100"

    def get_attribute(self, name):
        return {"data-id": "42"}.get(name)


class _Driver:
    def find_element(self, by, value):
        return _Element()

    def find_elements(self, by, value):
        return [_Element()]


def _kw(variables):
    return UiKeywords(_Driver(), ENV, variables, find_timeout=0.1,
                      sleep=lambda s: None)


def _step(keyword, data):
    return {"step_num": 1, "step_name": "提取", "keyword": keyword,
            "by": "xpath", "value": "//div", "data": data, "index": None}


# --- D-2 extract_text -------------------------------------------------------
def test_extract_text_keyword_registered_and_guide():
    assert len(KEYWORD_INFO) == 34
    assert KEYWORD_INFO["extract_text"][0] in ("操作", "业务")
    assert "文本" in KEYWORD_INFO["extract_text"][1]
    assert "变量" in KEYWORD_INFO["extract_text"][1]
    assert "属性" in KEYWORD_INFO["get_attribute"][1]
    guide = {g["keyword"]: g for g in KEYWORD_STEP_GUIDE}
    assert guide["extract_text"]["needs_locator"] is True
    assert "text" in guide["extract_text"]["data"]["example"]


def test_extract_text_text_human_and_attribute():
    variables = {}
    kw = _kw(variables)
    kw.extract_text(_step("extract_text", "{'order_no': 'text'}"))
    assert variables["order_no"] == "订单号 A-100"
    kw.extract_text(_step("extract_text", "{'order_text': '文本'}"))
    assert variables["order_text"] == "订单号 A-100"
    kw.extract_text(_step("extract_text", "{'row_id': 'data-id'}"))
    assert variables["row_id"] == "42"
    kw.get_attribute(_step("get_attribute", "{'row_id2': 'data-id'}"))
    assert variables["row_id2"] == "42"


def test_extract_variable_name_validation():
    kw = _kw({})
    for keyword in ("extract_text", "get_attribute"):
        with pytest.raises(StepError, match="变量名"):
            kw.__getattribute__(keyword)(
                _step(keyword, "{'1bad-name': 'text'}"))


def test_extract_text_in_keyword_list_api(client):
    data = client.get("/api/tools/keywords").json()
    assert data["total"] == 34
    names = {k["name"]: k for k in data["keywords"]}
    assert "文本" in names["extract_text"]["description"]
    assert "reference_count" in names["extract_text"]
    assert names["extract_text"]["reference_count"] == 0


# --- D-3 工具校验 -------------------------------------------------------------
def test_notify_validation(client):
    bad = client.put("/api/tools/notify-config", json={
        "dingtalk_webhook": "not-a-url"})
    assert bad.status_code == 422 and "dingtalk_webhook" in bad.json()["detail"]
    bad = client.put("/api/tools/notify-config", json={
        "email_recipients": "a@example.com,不是邮箱"})
    assert bad.status_code == 422 and "email_recipients" in bad.json()["detail"]
    bad = client.put("/api/tools/notify-config", json={
        "smtp_host": "https://smtp.example.com"})
    assert bad.status_code == 422 and "smtp_host" in bad.json()["detail"]
    bad = client.put("/api/tools/notify-config", json={"smtp_port": 70000})
    assert bad.status_code == 422 and "smtp_port" in bad.json()["detail"]
    bad = client.put("/api/tools/notify-config", json={
        "email_enabled": True, "smtp_host": "", "email_recipients": ""})
    assert bad.status_code == 422 and "smtp_host" in bad.json()["detail"]
    ok = client.put("/api/tools/notify-config", json={
        "dingtalk_enabled": True,
        "dingtalk_webhook": "https://oapi.dingtalk.com/robot/send?access_token=x",
        "smtp_host": "smtp.example.com", "smtp_port": 465,
        "email_from": "bot@example.com",
        "email_recipients": "a@example.com,b@example.com"})
    assert ok.status_code == 200, ok.text


def test_redis_validation(client):
    for body, field in (({"redis_host": "http://127.0.0.1"}, "redis_host"),
                        ({"redis_host": "127.0.0.1", "redis_port": 0},
                         "redis_port"),
                        ({"redis_host": "127.0.0.1", "redis_port": "abc"},
                         "redis_port"),
                        ({"redis_host": "127.0.0.1", "redis_db": 16},
                         "redis_db"),
                        ({"redis_host": "127.0.0.1", "redis_db": -1},
                         "redis_db")):
        r = client.put("/api/tools/redis-config", json=body)
        assert r.status_code == 422 and field in r.json()["detail"], body
    ok = client.put("/api/tools/redis-config", json={
        "redis_host": "127.0.0.1", "redis_port": 6379, "redis_db": 2})
    assert ok.status_code == 200 and ok.json()["redis_db"] == 2


def test_mock_rule_validation(client):
    cases = [
        ({"method": "FETCH", "path": "/a"}, "method"),
        ({"method": 123, "path": "/a"}, "method"),
        ({"method": "GET", "path": ""}, "path"),
        ({"method": "GET", "path": "/a b"}, "path"),
        ({"method": "GET", "path": "/a", "status_code": "abc"}, "status_code"),
        ({"method": "GET", "path": "/a", "status_code": 99}, "status_code"),
        ({"method": "GET", "path": "/a", "delay_ms": -1}, "delay_ms"),
        ({"method": "GET", "path": "/a", "delay_ms": "x"}, "delay_ms"),
        ({"method": "GET", "path": "/a", "headers": ["x"]}, "headers"),
        ({"method": "GET", "path": "/a", "body": "{'code':200}"}, "body"),
        ({"method": "GET", "path": "/a", "body": "[1,"}, "body"),
    ]
    for body, field in cases:
        r = client.post("/api/mock-rules", json=body)
        assert r.status_code == 422 and field in r.json()["detail"], body
    # 纯文本 body 与合法 JSON 都可
    assert client.post("/api/mock-rules", json={
        "method": "GET", "path": "/plain", "body": "hello"}).status_code == 200
    assert client.post("/api/mock-rules", json={
        "method": "GET", "path": "/json", "body": '{"code":200}',
        "headers": {"x-a": "1"}}).status_code == 200


def test_environment_validation_and_duplicate(client):
    bad = client.post("/api/environments", json={
        "name": "bad", "base_url": "example.com"})
    assert bad.status_code == 422 and "base_url" in bad.json()["detail"]
    bad = client.post("/api/environments", json={
        "name": "bad", "mock_url": "ftp://x"})
    assert bad.status_code == 422 and "mock_url" in bad.json()["detail"]
    bad = client.post("/api/environments", json={
        "name": "bad", "db_port": 99999})
    assert bad.status_code == 422 and "db_port" in bad.json()["detail"]
    env = client.post("/api/environments", json={
        "name": "test", "base_url": "https://example.com",
        "mock_url": "builtin", "db_port": 3306}).json()
    assert env["mock_url"] == "builtin"
    other = client.post("/api/environments", json={"name": "staging"}).json()
    dup = client.put(f"/api/environments/{other['id']}", json={"name": "test"})
    assert dup.status_code == 409 and "test" in dup.json()["detail"]


# --- D-1/D-5 用户 -------------------------------------------------------------
def test_create_user_with_project_and_role(client):
    project = Project.objects.create(name="盲审项目")
    created = client.post("/api/users", json={
        "username": "newbie", "password": "test-pass-123",
        "email": "newbie@example.com", "role": "editor",
        "project_id": project.id, "project_role": "readonly"})
    assert created.status_code == 200, created.text
    data = created.json()
    assert data["email"] == "newbie@example.com"
    assert data["project_id"] == project.id
    assert data["project_role"] == "readonly"
    assert data["projects"][0]["project_name"] == "盲审项目"
    bad = client.post("/api/users", json={
        "username": "ghost", "password": "test-pass-123",
        "project_id": 99999})
    assert bad.status_code == 404 and "项目" in bad.json()["detail"]
    bad = client.post("/api/users", json={
        "username": "ghost2", "password": "test-pass-123",
        "email": "not-email"})
    assert bad.status_code == 422 and "email" in bad.json()["detail"]


def test_user_optimistic_check_and_role_audit(client):
    created = client.post("/api/users", json={
        "username": "member", "password": "test-pass-123",
        "role": "editor"}).json()
    conflict = client.put(f"/api/users/{created['id']}", json={
        "role": "readonly", "expected_role": "admin"})
    assert conflict.status_code == 409
    assert "已被他人修改" in conflict.json()["detail"]
    conflict = client.put(f"/api/users/{created['id']}", json={
        "is_active": False, "expected_is_active": False})
    assert conflict.status_code == 409
    ok = client.put(f"/api/users/{created['id']}", json={
        "role": "readonly", "expected_role": "editor",
        "expected_is_active": True})
    assert ok.status_code == 200 and ok.json()["role"] == "readonly"
    log = OperationLog.objects.filter(entity_type="user",
                                      entity_id=str(created["id"]),
                                      action="role_change").first()
    assert log is not None and log.project_id is None
    assert "editor -> readonly" in log.detail


def test_last_admin_protection(client):
    # client.user 是唯一管理员（超级管理员）
    demote = client.put(f"/api/users/{client.user.id}",
                        json={"role": "editor"})
    assert demote.status_code == 422
    assert "最后一个管理员" in demote.json()["detail"]
    deactivate = client.put(f"/api/users/{client.user.id}",
                            json={"is_active": False})
    assert deactivate.status_code == 422
    assert "最后一个管理员" in deactivate.json()["detail"]
    delete = client.delete(f"/api/users/{client.user.id}")
    assert delete.status_code == 422
    assert "最后一个管理员" in delete.json()["detail"]
    # 有第二个管理员后，降级普通管理员放行
    second = client.post("/api/users", json={
        "username": "admin2", "password": "test-pass-123",
        "role": "admin"}).json()
    ok = client.put(f"/api/users/{second['id']}", json={"role": "editor"})
    assert ok.status_code == 200


# --- D-4/D-9/D-10/D-8 引用与重复 ------------------------------------------------
def test_variable_references(client):
    project = client.project
    ApiCase.objects.create(
        project=project, case_uid="api_1", sheet="Sheet1", row_order=3,
        fields={"title": "登录", "path": "/login/{{tenant}}",
                "headers": '{"x-token":"{{token}}"}',
                "jsonExData": '{"token":"token"}'})
    ui = UiCase.objects.create(
        project=project, case_uid="ui_1", sheet="Sheet1", row_order=3,
        fields={"title": "查单"})
    UiStep.objects.create(case=ui, row_order=3, fields={
        "step_num": 1, "keyword": "extract_text", "by": "xpath",
        "value": "//div", "data": "{'order_no': 'text'}"})
    UiStep.objects.create(case=ui, row_order=4, fields={
        "step_num": 2, "keyword": "input", "by": "xpath",
        "value": "//input", "data": "{{order_no}}"})
    for name in ("token", "order_no", "tenant", "unused_var"):
        client.post("/api/variables", json={"name": name, "value": "v"})
    variables = {v["name"]: v for v in client.get("/api/variables").json()}
    # token：headers 引用 + jsonExData 提取目标
    assert variables["token"]["reference_count"] == 2
    usages = {r["usage"] for r in variables["token"]["references"]}
    assert usages == {"引用", "提取目标"}
    # order_no：extract_text 提取目标 + 下一步引用
    assert variables["order_no"]["reference_count"] == 2
    assert variables["tenant"]["reference_count"] == 1
    assert variables["unused_var"]["reference_count"] == 0
    assert variables["unused_var"]["references"] == []


def test_variable_duplicate_specific_error(client):
    client.post("/api/variables", json={"name": "token", "value": "1"})
    dup = client.post("/api/variables", json={"name": "token", "value": "2"})
    assert dup.status_code == 409
    assert "token" in dup.json()["detail"] and "全局" in dup.json()["detail"]


def test_datasource_delete_blocked_by_reference(client):
    env = client.post("/api/environments", json={
        "name": "test", "base_url": "https://example.com",
        "db_host": "127.0.0.1", "db_port": 3306,
        "db_name": "main_db", "db_user": "u"}).json()
    ds = env["datasources"][0]
    ApiCase.objects.create(
        project=client.project, case_uid="api_ds", sheet="Sheet1",
        row_order=3,
        fields={"title": "查库",
                "sql_check": f"/*ds:{ds['name']}*/ select 1",
                "sql_expected": "1"})
    blocked = client.delete(f"/api/datasources/{ds['id']}")
    assert blocked.status_code == 409
    assert "引用" in blocked.json()["detail"]


# --- P-1/P-2 导入复杂字段 -------------------------------------------------------
def _api_workbook(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(API_HEADERS)
    ws.append(API_FIELDS)
    for row in rows:
        ws.append([row.get(f) for f in API_FIELDS])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _api_row(**overrides):
    row = {"id": "case_0001", "feature": "登录", "story": "正常",
           "order": 1, "title": "登录", "method": "post",
           "path": "/auth/login", "check": "code", "expected": 200,
           "is_true": True}
    row.update(overrides)
    return row


def test_import_check_expected_validation():
    bad_rows = [
        (_api_row(check='{"status_code":}'), "check"),
        (_api_row(check='{"status_code":"abc"}'), "check"),
        (_api_row(check='{"type":({"check_name":"code","check_type":money},)}'),
         "check"),
        (_api_row(check="!!!"), "check"),
        (_api_row(check="status_code", expected="abc"), "expected"),
        (_api_row(check="code", expected="200.5.1"), "expected"),
        (_api_row(check="code", expected='{"a":}'), "expected"),
        (_api_row(check="code", expected=None), "expected"),
    ]
    for row, col in bad_rows:
        parsed = parse_workbook(_api_workbook([row]))
        assert parsed["api_cases"] == [], row
        errors = [e for e in parsed["errors"] if e["col"] == col]
        assert errors and errors[0]["sheet"] == "Sheet1" \
            and errors[0]["row"] == 3, (row, parsed["errors"])


def test_import_dict_fields_validation():
    for field in ("headers", "params", "data", "json", "files",
                  "jsonExData", "sqlExData", "reExData"):
        parsed = parse_workbook(_api_workbook([_api_row(**{field: '{"a":}'})]))
        assert parsed["api_cases"] == [], field
        assert any(e["col"] == field for e in parsed["errors"]), field
    parsed = parse_workbook(_api_workbook([_api_row(headers="[1,2]")]))
    assert any(e["col"] == "headers" for e in parsed["errors"])


def test_import_legacy_seed_formats_still_ok():
    """真实种子写法不误杀：多重断言元组/裸类型、函数调用、{{变量}}、单引号。"""
    rows = [
        _api_row(
            id="captcha_0001", method="get", path="/auth/captcha",
            check='{"status_code":200,"code":200,'
                  '"str":("data:image/jpeg;base64","success"),'
                  '"type":({"check_name":"code","check_type":int,"index":0},)}',
            expected=None, jsonExData='{"sn":"sn","image":"image"}'),
        _api_row(
            id="login_0001",
            data='{"username":"u","sn":get_res_sn_text()["sn"],'
                 '"captcha":get_res_sn_text()["text"]}',
            headers='{"x-auth-token":"{{token}}"}',
            jsonExData='{"token":"token"}'),
        _api_row(id="list_0001", method="get", path="/list",
                 params='{"id":{{ck_id}}}',
                 reExData='{"ck_id":r"\'id\': \'(.*?)\'"}'),
        _api_row(id="contains_0001", check="contains", expected="success"),
        _api_row(id="text_0001", check="msg", expected="操作成功"),
    ]
    parsed = parse_workbook(_api_workbook(rows))
    assert parsed["errors"] == [], parsed["errors"]
    assert len(parsed["api_cases"]) == len(rows)


def test_import_ui_extract_text_and_bad_data():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(UI_HEADERS)
    ws.append(UI_FIELDS)
    ws.append(["ui_0001", "仓库", "查询", "提取单号", 1, "提取",
               "extract_text", "xpath", "//div", "{'order_no': 'text'}",
               None, True])
    ws.append([None, None, None, None, 2, "坏数据", "extract_text",
               "xpath", "//div", "{'order_no': }", None, None])
    buf = io.BytesIO()
    wb.save(buf)
    parsed = parse_workbook(buf.getvalue())
    assert len(parsed["ui_cases"]) == 1
    assert len(parsed["ui_cases"][0]["steps"]) == 1
    assert any(e["col"] == "data" and e["row"] == 4
               for e in parsed["errors"])


# --- D-11 定时防重叠 --------------------------------------------------------------
def test_schedule_overlap_skipped_and_out_fields(client):
    suite = Suite.objects.create(project=client.project, name="定时套件",
                                 kind="api", env_name="test")
    sch = Schedule.objects.create(
        suite=suite, cron_expr="*/5 * * * *", enabled=True,
        next_run_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    running = Run.objects.create(project=client.project, suite_id=suite.id,
                                 trigger="schedule", status="running",
                                 kind="api", env_name="test")
    assert run_due_schedules() == []
    log = OperationLog.objects.filter(entity_type="schedule",
                                      entity_id=str(sch.id),
                                      action="trigger_skipped").first()
    assert log is not None and f"#{running.id}" in log.detail
    out = client.get("/api/schedules").json()[0]
    assert out["timezone"] == "服务器本地时区"
    assert out["overlap_policy"] == "跳过重叠"
    assert out["last_skipped_at"] and "跳过" in out["last_skip_reason"]
    assert out["next_run_at"]  # 下次时刻已推进，不卡在过去


# --- D-6 Mock 命中日志 --------------------------------------------------------------
def test_mock_hit_count_and_last_hit(client):
    rule = client.post("/api/mock-rules", json={
        "name": "用户", "method": "GET", "path": "/user/{id}",
        "body": '{"code":200}'}).json()
    assert rule["hit_count"] == 0 and rule["last_hit_at"] is None
    assert client.get("/mock/user/1").status_code == 200
    assert client.get("/mock/user/2").status_code == 200
    assert client.get("/mock/nope").status_code == 404
    rules = client.get("/api/mock-rules").json()
    assert rules[0]["hit_count"] == 2
    assert rules[0]["last_hit_at"]
    log = OperationLog.objects.filter(entity_type="mock_rule",
                                      entity_id=str(rule["id"]),
                                      action="hit").order_by("-id").first()
    assert log is not None and "GET /user/2" in log.entity_name
    assert "命中规则" in log.detail


# --- 普通人易懂性补充：不静默改写 / 变量命名建议 ---------------------------------
def test_no_silent_rewrite_and_naming_suggestion(client):
    bad = client.post("/api/variables", json={
        "name": "订单号", "value": "1"})
    assert bad.status_code == 422 and "order_no" in bad.json()["detail"]
    bad = client.post("/api/variables", json={
        "name": "token", "value": "1", "scope": "everywhere"})
    assert bad.status_code == 422 and "scope" in bad.json()["detail"]
    env = client.post("/api/environments", json={
        "name": "test", "base_url": "https://example.com"}).json()
    bad = client.post(f"/api/environments/{env['id']}/datasources", json={
        "name": "订单库", "db_type": "oracle", "host": "127.0.0.1"})
    assert bad.status_code == 422 and "db_type" in bad.json()["detail"]
    parsed = parse_workbook(_api_workbook([
        _api_row(jsonExData='{"订单号":"order_no"}')]))
    assert parsed["api_cases"] == []
    assert any(e["col"] == "jsonExData" and "order_no" in e["message"]
               for e in parsed["errors"])
