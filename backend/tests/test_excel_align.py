"""Excel 对齐框架回归（看板#122 后端）：列名/field_guide 单源、断言模版
原版 6 条、sql 两列校验、check 单/多、定位 8 种、请求方式全集、新增无默认值。
编号不复用与 id-preview 不占号已有 test_easy_fill 覆盖，不在此重复。"""
import io

import openpyxl

from app.excel_io import (API_FIELDS, API_HEADERS, LOCATOR_ORDER,
                          METHOD_ORDER, UI_FIELDS, UI_HEADERS, parse_workbook,
                          template_workbook)
from app.field_guide import (API_FIELDS_GUIDE, ASSERTION_TEMPLATES,
                             UI_FIELDS_GUIDE)

API_TITLES = ["编号", "模块", "场景", "执行顺序", "标题", "请求方式", "路径",
              "请求头", "url参数", "data参数", "json参数", "文件参数",
              "校验字段", "预期结果", "数据库校验内容", "数据库预期结果",
              "json提取", "sql提取", "正则提取", "重试次数",
              "是否是mock接口", "是否执行"]
UI_TITLES = ["编号", "模块", "场景", "标题", "步骤序号", "步骤名称",
             "关键动作", "定位方式", "定位值", "输入数据", "组元素索引",
             "是否执行"]


def _xlsx(headers, fields, rows):
    wb = openpyxl.Workbook(); ws = wb.active
    ws.append(headers); ws.append(fields)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO(); wb.save(buf); wb.close()
    return buf.getvalue()


def _api_row(**over):
    row = {f: None for f in API_FIELDS}
    row.update({"feature": "登录", "title": "用例", "method": "get",
                "path": "/x", "is_true": True})
    row.update(over)
    return [row[f] for f in API_FIELDS]


def test_headers_and_field_guide_names_align_framework():
    assert API_HEADERS == API_TITLES and UI_HEADERS == UI_TITLES
    api_guide = {g["field"]: g["title"] for g in API_FIELDS_GUIDE}
    ui_guide = {g["field"]: g["title"] for g in UI_FIELDS_GUIDE}
    assert [api_guide[f] for f in API_FIELDS] == API_TITLES
    assert [ui_guide[f] for f in UI_FIELDS] == UI_TITLES
    # 每列规则+框架示例齐全
    for guide, fields in ((API_FIELDS_GUIDE, API_FIELDS),
                          (UI_FIELDS_GUIDE, UI_FIELDS)):
        by_field = {g["field"]: g for g in guide}
        for f in fields:
            assert by_field[f]["description"] and by_field[f]["example"], f


def test_template_assertion_sheet_and_guide_same_source():
    wb = openpyxl.load_workbook(io.BytesIO(template_workbook("api")),
                                data_only=True)
    assert wb.sheetnames == ["Sheet1", "断言模版", "填写说明"]
    rows = list(wb["断言模版"].iter_rows(values_only=True))
    assert [r[0] for r in rows[1:]] == ["状态码", "code码", "响应时间",
                                        "字符串", "类型", "综合"]
    assert [r[1] for r in rows[1:]] == [t["check"]
                                        for t in ASSERTION_TEMPLATES]
    assert rows[1][1] == '{"status_code":200}'
    assert rows[2][1] == '{"status_code":200,"code":200}'
    assert rows[3][1] == '{"status_code":200,"time":100}'
    assert rows[4][1] == '{"status_code":200,"str":("小米","success")}'
    assert rows[5][1] == ('{"status_code":200,"type":'
                          '({"check_name":"available","check_type":bool,'
                          '"index":"all"},)}')
    assert all(r[2] in (None, "") for r in rows[1:])  # expected 留空
    # 第三 sheet 与 field_guide 同源：规则/示例逐列一致
    guide_rows = list(wb["填写说明"].iter_rows(values_only=True))[1:]
    by_field = {g["field"]: g for g in API_FIELDS_GUIDE}
    assert [r[0] for r in guide_rows] == API_FIELDS
    for r in guide_rows:
        assert r[1] == by_field[r[0]]["title"]
        assert r[3] == by_field[r[0]]["description"]
        assert r[4] == by_field[r[0]]["example"]
    wb.close()
    wb = openpyxl.load_workbook(io.BytesIO(template_workbook("ui")),
                                data_only=True)
    assert wb.sheetnames == ["Sheet1", "填写说明"]
    assert [r[0] for r in
            list(wb["填写说明"].iter_rows(values_only=True))[1:]] == UI_FIELDS
    wb.close()


def test_sql_pair_validation_import():
    rows = [
        _api_row(title="只填校验", sql_check="select name from t;"),
        _api_row(title="只填预期", sql_expected="测试仓库5"),
        _api_row(title="条数不等",
                 sql_check="(\"select a;\",\"select b;\")",
                 sql_expected="(\"预期1\",)"),
        _api_row(title="单条配对", sql_check="select name from t;",
                 sql_expected="测试仓库5"),
        _api_row(title="多条配对",
                 sql_check="(\"select a;\",\"select b;\")",
                 sql_expected="(\"预期1\",\"预期2\")"),
        _api_row(title="两列同空"),
    ]
    result = parse_workbook(_xlsx(API_HEADERS, API_FIELDS, rows))
    assert [c["fields"]["title"] for c in result["api_cases"]] == \
        ["单条配对", "多条配对", "两列同空"]
    cols = {(e["row"], e["col"]) for e in result["errors"]}
    assert (3, "sql_expected") in cols and (4, "sql_check") in cols
    assert (5, "sql_expected") in cols


def test_sql_pair_validation_create_rejected(client):
    r = client.post("/api/cases/api/create", json={
        "project_id": client.project.id, "fields": {
            "feature": "登录", "title": "sql只填一列", "method": "get",
            "path": "/x", "is_true": True,
            "sql_check": "select name from t;"}})
    assert r.status_code == 422, r.text
    assert r.json()["field"] == "sql_expected"


def test_check_single_and_multi_import():
    rows = [_api_row(title="单断言code", check="code", expected=200),
            _api_row(title="单断言状态码", check="status_code", expected=200),
            _api_row(title="带引号错误", check='"code"', expected=200)]
    rows += [_api_row(title="多重" + t["name"], check=t["check"])
             for t in ASSERTION_TEMPLATES]
    result = parse_workbook(_xlsx(API_HEADERS, API_FIELDS, rows))
    titles = [c["fields"]["title"] for c in result["api_cases"]]
    assert titles == ["单断言code", "单断言状态码"] + \
        ["多重" + t["name"] for t in ASSERTION_TEMPLATES]
    assert {(e["row"], e["col"]) for e in result["errors"]} == {(5, "check")}


def test_locator_eight_kinds_import():
    rows = []
    for i, by in enumerate(LOCATOR_ORDER):
        row = {f: None for f in UI_FIELDS}
        if i == 0:
            row.update({"id": "ui_0001", "feature": "仓库", "story": "新增",
                        "title": "定位全集", "is_true": True})
        row.update({"step_num": i + 1, "step_name": by, "keyword": "click",
                    "by": by, "value": "x"})
        rows.append([row[f] for f in UI_FIELDS])
    bad = {f: None for f in UI_FIELDS}
    bad.update({"step_num": 9, "step_name": "坏定位", "keyword": "click",
                "by": "css", "value": ".x"})
    rows.append([bad[f] for f in UI_FIELDS])
    result = parse_workbook(_xlsx(UI_HEADERS, UI_FIELDS, rows))
    assert len(result["ui_cases"]) == 1
    assert [s["fields"]["by"] for s in result["ui_cases"][0]["steps"]] == \
        LOCATOR_ORDER
    assert {(e["row"], e["col"]) for e in result["errors"]} == {(11, "by")}
    assert LOCATOR_ORDER == ["xpath", "css selector", "id", "name",
                             "class name", "tag name", "link text",
                             "partial link text"]


def test_method_full_set_import():
    assert METHOD_ORDER == ["get", "post", "put", "patch", "delete",
                            "head", "options", "trace", "connect"]
    rows = [_api_row(title=m, method=m) for m in METHOD_ORDER]
    rows.append(_api_row(title="坏方法", method="fetch"))
    result = parse_workbook(_xlsx(API_HEADERS, API_FIELDS, rows))
    assert [c["fields"]["method"] for c in result["api_cases"]] == \
        METHOD_ORDER
    assert {(e["row"], e["col"]) for e in result["errors"]} == \
        {(12, "method")}


def test_create_case_no_default_business_values(client):
    r = client.post("/api/cases/api/create", json={
        "project_id": client.project.id, "fields": {
            "feature": "登录", "title": "无默认值", "method": "trace",
            "path": "/x", "is_true": True, "is_mock": False}})
    assert r.status_code == 200, r.text
    fields = r.json()["fields"]
    for f in ("story", "order", "headers", "params", "data", "json",
              "files", "check", "expected", "sql_check", "sql_expected",
              "jsonExData", "sqlExData", "reExData", "reruns"):
        assert fields.get(f) in (None, ""), (f, fields.get(f))
    # 开关按现有语义：传入值原样保留
    assert fields["is_true"] is True and fields["is_mock"] is False
