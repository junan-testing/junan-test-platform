"""Excel import/export with lossless round-trip.

Dual-layer: raw cell (value+type) is kept verbatim; structured fields hold
current values. Export writes raw unless the field was edited in platform.
"""
import io
from datetime import datetime
import openpyxl
from openpyxl import Workbook

API_FIELDS = ["id","feature","story","order","title","method","path","headers","params","data","json","files","check","expected","sql_check","sql_expected","jsonExData","sqlExData","reExData","reruns","is_mock","is_true"]
API_HEADERS = ["编号","模块","场景","执行顺序","标题","请求方式","路径","请求头","url参数","data参数","json参数","文件参数","校验字段","预期结果","数据库校验内容","数据库预期结果","json提取","sql提取","正则提取","重试次数","是否是mock接口","是否执行"]
UI_FIELDS = ["id","feature","story","title","step_num","step_name","keyword","by","value","data","index","is_true"]
UI_HEADERS = ["编号","模块","场景","标题","步骤序号","步骤名称","关键动作","定位方式","元素信息","数据","组元素索引","是否执行"]
# UI 关键字清单（与 kdt-ui-auto-framework 对应）：名称 -> (分组, 用途说明)
KEYWORD_INFO = {
    "open": ("操作", "打开 URL"), "click": ("操作", "点击元素"),
    "input": ("操作", "向输入框输入文本"), "clear": ("操作", "清空输入框"),
    "wait": ("操作", "等待指定秒数"), "shot": ("操作", "截图"),
    "refresh": ("操作", "刷新页面"), "forward": ("操作", "浏览器前进"),
    "back": ("操作", "浏览器后退"), "switch_to_window": ("操作", "切换窗口"),
    "select_by_text": ("操作", "下拉框按文本选择"), "select_by_value": ("操作", "下拉框按 value 选择"),
    "accept_alert": ("操作", "接受弹窗"), "dismiss_alert": ("操作", "取消弹窗"),
    "scroll_to": ("操作", "滚动页面位置"), "execute_js": ("操作", "执行 JavaScript"),
    "double_click": ("操作", "双击元素"), "right_click": ("操作", "右键点击元素"),
    "move_to_element": ("操作", "鼠标移动到元素"), "drag_and_drop": ("操作", "拖拽元素"),
    "enter": ("操作", "回车"), "upload": ("操作", "文件上传"),
    "switch_to_frame": ("操作", "切入 iframe"), "switch_to_default_content": ("操作", "切回主文档"),
    "find": ("操作", "查找元素"), "locate": ("操作", "定位元素"),
    "assert_url": ("断言", "断言当前 URL"), "assert_title": ("断言", "断言页面标题"),
    "assert_text": ("断言", "断言元素文本"), "assert_alert_text": ("断言", "断言弹窗文本"),
    "assert_element_exist": ("断言", "断言元素存在"),
    "login": ("业务", "登录系统"), "get_attribute": ("业务", "获取元素属性值"),
}
KEYWORDS = set(KEYWORD_INFO)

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
    """Return dict(kind, sheets, api_cases, ui_cases, extra_sheets, errors)."""
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    result = {"api_cases": [], "ui_cases": [], "extra_sheets": [], "errors": [], "sheet_order": []}
    seen_api, seen_ui = set(), set()
    for st in wb.worksheets:
        result["sheet_order"].append(st.title)
        rows = list(st.iter_rows(values_only=True))
        keys = list(rows[1]) if len(rows) > 1 else []
        keys = [k for k in keys if k is not None]
        if set(API_FIELDS) <= set(keys):
            kind, fields = "api", API_FIELDS
        elif set(UI_FIELDS) <= set(keys):
            kind, fields = "ui", UI_FIELDS
        else:
            # explanatory sheet (e.g. 断言模版): keep raw rows for export
            result["extra_sheets"].append({"name": st.title, "rows": [[encode(c) for c in r] for r in rows]})
            continue
        header_row = [encode(c) for c in rows[0][:len(fields)]]
        current_ui = None
        for ri, row in enumerate(rows[2:], start=3):
            cells = {f: encode(row[i] if i < len(row) else None) for i, f in enumerate(fields)}
            vals = {f: decode(cells[f]) for f in fields}
            if all(v is None for v in vals.values()):
                continue
            def err(col, msg):
                result["errors"].append({"sheet": st.title, "row": ri, "col": col, "message": msg})
            if vals.get("is_true") is not None and not isinstance(vals["is_true"], bool):
                err("is_true", f"is_true 应为布尔值，实际为 {type(vals['is_true']).__name__}")
                continue
            if kind == "api":
                uid = str(vals["id"]) if vals["id"] is not None else ""
                if not uid:
                    err("id", "id 为空"); continue
                if uid in seen_api:
                    err("id", f"id 重复: {uid}"); continue
                seen_api.add(uid)
                result["api_cases"].append({"case_uid": uid, "sheet": st.title, "row_order": ri,
                    "fields": vals, "raw": {"cells": cells, "header_row": header_row}})
            else:
                kw = vals.get("keyword")
                if kw is not None and kw not in (keywords if keywords is not None else KEYWORDS):
                    err("keyword", f"未知关键字: {kw}"); continue
                if vals["id"] is not None:
                    uid = str(vals["id"])
                    if uid in seen_ui:
                        err("id", f"id 重复: {uid}"); current_ui = None; continue
                    seen_ui.add(uid)
                    current_ui = {"case_uid": uid, "sheet": st.title, "row_order": ri,
                        "fields": {k: vals[k] for k in ("id","feature","story","title","is_true")},
                        "raw": {"cells": cells, "header_row": header_row}, "steps": []}
                    result["ui_cases"].append(current_ui)
                if current_ui is None:
                    err("id", "步骤行之前没有用例首行"); continue
                step_fields = {k: vals[k] for k in ("step_num","step_name","keyword","by","value","data","index")}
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
    fields, headers = (API_FIELDS, API_HEADERS) if kind == "api" else (UI_FIELDS, UI_HEADERS)
    wb = Workbook(); ws = wb.active; ws.title = "Sheet1"
    ws.append(headers); ws.append(fields)
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()
