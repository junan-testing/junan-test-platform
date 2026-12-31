"""断言瘦身：强校验 / UI 方式↔关键字单一数据源 / 组合外键引用 / 停用语义。"""
from core.models import AssertionComboItem, AssertionMethod, Keyword


def _methods(client):
    return client.get(
        f"/api/assertion-methods?project_id={client.project.id}").json()["methods"]


def test_operator_strong_validation(client):
    pid = client.project.id
    base = {"project_id": pid, "name": "x", "code": "x1", "kind": "api",
            "params": [{"key": "value", "label": "期望值", "required": True}]}
    # runner 不支持的运算符当场拦
    r = client.post("/api/assertion-methods",
                    json={**base, "operator": "greater_than"})
    assert r.status_code == 422 and "不支持" in r.json()["detail"]
    # 接口不支持 exists / UI 不支持 sql_contains、less_than、type
    r = client.post("/api/assertion-methods",
                    json={**base, "operator": "exists"})
    assert r.status_code == 422 and "接口断言不支持" in r.json()["detail"]
    r = client.post("/api/assertion-methods", json={
        **base, "kind": "ui", "operator": "sql_contains",
        "params": [{"key": "sql", "label": "SQL", "required": True},
                   {"key": "expected", "label": "期望", "required": True}]})
    assert r.status_code == 422 and "UI断言不支持" in r.json()["detail"]
    # 必填参数缺失 / 用不到的参数 / 空参数 / 重复参数
    r = client.post("/api/assertion-methods", json={
        **base, "operator": "type",
        "params": [{"key": "value", "label": "期望类型", "required": True}]})
    assert r.status_code == 422 and "必须勾选" in r.json()["detail"]
    r = client.post("/api/assertion-methods", json={
        **base, "operator": "less_than",
        "params": [{"key": "value", "label": "上限", "required": True},
                   {"key": "field", "label": "字段", "required": True}]})
    assert r.status_code == 422 and "用不到" in r.json()["detail"]
    r = client.post("/api/assertion-methods",
                    json={**base, "operator": "equals", "params": []})
    assert r.status_code == 422
    r = client.post("/api/assertion-methods", json={
        **base, "operator": "equals",
        "params": [{"key": "value", "label": "a", "required": True},
                   {"key": "value", "label": "b", "required": True}]})
    assert r.status_code == 422 and "重复" in r.json()["detail"]


def test_ui_method_keyword_single_source(client):
    pid = client.project.id
    methods = _methods(client)
    text_m = next(m for m in methods if m["code"] == "assert_text")
    assert text_m["keyword_id"]
    kw = Keyword.objects.get(id=text_m["keyword_id"])
    assert kw.name == "assert_text" and kw.category == "断言"
    # 改方式说明 -> 关键字同步
    client.put(f"/api/assertion-methods/{text_m['id']}", json={
        "project_id": pid, "name": text_m["name"], "code": "assert_text",
        "kind": "ui", "operator": "contains", "description": "新说明同步",
        "params": text_m["params"]})
    kw.refresh_from_db()
    assert kw.description == "新说明同步"
    # 改关键字说明 -> 方式同步
    client.put(f"/api/keywords/{kw.id}", json={
        "project_id": pid, "name": "assert_text", "category": "断言",
        "description": "关键字改的说明", "steps": []})
    m = AssertionMethod.objects.get(id=text_m["id"])
    assert m.description == "关键字改的说明"
    # 新建 UI 方式自动建断言关键字；新建断言关键字自动建方式
    created = client.post("/api/assertion-methods", json={
        "project_id": pid, "name": "自定义文本", "code": "assert_custom",
        "kind": "ui", "operator": "contains",
        "params": [{"key": "value", "label": "期望文字", "required": True}]})
    assert created.status_code == 200, created.text
    assert Keyword.objects.filter(
        project_id=pid, name="assert_custom", category="断言").exists()
    client.post("/api/keywords", json={
        "project_id": pid, "name": "assert_new_kw", "category": "断言",
        "description": "新断言关键字", "steps": []})
    assert AssertionMethod.objects.filter(
        project_id=pid, kind="ui", code="assert_new_kw").exists()


def test_combo_fk_rename_and_delete_missing(client):
    pid = client.project.id
    methods = _methods(client)
    code_m = next(m for m in methods if m["code"] == "code")
    combo = client.post("/api/assertion-templates", json={
        "project_id": pid, "name": "组合FK", "kind": "api",
        "assertions": [{"method_id": code_m["id"], "type": "code",
                        "value": "200"}],
        "sql_assertions": [{"sql": "select 1", "expected": "1"}]}).json()
    assert combo["assertions"][0]["method_id"] == code_m["id"]
    assert combo["missing_count"] == 0
    item = AssertionComboItem.objects.get(
        template_id=combo["id"], is_sql=False)
    assert item.method_id == code_m["id"]
    # 方式改名（名称+编码）组合经外键读到新值
    client.put(f"/api/assertion-methods/{code_m['id']}", json={
        "project_id": pid, "name": "业务码等于", "code": "biz_code",
        "kind": "api", "operator": "equals", "confirm_rename": True,
        "params": code_m["params"]})
    got = client.get(
        f"/api/assertion-templates?project_id={pid}&kind=api").json()
    row = next(t for t in got if t["id"] == combo["id"])["assertions"][0]
    assert row["type"] == "biz_code" and row["method_name"] == "业务码等于"
    assert row["missing"] is False
    # 删方式：组合标红缺失，snapshot 保留
    r = client.request("delete", f"/api/assertion-methods/{code_m['id']}",
                       json_body={"confirm": True})
    assert r.status_code == 200, r.text
    got = client.get(
        f"/api/assertion-templates?project_id={pid}&kind=api").json()
    tpl = next(t for t in got if t["id"] == combo["id"])
    assert tpl["assertions"][0]["missing"] is True
    assert tpl["assertions"][0]["method_name"] == "业务码等于"
    assert tpl["missing_count"] == 1
    item.refresh_from_db()
    assert item.method_id is None and item.snapshot_code == "biz_code"


def test_disabled_semantics_note(client):
    pid = client.project.id
    m = next(x for x in _methods(client) if x["code"] == "time")
    client.put(f"/api/assertion-methods/{m['id']}", json={
        "project_id": pid, "name": m["name"], "code": "time", "kind": "api",
        "operator": "less_than", "enabled": False, "params": m["params"]})
    got = next(x for x in _methods(client) if x["code"] == "time")
    assert got["enabled"] is False
    assert "填写时不出现" in got["enabled_note"]
    assert "存量用例照常执行" in got["enabled_note"]
