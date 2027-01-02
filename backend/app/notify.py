"""Run-result notifications: DingTalk / WeCom webhook / email SMTP.

Message format mirrors the old kdt-excel-pytest utils/send_message.py
(markdown 概述：测试时间、成功/失败/跳过、报告链接；邮件 HTML 卡片).
Implemented with requests + smtplib directly instead of the old
dingtalkchatbot / zmail dependencies; DingTalk signing (timestamp + HMAC)
follows the DingTalk robot protocol the old library used.

Secrets (webhook token, DingTalk secret, SMTP password) are stored in the
platform DB like environment db_password, returned masked by the API, and
scrubbed from every result message / log line produced here.
"""
import base64
import hashlib
import hmac
import html
import smtplib
import time
import urllib.parse
from datetime import datetime
from email.message import EmailMessage

import requests

MASK = "******"
CHANNEL_LABELS = {"dingtalk": "钉钉", "wechat": "企业微信", "email": "邮件"}


def mask_webhook(url):
    """Keep scheme/host/path visible, hide the token query value."""
    if not url:
        return ""
    parts = urllib.parse.urlsplit(url)
    if parts.query:
        query = "&".join(f"{k}={MASK}" if k else k
                         for k in (p.split("=", 1)[0] for p in parts.query.split("&")))
        return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))
    return url


def _scrub(text, config):
    out = str(text)
    for secret in (getattr(config, "dingtalk_secret", ""), getattr(config, "smtp_password", ""),
                   getattr(config, "dingtalk_webhook", ""), getattr(config, "wechat_webhook", "")):
        if secret:
            out = out.replace(secret, MASK)
            # also scrub bare token values inside webhook URLs
            for pair in urllib.parse.urlsplit(secret).query.split("&"):
                if "=" in pair and pair.split("=", 1)[1]:
                    out = out.replace(pair.split("=", 1)[1], MASK)
    return out


DEFAULT_TEMPLATE = """**{kind}自动化测试概述**
- **测试时间**：{time}
- **环境**：{env_name}
- **测试结果**：
  - 成功：{passed}条
  - 失败：{failed}条
  - 跳过：{skipped}条
  - 通过率：{pass_rate}"""


def render_template(template, summary):
    kind_label = "UI" if summary.get("kind") == "ui" else "接口"
    values = {**summary, "kind": kind_label}
    text = (template or "").strip() or DEFAULT_TEMPLATE
    for key in ("kind", "time", "env_name", "total", "passed", "failed",
                "skipped", "pass_rate", "report_link"):
        text = text.replace("{" + key + "}", str(values.get(key, "")))
    if summary.get("report_link") and "{report_link}" not in (template or ""):
        text += f"\n- **测试报告链接**：[点击访问]({summary['report_link']})"
    return text


def summary_markdown(summary):
    kind_label = "UI" if summary.get("kind") == "ui" else "接口"
    lines = [
        f"**{kind_label}自动化测试概述**",
        f"- **测试时间**：{summary['time']}",
        f"- **环境**：{summary.get('env_name', '')}",
        "- **测试结果**：",
        f"  - 成功：{summary['passed']}条",
        f"  - 失败：{summary['failed']}条",
        f"  - 跳过：{summary['skipped']}条",
        f"  - 通过率：{summary['pass_rate']}",
    ]
    if summary.get("report_link"):
        lines.append(f"- **测试报告链接**：[点击访问]({summary['report_link']})")
    return "\n".join(lines)


def make_summary(run, report_link=""):
    total = run.total or 0
    return {
        "kind": run.kind, "env_name": run.env_name,
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "passed": run.passed or 0, "failed": run.failed or 0,
        "skipped": run.skipped or 0, "total": total,
        "pass_rate": f"{round((run.passed or 0) / total * 1000) / 10}%" if total else "—",
        "report_link": report_link or "",
    }


def _post_json(url, payload, http_post):
    post = http_post or (lambda u, json: requests.post(u, json=json, timeout=10))
    resp = post(url, json=payload)
    try:
        body = resp.json()
    except Exception:
        body = {}
    errcode = body.get("errcode") if isinstance(body, dict) else None
    if getattr(resp, "status_code", 200) >= 400:
        raise RuntimeError(f"HTTP {resp.status_code}：{str(body)[:200]}")
    if errcode not in (None, 0):
        raise RuntimeError(f"errcode={errcode} errmsg={body.get('errmsg', '')}")
    return body


def send_dingtalk(config, summary, http_post=None):
    if not config.dingtalk_webhook:
        raise ValueError("钉钉已启用但未配置 webhook")
    url = config.dingtalk_webhook
    if config.dingtalk_secret:
        timestamp = str(round(time.time() * 1000))
        sign = base64.b64encode(hmac.new(
            config.dingtalk_secret.encode(), f"{timestamp}\n{config.dingtalk_secret}".encode(),
            digestmod=hashlib.sha256).digest()).decode()
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}timestamp={timestamp}&sign={urllib.parse.quote_plus(sign)}"
    kind_label = "UI" if summary.get("kind") == "ui" else "接口"
    _post_json(url, {"msgtype": "markdown",
                     "markdown": {"title": f"{kind_label}自动化测试报告",
                                  "text": render_template(getattr(config, "dingtalk_template", ""), summary)}}, http_post)


def send_wechat(config, summary, http_post=None):
    if not config.wechat_webhook:
        raise ValueError("企业微信已启用但未配置 webhook")
    _post_json(config.wechat_webhook,
               {"msgtype": "markdown", "markdown": {"content": render_template(getattr(config, "wechat_template", ""), summary)}},
               http_post)


def email_html(summary):
    kind_label = "UI" if summary.get("kind") == "ui" else "接口"
    link = (f'<p><a href="{html.escape(summary["report_link"], quote=True)}">点击访问完整测试报告</a></p>'
            if summary.get("report_link") else "")
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<title>{kind_label}自动化测试报告</title></head>
<body style="font-family:system-ui,sans-serif;line-height:1.6;max-width:800px;margin:2rem auto;padding:0 20px">
<h1>{kind_label}自动化测试概述</h1>
<p><strong>测试时间：</strong>{html.escape(summary['time'])}<br>
<strong>环境：</strong>{html.escape(str(summary.get('env_name', '')))}</p>
<table cellpadding="8" style="border-collapse:collapse">
<tr><td style="background:#e8f5e9">成功 {summary['passed']} 条</td>
<td style="background:#ffebee">失败 {summary['failed']} 条</td>
<td style="background:#f5f5f5">跳过 {summary['skipped']} 条</td>
<td>通过率 {summary['pass_rate']}</td></tr></table>
{link}
</body></html>"""


def send_email(config, summary, smtp_factory=None):
    recipients = [r.strip() for r in (config.email_recipients or "").replace(";", ",").split(",")
                  if r.strip()]
    if not config.smtp_host:
        raise ValueError("邮件已启用但未配置 SMTP 主机")
    if not recipients:
        raise ValueError("邮件已启用但未配置收件人")
    kind_label = "UI" if summary.get("kind") == "ui" else "接口"
    message = EmailMessage()
    message["Subject"] = f"{kind_label}自动化通知"
    message["From"] = config.email_from or config.smtp_user
    message["To"] = ", ".join(recipients)
    message.set_content(summary_markdown(summary).replace("**", ""))
    message.add_alternative(email_html(summary), subtype="html")
    port = config.smtp_port or (465 if config.smtp_use_ssl else 25)
    if smtp_factory is not None:
        server = smtp_factory(config.smtp_host, port)
    elif config.smtp_use_ssl:
        server = smtplib.SMTP_SSL(config.smtp_host, port, timeout=15)
    else:
        server = smtplib.SMTP(config.smtp_host, port, timeout=15)
    try:
        if not config.smtp_use_ssl and getattr(config, "smtp_use_tls", False):
            server.starttls()
        if config.smtp_user:
            server.login(config.smtp_user, config.smtp_password or "")
        server.send_message(message)
    finally:
        try:
            server.quit()
        except Exception:
            pass


def send_notifications(config, summary, channels=None, http_post=None, smtp_factory=None):
    """Send to enabled (or explicitly requested) channels.

    Returns [{channel, ok, message}]; never raises, failures are recorded
    honestly with secrets scrubbed.
    """
    senders = {"dingtalk": lambda: send_dingtalk(config, summary, http_post),
               "wechat": lambda: send_wechat(config, summary, http_post),
               "email": lambda: send_email(config, summary, smtp_factory)}
    enabled = {"dingtalk": bool(config.dingtalk_enabled),
               "wechat": bool(config.wechat_enabled),
               "email": bool(config.email_enabled)}
    targets = channels if channels else [c for c in senders if enabled[c]]
    results = []
    for channel in targets:
        label = CHANNEL_LABELS.get(channel, channel)
        if channel not in senders:
            results.append({"channel": channel, "ok": False, "message": f"未知通知渠道：{channel}"})
            continue
        if not enabled[channel]:
            results.append({"channel": channel, "ok": False,
                            "message": f"{label}通知未启用，未发送"})
            continue
        try:
            senders[channel]()
            results.append({"channel": channel, "ok": True, "message": f"{label}通知发送成功"})
        except Exception as exc:
            results.append({"channel": channel, "ok": False,
                            "message": _scrub(f"{label}通知发送失败：{exc}", config)})
    return results
