"""Phase 2: UI execution (33 keywords), HTML report, notifications,
parallel API runs, field guide. Real-browser test runs only when a
Chrome/Chromium binary is discoverable; otherwise it is skipped and the
mock-driver tests still cover keyword dispatch / parameter parsing."""
import os
import threading
import time
from types import SimpleNamespace

import pytest

from app import ui_runner  # noqa: E402
from app.excel_io import KEYWORDS  # noqa: E402
from core.models import NotifyConfig, Run, RunResult  # noqa: E402
from app.notify import make_summary, mask_webhook, send_notifications  # noqa: E402
from app.report import build_html_report  # noqa: E402
from app.ui_runner import (BrowserUnavailable, StepError, UiKeywords,  # noqa: E402
                           chrome_candidates, parse_data_dict, run_ui_case)

ENV = SimpleNamespace(name="test", base_url="http://example.test/wms")




def wait_run(client, run_id, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] == "finished":
            return run
        time.sleep(0.1)
    raise AssertionError("run did not finish")


# --- fake driver ---------------------------------------------------------
class FakeElement:
    def __init__(self, text="", attrs=None, options=None):
        self.text = text
        self.attrs = attrs or {}
        self.options = options or []
        self.clicked = 0
        self.sent = []
        self.cleared = 0

    def click(self):
        self.clicked += 1

    def send_keys(self, value):
        self.sent.append(value)

    def clear(self):
        self.cleared += 1

    def get_attribute(self, name):
        return self.attrs.get(name)

    def find_elements(self, by, value):
        assert (by, value) == ("tag name", "option")
        return self.options


class FakeSwitchTo:
    def __init__(self, driver):
        self.driver = driver
        self.alert = SimpleNamespace(
            text="确定删除吗？", accept=lambda: setattr(driver, "alert_action", "accept"),
            dismiss=lambda: setattr(driver, "alert_action", "dismiss"))

    def window(self, handle):
        self.driver.current_window = handle

    def frame(self, element):
        self.driver.frame_element = element

    def default_content(self):
        self.driver.frame_element = None


class FakeDriver:
    def __init__(self, elements=None):
        self.elements = elements or {}          # (by, value) -> element | [elements]
        self.current_url = "http://example.test/wms/home"
        self.title = "WMS 首页"
        self.window_handles = ["h0", "h1"]
        self.switch_to = FakeSwitchTo(self)
        self.visited, self.scripts, self.quit_called = [], [], False
        self.nav = []

    def get(self, url):
        self.visited.append(url)
        self.current_url = url

    def find_element(self, by, value):
        found = self.elements.get((by, value))
        if found is None or isinstance(found, list):
            raise Exception(f"no such element {by}={value}")
        return found

    def find_elements(self, by, value):
        found = self.elements.get((by, value), [])
        return found if isinstance(found, list) else [found]

    def refresh(self):
        self.nav.append("refresh")

    def forward(self):
        self.nav.append("forward")

    def back(self):
        self.nav.append("back")

    def execute_script(self, script):
        self.scripts.append(script)

    def get_screenshot_as_png(self):
        return b"\x89PNG-fake"

    def quit(self):
        self.quit_called = True


class FakeActions:
    def __init__(self, driver):
        self.driver = driver
        self.calls = []

    def __getattr__(self, name):
        def record(*args):
            self.calls.append((name, args))
            return self
        return record

    def perform(self):
        self.driver.actions = self.calls


def make_keywords(driver=None, variables=None, tmp_path=None, monkeypatch=None):
    driver = driver or FakeDriver()
    if monkeypatch is not None:
        monkeypatch.setattr(ui_runner, "_actions", lambda d: FakeActions(d))
    return UiKeywords(driver, ENV, variables if variables is not None else {},
                      screenshot_dir=tmp_path, case_uid="case_1",
                      find_timeout=0.3, sleep=lambda s: None), driver


def step(keyword, by=None, value=None, data=None, index=None, num=1, name="步骤"):
    return {"step_num": num, "step_name": name, "keyword": keyword,
            "by": by, "value": value, "data": data, "index": index}


# --- keyword dispatch / parameter parsing --------------------------------
def test_all_33_keywords_dispatchable():
    assert len(KEYWORDS) == 33
    for keyword in KEYWORDS:
        assert callable(getattr(UiKeywords, keyword, None)), keyword


def test_parse_data_dict_no_eval():
    assert parse_data_dict("{'x': 1, 'y': 2}", "scroll_to") == {"x": 1, "y": 2}
    with pytest.raises(StepError):
        parse_data_dict("__import__('os').system('echo hi')", "login")
    with pytest.raises(StepError):
        parse_data_dict("[1, 2]", "login")
    with pytest.raises(StepError):
        parse_data_dict("", "login")


def test_basic_keywords_with_fake_driver(tmp_path, monkeypatch):
    btn, inp = FakeElement(), FakeElement()
    group = [FakeElement(), FakeElement()]
    select = FakeElement(options=[FakeElement(text="仓库A", attrs={"value": "a"}),
                                  FakeElement(text="仓库B", attrs={"value": "b"})])
    driver = FakeDriver({("xpath", "//button"): btn, ("id", "kw"): inp,
                         ("xpath", "//span[.='确 定']"): group,
                         ("name", "store"): select})
    kw, _ = make_keywords(driver, tmp_path=tmp_path, monkeypatch=monkeypatch)
    assert "打开" in kw.open(step("open", data="/login"))
    assert driver.visited == ["http://example.test/wms/login"]
    kw.click(step("click", "xpath", "//button"))
    kw.input(step("input", "id", "kw", data="仓库"))
    kw.clear(step("clear", "id", "kw"))
    kw.enter(step("enter", "id", "kw"))
    assert btn.clicked == 1 and inp.sent == ["仓库", ui_runner.ENTER_KEY] and inp.cleared == 1
    kw.click(step("click", "xpath", "//span[.='确 定']", index=1))  # 组元素索引
    assert group[1].clicked == 1 and group[0].clicked == 0
    kw.select_by_text(step("select_by_text", "name", "store", data="仓库B"))
    kw.select_by_value(step("select_by_value", "name", "store", data="a"))
    assert select.options[1].clicked == 1 and select.options[0].clicked == 1
    with pytest.raises(StepError, match="无此选项"):
        kw.select_by_text(step("select_by_text", "name", "store", data="不存在"))
    kw.refresh(step("refresh")); kw.forward(step("forward")); kw.back(step("back"))
    assert driver.nav == ["refresh", "forward", "back"]
    kw.switch_to_window(step("switch_to_window", data="1"))
    assert driver.current_window == "h1"
    with pytest.raises(StepError, match="越界"):
        kw.switch_to_window(step("switch_to_window", data=5))
    kw.accept_alert(step("accept_alert")); assert driver.alert_action == "accept"
    kw.dismiss_alert(step("dismiss_alert")); assert driver.alert_action == "dismiss"
    kw.scroll_to(step("scroll_to", data="{'x': 0, 'y': 1000}"))
    assert driver.scripts[-1] == "window.scrollTo(0, 1000);"
    kw.execute_js(step("execute_js", data="return 1"))
    kw.wait(step("wait", data="0"))
    with pytest.raises(StepError):
        kw.wait(step("wait", data="abc"))
    shot = kw.shot(step("shot", num=9))
    assert kw.last_screenshot and (tmp_path / kw.last_screenshot).is_file()
    assert "截图已保存" in shot
    kw.switch_to_frame(step("switch_to_frame", "xpath", "//button"))
    assert driver.frame_element is btn
    kw.switch_to_default_content(step("switch_to_default_content"))
    assert driver.frame_element is None
    assert kw.find(step("find", "xpath", "//button")) is btn
    assert kw.locate(step("locate", "xpath", "//button")) is btn


def test_action_keywords_and_drag(tmp_path, monkeypatch):
    src, dst = FakeElement(), FakeElement()
    driver = FakeDriver({("xpath", "//src"): src, ("xpath", "//dst"): dst})
    kw, _ = make_keywords(driver, monkeypatch=monkeypatch)
    kw.double_click(step("double_click", "xpath", "//src"))
    assert driver.actions[0][0] == "double_click"
    kw.right_click(step("right_click", "xpath", "//src"))
    assert driver.actions[0][0] == "context_click"
    kw.move_to_element(step("move_to_element", "xpath", "//src"))
    assert driver.actions[0][0] == "move_to_element"
    kw.drag_and_drop(step("drag_and_drop", "xpath", "//src",
                          data="{'by': 'xpath', 'value': '//dst'}"))
    assert driver.actions[0] == ("drag_and_drop", (src, dst))
    with pytest.raises(StepError):
        kw.drag_and_drop(step("drag_and_drop", "xpath", "//src", data="{'by': 'xpath'}"))


def test_assert_keywords_contains_semantics():
    el = FakeElement(text="新增成功")
    driver = FakeDriver({("xpath", "//div[@role='alert']"): el})
    kw, _ = make_keywords(driver)
    kw.assert_url(step("assert_url", data="/wms/home"))
    kw.assert_title(step("assert_title", data="WMS"))
    kw.assert_text(step("assert_text", "xpath", "//div[@role='alert']", data="成功"))
    kw.assert_alert_text(step("assert_alert_text", data="删除"))
    kw.assert_element_exist(step("assert_element_exist", "xpath", "//div[@role='alert']"))
    for fn, s in [(kw.assert_url, step("assert_url", data="/nope")),
                  (kw.assert_title, step("assert_title", data="ERP")),
                  (kw.assert_text, step("assert_text", "xpath", "//div[@role='alert']", data="失败")),
                  (kw.assert_alert_text, step("assert_alert_text", data="保存"))]:
        with pytest.raises(StepError):
            fn(s)
    with pytest.raises(StepError, match="元素定位失败"):
        kw.assert_element_exist(step("assert_element_exist", "xpath", "//missing"))


def test_login_and_get_attribute(tmp_path):
    user, pwd, code, btn = FakeElement(), FakeElement(), FakeElement(), FakeElement()
    row = FakeElement(attrs={"data-id": "42"})
    driver = FakeDriver({
        ("xpath", "//input[@placeholder='账号']"): user,
        ("xpath", "//input[@placeholder='密码']"): pwd,
        ("xpath", "//input[@placeholder='验证码']"): code,
        ("xpath", "//span[.='登 录']"): btn,
        ("xpath", "//tr"): row})
    variables = {}
    kw, _ = make_keywords(driver, variables)
    detail = kw.login(step("login", data="{'username': 'admin', 'password': 's3cret', 'code': '2'}"))
    assert driver.visited == ["http://example.test/wms"]
    assert user.sent == ["admin"] and pwd.sent == ["s3cret"] and code.sent == ["2"]
    assert btn.clicked == 1 and "s3cret" not in detail
    with pytest.raises(StepError, match="缺少 password"):
        kw.login(step("login", data="{'username': 'admin'}"))
    kw.get_attribute(step("get_attribute", "xpath", "//tr", data="{'row_id': 'data-id'}"))
    assert variables == {"row_id": "42"}
    with pytest.raises(StepError, match="单组键值对"):
        kw.get_attribute(step("get_attribute", "xpath", "//tr", data="{'a': 'id', 'b': 'id'}"))


def test_upload_missing_file_honest(tmp_path):
    el = FakeElement()
    kw, _ = make_keywords(FakeDriver({("id", "file"): el}))
    target = tmp_path / "demo.txt"
    target.write_text("x")
    kw.upload(step("upload", "id", "file", data=str(target)))
    assert el.sent == [str(target)]
    with pytest.raises(StepError, match="上传文件不存在"):
        kw.upload(step("upload", "id", "file", data=str(tmp_path / "nope.txt")))


def test_run_ui_case_steps_failure_screenshot_and_skip_rest(tmp_path):
    el = FakeElement(text="hello")
    driver = FakeDriver({("id", "x"): el})
    steps = [dict(step("open", data="http://example.test/", num=1), row_order=1),
             dict(step("assert_text", "id", "x", data="bye", num=2), row_order=2),
             dict(step("click", "id", "x", num=3), row_order=3)]
    result = run_ui_case({"id": "ui_1", "title": "失败用例", "is_true": True}, steps, ENV, {},
                         screenshot_dir=tmp_path, driver_factory=lambda: driver,
                         find_timeout=0.3, sleep=lambda s: None)
    assert result["status"] == "failed"
    assert [s["status"] for s in result["steps"]] == ["passed", "failed", "skipped"]
    assert result["screenshot"] and (tmp_path / result["screenshot"]).is_file()
    assert driver.quit_called
    skipped = run_ui_case({"id": "ui_2", "title": "停用", "is_true": False}, steps, ENV, {},
                          driver_factory=lambda: (_ for _ in ()).throw(AssertionError()))
    assert skipped["status"] == "skipped"


def test_run_ui_case_variable_rendering(tmp_path):
    row = FakeElement(attrs={"data-id": "7"})
    target = FakeElement()
    driver = FakeDriver({("xpath", "//tr"): row, ("xpath", "//tr[@data-id='7']"): target})
    variables = {}
    steps = [dict(step("get_attribute", "xpath", "//tr", data="{'row_id': 'data-id'}", num=1), row_order=1),
             dict(step("click", "xpath", "//tr[@data-id='{{row_id}}']", num=2), row_order=2)]
    result = run_ui_case({"id": "ui_3", "title": "变量", "is_true": True}, steps, ENV, variables,
                         screenshot_dir=tmp_path, driver_factory=lambda: driver,
                         find_timeout=0.3, sleep=lambda s: None)
    assert result["status"] == "passed" and target.clicked == 1 and variables["row_id"] == "7"


def test_run_ui_case_no_browser_honest():
    def no_browser():
        raise BrowserUnavailable("未找到 Chrome/Chromium 浏览器")
    result = run_ui_case({"id": "ui_4", "title": "无浏览器", "is_true": True},
                         [dict(step("open", data="http://x/", num=1), row_order=1)], ENV, {},
                         driver_factory=no_browser)
    assert result["status"] == "failed"
    assert "浏览器不可用" in result["log"][0]
    assert result["steps"][0]["status"] == "skipped"


@pytest.mark.skipif(not chrome_candidates(), reason="本机无 Chrome/Chromium，真浏览器未验证")
def test_real_headless_chrome(tmp_path):
    page = tmp_path / "page.html"
    page.write_text("<title>演示页</title><h1 id='t'>新增成功</h1>"
                    "<input id='kw'><button id='b' onclick=\"document.title='已点击'\">确定</button>",
                    encoding="utf-8")
    steps = [dict(step("open", data=page.as_uri(), num=1), row_order=1),
             dict(step("assert_title", data="演示", num=2), row_order=2),
             dict(step("input", "id", "kw", data="仓库", num=3), row_order=3),
             dict(step("click", "id", "b", num=4), row_order=4),
             dict(step("assert_title", data="已点击", num=5), row_order=5),
             dict(step("assert_text", "id", "t", data="成功", num=6), row_order=6),
             dict(step("shot", num=7), row_order=7)]
    result = run_ui_case({"id": "ui_real", "title": "真浏览器", "is_true": True}, steps, ENV, {},
                         screenshot_dir=tmp_path / "shots")
    assert result["status"] == "passed", result["log"]
    shot_step = result["steps"][-1]
    assert shot_step["screenshot"]
    assert (tmp_path / "shots" / shot_step["screenshot"]).stat().st_size > 1000


# --- notifications -------------------------------------------------------
def notify_config(**overrides):
    base = dict(dingtalk_enabled=False, dingtalk_webhook="", dingtalk_secret="",
                wechat_enabled=False, wechat_webhook="", email_enabled=False,
                smtp_host="", smtp_port=465, smtp_user="", smtp_password="",
                smtp_use_ssl=True, smtp_use_tls=False, email_from="",
                email_recipients="", report_link="")
    base.update(overrides)
    return SimpleNamespace(**base)


def summary():
    run = SimpleNamespace(kind="api", env_name="test", total=4, passed=3, failed=1, skipped=0)
    return make_summary(run, "http://example.test/report")


def test_mask_webhook():
    masked = mask_webhook("https://oapi.dingtalk.com/robot/send?access_token=tok123")
    assert "tok123" not in masked and "access_token=******" in masked
    assert mask_webhook("") == ""


def test_dingtalk_signed_and_wechat_payloads():
    calls = []
    def fake_post(url, json):
        calls.append((url, json))
        return SimpleNamespace(status_code=200, json=lambda: {"errcode": 0, "errmsg": "ok"})
    config = notify_config(
        dingtalk_enabled=True,
        dingtalk_webhook="https://oapi.dingtalk.com/robot/send?access_token=tok123",
        dingtalk_secret="SECabc", wechat_enabled=True,
        wechat_webhook="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=key456")
    results = send_notifications(config, summary(), http_post=fake_post)
    assert [r["ok"] for r in results] == [True, True]
    ding_url, ding_payload = calls[0]
    assert "timestamp=" in ding_url and "sign=" in ding_url
    assert ding_payload["msgtype"] == "markdown"
    assert "成功：3条" in ding_payload["markdown"]["text"]
    assert "失败：1条" in ding_payload["markdown"]["text"]
    assert calls[1][1]["markdown"]["content"].startswith("**接口自动化测试概述**")


def test_notify_failure_recorded_and_scrubbed():
    def failing_post(url, json):
        return SimpleNamespace(status_code=200,
                               json=lambda: {"errcode": 310000, "errmsg": "sign not match tok123"})
    config = notify_config(dingtalk_enabled=True,
                           dingtalk_webhook="https://oapi.dingtalk.com/robot/send?access_token=tok123")
    results = send_notifications(config, summary(), http_post=failing_post)
    assert results[0]["ok"] is False
    assert "310000" in results[0]["message"] and "tok123" not in results[0]["message"]


def test_email_via_fake_smtp():
    sent = {}
    class FakeSMTP:
        def __init__(self, host, port):
            sent["host"], sent["port"] = host, port
        def login(self, user, password):
            sent["login"] = (user, password)
        def send_message(self, message):
            sent["message"] = message
        def quit(self):
            sent["quit"] = True
    config = notify_config(email_enabled=True, smtp_host="smtp.example.test", smtp_port=465,
                           smtp_user="bot@example.test", smtp_password="pw",
                           email_recipients="a@example.test; b@example.test")
    results = send_notifications(config, summary(), smtp_factory=FakeSMTP)
    assert results[0]["ok"] is True
    assert sent["login"] == ("bot@example.test", "pw") and sent["quit"]
    assert sent["message"]["To"] == "a@example.test, b@example.test"
    assert "接口自动化通知" in sent["message"]["Subject"]


def test_notify_config_api_masking_and_test_message(client, monkeypatch):
    body = {"dingtalk_enabled": True,
            "dingtalk_webhook": "https://oapi.dingtalk.com/robot/send?access_token=tok123",
            "dingtalk_secret": "SECabc", "email_enabled": False,
            "smtp_password": "mailpw", "report_link": "http://example.test/r"}
    saved = client.put("/api/tools/notify-config", json=body).json()
    assert "tok123" not in str(saved) and saved["dingtalk_secret"] == "******"
    assert saved["smtp_password"] == "******"
    # 回传脱敏值不覆盖原密钥
    again = client.put("/api/tools/notify-config", json=saved).json()
    assert again["dingtalk_webhook"] == saved["dingtalk_webhook"]
    assert NotifyConfig.objects.get(id=1).dingtalk_secret == "SECabc"
    # 测试消息：mock HTTP 层，断言真发送路径被调用
    import app.notify as notify_module
    calls = []
    monkeypatch.setattr(notify_module.requests, "post",
                        lambda url, json, timeout: calls.append((url, json)) or
                        SimpleNamespace(status_code=200, json=lambda: {"errcode": 0}))
    result = client.post("/api/tools/notify-config/test", json={}).json()
    assert result["ok"] is True and len(calls) == 1
    assert "测试消息" in calls[0][1]["markdown"]["text"]


def test_notify_test_message_none_enabled_honest(client):
    result = client.post("/api/tools/notify-config/test", json={}).json()
    assert result["ok"] is False and "未启用" in result["message"]


# --- report --------------------------------------------------------------
def test_html_report_contents_and_download(client):
    run = Run.objects.create(kind="ui", env_name="test", status="finished", total=2,
                             passed=1, failed=1, skipped=0, log="[failed] 演示",
                             warning="示例警告", notification_log="钉钉通知发送成功")
    RunResult.objects.create(run=run, case_uid="ui_1", title="失败用例", status="failed",
                             duration_ms=1200, detail="失败原因：元素定位失败", seq=0,
                             steps=[{"step_num": 2, "step_name": "点击", "keyword": "click",
                                     "status": "failed", "duration_ms": 10000,
                                     "detail": "元素定位失败", "screenshot": "ui_1_failed.png"}],
                             screenshot="ui_1_failed.png")
    RunResult.objects.create(run=run, case_uid="ui_2", title="<script>x</script>",
                             status="passed", duration_ms=300, detail="ok", seq=1)
    run_id = run.id
    resp = client.get(f"/api/runs/{run_id}/report.html")
    assert resp.status_code == 200
    assert "attachment" in resp.headers["content-disposition"]
    text = resp.text
    assert "50.0%" in text and "失败原因" in text and "元素定位失败" in text
    assert "钉钉通知发送成功" in text and "示例警告" in text
    assert "<script>x</script>" not in text  # 转义
    detail = client.get(f"/api/runs/{run_id}").json()
    assert detail["kind"] == "ui" and detail["pass_rate"] == 50.0
    assert detail["results"][0]["steps"][0]["keyword"] == "click"
    assert detail["results"][0]["screenshot_url"].endswith("ui_1_failed.png")
    assert client.get(f"/api/runs/{run_id}/screenshots/..%2Fsecret.png").status_code == 404


def test_build_html_report_embeds_screenshot():
    run = SimpleNamespace(id=9, kind="ui", env_name="test", status="finished", total=1,
                          passed=0, failed=1, skipped=0, log="log", warning="",
                          notification_log="", created_at=None, finished_at=None)
    result = SimpleNamespace(case_uid="ui_1", title="t", status="failed", duration_ms=5,
                             detail="boom", steps=[], screenshot="a.png")
    text = build_html_report(run, [result], lambda name: b"\x89PNGdata")
    assert "data:image/png;base64," in text and "失败截图" in text


# --- runs: UI kind + parallel -------------------------------------------
def test_ui_run_via_api_no_browser_or_real(client, monkeypatch, tmp_path):
    import core.views as main_module
    monkeypatch.setattr(main_module, "SCREENSHOT_DIR", tmp_path)
    created = client.post("/api/cases/ui", json={"fields": {
        "id": "ui_api_1", "feature": "演示", "story": "打开页面", "title": "打开 data 页",
        "is_true": True,
        "steps": [{"step_num": 1, "step_name": "打开", "keyword": "open", "by": "",
                   "value": "", "data": "data:text/html;charset=utf-8,<title>演示</title><h1>hi</h1>",
                   "index": None},
                  {"step_num": 2, "step_name": "断言标题", "keyword": "assert_title", "by": "",
                   "value": "", "data": "演示", "index": None}]}}).json()
    run = client.post("/api/runs", json={"case_ids": [created["id"]], "env_name": "test",
                                         "kind": "ui"}).json()
    assert run["kind"] == "ui"
    finished = wait_run(client, run["id"], timeout=60)
    assert finished["total"] == 1
    if chrome_candidates():
        assert finished["passed"] == 1, finished["log"]
        assert [s["status"] for s in finished["results"][0]["steps"]] == ["passed", "passed"]
    else:  # 无浏览器时如实失败，不假装通过
        assert finished["failed"] == 1 and "浏览器不可用" in finished["log"]
    assert "通知" in finished["notification_log"] or "通知" in finished["log"]


def test_parallel_api_run_and_dependency_warning(client):
    # 本地 mock 服务：两条独立用例 + 一条提取 + 一条引用
    import json as json_module
    from http.server import BaseHTTPRequestHandler, HTTPServer
    class Handler(BaseHTTPRequestHandler):
        def _reply(self):
            time.sleep(0.05)
            body = json_module.dumps({"code": 200, "token": "tok"}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)
        do_GET = _reply; do_POST = _reply
        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        client.post("/api/environments", json={"name": "test", "base_url": base})
        ids = []
        for i, extra in enumerate([{}, {"jsonExData": '{"token":"token"}'},
                                   {"headers": '{"x-auth-token":"{{token}}"}'}]):
            fields = {"id": f"api_p{i}", "feature": "并行", "story": "演示", "order": i + 1,
                      "title": f"用例{i}", "method": "get", "path": "/x", "check": "code",
                      "expected": 200, "is_true": True, **extra}
            ids.append(client.post("/api/cases/api", json={"fields": fields}).json()["id"])
        run = client.post("/api/runs", json={"case_ids": ids, "env_name": "test",
                                             "kind": "api", "concurrency": 3}).json()
        assert run["concurrency"] == 3
        assert "顺序依赖" in run["warning"] and "变量" in run["warning"]
        finished = wait_run(client, run["id"])
        assert finished["total"] == 3 and finished["passed"] == 3, finished["log"]
        assert [r["case_uid"] for r in finished["results"]] == ["case_0001", "case_0002", "case_0003"]  # 系统自增编号
        bad = client.post("/api/runs", json={"case_ids": [], "env_name": "test",
                                             "concurrency": 99})
        assert bad.status_code == 422
    finally:
        server.shutdown()


# --- field guide ---------------------------------------------------------
def test_field_guide_endpoint(client):
    guide = client.get("/api/tools/field-guide").json()
    api_fields = {f["field"]: f for f in guide["api_fields"]}
    for key in ("check", "expected", "sql_check", "sql_expected", "jsonExData",
                "sqlExData", "reExData", "data", "json", "headers", "params", "files",
                "variables", "is_mock", "reruns", "is_true", "function_call"):
        assert key in api_fields, key
        assert api_fields[key]["description"] and api_fields[key]["example"]
    check_desc = api_fields["check"]["description"]
    for token in ("status_code", "code", "str", "type", "time", "单字段"):
        assert token in check_desc
    assert "get_res_sn_text" in api_fields["function_call"]["description"]
    assert "未实现" in api_fields["function_call"]["description"]
    assert api_fields["function_call"]["status"] == "未实现"
    ui_fields = {f["field"]: f for f in guide["ui_fields"]}
    for key in ("keyword", "by", "value", "data", "index", "login", "get_attribute"):
        assert key in ui_fields, key
    assert "username" in ui_fields["login"]["example"]
    titles = [e["title"] for e in guide["examples"]]
    assert any("验证码" in t for t in titles)
    assert any("登录" in t and "token" in t for t in titles)
    assert any("新增仓库" in t and "SQL" in t for t in titles)
    assert any("正则" in t for t in titles)
    warehouse = next(e for e in guide["examples"] if "新增仓库" in e["title"])
    assert "base_data_store_center" in warehouse["fields"]["sql_check"]
