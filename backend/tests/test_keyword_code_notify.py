"""关键字代码字段 + 钉钉/企微通知内容格式。"""
from types import SimpleNamespace

from app.notify import render_template, send_dingtalk, send_wechat


def test_keyword_code_roundtrip_and_builtin_source(client):
    rows = client.get("/api/keywords").json()["keywords"]
    click = next(k for k in rows if k["name"] == "click")
    assert "def click" in click["code"]
    created = client.post("/api/keywords", json={
        "name": "biz_login", "category": "业务", "description": "业务登录",
        "steps": [], "code": "def biz_login(self, by, value, data):\n    pass"})
    assert created.status_code == 200, created.text
    assert "def biz_login" in created.json()["code"]


def test_notify_templates_render_and_send():
    summary = {"kind": "api", "time": "2027-01-03 10:00:00",
               "env_name": "test", "total": 8, "passed": 7, "failed": 1,
               "skipped": 0, "pass_rate": "87.5%", "report_link": ""}
    assert render_template("通过 {passed}/{total}", summary) == "通过 7/8"
    sent = []
    cfg = SimpleNamespace(
        dingtalk_webhook="https://example.com/hook", dingtalk_secret="",
        dingtalk_template="钉钉 {passed}", wechat_webhook="https://example.com/wx",
        wechat_template="企微 {failed}")
    post = lambda url, json: (sent.append(json), SimpleNamespace(
        status_code=200, json=lambda: {"errcode": 0}))[1]
    send_dingtalk(cfg, summary, http_post=post)
    send_wechat(cfg, summary, http_post=post)
    assert sent[0]["markdown"]["text"] == "钉钉 7"
    assert sent[1]["markdown"]["content"] == "企微 1"


def test_notify_template_config_roundtrip(client):
    out = client.put("/api/tools/notify-config", json={
        "dingtalk_template": "钉钉 {passed}", "wechat_template": "企微 {failed}"})
    assert out.status_code == 200, out.text
    assert out.json()["dingtalk_template"] == "钉钉 {passed}"
    assert client.get("/api/tools/notify-config").json()["wechat_template"] == "企微 {failed}"
