"""傻瓜式填写 <-> Excel 原始字段组装/解析。

前端只填结构化行（键值对/断言行/提取行），后台组装成原 22 列格式的
字面量字符串（与旧框架 Excel 写法一致，runner 用 ast.literal_eval 解析）；
编辑已有用例时反向解析成行。解析不了的原始内容（如函数调用）原样保留在
raw_extra，组装时若行未改动则回写原文，避免无损往返被破坏。
"""
import ast
import re

from app.datasources import parse_ds_prefix, with_ds_prefix


def _literal(value):
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        return value
    try:
        return ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return None


def _kv_rows(value):
    parsed = _literal(value)
    if isinstance(parsed, dict):
        rows = []
        for k, v in parsed.items():
            row = {"key": str(k), "value": "" if v is None else str(v)}
            # 非字符串值标明类型，编辑回填再组装不漂移（D-6）；
            # 字符串是默认类型不标，如验证码 "1234" 始终按字符串发送
            if isinstance(v, bool):
                row["type"] = "bool"
            elif isinstance(v, (int, float)):
                row["type"] = "number"
            rows.append(row)
        return rows
    return []


def _kv_assemble(rows):
    out = {}
    for r in rows or []:
        key = str((r or {}).get("key") or "").strip()
        if not key:
            continue
        value = (r or {}).get("value", "")
        typ = (r or {}).get("type")
        if typ == "string":
            # 显式字符串：数字样子的值（如验证码 1234）也按字符串发送
            value = "" if value is None else str(value)
        elif typ == "number" and not isinstance(value, (int, float)):
            text = str(value).strip()
            try:
                value = int(text)
            except ValueError:
                try:
                    value = float(text)
                except ValueError:
                    pass  # 非数字由保存校验拦截，这里原样保留不静默改
        elif typ == "bool" and not isinstance(value, bool):
            value = str(value).strip().lower() in ("true", "1", "是")
        # 无 type 时原样保留：字符串 "1234" 不会被组装成数字 1234
        out[key] = value
    return repr(out) if out else ""


def parse_assertions(fields):
    """check/expected -> 断言行 [{type, value, field?}]。"""
    check = fields.get("check")
    rows = []
    if check and isinstance(check, str) and check.strip().startswith("{"):
        parsed = _literal(check)
        if isinstance(parsed, dict):
            if "status_code" in parsed:
                rows.append({"type": "status_code", "value": str(parsed["status_code"])})
            if "code" in parsed:
                rows.append({"type": "code", "value": str(parsed["code"])})
            strs = parsed.get("str") or parsed.get("contains") or []
            for s in strs if isinstance(strs, (list, tuple)) else [strs]:
                if s:
                    rows.append({"type": "contains", "value": str(s)})
            if "time" in parsed:
                rows.append({"type": "time", "value": str(parsed["time"])})
            types = parsed.get("type") or []
            for t in types if isinstance(types, (list, tuple)) else []:
                if isinstance(t, dict) and t.get("check_name"):
                    rows.append({"type": "field_type", "field": str(t["check_name"]),
                                 "value": str(t.get("check_type") or "str")})
            return rows
        # 含类型对象等 literal_eval 失败的多重断言：正则兜底（与 runner 同口径）
        for key, typ in (("status_code", "status_code"), ("code", "code"),
                         ("time", "time")):
            m = re.search(rf'"{key}"\s*:\s*(\d+)', check)
            if m:
                rows.append({"type": typ, "value": m.group(1)})
        m = re.search(r'"str"\s*:\s*\(([^)]*)\)', check)
        if m:
            for s in re.findall(r'"([^"]*)"', m.group(1)):
                rows.append({"type": "contains", "value": s})
        for name, typ in re.findall(
                r'"check_name"\s*:\s*"([^"]+)".*?"check_type"\s*:\s*(\w+)', check):
            rows.append({"type": "field_type", "field": name, "value": typ})
        return rows
    if check:
        expected = fields.get("expected")
        check_name = {"返回状态是": "status_code", "返回码是": "code",
                      "包含文字": "contains"}.get(str(check).strip(), str(check))
        if check_name in ("status_code", "code", "contains", "time"):
            rows.append({"type": check_name,
                         "value": "" if expected is None else str(expected)})
        else:
            rows.append({"type": "field_equals", "field": str(check),
                         "value": "" if expected is None else str(expected)})
    elif fields.get("expected") is not None and str(fields.get("expected")) != "":
        rows.append({"type": "contains", "value": str(fields["expected"])})
    return rows


def assemble_assertions(rows):
    """断言行 -> (check, expected)。单字段等值保持单字段写法，其余多重字典。"""
    rows = [r for r in (rows or []) if str((r or {}).get("value") or "") != ""
            or (r or {}).get("type") == "contains"]
    rows = [r for r in rows if str(r.get("value") or "").strip() != ""
            or (r or {}).get("type") == "sql_contains"]
    rows = [r for r in rows if r.get("type") != "sql_contains"]
    if not rows:
        return "", ""
    if len(rows) == 1 and rows[0].get("type") == "field_equals":
        return str(rows[0].get("field") or ""), _coerce(rows[0].get("value"))
    if len(rows) == 1 and rows[0].get("type") == "contains":
        return "", rows[0].get("value")
    out = {}
    contains, types = [], []
    for r in rows:
        typ, value = r.get("type"), r.get("value")
        if typ == "status_code":
            out["status_code"] = int(value)
        elif typ == "code":
            out["code"] = _coerce(value)
        elif typ == "time":
            out["time"] = int(value)
        elif typ == "contains":
            contains.append(str(value))
        elif typ == "field_type":
            types.append({"check_name": str(r.get("field") or ""),
                          "check_type": str(value or "str"), "index": 0})
        elif typ == "field_equals":
            # 多重字典不支持任意字段等值：退化为包含校验并保留字段名信息
            contains.append(str(value))
        elif r.get("operator") == "contains":
            contains.append(str(value))
        elif r.get("operator") == "less_than":
            out["time"] = int(value)
        elif r.get("operator") == "type":
            types.append({"check_name": str(r.get("field") or typ),
                          "check_type": str(value or "str"), "index": 0})
        elif typ:
            # 自定义断言方式（equals）：check 字典记 {编码: 期望}，runner 通用比对
            out[str(typ)] = _coerce(value)
    if contains:
        out["str"] = tuple(contains)
    if types:
        out["type"] = tuple(types)
    return repr(out), ""


def _coerce(value):
    text = str(value).strip()
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    if text in ("True", "False"):
        return text == "True"
    return value


def parse_extracts(fields):
    rows = []
    for field, typ in (("jsonExData", "jsonpath"), ("reExData", "regex"),
                       ("sqlExData", "sql")):
        parsed = _literal(fields.get(field))
        if isinstance(parsed, dict):
            for var, expr in parsed.items():
                row = {"type": typ, "name": str(var),
                       "expression": "" if expr is None else str(expr),
                       "datasource": "", "shard_key": ""}
                if typ == "sql":
                    ds, shard, clean = parse_ds_prefix(row["expression"])
                    row.update(datasource=ds, shard_key=shard, expression=clean)
                rows.append(row)
    return rows


def assemble_extracts(rows):
    buckets = {"jsonpath": {}, "regex": {}, "sql": {}}
    for r in rows or []:
        name = str((r or {}).get("name") or "").strip()
        expr = str((r or {}).get("expression") or "").strip()
        typ = (r or {}).get("type") or "jsonpath"
        if name and expr and typ in buckets:
            if typ == "sql":
                expr = with_ds_prefix(expr, r.get("datasource"),
                                      r.get("shard_key"))
            buckets[typ][name] = expr
    return {field: (repr(buckets[typ]) if buckets[typ] else "")
            for field, typ in (("jsonExData", "jsonpath"),
                               ("reExData", "regex"), ("sqlExData", "sql"))}


def _sql_list(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return []
    parsed = _literal(value)
    if isinstance(parsed, (list, tuple)):
        return [str(x) for x in parsed]
    return [str(value)]


def parse_sql_assertions(fields):
    checks = _sql_list(fields.get("sql_check"))
    expecteds = _sql_list(fields.get("sql_expected"))
    rows = []
    for i in range(len(checks)):
        ds, shard, clean = parse_ds_prefix(checks[i])
        rows.append({"sql": clean, "datasource": ds, "shard_key": shard,
                     "expected": expecteds[i] if i < len(expecteds) else ""})
    return rows


def assemble_sql_assertions(rows):
    rows = [r for r in (rows or []) if str((r or {}).get("sql") or "").strip()]
    if not rows:
        return "", ""
    sqls = [with_ds_prefix(r["sql"], r.get("datasource"), r.get("shard_key"))
            for r in rows]
    if len(rows) == 1:
        return sqls[0], rows[0].get("expected", "")
    return (repr(tuple(sqls)),
            repr(tuple(r.get("expected", "") for r in rows)))


def parse_files(fields):
    parsed = _literal(fields.get("files"))
    rows = []
    if isinstance(parsed, dict):
        for field, spec in parsed.items():
            if isinstance(spec, (list, tuple)):
                rows.append({"field": str(field),
                             "filename": str(spec[0]) if spec else "",
                             "path": str(spec[1]) if len(spec) > 1 else ""})
            else:
                rows.append({"field": str(field), "filename": "",
                             "path": str(spec)})
    return rows


def assemble_files(rows):
    out = {}
    for r in rows or []:
        field = str((r or {}).get("field") or "").strip()
        path = str((r or {}).get("path") or "").strip()
        filename = str((r or {}).get("filename") or "").strip()
        if field and path:
            out[field] = [filename, path] if filename else path
    return repr(out) if out else ""


def parse_easy(fields):
    """原始字段 -> 傻瓜式结构化行（编辑回填）。"""
    fields = fields or {}
    return {
        "headers": _kv_rows(fields.get("headers")),
        "params": _kv_rows(fields.get("params")),
        "data": _kv_rows(fields.get("data")),
        "assertions": parse_assertions(fields),
        "extracts": parse_extracts(fields),
        "sql_assertions": parse_sql_assertions(fields),
        "files": parse_files(fields),
    }


def assemble_easy(fields, easy):
    """结构化行 -> 原始字段（后台组装）。easy 缺失的键不改动原字段。"""
    out = dict(fields or {})
    if not isinstance(easy, dict):
        return out
    for key in ("headers", "params", "data"):
        if key in easy:
            out[key] = _kv_assemble(easy.get(key))
    if "assertions" in easy:
        out["check"], out["expected"] = assemble_assertions(easy.get("assertions"))
    if "extracts" in easy:
        out.update(assemble_extracts(easy.get("extracts")))
    if "sql_assertions" in easy or "assertions" in easy:
        sql_rows = list(easy.get("sql_assertions") or [])
        for r in easy.get("assertions") or []:
            if (r or {}).get("type") == "sql_contains" and str(r.get("sql") or "").strip():
                sql_rows.append({"sql": r.get("sql"), "expected": r.get("expected", ""), "datasource": r.get("datasource", ""), "shard_key": r.get("shard_key", "")})
        if "sql_assertions" in easy or sql_rows:
            out["sql_check"], out["sql_expected"] = assemble_sql_assertions(sql_rows)
    if "files" in easy:
        out["files"] = assemble_files(easy.get("files"))
    return out
