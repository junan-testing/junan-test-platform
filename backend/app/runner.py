"""P0 API case runner: Jinja2 rendering, extraction, assertions.

Literal cells are parsed with ast.literal_eval (no eval). Cells containing
function calls (e.g. captcha OCR get_res_sn_text()) fail honestly; that
pre-processing is P1 in the requirements draft.
"""
import ast, json, re, time
import requests
from jinja2 import Template

def render(value, variables):
    if isinstance(value, str) and "{{" in value:
        return Template(value).render(variables)
    if isinstance(value, dict):
        return {k: render(v, variables) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, variables) for v in value]
    return value

def parse_literal(value, variables):
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        return value
    rendered = render(value, variables)
    try:
        return ast.literal_eval(rendered)
    except (ValueError, SyntaxError):
        raise ValueError(f"无法解析字面量（函数调用类前置处理为 P1）: {rendered[:80]}")

def lookup(data, name, index=0):
    """Recursive key lookup, mirroring old framework's $..name behaviour."""
    found = []
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == name:
                    found.append(v)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(data)
    return found[index] if len(found) > index else None

def lookup_all(data, name):
    found = []
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == name:
                    found.append(v)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(data)
    return found

TYPE_MAP = {"int": int, "str": str, "float": float, "bool": bool, "list": list, "dict": dict}

def assert_case(case, resp_json, status_code, elapsed_ms):
    """Return list of failure messages (empty = pass)."""
    failures = []
    check, expected = case.get("check"), case.get("expected")
    if check and isinstance(check, str) and check.strip().startswith("{"):
        # multi-assert dict; may contain tuples / type objects -> regex-assisted parse
        try:
            parsed = ast.literal_eval(check)
        except (ValueError, SyntaxError):
            parsed = {}
            for key in ("status_code", "code", "time"):
                m = re.search(rf'"{key}"\s*:\s*(\d+)', check)
                if m: parsed[key] = int(m.group(1))
            m = re.search(r'"str"\s*:\s*\(([^)]*)\)', check)
            if m: parsed["str"] = tuple(re.findall(r'"([^"]*)"', m.group(1)))
            types = re.findall(r'"check_name"\s*:\s*"([^"]+)".*?"check_type"\s*:\s*(\w+)(?:.*?"index"\s*:\s*("[^"]*"|\d+))?', check)
            if types:
                parsed["type"] = tuple({"check_name": n, "check_type": t,
                    "index": (i.strip('"') if i.startswith('"') else int(i)) if i else 0} for n, t, i in types)
        if "status_code" in parsed and status_code != parsed["status_code"]:
            failures.append(f"status_code {status_code} != {parsed['status_code']}")
        if "code" in parsed and lookup(resp_json, "code") != parsed["code"]:
            failures.append(f"code {lookup(resp_json, 'code')} != {parsed['code']}")
        if "time" in parsed and elapsed_ms > parsed["time"]:
            failures.append(f"耗时 {elapsed_ms}ms > {parsed['time']}ms")
        for s in parsed.get("str", []) if isinstance(parsed.get("str"), (list, tuple)) else [parsed.get("str")]:
            if s and s not in json.dumps(resp_json, ensure_ascii=False):
                failures.append(f"响应不包含: {s}")
        for t in parsed.get("type", []) if isinstance(parsed.get("type"), (list, tuple)) else []:
            if not isinstance(t, dict): continue
            want = TYPE_MAP.get(str(t.get("check_type")))
            if not want: continue
            idx = t.get("index", 0)
            values = lookup_all(resp_json, t["check_name"]) if idx == "all" else [lookup(resp_json, t["check_name"], idx if isinstance(idx, int) else 0)]
            for v in values:
                if not isinstance(v, want) or (want is int and isinstance(v, bool)):
                    failures.append(f"字段 {t['check_name']} 类型应为 {want.__name__}，实际 {type(v).__name__}")
    elif check:
        actual = status_code if check == "status_code" else lookup(resp_json, check)
        if actual != expected:
            failures.append(f"{check} 实际 {actual!r} != 预期 {expected!r}")
    elif expected is not None:
        if str(expected) not in json.dumps(resp_json, ensure_ascii=False):
            failures.append(f"响应不包含预期: {expected}")
    return failures

def extract(case, resp_json, resp_text, variables, log):
    for field, source in (("jsonExData", "json"), ("reExData", "regex")):
        raw = case.get(field)
        if not raw:
            continue
        mapping = parse_literal(raw, variables)
        if not isinstance(mapping, dict):
            continue
        for var, expr in mapping.items():
            if source == "json":
                variables[var] = lookup(resp_json, expr)
            else:
                m = re.search(expr, resp_text)
                variables[var] = m.group(1) if m and m.groups() else (m.group(0) if m else None)
            log.append(f"提取 {var} = {variables[var]!r}")

def run_api_case(case, env, variables):
    """Return (status, duration_ms, detail_lines)."""
    log = []
    if case.get("is_true") is False:
        return "skipped", 0, ["is_true=False，跳过"]
    base = env.mock_url if case.get("is_mock") else env.base_url
    url = (base or "").rstrip("/") + str(render(case.get("path") or "", variables))
    kwargs = {}
    for key in ("headers", "params", "data", "json"):
        parsed = parse_literal(case.get(key), variables)
        if parsed is not None:
            kwargs[key] = render(parsed, variables)
    if case.get("files"):
        raise ValueError("文件上传执行为 P1，P0 不支持 files 字段执行")
    start = time.time()
    resp = requests.request(str(case.get("method") or "get").upper(), url, timeout=10, **kwargs)
    elapsed = int((time.time() - start) * 1000)
    try:
        resp_json = resp.json()
    except ValueError:
        resp_json = {"text": resp.text}
    log.append(f"{str(case.get('method')).upper()} {url} -> {resp.status_code} ({elapsed}ms)")
    failures = assert_case(case, resp_json, resp.status_code, elapsed)
    if case.get("sql_check"):
        log.append("数据库断言为 P1，P0 未执行 sql_check")
    extract(case, resp_json, resp.text, variables, log)
    if failures:
        log.extend("断言失败: " + f for f in failures)
        return "failed", elapsed, log
    return "passed", elapsed, log
