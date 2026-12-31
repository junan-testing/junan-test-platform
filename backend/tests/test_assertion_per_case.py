"""断言下沉到单个用例：用例第③步配好存为组合 / 空组合拦截 / 存量不丢。"""


def test_save_case_assertions_as_combo(client):
    pid = client.project.id
    # 接口用例第③步的行（含 SQL 选数据源）存为组合
    r = client.post("/api/assertion-templates", json={
        "project_id": pid, "name": "本用例存的组合", "kind": "api",
        "description": "从用例断言存入",
        "assertions": [
            {"type": "status_code", "operator": "equals", "value": "200"},
            {"type": "field", "field": "data.name", "value": "测试仓库"}],
        "sql_assertions": [
            {"sql": "select name from store", "expected": "测试仓库",
             "datasource": "订单库", "shard_key": "1001"}]})
    assert r.status_code == 200, r.text
    combo = r.json()
    assert [a["type"] for a in combo["assertions"]] == ["status_code", "field"]
    assert combo["assertions"][1]["value"] == "测试仓库"
    assert combo["sql_assertions"][0]["datasource"] == "订单库"
    assert combo["sql_assertions"][0]["shard_key"] == "1001"
    # UI 用例断言步存为组合
    r = client.post("/api/assertion-templates", json={
        "project_id": pid, "name": "UI本用例组合", "kind": "ui",
        "assertions": [{"type": "assert_text", "by": "xpath",
                        "element": "//*[contains(text(),'保存成功')]",
                        "value": "保存成功"}],
        "sql_assertions": []})
    assert r.status_code == 200, r.text
    assert r.json()["assertions"][0]["element"].endswith("保存成功')]")


def test_empty_combo_rejected(client):
    pid = client.project.id
    r = client.post("/api/assertion-templates", json={
        "project_id": pid, "name": "空组合", "kind": "api",
        "assertions": [], "sql_assertions": []})
    assert r.status_code == 422 and "至少要有一条断言" in r.json()["detail"]
    # 已有组合改成空也拦
    combos = client.get(
        f"/api/assertion-templates?project_id={pid}&kind=api").json()
    assert combos  # 预置组合还在
    r = client.put(f"/api/assertion-templates/{combos[0]['id']}", json={
        "project_id": pid, "name": combos[0]["name"], "kind": "api",
        "assertions": [], "sql_assertions": []})
    assert r.status_code == 422


def test_presets_and_methods_intact(client):
    pid = client.project.id
    combos = client.get(f"/api/assertion-templates?project_id={pid}").json()
    names = {c["name"] for c in combos}
    assert "登录成功断言" in names
    methods = client.get(
        f"/api/assertion-methods?project_id={pid}").json()["methods"]
    assert len(methods) == 12
