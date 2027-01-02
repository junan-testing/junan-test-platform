"""Excel import/export with lossless round-trip.

Dual-layer: raw cell (value+type) is kept verbatim; structured fields hold
current values. Export writes raw unless the field was edited in platform.
"""
import ast
import io
import json
import re
from datetime import datetime
import openpyxl
from openpyxl import Workbook

API_FIELDS = ["id","feature","story","order","title","method","path","headers","params","data","json","files","check","expected","sql_check","sql_expected","jsonExData","sqlExData","reExData","reruns","is_mock","is_true"]
API_HEADERS = ["编号","模块","场景","执行顺序","标题","请求方式","路径","请求头","url参数","data参数","json参数","文件参数","校验字段","预期结果","数据库校验内容","数据库预期结果","json提取","sql提取","正则提取","重试次数","是否是mock接口","是否执行"]
UI_FIELDS = ["id","feature","story","title","step_num","step_name","keyword","by","value","data","index","is_true"]
UI_HEADERS = ["编号","模块","场景","标题","步骤序号","步骤名称","关键动作","定位方式","定位值","输入数据","组元素索引","是否执行"]
# UI 关键字清单单源在 ui_keywords 注册表（与 ui_runner 实现同源派生）
from .ui_keywords import KEYWORD_INFO, KEYWORDS  # noqa: E402,F401


# 请求方式全集（框架 9 种）与定位方式全集（8 种），顺序即下拉/说明顺序
METHOD_ORDER = ["get", "post", "put", "patch", "delete", "head",
                "options", "trace", "connect"]
METHODS = set(METHOD_ORDER)
LOCATOR_ORDER = ["xpath", "css selector", "id", "name", "class name",
                 "tag name", "link text", "partial link text"]
LOCATORS = set(LOCATOR_ORDER)

def _norm_bool(v):
    """是/否/true/false/1/0/布尔 -> bool；无法识别返回 None 标记。"""
    if isinstance(v, bool):
        return v
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    t = str(v).strip().lower()
    if t in ("是", "true", "1", "yes", "y", "启用"):
        return True
    if t in ("否", "false", "0", "no", "n", "停用"):
        return False
    return "invalid"

def _norm_int(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        return int(float(v)) if isinstance(v, (int, float)) else int(str(v).strip())
    except (TypeError, ValueError):
        return "invalid"

_VAR_RE = re.compile(r"\{\{[^{}]*\}\}")
_FUNC_CALL_RE = re.compile(
    r"[A-Za-z_][A-Za-z0-9_]*\s*\([^()]*\)(?:\s*\[[^\]]*\])?")
_BARE_TYPE_RE = re.compile(
    r"(:\s*)(int|str|float|bool|list|dict)(\s*[,}])")
_CHECK_TYPES = ("int", "str", "float", "bool", "list", "dict")
# 字典形字段：填了且以 {/[ 开头就必须能解析且是字典（json 允许数组 body）
_DICT_FIELDS = {
    "headers": "请求头", "params": "url参数", "data": "data参数",
    "files": "文件参数", "jsonExData": "json提取",
    "sqlExData": "sql提取", "reExData": "正则提取",
}
_DICT_EXAMPLES = {
    "headers": '{"x-auth-token":"{{token}}"}', "params": '{"pageIndex":1}',
    "data": '{"code":"test_ck_04"}', "files": '{"file":"/data/demo.xlsx"}',
    "jsonExData": '{"token":"token"}',
    "sqlExData": '{"store":"select id from t"}',
    "reExData": '{"ck_id":"id=(\\\\d+)"}',
}


def _parse_literal_cell(text):
    """解析字典形单元格，兼容真实种子 Excel 的旧写法，不误杀：

    JSON / Python 字面量（单引号、元组、True）/ {{变量}} 占位 /
    函数调用 get_res_sn_text()["sn"]（未实现但种子里有，导入须保留）/
    多重断言里的裸类型名 check_type:int。返回 (值, 是否成功)。
    """
    raw = str(text).strip()
    try:
        return json.loads(raw), True
    except ValueError:
        pass
    normalized = _VAR_RE.sub("0", raw)
    normalized = _FUNC_CALL_RE.sub('"__func__"', normalized)
    normalized = _BARE_TYPE_RE.sub(r'\1"\2"\3', normalized)
    try:
        return ast.literal_eval(normalized), True
    except (ValueError, SyntaxError):
        return None, False


def _validate_dict_field(field, value, err):
    if value is None or not isinstance(value, str) or not value.strip():
        return
    text = value.strip()
    if text[0] not in "{[":
        return  # 纯文本/函数调用等非字典写法不在此拦截
    label = _DICT_FIELDS.get(field, field)
    example = _DICT_EXAMPLES.get(field, '{"键":"值"}')
    parsed, ok = _parse_literal_cell(text)
    if not ok:
        err(field, f"{label}（{field}）格式不对：以 {{ 或 [ 开头必须是合法的"
                   f"JSON/字典写法，请改成如 {example}，"
                   "注意引号、逗号、括号要配对")
        return
    if field != "json" and not isinstance(parsed, dict):
        err(field, f"{label}（{field}）应填字典，如 {example}，"
                   f"不要填数组/列表")
        return
    if field in ("jsonExData", "sqlExData", "reExData") \
            and isinstance(parsed, dict):
        for var_name in parsed:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(var_name)):
                err(field, f"{label}（{field}）保存到的变量名不合法："
                           f"{var_name!r}。建议用英文小写加下划线，"
                           "如 order_no（订单号）、token（令牌），"
                           "后面用 {{变量名}} 引用")


def _looks_like_bad_number(text):
    """像数字但写错（如 200.5.1、1..2、--3）；纯文本预期不误杀。"""
    if not re.fullmatch(r"[+-]?[\d.]+([eE][+-]?\d*)?", text):
        return False
    try:
        float(text)
        return False
    except ValueError:
        return True


def _validate_check_expected(vals, err):
    """check/expected 复杂字段校验（人话定位：说清改什么）。"""
    check, expected = vals.get("check"), vals.get("expected")
    check_text = "" if check is None else str(check).strip()
    if check_text.startswith("{") or check_text.startswith("["):
        parsed, ok = _parse_literal_cell(check_text)
        if not ok or not isinstance(parsed, dict):
            err("check", "校验字段（check）的多重断言格式不对：请改成字典写法，"
                         "如 {\"status_code\":200,\"code\":200}，"
                         "或单字段填法 check 填 code、expected 填 200；"
                         "注意引号、逗号、括号要配对")
            return
        for key in ("status_code", "time"):
            if key in parsed:
                value = parsed[key]
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    err("check", f"多重断言里 {key} 应填数字"
                                 f"（{'HTTP 状态码如 200' if key == 'status_code' else '耗时上限毫秒如 1000'}），"
                                 f"实际为 {value!r}，请改成数字")
                elif key == "status_code" and not 100 <= value <= 599:
                    err("check", f"多重断言里 status_code 应在 100~599 之间，"
                                 f"实际为 {value}，请改成如 200")
                elif key == "time" and value < 0:
                    err("check", f"多重断言里 time 不能为负数，实际为 {value}")
        for key in ("str", "contains"):
            if key in parsed:
                value = parsed[key]
                items = value if isinstance(value, (list, tuple)) else [value]
                if not all(isinstance(x, str) for x in items):
                    err("check", f"多重断言里 {key} 应填要包含的文字，"
                                 "如 \"str\":(\"success\",)，请改成文字")
        if "type" in parsed:
            value = parsed["type"]
            items = value if isinstance(value, (list, tuple)) else [value]
            for item in items:
                if not isinstance(item, dict) or not item.get("check_name") \
                        or str(item.get("check_type")) not in _CHECK_TYPES:
                    err("check", "多重断言里 type 应填如 "
                                 "{\"check_name\":\"code\",\"check_type\":int}，"
                                 "check_type 只能是 int/str/float/bool/list/dict，"
                                 f"实际为 {item!r}")
                    break
        return
    if check_text:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.\-]*", check_text) \
                and check_text not in ("返回码是", "包含文字"):
            err("check", f"校验字段（check）填法不对：单字段填响应字段名（如 code），"
                         f"或填 status_code（状态码）/contains（包含文字）/time（耗时），"
                         f"多重断言填字典如 {{\"status_code\":200,\"code\":200}}；"
                         f"实际为 {check_text!r}，请按上面改")
            return
        if expected is None or (isinstance(expected, str)
                                and not expected.strip()):
            err("expected", f"预期结果（expected）不能为空：check 填了 "
                            f"{check_text}，expected 要填期望值"
                            + ("，如 200" if check_text in ("status_code", "code")
                               else ""))
            return
        if check_text == "status_code":
            nv = _norm_int(expected)
            if nv is None or nv == "invalid" or not 100 <= nv <= 599:
                err("expected", f"预期结果（expected）应填 HTTP 状态码数字"
                                f"（100~599，如 200），实际为 {expected!r}")
            return
        if check_text == "time":
            try:
                if float(expected) < 0:
                    raise ValueError
            except (TypeError, ValueError):
                err("expected", f"预期结果（expected）应填耗时上限毫秒数字"
                                f"（如 1000），实际为 {expected!r}")
            return
        # 单字段：expected 像数字/布尔/JSON 时须可解析，纯文本放行
        if isinstance(expected, str):
            text = expected.strip()
            if text[:1] in "{[":
                _, ok = _parse_literal_cell(text)
                if not ok:
                    err("expected", "预期结果（expected）以 { 或 [ 开头必须是"
                                    "合法 JSON/字典写法，请检查引号、逗号、括号；"
                                    "若只是普通文字预期，不要以 { 或 [ 开头")
            elif _looks_like_bad_number(text):
                err("expected", f"预期结果（expected）像数字但写错了：{text!r}，"
                                "请改成如 200 或 200.5；若是文字预期请写完整文字")
            elif text.lower() in ("tru", "fals", "ture", "flase"):
                err("expected", f"预期结果（expected）布尔值写错了：{text!r}，"
                                "请改成 true 或 false")


def _sql_item_count(value):
    """sql_check/sql_expected 条数：元组写法数条数，单条为 1。

    返回 (条数, 是否元组写法)。括号开头但解析不出元组的按单条文本处理
    （如预期值本身带括号），不误杀；对方是元组时由条数对比报错。
    """
    if isinstance(value, (list, tuple)):
        return len(value), True
    text = str(value).strip()
    if text.startswith("("):
        parsed, ok = _parse_literal_cell(text)
        if ok and isinstance(parsed, (list, tuple)):
            return len(parsed), True
    return 1, False


def validate_sql_pair(vals):
    """数据库校验两列校验，返回 [(field, message)]，无错为空。

    两列同填同空；多条两列都写元组、顺序一一对应、条数相等。
    """
    check, expected = vals.get("sql_check"), vals.get("sql_expected")
    has_check = check is not None and str(check).strip() != ""
    has_expected = expected is not None and str(expected).strip() != ""
    if not has_check and not has_expected:
        return []
    if has_check != has_expected:
        empty = "sql_expected" if has_check else "sql_check"
        label = "数据库预期结果" if has_check else "数据库校验内容"
        filled = "sql_check" if has_check else "sql_expected"
        return [(empty, f"{label}（{empty}）不能为空：数据库校验两列同填同空，"
                         f"已填 {filled}，{empty} 也要填；不用数据库校验就两列都清空")]
    n_check, tuple_check = _sql_item_count(check)
    n_expected, tuple_expected = _sql_item_count(expected)
    if tuple_check != tuple_expected or n_check != n_expected:
        return [("sql_expected",
                 f"数据库校验条数对不上：sql_check {n_check} 条、"
                 f"sql_expected {n_expected} 条。单条两列各写一条；"
                 "多条两列都写元组、顺序一一对应、条数相等，如 "
                 'sql_check ("SQL1","SQL2")、sql_expected ("预期1","预期2")')]
    return []


def encode(v):
    if v is None: return {"t": "none", "v": None}
    if isinstance(v, bool): return {"t": "bool", "v": v}
    if isinstance(v, int): return {"t": "int", "v": v}
    if isinstance(v, float): return {"t": "float", "v": v}
    if isinstance(v, datetime): return {"t": "datetime", "v": v.isoformat()}
    return {"t": "str", "v": str(v)}

def decode(e):
    if not e or e["t"] == "none": return None
    if e["t"] == "datetime": return datetime.fromisoformat(e["v"])
    return e["v"]

def parse_workbook(data: bytes, keywords=None):
    """Return dict(kind, sheets, api_cases, ui_cases, extra_sheets, errors).

    逐行校验：表头字段名、必填非空、取值枚举；编号可空（导入时按模块
    自动生成），填了不许重复。错行进 errors（sheet/row/col/message），
    好行照常返回。说明性 Sheet（断言模版/填写说明）原样保留。
    """
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    result = {"api_cases": [], "ui_cases": [], "extra_sheets": [], "errors": [], "sheet_order": []}
    seen_api, seen_ui = set(), set()
    kw_set = keywords if keywords is not None else KEYWORDS
    for st in wb.worksheets:
        result["sheet_order"].append(st.title)
        rows = list(st.iter_rows(values_only=True))
        keys = [k for k in (rows[1] if len(rows) > 1 else []) if k is not None]
        if set(API_FIELDS) <= set(keys):
            kind, fields = "api", API_FIELDS
        elif set(UI_FIELDS) <= set(keys):
            kind, fields = "ui", UI_FIELDS
        elif len(set(keys) & set(API_FIELDS + UI_FIELDS)) >= 3:
            missing = [f for f in (API_FIELDS if "method" in keys else UI_FIELDS)
                       if f not in keys]
            result["errors"].append({
                "sheet": st.title, "row": 2, "col": ",".join(missing),
                "message": f"表头字段名不完整，缺：{', '.join(missing)}"})
            continue
        else:
            result["extra_sheets"].append({"name": st.title, "rows": [[encode(c) for c in r] for r in rows]})
            continue
        header_row = [encode(c) for c in rows[0][:len(fields)]]
        current_ui = None
        for ri, row in enumerate(rows[2:], start=3):
            cells = {f: encode(row[i] if i < len(row) else None) for i, f in enumerate(fields)}
            vals = {f: decode(cells[f]) for f in fields}
            if all(v is None or (isinstance(v, str) and not v.strip())
                   for v in vals.values()):
                continue
            row_errors = []
            def err(col, msg):
                row_errors.append({"sheet": st.title, "row": ri, "col": col, "message": msg})
            for bf in ("is_true", "is_mock"):
                if bf in vals:
                    nb = _norm_bool(vals[bf])
                    if nb == "invalid":
                        err(bf, f"{bf} 只能填是/否或 TRUE/FALSE，实际为 {vals[bf]!r}")
                    elif nb is not None:
                        vals[bf] = nb
            if kind == "api":
                for req in ("feature", "title", "method", "path"):
                    if vals.get(req) is None or not str(vals[req]).strip():
                        err(req, f"{req} 必填，不能为空")
                if vals.get("method") and str(vals["method"]).strip().lower() not in METHODS:
                    err("method", f"请求方式只能是 {'/'.join(METHOD_ORDER)}，实际为 {vals['method']!r}")
                for nf in ("order", "reruns"):
                    nv = _norm_int(vals.get(nf))
                    if nv == "invalid" or (nv is not None and nv < 0):
                        err(nf, f"{nf} 必须是大于等于 0 的整数，实际为 {vals[nf]!r}")
                    elif nv is not None:
                        vals[nf] = nv
                for df in (*_DICT_FIELDS, "json"):
                    _validate_dict_field(df, vals.get(df), err)
                _validate_check_expected(vals, err)
                for _f, _m in validate_sql_pair(vals):
                    err(_f, _m)
                uid = str(vals["id"]).strip() if vals["id"] is not None else ""
                if uid and uid in seen_api:
                    err("id", f"编号重复: {uid}")
                if row_errors:
                    result["errors"].extend(row_errors); continue
                if uid:
                    seen_api.add(uid)
                vals["id"] = uid or None
                result["api_cases"].append({"case_uid": uid, "sheet": st.title, "row_order": ri,
                    "fields": vals, "raw": {"cells": cells, "header_row": header_row}})
            else:
                by_val = vals.get("by")
                if by_val is not None and str(by_val).strip() \
                        and str(by_val).strip() not in LOCATORS:
                    err("by", f"定位方式只能是 {'/'.join(LOCATOR_ORDER)}，"
                              f"实际为 {by_val!r}")
                kw = vals.get("keyword")
                if not kw or not str(kw).strip():
                    err("keyword", "keyword 必填，不能为空")
                elif kw not in kw_set:
                    err("keyword", f"未知关键字: {kw}，请改成关键字清单里的名称，"
                                   "如 click/input/extract_text/get_attribute/login")
                if kw in ("login", "get_attribute", "extract_text",
                          "scroll_to", "drag_and_drop"):
                    data_val = vals.get("data")
                    if isinstance(data_val, str) and data_val.strip()[:1] in "{[":
                        parsed, ok = _parse_literal_cell(data_val)
                        if not ok or not isinstance(parsed, dict):
                            err("data", f"关键字 {kw} 的数据（data）应填字典，"
                                        + ("如 {'变量名':'text'}（把元素文本保存到变量）"
                                           if kw == "extract_text" else
                                           "如 {'变量名':'属性名'}"
                                           if kw == "get_attribute" else
                                           "请检查引号、逗号、括号是否配对"))
                nv = _norm_int(vals.get("step_num"))
                if str(vals.get("step_num")).strip() == "debug":
                    nv = None  # 旧框架调试等待步 step_num 写 debug，保留原值
                if nv == "invalid":
                    err("step_num", f"step_num 必须是整数，实际为 {vals['step_num']!r}")
                elif nv is not None:
                    vals["step_num"] = nv
                is_first = any(vals.get(k) is not None and str(vals[k]).strip()
                               for k in ("id", "feature", "title"))
                if is_first:
                    for req in ("feature", "title"):
                        if vals.get(req) is None or not str(vals[req]).strip():
                            err(req, f"{req} 必填，不能为空（用例首行）")
                    uid = str(vals["id"]).strip() if vals["id"] is not None else ""
                    if uid and uid in seen_ui:
                        err("id", f"编号重复: {uid}")
                    if row_errors:
                        result["errors"].extend(row_errors); current_ui = None; continue
                    if uid:
                        seen_ui.add(uid)
                    current_ui = {"case_uid": uid, "sheet": st.title, "row_order": ri,
                        "fields": {k: vals[k] for k in ("id","feature","story","title","is_true")},
                        "raw": {"cells": cells, "header_row": header_row}, "steps": []}
                    current_ui["fields"]["id"] = uid or None
                    result["ui_cases"].append(current_ui)
                else:
                    if current_ui is None:
                        err("id", "步骤行之前没有用例首行")
                    if row_errors:
                        result["errors"].extend(row_errors); continue
                step_fields = {k: vals[k] for k in ("step_num","step_name","keyword","by","value","data","index")}
                if step_fields.get("step_num") is None:
                    step_fields["step_num"] = len(current_ui["steps"]) + 1
                current_ui["steps"].append({"row_order": ri, "fields": step_fields,
                    "raw": {"cells": cells, "header_row": header_row}})
    wb.close()
    result["kind"] = "api" if result["api_cases"] and not result["ui_cases"] else ("ui" if result["ui_cases"] else "unknown")
    return result

def _cell_value(fields, raw_cells, edited, field):
    if field in (edited or []):
        return fields.get(field)
    return decode(raw_cells.get(field)) if raw_cells else fields.get(field)

def build_workbook(kind, cases, extra_sheets=None, sheet_order=None):
    """cases: list of objects/dicts with sheet,row_order,fields,raw,edited (+steps for ui)."""
    fields, headers = (API_FIELDS, API_HEADERS) if kind == "api" else (UI_FIELDS, UI_HEADERS)
    wb = Workbook(); wb.remove(wb.active)
    by_sheet = {}
    for c in cases:
        by_sheet.setdefault(c["sheet"], []).append(c)
    extra = {e["name"]: e for e in (extra_sheets or [])}
    order = sheet_order or list(by_sheet.keys()) + [n for n in extra if n not in by_sheet]
    for name in order:
        if name in extra and name not in by_sheet:
            ws = wb.create_sheet(name)
            for r in extra[name]["rows"]:
                ws.append([decode(c) for c in r])
            continue
        if name not in by_sheet:
            continue
        ws = wb.create_sheet(name)
        first = sorted(by_sheet[name], key=lambda c: c["row_order"])[0]
        header = [decode(c) for c in first["raw"].get("header_row", [])] or headers
        ws.append((header + [None] * len(fields))[:len(fields)])
        ws.append(fields)
        for c in sorted(by_sheet[name], key=lambda c: c["row_order"]):
            if kind == "api":
                ws.append([_cell_value(c["fields"], c["raw"].get("cells", {}), c.get("edited"), f) for f in fields])
            else:
                for i, s in enumerate(sorted(c["steps"], key=lambda s: s["row_order"])):
                    merged_fields = dict(s["fields"])
                    merged_raw = dict(s["raw"].get("cells", {}))
                    edited = list(s.get("edited") or [])
                    if i == 0:
                        for k in ("id","feature","story","title","is_true"):
                            merged_fields[k] = c["fields"].get(k)
                            if k in (c.get("edited") or []) and k not in edited:
                                edited.append(k)
                    ws.append([_cell_value(merged_fields, merged_raw, edited, f) for f in fields])
    if not wb.sheetnames:
        ws = wb.create_sheet("Sheet1"); ws.append(headers); ws.append(fields)
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()

def template_workbook(kind):
    """下载模板：Sheet1 表头+示例行；接口第二 sheet 框架「断言模版」原版
    6 条、第三 sheet 填写说明；UI 第二 sheet 填写说明。
    断言模版与填写说明均与 field_guide 单一数据源同源。"""
    from .field_guide import (API_FIELDS_GUIDE, ASSERTION_TEMPLATES,
                              UI_FIELDS_GUIDE)
    fields, headers = (API_FIELDS, API_HEADERS) if kind == "api" else (UI_FIELDS, UI_HEADERS)
    wb = Workbook(); ws = wb.active; ws.title = "Sheet1"
    ws.append(headers); ws.append(fields)
    if kind == "api":
        ws.append(["login_0001", "登录", "正常登录", 1, "正常登录获取令牌",
                   "post", "/auth/login", None, None, None,
                   '{"username":"your-username","password":"your-password"}',
                   None, "code", 200, None, None,
                   '{"token":"token"}', None, None, 0, False, True])
        ws2 = wb.create_sheet("断言模版")
        ws2.append(["断言", "check（校验字段）填法",
                    "expected（预期结果）填法", "说明"])
        for t in ASSERTION_TEMPLATES:
            ws2.append([t["name"], t["check"], t["expected"], t["note"]])
    else:
        ws.append(["warehouse_0001", "仓库", "新增仓库", "创建仓库成功",
                   1, "登录系统", "login", None, None,
                   "{'username':'your-username','password':'your-password','code':'2'}",
                   None, True])
        ws.append([None, None, None, None, 2, "点击仓库菜单", "click",
                   "xpath", "//span[.='仓库/库区']", None, None, None])
    guide_rows = {g["field"]: g for g in
                  (API_FIELDS_GUIDE if kind == "api" else UI_FIELDS_GUIDE)}
    guide = wb.create_sheet("填写说明")
    guide.append(["字段", "中文名", "必填", "填写规则", "框架示例"])
    required = {"feature", "title", "method", "path"} if kind == "api" else {"feature", "title", "keyword"}
    for f, h in zip(fields, headers):
        g = guide_rows.get(f) or {}
        guide.append([f, h, "必填" if f in required else "选填",
                      g.get("description", ""), g.get("example", "")])
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()
