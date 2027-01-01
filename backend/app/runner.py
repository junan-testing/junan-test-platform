"""API case runner: Jinja2 rendering, extraction, assertions, DB checks.

Semantics mirror the old kdt-excel-pytest framework:
- sql_check/sql_expected: single SQL string, or tuple of SQLs paired with a
  tuple of expected values; assertion is `str(expected) in str(row)`.
- sqlExData: {variable: SQL}, the whole first row (dict) goes into variables.
- files: {field: path} (or [filename, path] / [filename, path, mime]),
  sent as multipart; a missing path fails the case honestly.
- reruns: retry a failed case up to N extra times, logging every attempt.

Literal cells are parsed with ast.literal_eval (no eval). Cells containing
function calls (e.g. captcha OCR get_res_sn_text()) fail honestly; that
pre-processing is still unimplemented.
"""
import ast, json, mimetypes, os, re, shlex, time
from app.datasources import parse_ds_prefix, route as ds_route
from datetime import date, datetime
from decimal import Decimal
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
        raise ValueError(f"无法解析字面量（函数调用类前置处理未实现）: {rendered[:80]}")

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
        contains = []
        for key in ("str", "contains"):
            value = parsed.get(key)
            contains.extend(value if isinstance(value, (list, tuple))
                            else [value] if value else [])
        for s in contains:
            if s and str(s) not in json.dumps(resp_json, ensure_ascii=False):
                failures.append(f"响应不包含: {s}")
        for key, want in parsed.items():
            if key in ("status_code", "code", "time", "str", "contains", "type"):
                continue
            if lookup(resp_json, key) != want:
                failures.append(f"{key} 实际 {lookup(resp_json, key)!r} != 预期 {want!r}")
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
        check_name = {"返回状态是": "status_code", "返回码是": "code",
                      "包含文字": "contains"}.get(str(check).strip(), check)
        if check_name == "contains":
            if expected is not None and str(expected) not in \
                    json.dumps(resp_json, ensure_ascii=False):
                failures.append(f"响应不包含预期: {expected}")
        elif check_name == "time":
            try:
                limit = float(expected)
            except (TypeError, ValueError):
                failures.append(f"time 预期应为毫秒数字，实际为 {expected!r}")
            else:
                if elapsed_ms > limit:
                    failures.append(f"耗时 {elapsed_ms}ms > {expected}ms")
        else:
            actual = status_code if check_name == "status_code" \
                else lookup(resp_json, check_name)
            if actual != expected:
                failures.append(f"{check} 实际 {actual!r} != 预期 {expected!r}")
    elif expected is not None:
        if str(expected) not in json.dumps(resp_json, ensure_ascii=False):
            failures.append(f"响应不包含预期: {expected}")
    return failures

class DbError(Exception):
    """Database not configured / unreachable / SQL error; message is user-facing."""

def _scrub(text, env):
    passwords = [getattr(env, "db_password", "") or ""]
    for d in getattr(env, "datasource_list", None) or []:
        passwords.append((d.get("password") if isinstance(d, dict)
                          else getattr(d, "password", "")) or "")
    for password in passwords:
        if password:
            text = text.replace(password, "******")
    return text

def _ds_dicts(env):
    """环境的数据源列表（dict）；无则存量单库字段合成默认主库。"""
    raw = getattr(env, "datasource_list", None)
    if raw:
        out = []
        for d in raw:
            out.append(dict(d) if isinstance(d, dict) else {
                k: getattr(d, k, None) for k in (
                    "id", "name", "purpose", "db_type", "host", "port", "db_name",
                    "username", "password", "is_default", "shard_enabled",
                    "logical_name", "shard_strategy", "shard_field",
                    "shard_count", "shard_range_size", "table_template",
                    "db_template")})
        if out:
            return out
    if getattr(env, "db_host", "") or getattr(env, "db_name", ""):
        return [{"name": "主库", "purpose": "主库", "db_type": "mysql",
                 "host": env.db_host or "", "port": env.db_port or 3306,
                 "db_name": env.db_name or "", "username": env.db_user or "",
                 "password": env.db_password or "", "is_default": True,
                 "shard_enabled": False}]
    return []


class DbSession:
    """多数据源连接池（懒连接，按 数据源+物理库 缓存），一次尝试一个。

    SQL 前缀 /*ds:订单库;shard:键值*/ 选数据源并分片路由；不写用默认库。
    `connect` 可注入测试（MySQL 口径 kwargs）；生产按类型连
    PyMySQL / psycopg2 / redis。"""
    def __init__(self, env, connect=None):
        self.env = env
        self._connect = connect
        self._conns = {}
        self._sources = _ds_dicts(env)

    def _pick(self, name):
        if not self._sources:
            raise DbError(f"环境「{getattr(self.env, 'name', '')}」未配置数据库主机/数据源，"
                          "请在环境页添加数据源后重试，数据库操作未执行")
        if name:
            for d in self._sources:
                if str(d.get("name")) == name or str(d.get("id")) == name:
                    return d
            names = "、".join(str(d.get("name")) for d in self._sources)
            raise DbError(f"数据源「{name}」在环境「{getattr(self.env, 'name', '')}」"
                          f"不存在（现有：{names}），数据库操作未执行")
        for d in self._sources:
            if d.get("is_default"):
                return d
        return self._sources[0]

    def _scrub_ds(self, text, ds):
        pw = ds.get("password") or ""
        return text.replace(pw, "******") if pw else text

    def _open(self, ds, db_name):
        key = (str(ds.get("name")), db_name)
        if key in self._conns:
            return self._conns[key]
        if not ds.get("host"):
            raise DbError(f"数据源「{ds.get('name')}」未配置数据库主机，数据库操作未执行")
        db_type = str(ds.get("db_type") or "mysql").lower()
        try:
            if self._connect is not None:
                conn = self._connect(
                    host=ds["host"], port=ds.get("port") or 3306,
                    user=ds.get("username") or "",
                    password=ds.get("password") or "",
                    database=db_name or None, charset="utf8mb4",
                    connect_timeout=5, autocommit=True)
            elif db_type == "postgresql":
                import psycopg2
                import psycopg2.extras
                conn = psycopg2.connect(
                    host=ds["host"], port=ds.get("port") or 5432,
                    user=ds.get("username") or "",
                    password=ds.get("password") or "",
                    dbname=db_name or None, connect_timeout=5)
                conn.autocommit = True
                conn._dict_cursor_factory = psycopg2.extras.RealDictCursor
            elif db_type == "redis":
                import redis as redis_lib
                conn = redis_lib.Redis(
                    host=ds["host"], port=ds.get("port") or 6379,
                    username=ds.get("username") or None,
                    password=ds.get("password") or None,
                    db=int(db_name) if str(db_name or "").isdigit() else 0,
                    socket_connect_timeout=5, decode_responses=True)
                conn.ping()
            else:
                import pymysql
                from pymysql.cursors import DictCursor
                conn = pymysql.connect(
                    host=ds["host"], port=ds.get("port") or 3306,
                    user=ds.get("username") or "",
                    password=ds.get("password") or "",
                    database=db_name or None, charset="utf8mb4",
                    connect_timeout=5, autocommit=True, cursorclass=DictCursor)
        except DbError:
            raise
        except Exception as exc:
            raise DbError(f"数据库连接失败（数据源「{ds.get('name')}」"
                          f"（{ds['host']}:{ds.get('port')}/{db_name or ''}）："
                          f"{self._scrub_ds(str(exc), ds)}") from exc
        self._conns[key] = conn
        return conn

    def execute_one(self, sql):
        """跑一条 SQL/命令：先解析 ds 前缀选源+分片路由，再执行。
        SELECT 返回首行 dict（或 None），写语句返回 {'affected_rows': n}；
        Redis 数据源把文本当命令执行（如 GET key），返回 {'result': ...}。"""
        ds_name, shard_key, clean = parse_ds_prefix(sql)
        ds = self._pick(ds_name)
        try:
            routed = ds_route(ds, shard_key, clean)
        except ValueError as exc:
            raise DbError(str(exc)) from exc
        conn = self._open(ds, routed["db_name"])
        db_type = str(ds.get("db_type") or "mysql").lower()
        try:
            if db_type == "redis" and self._connect is None:
                parts = shlex.split(routed["sql"])
                if not parts:
                    raise DbError("Redis 命令为空")
                result = conn.execute_command(*parts)
                return {"result": result}
            factory = getattr(conn, "_dict_cursor_factory", None)
            cur_ctx = conn.cursor(cursor_factory=factory) if factory else conn.cursor()
            with cur_ctx as cur:
                cur.execute(routed["sql"])
                if cur.description is None:
                    return {"affected_rows": cur.rowcount}
                row = cur.fetchone()
                return dict(row) if row is not None else None
        except DbError:
            raise
        except Exception as exc:
            raise DbError(f"SQL 执行失败（数据源「{ds.get('name')}」"
                          f"{' 分片 ' + str(routed['shard']) if routed['shard'] is not None else ''}）："
                          f"{self._scrub_ds(str(exc), ds)}") from exc

    def close(self):
        for conn in self._conns.values():
            try:
                conn.close()
            except Exception:
                pass
        self._conns = {}

def _as_sql_list(value):
    """Single SQL/expected -> [value]; tuple/list literal -> list (multi)."""
    if isinstance(value, (list, tuple)):
        return list(value)
    if isinstance(value, str):
        try:
            parsed = ast.literal_eval(value)
        except (ValueError, SyntaxError):
            return [value]
        if isinstance(parsed, (list, tuple)):
            return list(parsed)
        if isinstance(parsed, str):
            return [parsed]
    return [value]

def sql_assert(case, variables, db, log):
    """Database assertion; returns failure messages (empty = pass/not set)."""
    check, expected = case.get("sql_check"), case.get("sql_expected")
    has_check = check is not None and str(check).strip() != ""
    has_expected = expected is not None and str(expected).strip() != ""
    if not has_check and not has_expected:
        return []
    if has_check != has_expected:
        filled = "sql_check" if has_check else "sql_expected"
        return [f"数据库断言配置不完整：sql_check 与 sql_expected 需同时填写"
                f"（当前仅填了 {filled}），未执行数据库断言"]
    checks = _as_sql_list(render(check, variables) if isinstance(check, str) else check)
    expecteds = _as_sql_list(render(expected, variables) if isinstance(expected, str) else expected)
    if len(checks) != len(expecteds):
        return [f"数据库断言条数不一致：sql_check {len(checks)} 条，"
                f"sql_expected {len(expecteds)} 条，未执行"]
    failures = []
    for i, (sql, exp) in enumerate(zip(checks, expecteds), start=1):
        label = f"数据库断言[{i}/{len(checks)}]" if len(checks) > 1 else "数据库断言"
        try:
            result = db.execute_one(str(sql))
        except DbError as exc:
            failures.append(f"{label}未执行：{exc}")
            if i < len(checks):
                log.append(f"其余 {len(checks) - i} 条数据库断言未执行")
            break
        log.append(f"{label}: {str(sql)[:200]} -> {result!r}")
        if str(exp) not in str(result):
            failures.append(f"{label}失败：预期 {exp!r} 不在实际结果 {result!r} 中")
    return failures

def extract(case, resp_json, resp_text, variables, log, db=None):
    """jsonExData / sqlExData / reExData extraction; returns failure messages."""
    failures = []
    raw = case.get("jsonExData")
    if raw:
        mapping = parse_literal(raw, variables)
        if isinstance(mapping, dict):
            for var, expr in mapping.items():
                variables[var] = lookup(resp_json, expr)
                log.append(f"提取 {var} = {variables[var]!r}")
    raw = case.get("sqlExData")
    if raw:
        mapping = parse_literal(raw, variables)
        if not isinstance(mapping, dict):
            failures.append('sqlExData 应为 {"变量名": "SQL"} 字典，未执行 SQL 提取')
        else:
            for var, sql in mapping.items():
                sql = render(str(sql), variables)
                try:
                    row = db.execute_one(sql)
                except DbError as exc:
                    failures.append(f"SQL 提取 {var} 未执行：{exc}")
                    break
                variables[var] = row
                log.append(f"提取 {var} = {row!r}（SQL: {sql[:120]}）")
    raw = case.get("reExData")
    if raw:
        mapping = parse_literal(raw, variables)
        if isinstance(mapping, dict):
            for var, expr in mapping.items():
                m = re.search(expr, resp_text)
                variables[var] = m.group(1) if m and m.groups() else (m.group(0) if m else None)
                log.append(f"提取 {var} = {variables[var]!r}")
    return failures

def open_files(case, variables, log):
    """Parse the files field into requests multipart tuples.

    Values are server-local paths: {"field": "path"} or
    {"field": ["filename", "path"]} / ["filename", "path", "mime"].
    Returns (files_dict, open_handles); raises ValueError with a clear
    message when the format is wrong or a path does not exist.
    """
    raw = case.get("files")
    if not raw:
        return {}, []
    parsed = parse_literal(raw, variables)
    if not isinstance(parsed, dict) or not parsed:
        raise ValueError('files 应为 {"字段名": "文件路径"} 字典，未执行上传')
    files, handles = {}, []
    try:
        for field, spec in parsed.items():
            filename = path = mime = None
            if isinstance(spec, (list, tuple)):
                if len(spec) >= 2:
                    filename, path = spec[0], spec[1]
                if len(spec) >= 3:
                    mime = spec[2]
                if path is None:
                    raise ValueError(f"files 字段 {field} 格式应为路径或 [文件名, 路径]")
            else:
                path = spec
            path = render(str(path), variables)
            if not os.path.isfile(path):
                raise ValueError(f"上传文件不存在：字段 {field} 路径 {path}"
                                 f"（相对路径以服务端工作目录 {os.getcwd()} 为准）")
            handle = open(path, "rb")
            handles.append(handle)
            files[field] = (filename or os.path.basename(path), handle,
                            mime or mimetypes.guess_type(path)[0] or "application/octet-stream")
            log.append(f"文件上传 {field}: {path}（{os.path.getsize(path)} 字节）")
    except Exception:
        for handle in handles:
            handle.close()
        raise
    return files, handles

def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value

def _run_once(case, env, variables, db_connect=None):
    log, failures = [], []
    before = dict(variables)
    elapsed, status_code, response = 0, None, None
    db = DbSession(env, db_connect)
    try:
        base = env.mock_url if case.get("is_mock") else env.base_url
        url = (base or "").rstrip("/") + str(render(case.get("path") or "", variables))
        kwargs = {}
        for key in ("headers", "params", "data", "json"):
            parsed = parse_literal(case.get(key), variables)
            if parsed is not None:
                kwargs[key] = render(parsed, variables)
        files, handles = open_files(case, variables, log)
        if files:
            kwargs["files"] = files
        start = time.time()
        try:
            resp = requests.request(str(case.get("method") or "get").upper(), url,
                                    timeout=10, **kwargs)
        finally:
            elapsed = int((time.time() - start) * 1000)
            for handle in handles:
                handle.close()
        status_code = resp.status_code
        try:
            resp_json = resp.json()
            response = resp_json
        except ValueError:
            resp_json = {"text": resp.text}
            response = resp.text[:20000]
        log.append(f"{str(case.get('method')).upper()} {url} -> {resp.status_code} ({elapsed}ms)")
        failures.extend(assert_case(case, resp_json, resp.status_code, elapsed))
        failures.extend(sql_assert(case, variables, db, log))
        failures.extend(extract(case, resp_json, resp.text, variables, log, db))
    except Exception as exc:
        failures.append(f"执行异常: {_scrub(str(exc), env)}")
    finally:
        db.close()
    log.extend("断言失败: " + f for f in failures)
    extracted = {k: _jsonable(v) for k, v in variables.items()
                 if k not in before or before[k] != v}
    return {"status": "failed" if failures else "passed", "duration_ms": elapsed,
            "status_code": status_code, "response": response,
            "failures": failures, "extracted": extracted, "log": log, "attempts": 1}

def _reruns(case):
    raw = case.get("reruns")
    try:
        value = int(raw) if raw not in (None, "") else 0
    except (TypeError, ValueError):
        return 0, f"reruns 值 {raw!r} 不是整数，按 0 处理"
    if value < 0:
        return 0, f"reruns 值 {value} 小于 0，按 0 处理"
    if value > 20:
        return 20, f"reruns 值 {value} 过大，按上限 20 处理"
    return value, None

def run_api_case_detailed(case, env, variables, db_connect=None, force=False, retries=None):
    """Run one case (with reruns retries) and return the full result dict.

    force=True runs even when is_true is False (single-case debug);
    retries overrides the case reruns value (debug passes 0).
    duration_ms is the last attempt's request time, for slow-API ranking.
    """
    if case.get("is_true") is False and not force:
        return {"status": "skipped", "duration_ms": 0, "status_code": None,
                "response": None, "failures": [], "extracted": {},
                "log": ["is_true=False，跳过"], "attempts": 0}
    if retries is None:
        retries, note = _reruns(case)
    else:
        note = None
    snapshot = dict(variables)
    log = [note] if note else []
    result = None
    for attempt in range(1, retries + 2):
        variables.clear()
        variables.update(snapshot)
        result = _run_once(case, env, variables, db_connect)
        if retries:
            log.append(f"第 {attempt} 次尝试（共最多 {retries + 1} 次）：{result['status']}")
        log.extend(result["log"])
        result["attempts"] = attempt
        if result["status"] != "failed" or attempt > retries:
            break
        log.append(f"第 {attempt} 次尝试失败，准备重试（剩余 {retries - attempt + 1} 次）")
    result["log"] = log
    return result

def run_api_case(case, env, variables, db_connect=None):
    """Return (status, duration_ms, detail_lines)."""
    result = run_api_case_detailed(case, env, variables, db_connect=db_connect)
    return result["status"], result["duration_ms"], result["log"]
