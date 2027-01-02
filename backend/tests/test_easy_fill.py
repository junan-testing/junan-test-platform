"""傻瓜式填写整包：组装往返 / 关键字引用分级 / 模板 / 环境变量 / 仅查看权限。"""
import ast

from app.easy_fill import assemble_easy, parse_easy
from core.models import GlobalVariable, ProjectMember, UiCase, UiStep
from core.views import _global_vars

from .conftest import make_user


def _ui_case(client, uid="ui_001", title="创建仓库", keyword="login"):
    r = client.post("/api/cases/ui/create", json={
        "project_id": client.project.id,
        "fields": {"id": uid, "feature": "仓库", "story": "创建仓库",
                   "title": title, "is_true": True, "sheet": "仓库-库区",
                   "steps": [{"fields": {"step_num": 1, "step_name": "登录",
                                         "keyword": keyword, "by": "",
                                         "value": "", "data": "admin",
                                         "index": None}}]}})
    assert r.status_code == 200, r.text
    return r.json()


def test_easy_assemble_roundtrip_mixed_extracts_and_multi_assert():
    easy = {
        "headers": [{"key": "Authorization", "value": "Bearer {{token}}"}],
        "params": [{"key": "page", "value": "1"}],
        "data": [{"key": "username", "value": "admin"}],
        "assertions": [{"type": "status_code", "value": "200"},
                       {"type": "code", "value": "200"},
                       {"type": "contains", "value": "success"},
                       {"type": "time", "value": "1000"},
                       {"type": "field_type", "field": "name", "value": "str"}],
        "extracts": [{"type": "jsonpath", "name": "sn", "expression": "sn"},
                     {"type": "jsonpath", "name": "image", "expression": "image"},
                     {"type": "regex", "name": "ck_id",
                      "expression": "'id': '(.*?)'"},
                     {"type": "sql", "name": "row",
                      "expression": "select id from store"}],
        "sql_assertions": [{"sql": "select name from store", "expected": "测试仓库",
                            "datasource": "", "shard_key": ""},
                           {"sql": "select operator from log", "expected": "管理员",
                            "datasource": "", "shard_key": ""}],
        "files": [{"field": "file", "filename": "a.txt", "path": "/tmp/a.txt"}],
    }
    fields = assemble_easy({}, easy)
    # 组装回原 22 列字面量格式，runner 可 literal_eval
    assert ast.literal_eval(fields["headers"]) == {"Authorization": "Bearer {{token}}"}
    check = ast.literal_eval(fields["check"])
    assert check["status_code"] == 200 and check["code"] == 200
    assert check["str"] == ("success",) and check["time"] == 1000
    assert ast.literal_eval(fields["jsonExData"]) == {"sn": "sn", "image": "image"}
    assert ast.literal_eval(fields["reExData"]) == {"ck_id": "'id': '(.*?)'"}
    assert ast.literal_eval(fields["sqlExData"]) == {"row": "select id from store"}
    assert ast.literal_eval(fields["sql_check"])[1] == "select operator from log"
    assert ast.literal_eval(fields["files"]) == {"file": ["a.txt", "/tmp/a.txt"]}
    # 反向解析回行一致（编辑回填）
    back = parse_easy(fields)
    assert back["headers"] == easy["headers"]
    assert {a["type"] for a in back["assertions"]} == {
        "status_code", "code", "contains", "time", "field_type"}
    assert {(e["type"], e["name"]) for e in back["extracts"]} == {
        ("jsonpath", "sn"), ("jsonpath", "image"), ("regex", "ck_id"),
        ("sql", "row")}
    assert back["sql_assertions"] == easy["sql_assertions"]
    assert back["files"] == easy["files"]


def test_create_api_case_with_easy_assembles_fields(client):
    r = client.post("/api/cases/api/create", json={
        "project_id": client.project.id,
        "fields": {"id": "login_002", "feature": "登录", "story": "登录",
                   "title": "正常登录", "method": "post", "path": "/auth/login",
                   "is_true": True},
        "easy": {"data": [{"key": "username", "value": "admin"}],
                 "assertions": [{"type": "code", "value": "200"}],
                 "extracts": [{"type": "jsonpath", "name": "token",
                               "expression": "token"}]}})
    assert r.status_code == 200, r.text
    fields = r.json()["fields"]
    assert ast.literal_eval(fields["data"]) == {"username": "admin"}
    assert ast.literal_eval(fields["check"]) == {"code": 200}
    assert ast.literal_eval(fields["jsonExData"]) == {"token": "token"}


def test_keyword_crud_delete_impact_and_restore(client):
    _ui_case(client)
    data = client.get(f"/api/keywords?project_id={client.project.id}").json()
    assert data["total"] == 34
    groups = {g["group"]: len(g["keywords"]) for g in data["groups"]}
    assert groups == {"操作": 27, "断言": 5, "业务": 2}
    login = next(k for k in data["keywords"] if k["name"] == "login")
    assert login["ref_case_count"] == 1
    # 未确认删除被拦截并给出影响清单（编号+名称+步号）
    r = client.request("delete", f"/api/keywords/{login['id']}", json_body={})
    assert r.status_code == 409
    impact = r.json()["impact"]
    assert impact["tier"] == "full" and impact["total_cases"] == 1
    assert impact["refs"][0]["case_uid"] == "warehouse_0001"
    assert impact["refs"][0]["title"] == "创建仓库"
    assert impact["refs"][0]["steps"] == [1]
    # 影响清单分页接口
    page = client.get(f"/api/keywords/{login['id']}/impact?page=1").json()
    assert page["total"] == 1 and page["refs"][0]["case_uid"] == "warehouse_0001"
    # 确认删除 + 删前备份恢复
    r = client.request("delete", f"/api/keywords/{login['id']}",
                       json_body={"confirm": True})
    assert r.status_code == 200 and r.json()["backup"]["keyword"]["name"] == "login"
    names = [k["name"] for k in
             client.get(f"/api/keywords?project_id={client.project.id}").json()["keywords"]]
    assert "login" not in names
    r = client.post("/api/keywords/restore",
                    json={"project_id": client.project.id})
    assert r.status_code == 200 and r.json()["name"] == "login"


def test_keyword_rename_syncs_refs_and_business_expand(client):
    case = _ui_case(client, keyword="click")
    data = client.get(f"/api/keywords?project_id={client.project.id}").json()
    click = next(k for k in data["keywords"] if k["name"] == "click")
    body = {"name": "tap", "category": "操作", "description": "点击元素",
            "steps": [], "sync_refs": True}
    r = client.put(f"/api/keywords/{click['id']}", json=body)
    assert r.status_code == 409  # 改名影响未确认
    r = client.put(f"/api/keywords/{click['id']}",
                   json={**body, "confirm_rename": True})
    assert r.status_code == 200 and r.json()["synced_steps"] == 1
    step = UiStep.objects.get(case_id=case["id"])
    assert step.fields["keyword"] == "tap"
    # 业务组合关键字展开
    r = client.post("/api/keywords", json={
        "project_id": client.project.id, "name": "open_and_tap",
        "category": "业务", "description": "打开并点击",
        "steps": [{"step_name": "打开", "keyword": "open", "by": "",
                   "value": "", "data": "/home"},
                  {"step_name": "点击", "keyword": "tap", "by": "xpath",
                   "value": "//button", "data": ""}]})
    assert r.status_code == 200, r.text
    from core.assets import expand_steps
    expanded = expand_steps(client.project,
                            [{"keyword": "open_and_tap", "step_name": "组合"}])
    assert [s["keyword"] for s in expanded] == ["open", "tap"]
    assert [s["step_num"] for s in expanded] == [1, 2]


def test_templates_presets_crud_apply_and_delete_refs(client):
    pid = client.project.id
    case_templates = client.get(f"/api/case-templates?project_id={pid}").json()
    assert [t["name"] for t in case_templates] == ["登录类", "查询类", "新增类"]
    assertion_templates = client.get(
        f"/api/assertion-templates?project_id={pid}").json()
    assert assertion_templates[0]["name"] == "登录成功断言"
    assert len(assertion_templates[0]["assertions"]) == 4
    # 从用例存模板 + 套用记录 + 删除查引用
    created = client.post("/api/cases/api/create", json={
        "project_id": pid,
        "fields": {"id": "q1", "feature": "商品", "story": "品牌",
                   "title": "查品牌", "method": "get", "path": "/brand",
                   "is_true": True}}).json()
    saved = client.post("/api/case-templates/from-case", json={
        "project_id": pid, "kind": "api", "case_id": created["id"],
        "name": "品牌查询模板"})
    assert saved.status_code == 200, saved.text
    template = saved.json()
    assert "id" not in template["fields"] and template["fields"]["path"] == "/brand"
    r = client.post(f"/api/templates/case/{template['id']}/apply", json={
        "case_id": created["id"], "case_uid": created["case_uid"], "title": "查品牌",
        "feature": "商品"})
    assert r.json()["used_count"] == 1 and r.json()["ref_case_count"] == 1
    r = client.request("delete", f"/api/case-templates/{template['id']}",
                       json_body={})
    assert r.status_code == 409
    assert r.json()["impact"]["refs"][0]["case_uid"] == created["case_uid"]
    r = client.request("delete", f"/api/case-templates/{template['id']}",
                       json_body={"confirm": True})
    assert r.status_code == 200


def test_env_variable_overrides_global(client):
    pid = client.project.id
    r = client.post("/api/variables", json={
        "project_id": pid, "name": "login_user", "value": "global_admin",
        "scope": "global"})
    assert r.status_code == 200, r.text
    r = client.post("/api/variables", json={
        "project_id": pid, "name": "login_user", "value": "test_admin",
        "scope": "env", "env_name": "test"})
    assert r.status_code == 200, r.text  # 同名不同作用域可共存
    assert _global_vars(pid)["login_user"] == "global_admin"
    assert _global_vars(pid, "test")["login_user"] == "test_admin"
    assert _global_vars(pid, "prod")["login_user"] == "global_admin"
    env_vars = client.get(f"/api/variables?project_id={pid}&scope=env").json()
    assert len(env_vars) == 1 and env_vars[0]["env_name"] == "test"


def test_ui_list_filters_and_readonly_cannot_modify_assets(client):
    _ui_case(client)
    created2 = _ui_case(client, uid="ui_002", title="创建物料", keyword="click")
    UiCase.objects.filter(case_uid=created2["case_uid"]).update(
        sheet="物料管理")
    case2 = UiCase.objects.get(case_uid=created2["case_uid"])
    case2.fields = {**case2.fields, "feature": "物料管理", "story": "创建物料"}
    case2.save()
    pid = client.project.id
    rows = client.get(f"/api/cases/ui?project_id={pid}&feature=仓库").json()
    assert [r["case_uid"] for r in rows] == ["warehouse_0001"]
    rows = client.get(f"/api/cases/ui?project_id={pid}&sheet=物料管理&q=物料").json()
    assert [r["case_uid"] for r in rows] == [created2["case_uid"]]
    # 仅查看不能改资产
    user, readonly = make_user("viewer2", role="readonly")
    ProjectMember.objects.create(project=client.project, user=user,
                                 role="readonly")
    assert readonly.get(f"/api/keywords?project_id={pid}").status_code == 200
    assert readonly.post("/api/keywords", json={
        "project_id": pid, "name": "x_kw", "category": "操作"}).status_code == 403
    assert readonly.post("/api/assertion-templates", json={
        "project_id": pid, "name": "x"}).status_code == 403
    assert readonly.post("/api/case-templates", json={
        "project_id": pid, "name": "x", "kind": "api"}).status_code == 403
    assert GlobalVariable.objects.filter(project_id=pid).count() == 0


def test_case_id_auto_increment_never_reused(client):
    pid = client.project.id
    def create(title, feature="登录", module_en=None):
        body = {"project_id": pid, "fields": {
            "id": "hand_typed_id", "feature": feature, "story": "登录",
            "title": title, "method": "post", "path": "/auth/login",
            "is_true": True}}
        if module_en:
            body["module_en"] = module_en
        r = client.post("/api/cases/api/create", json=body)
        assert r.status_code == 200, r.text
        return r.json()
    first = create("第一条")
    second = create("第二条")
    assert first["case_uid"] == "login_0001"  # 手填 id 被忽略
    assert second["case_uid"] == "login_0002"
    # 删除后不复用
    assert client.delete(f"/api/cases/api/{second['id']}").status_code == 200
    third = create("第三条")
    assert third["case_uid"] == "login_0003"
    # 新模块英文名可指定，计数独立
    other = create("订单一条", feature="订单中心", module_en="order")
    assert other["case_uid"] == "order_0001"
    # 编辑不许改编号
    r = client.put(f"/api/cases/api/{first['id']}", json={
        "fields": {**first["fields"], "id": "hacked_9999", "title": "改名"}})
    assert r.json()["case_uid"] == "login_0001"
    # Excel 导出 id 列写用例编号
    exported = client.get(f"/api/export/api?project_id={pid}")
    assert exported.status_code == 200
    import io as _io
    import openpyxl as _op
    wb = _op.load_workbook(_io.BytesIO(exported.content))
    ids = [row[0] for row in wb.active.iter_rows(min_row=3, values_only=True)]
    assert "login_0001" in ids and "hand_typed_id" not in ids


def test_case_id_preview_matches_next_allocation(client):
    pid = client.project.id
    # 选模块即预览：不占号，连看两次一样
    for _ in range(2):
        r = client.get(f"/api/cases/id-preview?project_id={pid}&feature=登录")
        assert r.status_code == 200, r.text
        assert r.json() == {"case_uid": "login_0001", "module_en": "login"}
    # 建一条后预览随之进一位，与实际分配一致
    r = client.post("/api/cases/api/create", json={"project_id": pid, "fields": {
        "feature": "登录", "story": "登录", "title": "第一条",
        "method": "post", "path": "/auth/login", "is_true": True}})
    assert r.json()["case_uid"] == "login_0001"
    r = client.get(f"/api/cases/id-preview?project_id={pid}&feature=登录")
    assert r.json()["case_uid"] == "login_0002"
    # 换模块预览换前缀；自定义英文名优先
    r = client.get(f"/api/cases/id-preview?project_id={pid}&feature=订单中心"
                   "&module_en=order")
    assert r.json() == {"case_uid": "order_0001", "module_en": "order"}
    # UI 用例同计数器：预览与建 UI 用例分配一致
    r = client.post("/api/cases/ui/create", json={"project_id": pid, "fields": {
        "feature": "登录", "story": "登录", "title": "UI一条", "is_true": True,
        "steps": []}})
    assert r.json()["case_uid"] == "login_0002"


def test_drag_reorder_persisted_api_and_ui(client):
    pid = client.project.id
    api_ids = []
    for title in ("甲", "乙", "丙"):
        r = client.post("/api/cases/api/create", json={
            "project_id": pid, "fields": {
                "feature": "登录", "story": "登录", "title": title,
                "method": "get", "path": "/x", "is_true": True}})
        api_ids.append(r.json()["id"])
    new_order = [api_ids[2], api_ids[0], api_ids[1]]
    r = client.post("/api/cases/api/reorder", json={"ids": new_order})
    assert r.status_code == 200, r.text
    rows = client.get(f"/api/cases/api?project_id={pid}").json()
    assert [row["id"] for row in rows] == new_order
    assert [row["fields"]["order"] for row in rows] == [1, 2, 3]
    assert [row["case_uid"] for row in rows] == [
        "login_0003", "login_0001", "login_0002"]  # ID 与排序分离
    # UI 拖拽同样持久化（刷新后保持）
    ui_ids = [_ui_case(client, title=f"UI{t}")["id"] for t in ("甲", "乙", "丙")]
    new_ui = [ui_ids[1], ui_ids[2], ui_ids[0]]
    assert client.post("/api/cases/ui/reorder",
                       json={"ids": new_ui}).status_code == 200
    rows = client.get(f"/api/cases/ui?project_id={pid}").json()
    assert [row["id"] for row in rows] == new_ui


def test_dashboard_module_dist_and_assertion_split(client):
    pid = client.project.id
    client.post("/api/cases/api/create", json={
        "project_id": pid,
        "fields": {"feature": "登录", "story": "登录", "title": "登录",
                   "method": "post", "path": "/auth/login", "is_true": True,
                   "check": "{'code': 200}",
                   "sql_check": "('select name from store',)",
                   "sql_expected": "('测试仓库',)"}})  # 两列同填同空（#122）
    _ui_case(client, keyword="assert_text")
    # 触发预置（关键字/断言模板）
    client.get(f"/api/assertion-templates?project_id={pid}")
    dash = client.get(f"/api/dashboard?project_id={pid}").json()
    assert dash["api_module_dist"] == [
        {"feature": "登录", "count": 1, "steps": 0}]
    assert dash["ui_module_dist"][0]["feature"] == "仓库"
    assert dash["ui_module_dist"][0]["count"] == 1
    assert dash["ui_module_dist"][0]["steps"] == 1
    stats = dash["assertion_stats"]
    assert stats["api"]["cases_with_assert"] == 1
    assert stats["api"]["sql_cases"] == 1
    assert stats["api"]["templates"] == 2
    assert stats["ui"]["cases_with_assert"] == 1
    assert stats["ui"]["assert_steps"] == 1
    assert stats["ui"]["templates"] == 2
    # 断言模板按 kind 分开筛选
    api_tpl = client.get(
        f"/api/assertion-templates?project_id={pid}&kind=api").json()
    ui_tpl = client.get(
        f"/api/assertion-templates?project_id={pid}&kind=ui").json()
    assert {t["kind"] for t in api_tpl} == {"api"}
    assert {t["kind"] for t in ui_tpl} == {"ui"}
    assert ui_tpl[0]["assertions"][0]["type"].startswith("assert_")
    # 新建 UI 断言模板 kind 落库，非法 kind 回退 api
    created = client.post("/api/assertion-templates", json={
        "project_id": pid, "name": "我的UI断言", "kind": "ui",
        "assertions": [{"type": "assert_title", "value": "首页"}]}).json()
    assert created["kind"] == "ui"


def test_assertion_methods_presets_crud_and_delete_impact(client):
    pid = client.project.id
    # ①断言方式预置：接口 7 / UI 5，含运算符与参数定义
    data = client.get(f"/api/assertion-methods?project_id={pid}").json()
    methods = data["methods"]
    assert {m["code"] for m in methods if m["kind"] == "api"} == {
        "status_code", "code", "contains", "time", "field_equals",
        "field_type", "sql_contains"}
    assert {m["code"] for m in methods if m["kind"] == "ui"} == {
        "assert_text", "assert_element_exist", "assert_url",
        "assert_title", "assert_alert_text"}
    sql_m = next(m for m in methods if m["code"] == "sql_contains")
    assert sql_m["operator"] == "sql_contains"
    assert [p["key"] for p in sql_m["params"]] == ["sql", "expected"]
    # 用例引用：接口 code 断言 + UI assert_text 步
    client.post("/api/cases/api/create", json={
        "project_id": pid,
        "fields": {"feature": "登录", "story": "登录", "title": "正常登录",
                   "method": "post", "path": "/auth/login", "is_true": True,
                   "check": "{'code': 200, 'status_code': 200}",
                   "sql_check": "select name from store",
                   "sql_expected": "测试仓库"}})
    _ui_case(client, keyword="assert_text")
    code_m = next(m for m in methods if m["code"] == "code")
    detail = client.get(f"/api/assertion-methods/{code_m['id']}").json()
    assert detail["impact"]["total_cases"] == 1
    assert detail["impact"]["refs"][0]["title"] == "正常登录"
    assert detail["impact"]["refs"][0]["case_uid"]
    # 删除被引用方式：先 409 带影响清单，确认后删并可恢复
    r = client.request("delete", f"/api/assertion-methods/{code_m['id']}", json_body={})
    assert r.status_code == 409 and r.json()["impact"]["tier"] == "full"
    r = client.request("delete", f"/api/assertion-methods/{code_m['id']}",
                       json_body={"confirm": True})
    assert r.status_code == 200 and r.json()["backup"]["method"]["code"] == "code"
    r = client.post("/api/assertion-methods/restore",
                    json={"project_id": pid, "backup": r.json()["backup"]})
    assert r.status_code == 200 and r.json()["code"] == "code"
    # UI 方式引用步号
    text_m = next(m for m in methods if m["code"] == "assert_text")
    detail = client.get(f"/api/assertion-methods/{text_m['id']}").json()
    assert detail["impact"]["refs"][0]["steps"] == [1]
    # 新增自定义方式 + 停用后 enabled 筛选不出 + 重复 code 409
    created = client.post("/api/assertion-methods", json={
        "project_id": pid, "name": "msg 等于", "code": "msg", "kind": "api",
        "operator": "equals", "description": "响应 msg 等于期望",
        "params": [{"key": "value", "label": "期望 msg",
                    "placeholder": "success", "required": True}]})
    assert created.status_code == 200, created.text
    dup = client.post("/api/assertion-methods", json={
        "project_id": pid, "name": "重复", "code": "msg", "kind": "api",
        "operator": "equals", "params": []})
    assert dup.status_code == 409
    mid = created.json()["id"]
    client.put(f"/api/assertion-methods/{mid}", json={
        "project_id": pid, "name": "msg 等于", "code": "msg", "kind": "api",
        "operator": "equals", "enabled": False,
        "params": [{"key": "value", "label": "期望 msg", "required": True}]})
    enabled = client.get(
        f"/api/assertion-methods?project_id={pid}&kind=api&enabled=1").json()
    assert "msg" not in {m["code"] for m in enabled["methods"]}
    # 仅查看不能改方式
    ro_user, ro_client = make_user("ro_methods", role="readonly")
    ProjectMember.objects.create(project_id=pid, user=ro_user, role="readonly")
    assert ro_client.post("/api/assertion-methods", json={
        "project_id": pid, "name": "x", "code": "x", "kind": "api",
        "operator": "equals", "params": []}).status_code == 403


def test_sql_contains_method_row_assembles_to_sql_assertion():
    fields = assemble_easy({}, {"assertions": [
        {"type": "code", "operator": "equals", "value": "200"},
        {"type": "sql_contains", "operator": "sql_contains",
         "sql": "select name from store", "expected": "测试仓库"}],
        "sql_assertions": []})
    assert ast.literal_eval(fields["check"]) == {"code": 200}
    assert fields["sql_check"] == "select name from store"
    assert fields["sql_expected"] == "测试仓库"
    # 自定义方式 equals 组装为 check 字典，runner 通用比对
    fields = assemble_easy({}, {"assertions": [
        {"type": "msg", "operator": "equals", "value": "success"}]})
    assert ast.literal_eval(fields["check"]) == {"msg": "success"}
