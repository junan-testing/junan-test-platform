"""多数据源 / 分库分表路由纯逻辑（无 Django 依赖，可单测）。

用例里选数据源的编码方式：SQL 前缀注释，Excel 22 列不变、无损往返不破，
在 Excel 里也看得见：
    /*ds:订单库;shard:{{user_id}}*/ select ... from orders where user_id=...
不写前缀 = 用环境默认库（存量用例行为不变）。

分片：数据源组 = 逻辑库名 + 分片规则。SQL 里写逻辑表名（如 orders）、
{table} 或 orders_{shard}，执行时按分片键值算分片号，替换成物理表名；
库名模板 order_db_{shard} 算出物理库名再连接。
"""
import re
import zlib

DS_PREFIX_RE = re.compile(
    r"^\s*/\*\s*ds\s*:\s*(?P<ds>[^;*]+?)\s*"
    r"(?:;\s*shard\s*:\s*(?P<shard>[^*]*?)\s*)?\*/\s*",
    re.IGNORECASE)

SHARD_STRATEGIES = ("mod", "range", "hash")


def parse_ds_prefix(sql):
    """SQL -> (datasource_name, shard_key, clean_sql)。无前缀返回 ('', '', sql)。"""
    text = "" if sql is None else str(sql)
    m = DS_PREFIX_RE.match(text)
    if not m:
        return "", "", text
    return (m.group("ds") or "").strip(), (m.group("shard") or "").strip(), text[m.end():]


def build_ds_prefix(datasource, shard_key=""):
    ds = str(datasource or "").strip()
    if not ds:
        return ""
    shard = str(shard_key or "").strip()
    return f"/*ds:{ds};shard:{shard}*/ " if shard else f"/*ds:{ds}*/ "


def with_ds_prefix(sql, datasource, shard_key=""):
    _, _, clean = parse_ds_prefix(sql)
    return build_ds_prefix(datasource, shard_key) + clean


def _get(ds, key, default=None):
    if isinstance(ds, dict):
        return ds.get(key, default)
    return getattr(ds, key, default)


def shard_index(ds, shard_key):
    """按分片规则算分片号。mod: 数字取模；range: 按区间大小分段；
    hash: crc32 后取模（字符串键也可用）。"""
    count = int(_get(ds, "shard_count") or 0)
    if count <= 0:
        raise ValueError(f"数据源「{_get(ds, 'name', '')}」分片数未配置（应大于 0）")
    strategy = str(_get(ds, "shard_strategy") or "mod")
    key = str(shard_key if shard_key is not None else "").strip()
    if key == "":
        field = _get(ds, "shard_field") or "分片键"
        raise ValueError(f"数据源「{_get(ds, 'name', '')}」是分片库，需填分片键值（{field}）")
    if strategy == "hash":
        return zlib.crc32(key.encode("utf-8")) % count
    try:
        num = int(float(key)) if re.fullmatch(r"-?\d+(\.\d+)?", key) else None
    except ValueError:
        num = None
    if num is None:
        if strategy == "mod":
            # 非数字键取模退化为哈希取模，避免直接报错卡住
            return zlib.crc32(key.encode("utf-8")) % count
        raise ValueError(f"分片键值「{key}」不是数字，范围分片无法路由")
    if strategy == "range":
        size = int(_get(ds, "shard_range_size") or 0)
        if size <= 0:
            raise ValueError(f"数据源「{_get(ds, 'name', '')}」范围分片未配置区间大小")
        idx = abs(num) // size
        return min(idx, count - 1)
    return abs(num) % count


def render_template(template, shard):
    return str(template or "").replace("{shard}", str(shard))


def route(ds, shard_key="", sql=""):
    """算路由结果：{shard, db_name, table_name, sql}。非分片原样返回。"""
    db_name = str(_get(ds, "db_name") or "")
    table_name = ""
    out_sql = "" if sql is None else str(sql)
    if not _get(ds, "shard_enabled"):
        return {"shard": None, "db_name": db_name, "table_name": table_name,
                "sql": out_sql}
    idx = shard_index(ds, shard_key)
    db_tpl = str(_get(ds, "db_template") or "")
    if db_tpl:
        db_name = render_template(db_tpl, idx)
    table_tpl = str(_get(ds, "table_template") or "")
    logical = str(_get(ds, "logical_name") or "").strip()
    if table_tpl:
        table_name = render_template(table_tpl, idx)
        if "{table}" in out_sql:
            out_sql = out_sql.replace("{table}", table_name)
        elif "{shard}" in out_sql:
            out_sql = render_template(out_sql, idx)
        elif logical:
            # 逻辑表名 -> 物理表名（整词替换，不误伤 orders_detail 这类）
            out_sql = re.sub(rf"(?<![\w]){re.escape(logical)}(?![\w])",
                             table_name, out_sql)
    elif "{shard}" in out_sql:
        out_sql = render_template(out_sql, idx)
    return {"shard": idx, "db_name": db_name, "table_name": table_name,
            "sql": out_sql}


def preview(ds, shard_key="", sql=""):
    """给前端/接口的路由预览（不连库）。"""
    r = route(ds, shard_key, sql)
    return {"datasource": _get(ds, "name", ""), "shard": r["shard"],
            "db_name": r["db_name"], "table_name": r["table_name"],
            "sql": r["sql"],
            "summary": (f"分片 {r['shard']} → 库 {r['db_name'] or '-'}"
                        + (f" / 表 {r['table_name']}" if r["table_name"] else "")
                        if r["shard"] is not None
                        else f"库 {r['db_name'] or '-'}（未分片）")}
