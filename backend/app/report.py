"""Standalone HTML run report (downloadable, screenshots embedded).

Allure native format is not generated yet (see README 已知限制）; this HTML
report is the phase-2 deliverable.
"""
import base64
import html


def _esc(value):
    return html.escape("" if value is None else str(value))


def run_stats(run):
    total = run.total or 0
    duration_ms = None
    if run.created_at and run.finished_at:
        duration_ms = int((run.finished_at - run.created_at).total_seconds() * 1000)
    return {
        "pass_rate": round((run.passed or 0) / total * 1000) / 10 if total else None,
        "duration_ms": duration_ms,
    }


def build_html_report(run, results, screenshot_bytes=None):
    """results: RunResult rows in display order.

    screenshot_bytes(filename) -> bytes|None embeds UI screenshots as
    data URIs so the downloaded file is self-contained.
    """
    stats = run_stats(run)
    kind_label = "UI" if run.kind == "ui" else "接口"
    pass_rate = f"{stats['pass_rate']}%" if stats["pass_rate"] is not None else "—"
    duration = f"{stats['duration_ms']} ms" if stats["duration_ms"] is not None else "—"
    created = run.created_at.strftime("%Y-%m-%d %H:%M:%S") if run.created_at else "—"
    finished = run.finished_at.strftime("%Y-%m-%d %H:%M:%S") if run.finished_at else "—"

    def shot_img(filename, caption):
        if not filename or screenshot_bytes is None:
            return ""
        data = screenshot_bytes(filename)
        if not data:
            return f'<p class="mut">截图文件缺失：{_esc(filename)}</p>'
        encoded = base64.b64encode(data).decode()
        return (f'<figure><img alt="{_esc(caption)}" '
                f'src="data:image/png;base64,{encoded}">'
                f'<figcaption>{_esc(caption)}（{_esc(filename)}）</figcaption></figure>')

    rows = []
    for result in results:
        steps_html = ""
        if result.steps:
            step_rows = []
            for step in result.steps:
                step_rows.append(
                    f"<tr><td>{_esc(step.get('step_num'))}</td>"
                    f"<td>{_esc(step.get('step_name'))}</td>"
                    f"<td class='mono'>{_esc(step.get('keyword'))}</td>"
                    f"<td><span class='tag {_esc(step.get('status'))}'>{_esc(step.get('status'))}</span></td>"
                    f"<td>{_esc(step.get('duration_ms'))} ms</td>"
                    f"<td>{_esc(step.get('detail'))}</td></tr>")
                if step.get("screenshot"):
                    step_rows.append(
                        f"<tr><td colspan='6'>{shot_img(step['screenshot'], '步骤截图')}</td></tr>")
            steps_html = ("<table class='steps'><tr><th>步</th><th>步骤名称</th><th>关键字</th>"
                          "<th>结果</th><th>耗时</th><th>详情 / 失败原因</th></tr>"
                          + "".join(step_rows) + "</table>")
        failure = ""
        if result.status == "failed":
            failure = f"<div class='fail'><b>失败原因</b><pre>{_esc(result.detail)}</pre></div>"
        rows.append(
            f"<section class='case'><h3>{_esc(result.title)}"
            f"<span class='mut mono'> · {_esc(result.case_uid)}</span> "
            f"<span class='tag {_esc(result.status)}'>{_esc(result.status)}</span> "
            f"<span class='mut'>{result.duration_ms or 0} ms</span></h3>"
            f"{failure}{steps_html}"
            f"{shot_img(result.screenshot, '失败截图') if result.screenshot else ''}"
            f"<details><summary>执行日志</summary><pre>{_esc(result.detail)}</pre></details>"
            "</section>")

    warning = f"<p class='warn'>⚠ {_esc(run.warning)}</p>" if getattr(run, "warning", "") else ""
    notify_log = ""
    if getattr(run, "notification_log", ""):
        notify_log = (f"<section class='case'><h3>通知发送记录</h3>"
                      f"<pre>{_esc(run.notification_log)}</pre></section>")

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{kind_label}执行报告 #{run.id}</title>
<style>
body{{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;max-width:960px;margin:24px auto;padding:0 16px;color:#1d1d1f;line-height:1.6}}
.mono{{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12.5px}}
.mut{{color:#6e6e73;font-size:12.5px}} .warn{{color:#b25000}}
.stats{{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}}
.stat{{background:#f5f5f7;border-radius:12px;padding:12px 18px;min-width:110px}}
.stat b{{font-size:22px;display:block}}
.tag{{display:inline-block;padding:1px 9px;border-radius:999px;background:#eef4fc;font-size:12px}}
.tag.passed{{color:#248a3d}} .tag.failed{{color:#d70015}} .tag.skipped{{color:#b25000}}
.case{{border:1px solid #e3e3e6;border-radius:12px;padding:14px 16px;margin:12px 0}}
.fail{{background:#fff2f2;border-radius:8px;padding:8px 12px}}
pre{{white-space:pre-wrap;word-break:break-word;font-size:12.5px}}
table{{width:100%;border-collapse:collapse;margin:10px 0}}
th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid #e3e3e6;font-size:13px;vertical-align:top}}
img{{max-width:100%;border:1px solid #e3e3e6;border-radius:8px}}
figcaption{{color:#6e6e73;font-size:12px}}
</style></head><body>
<h1>{kind_label}自动化测试报告 #{run.id}</h1>
<p class="mut">环境：{_esc(run.env_name)} · 状态：{_esc(run.status)} · 开始：{created} · 结束：{finished}</p>
{warning}
<div class="stats">
<div class="stat"><b>{pass_rate}</b>通过率</div>
<div class="stat"><b>{run.passed or 0}</b>通过</div>
<div class="stat"><b>{run.failed or 0}</b>失败</div>
<div class="stat"><b>{run.skipped or 0}</b>跳过</div>
<div class="stat"><b>{run.total or 0}</b>总数</div>
<div class="stat"><b>{duration}</b>总耗时</div>
</div>
{''.join(rows) if rows else '<p class="mut">本次执行没有用例结果。</p>'}
{notify_log}
<section class="case"><h3>完整日志</h3><pre>{_esc(run.log)}</pre></section>
</body></html>"""
