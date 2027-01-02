"""第2轮盲审后端回归：保存校验/引用完整性/计数日志/Python 引用。

对应报告条目 D-1~D-9、P-5、P-7、附录 P-1/P-2/P-3（后端部分）。
警告类问题（未定义变量/重名/多来源/未定义或停用函数）保存成功但
响应带 warnings 且操作日志留痕；硬错误字段级中文拦截不落库。
"""
import ast

from core.models import ApiCase, OperationLog, Suite


def _api(client, title="用例", **fields):
    body = {"feature": "登录", "story": "登录", "title": title,
            "method": "post", "path": "/auth/login", "is_true": True}
    body.update(fields)
    return client.post("/api/cases/api/create", json={"fields": body})


# D-1 非法 JSON 请求体保存拦截（字段级中文）
def test_d1_illegal_json_body_blocked(client):
    r = _api(client, json='{"username":}')
    assert r.status_code == 422, r.text
    assert r.json()["field"] == "json" and "JSON 请求体" in r.json()["detail"]
    assert ApiCase.objects.count() == 0
    # 合法 JSON / 模板变量 / 单引号字面量（存量 Excel 写法）放行
    assert _api(client, title="a", json='{"username": "admin"}').status_code == 200
    assert _api(client, title="b", json='{"token": "{{token}}"}').status_code == 200
    assert _api(client, title="c", json="{'username': 'admin'}").status_code == 200
    # 更新时改成非法 JSON 同样拦截且不落库
    case = _api(client, title="d").json()
    r = client.put(f"/api/cases/api/{case['id']}",
                   json={"fields": {"json": '{"x":}'}})
    assert r.status_code == 422 and r.json()["field"] == "json"
    assert ApiCase.objects.get(id=case["id"]).fields.get("json") in (None, "")


# D-2 非法 URL/路径拦截
def test_d2_illegal_path_blocked(client):
    for bad in ("ht tp://bad url%%", "/auth login", "/x%%",
                "ftp://example.com/x", "https://example.com/auth/login"):
        r = _api(client, path=bad)
        assert r.status_code == 422, (bad, r.text)
        assert r.json()["field"] == "path" and "接口地址" in r.json()["detail"]
    assert ApiCase.objects.count() == 0
    assert _api(client, path="/login/{{tenant}}").status_code == 200
    assert _api(client, title="编码", path="/search?q=a%20b").status_code == 200


# D-3 未定义变量：保存警告 + 日志留痕；已定义不警告
def test_d3_undefined_variable_warning_and_log(client):
    r = _api(client, headers="{'x-d-test': '{{D_not_exist}}'}")
    assert r.status_code == 200, r.text
    warnings = r.json()["warnings"]
    assert any(w["type"] == "undefined_variable" and w["name"] == "D_not_exist"
               and "未定义" in w["message"] for w in warnings)
    log = OperationLog.objects.filter(entity_type="api_case",
                                      action="create").latest("id")
    assert "D_not_exist" in log.detail  # 强制保存留痕
    client.post("/api/variables", json={"name": "known_var", "value": "1"})
    r = _api(client, title="已定义", headers="{'x': '{{known_var}}'}")
    assert not any(w["type"] == "undefined_variable"
                   for w in r.json()["warnings"])


# D-4 删除被套件引用用例：阻止并列套件；确认后删除且清理悬空引用
def test_d4_delete_case_referenced_by_suite(client):
    case = _api(client).json()
    suite = client.post("/api/suites", json={
        "name": "回归套件", "kind": "api",
        "api_case_ids": [case["id"]]}).json()
    r = client.delete(f"/api/cases/api/{case['id']}/delete")
    assert r.status_code == 409, r.text
    assert "回归套件" in r.json()["detail"]
    assert r.json()["suites"][0]["name"] == "回归套件"
    assert ApiCase.objects.filter(id=case["id"]).exists()
    r = client.request("delete", f"/api/cases/api/{case['id']}/delete",
                       json_body={"confirm": True})
    assert r.status_code == 200, r.text
    suite_after = Suite.objects.get(id=suite["id"])
    assert case["id"] not in (suite_after.api_case_ids or [])  # 无悬空引用
    out = client.get("/api/suites").json()[0]
    assert out["case_count"] == 0 and out["missing_api_case_ids"] == []


# P-5 空数据源不保存假数据；非法 webhook 字段级错误
def test_p5_empty_datasource_and_webhook_field_error(client):
    env = client.post("/api/environments", json={
        "name": "test", "base_url": "https://example.com"}).json()
    r = client.post(f"/api/environments/{env['id']}/datasources", json={})
    assert r.status_code == 422 and r.json()["field"] == "name"
    r = client.post(f"/api/environments/{env['id']}/datasources",
                    json={"name": "order"})
    assert r.status_code == 422 and r.json()["field"] == "host", r.text
    r = client.post(f"/api/environments/{env['id']}/datasources",
                    json={"name": "order", "host": "127.0.0.1"})
    assert r.status_code == 422 and r.json()["field"] == "db_name", r.text
    listed = client.get(f"/api/environments/{env['id']}/datasources").json()
    assert listed == []  # 没有 order/127.0.0.1/order_db 假数据
    r = client.put("/api/tools/notify-config",
                   json={"dingtalk_webhook": "not-a-url"})
    assert r.status_code == 422
    assert r.json()["field"] == "dingtalk_webhook"
    assert "钉钉" in r.json()["detail"]


# D-5 空期望断言不静默丢弃
def test_d5_empty_expected_assertion_blocked(client):
    r = client.post("/api/cases/api/create", json={
        "fields": {"feature": "登录", "title": "空断言", "method": "post",
                   "path": "/auth/login"},
        "easy": {"assertions": [{"type": "code", "value": "200"},
                                {"type": "field_equals", "field": "msg",
                                 "value": ""}]}})
    assert r.status_code == 422, r.text
    assert r.json()["field"] == "assertions" and "期望值" in r.json()["detail"]
    assert ApiCase.objects.count() == 0
    # 全空占位行不算断言，放行
    r = client.post("/api/cases/api/create", json={
        "fields": {"feature": "登录", "title": "占位行", "method": "post",
                   "path": "/auth/login"},
        "easy": {"assertions": [{"type": "", "value": ""},
                                {"type": "code", "value": "200"}]}})
    assert r.status_code == 200, r.text


# D-6 字符串类型不漂移（后端组装）：captcha=1234 保持字符串
def test_d6_string_value_not_coerced_to_number(client):
    r = client.post("/api/cases/api/create", json={
        "fields": {"feature": "登录", "title": "验证码", "method": "post",
                   "path": "/auth/login"},
        "easy": {"data": [{"key": "captcha", "value": "1234"},
                          {"key": "page", "value": 2, "type": "string"}]}})
    assert r.status_code == 200, r.text
    data = ast.literal_eval(r.json()["fields"]["data"])
    assert data == {"captcha": "1234", "page": "2"}
    assert isinstance(data["captcha"], str)


# D-7 变量多来源提示数据：变量列表与保存警告都明示来源
def test_d7_variable_multi_source(client):
    _api(client, title="登录提取", jsonExData="{'token': 'token'}")
    _api(client, title="再次提取", jsonExData="{'token': 'data.token'}")
    client.post("/api/variables", json={"name": "token", "value": ""})
    var = [v for v in client.get("/api/variables").json()
           if v["name"] == "token"][0]
    assert var["multi_source"] is True
    titles = {s["title"] for s in var["extract_sources"]}
    assert titles == {"登录提取", "再次提取"}
    assert "覆盖" in var["source_summary"]
    r = _api(client, title="引用token",
             headers="{'Authorization': 'Bearer {{token}}'}")
    assert any(w["type"] == "multi_source_variable" and w["name"] == "token"
               for w in r.json()["warnings"])
    dash = client.get("/api/dashboard").json()
    assert dash["variable_sources"]["token"]["multi_source"] is True


# D-8 空套件拦截；按模块选但暂无用例给警告数据
def test_d8_empty_suite_blocked(client):
    r = client.post("/api/suites", json={"name": "空套件", "kind": "api"})
    assert r.status_code == 422, r.text
    assert "还没有勾选" in r.json()["detail"]
    assert Suite.objects.count() == 0
    r = client.post("/api/suites", json={
        "name": "按模块", "kind": "api", "features": ["不存在的模块"]})
    assert r.status_code == 200, r.text
    assert r.json()["case_count"] == 0
    assert any("0 条" in w["message"] for w in r.json()["warnings"])


# D-9 标题重名警告（不阻止保存）
def test_d9_duplicate_title_warning(client):
    _api(client, title="重名用例")
    r = _api(client, title="重名用例")
    assert r.status_code == 200, r.text
    assert any(w["type"] == "duplicate_title" and "重名" in w["message"]
               for w in r.json()["warnings"])
    r = _api(client, title="不重名")
    assert not any(w["type"] == "duplicate_title"
                   for w in r.json()["warnings"])


# P-7 计数同源 + 操作日志补记录
def test_p7_counts_same_source_and_op_logs(client):
    case = _api(client).json()
    client.post("/api/suites", json={"name": "套件", "kind": "api",
                                     "api_case_ids": [case["id"]]})
    client.post("/api/variables", json={"name": "p7_var", "value": "1"})
    client.put("/api/tools/notify-config",
               json={"dingtalk_webhook": "https://example.com/hook"})
    dash = client.get("/api/dashboard").json()
    assert dash["api_cases"] == 1 and dash["suites"] == 1
    assert dash["variables"] == 1 and dash["environments"] == 0
    backup = client.get("/api/backup/export").json()["projects"][0]
    assert backup["counts"]["api_cases"] == dash["api_cases"]
    assert backup["counts"]["suites"] == dash["suites"]
    assert backup["counts"]["variables"] == dash["variables"]
    logs = client.get("/api/operation-logs").json()
    actions = {(log["entity_type"], log["action"]) for log in logs}
    assert ("variable", "create") in actions
    assert ("notify_config", "update") in actions  # 全局配置也进日志（管理员可见）
    found = client.get("/api/operation-logs?q=p7_var").json()
    assert found and all("p7_var" in (log["entity_name"] + log["detail"])
                         for log in found)


# 附录 P-1/P-2 Python 引用统计准确、未定义/停用函数保存警告
def test_python_ref_count_and_undefined_disabled_warnings(client):
    pid = client.project.id
    tool = client.post("/api/code-tools", json={
        "project_id": pid, "name": "d_sign",
        "code": "def d_sign(x):\n    return str(x)\n"}).json()
    assert tool["ref_count"] == 0 and tool["references"] == []
    r = _api(client, title="引用函数",
             headers="{'x-sign': '{{d_sign(abc)}}'}",
             params="{'q': '{{ d_sign(1) }}'}")
    assert not any(w["type"] in ("undefined_function", "disabled_function")
                   for w in r.json()["warnings"])
    listed = client.get(f"/api/code-tools?project_id={pid}").json()
    assert listed[0]["ref_count"] == 2
    assert listed[0]["references"][0]["title"] == "引用函数"
    # 未定义函数
    r = _api(client, title="未定义函数",
             headers="{'x': '{{d_not_exist()}}'}")
    assert any(w["type"] == "undefined_function" and w["name"] == "d_not_exist"
               for w in r.json()["warnings"])
    # 停用后引用警告；停用动作本身返回影响警告
    off = client.put(f"/api/code-tools/{tool['id']}", json={"enabled": False})
    assert any("引用" in w["message"] for w in off.json()["warnings"])
    r = _api(client, title="停用引用", headers="{'x': '{{d_sign(1)}}'}")
    assert any(w["type"] == "disabled_function" and w["name"] == "d_sign"
               for w in r.json()["warnings"])
    # 删除被引用函数阻止并列引用
    r = client.delete(f"/api/code-tools/{tool['id']}")
    assert r.status_code == 409 and "引用函数" in r.json()["detail"]


# 附录 P-3 语法错误给行号、重名/不一致给具体原因（字段级）
def test_python_syntax_error_line_number(client):
    pid = client.project.id
    r = client.post("/api/code-tools", json={
        "project_id": pid, "name": "bad_fn",
        "code": "def bad_fn(x):\n    return x +\n"})
    assert r.status_code == 422, r.text
    assert r.json()["field"] == "code"
    assert "第 2 行" in r.json()["detail"]
    client.post("/api/code-tools", json={
        "project_id": pid, "name": "dup_fn",
        "code": "def dup_fn(x):\n    return x\n"})
    r = client.post("/api/code-tools", json={
        "project_id": pid, "name": "dup_fn",
        "code": "def dup_fn(x):\n    return x\n"})
    assert r.status_code == 422 and r.json()["field"] == "name"
    assert "已存在" in r.json()["detail"]
    r = client.post("/api/code-tools", json={
        "project_id": pid, "name": "want_name",
        "code": "def other_name(x):\n    return x\n"})
    assert r.status_code == 422 and "want_name" in r.json()["detail"]
    assert "other_name" in r.json()["detail"]
