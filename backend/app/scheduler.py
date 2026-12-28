"""5 段 cron 解析与下次执行时间计算（自研，不引 APScheduler）。

格式：分 时 日 月 周，如 `0 9 * * 1-5`（周一至周五 9:00）。
每段支持 `*`、`*/n`、`a`、`a-b`、`a-b/n`、逗号列表；周 0/7 均为周日。
日与周同时受限时按标准 cron 语义取或（任一命中即执行）。
时间以服务器本地时区（naive 本地时间）解释，next_run_at 存 UTC。
"""
from datetime import datetime, timedelta, timezone

_RANGES = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]


def _parse_field(expr, lo, hi):
    values = set()
    for part in expr.split(","):
        part = part.strip()
        if not part:
            raise ValueError(f"cron 字段为空: {expr!r}")
        step = 1
        if "/" in part:
            part, step_s = part.split("/", 1)
            if not step_s.isdigit() or int(step_s) < 1:
                raise ValueError(f"cron 步长不合法: {part}/{step_s}")
            step = int(step_s)
        if part == "*":
            start, end = lo, hi
        elif "-" in part:
            a, b = part.split("-", 1)
            if not (a.isdigit() and b.isdigit()):
                raise ValueError(f"cron 范围不合法: {part}")
            start, end = int(a), int(b)
        elif part.isdigit():
            start = end = int(part)
            if step != 1:  # a/n 视为 a-hi/n（标准 cron 语义）
                end = hi
        else:
            raise ValueError(f"cron 字段不合法: {part!r}（支持 *、*/n、a、a-b、逗号列表）")
        if start < lo or end > hi or start > end:
            raise ValueError(f"cron 值 {part} 超出范围 {lo}-{hi}")
        values.update(range(start, end + 1, step))
    return values


def parse_cron(expr):
    """返回 (分, 时, 日, 月, 周) 五个集合；周集合已把 7 归一为 0。非法抛 ValueError。"""
    parts = str(expr or "").split()
    if len(parts) != 5:
        raise ValueError("cron 应为 5 段：分 时 日 月 周，如 0 9 * * 1-5")
    fields = [_parse_field(p, lo, hi) for p, (lo, hi) in zip(parts, _RANGES)]
    if 7 in fields[4]:
        fields[4].discard(7)
        fields[4].add(0)
    return fields


def _matches(fields, dt):
    minute, hour, dom, month, dow = fields
    if dt.minute not in minute or dt.hour not in hour or dt.month not in month:
        return False
    dom_hit = dt.day in dom
    dow_hit = (dt.weekday() + 1) % 7 in dow  # cron: 周日=0
    dom_restricted = len(dom) < 31
    dow_restricted = len(dow) < 7
    if dom_restricted and dow_restricted:
        return dom_hit or dow_hit
    return dom_hit and dow_hit


def next_run(expr, after=None):
    """after（aware 或 naive 本地时间，默认现在）之后下一次执行时刻，返回 aware UTC。"""
    fields = parse_cron(expr)
    if after is None:
        local = datetime.now()
    elif after.tzinfo is not None:
        local = after.astimezone().replace(tzinfo=None)
    else:
        local = after
    candidate = local.replace(second=0, microsecond=0) + timedelta(minutes=1)
    # 最多找约 4 年（覆盖 2 月 29 日）；逐分钟步进但按月/日跳过不匹配段
    deadline = candidate + timedelta(days=366 * 4 + 2)
    while candidate <= deadline:
        if candidate.month not in fields[3]:
            year = candidate.year + (1 if candidate.month == 12 else 0)
            month = 1 if candidate.month == 12 else candidate.month + 1
            candidate = candidate.replace(year=year, month=month, day=1, hour=0, minute=0)
            continue
        if _matches(fields, candidate):
            return candidate.astimezone(timezone.utc)  # naive 按服务器本地时区解释
        candidate += timedelta(minutes=1)
    raise ValueError("cron 在未来 4 年内无执行时刻，请检查表达式")
