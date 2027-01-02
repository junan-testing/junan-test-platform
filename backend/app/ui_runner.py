"""UI case runner: Selenium headless Chrome, 34 keywords.

Semantics mirror the old kdt-ui-auto-framework (core/keywords.py,
assert_keywords.py, business_keywords.py) without copying its eval() usage:
dict-shaped `data` cells are parsed with ast.literal_eval, step strings are
rendered with Jinja2 against extracted variables (extract_text/get_attribute).

Differences from the old framework, on purpose:
- Element lookup failure raises with a clear message instead of returning
  None and crashing later on .click().
- get_attribute runs once (the old test_runner called it twice).
- login opens the environment base_url (or data["url"]) instead of the old
  hard-coded placeholder host; locators stay the old placeholders
  (账号/密码/验证码/登 录).
- Passwords in login data are masked in logs/step details.

Selenium is imported lazily: if it or a Chrome/Chromium binary is missing,
execution fails honestly with the reason instead of pretending to pass.
"""
import ast
import os
import re
import shutil
import time
from pathlib import Path

from jinja2 import Template

from .ui_keywords import KEYWORDS

ENTER_KEY = "\ue007"  # selenium Keys.ENTER

BY_ALIASES = {
    "xpath": "xpath", "css": "css selector", "css selector": "css selector",
    "id": "id", "name": "name", "class": "class name", "class name": "class name",
    "tag": "tag name", "tag name": "tag name", "link": "link text",
    "link text": "link text", "partial link": "partial link text",
    "partial link text": "partial link text",
}


class BrowserUnavailable(Exception):
    """No selenium / no Chrome binary / driver failed to start."""


class StepError(Exception):
    """A step failed; message is user-facing."""


def chrome_candidates():
    """Chrome/Chromium binaries to try, in order."""
    found = []
    env_binary = os.environ.get("CHROME_BINARY", "").strip()
    if env_binary:
        found.append(env_binary)
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        path = shutil.which(name)
        if path:
            found.append(path)
    # Playwright-managed Chromium (present on some dev/CI machines)
    cache = Path.home() / ".cache" / "ms-playwright"
    if cache.is_dir():
        for pattern in ("chromium-*/chrome-linux64/chrome", "chromium-*/chrome-linux/chrome",
                        "chromium_headless_shell-*/chrome-linux/headless_shell"):
            found.extend(str(p) for p in sorted(cache.glob(pattern), reverse=True))
    seen, out = set(), []
    for path in found:
        if path and path not in seen and os.path.isfile(path):
            seen.add(path)
            out.append(path)
    return out


def create_driver():
    """Start headless Chrome; raise BrowserUnavailable with the real reason."""
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
    except ImportError as exc:
        raise BrowserUnavailable(
            "未安装 selenium，UI 执行不可用：请在后端环境执行 pip install selenium"
            f"（原始错误：{exc}）") from exc
    candidates = chrome_candidates()
    if not candidates:
        raise BrowserUnavailable(
            "未找到 Chrome/Chromium 浏览器，UI 执行不可用：请安装 Chrome/Chromium，"
            "或用环境变量 CHROME_BINARY 指定浏览器二进制路径")
    errors = []
    for binary in candidates:
        options = Options()
        options.binary_location = binary
        for arg in ("--headless=new", "--no-sandbox", "--disable-gpu",
                    "--disable-dev-shm-usage", "--window-size=1440,900"):
            options.add_argument(arg)
        try:
            return webdriver.Chrome(options=options)
        except Exception as exc:  # driver download / version mismatch / crash
            errors.append(f"{binary}: {type(exc).__name__}: {str(exc)[:300]}")
    raise BrowserUnavailable("Chrome 启动失败（已尝试全部候选浏览器）：\n" + "\n".join(errors))


def _actions(driver):
    from selenium.webdriver import ActionChains
    return ActionChains(driver)


def render(value, variables):
    if isinstance(value, str) and "{{" in value:
        return Template(value).render(variables)
    return value


def parse_data_dict(value, what):
    """Parse a dict-shaped data cell without eval."""
    if isinstance(value, dict):
        return value
    if value is None or str(value).strip() == "":
        raise StepError(f"{what} 的 data 为空，应填写字典，如 {{'键': '值'}}")
    try:
        parsed = ast.literal_eval(str(value))
    except (ValueError, SyntaxError) as exc:
        raise StepError(f"{what} 的 data 无法解析为字典：{str(value)[:120]}") from exc
    if not isinstance(parsed, dict):
        raise StepError(f"{what} 的 data 应为字典，实际为 {type(parsed).__name__}：{str(value)[:120]}")
    return parsed


def parse_number(value, what):
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise StepError(f"{what} 的 data 应为数字，实际为 {value!r}") from exc


def parse_index(value, what="index"):
    if value is None or value == "":
        return None
    try:
        return int(float(value)) if isinstance(value, str) and "." in value else int(value)
    except (TypeError, ValueError) as exc:
        raise StepError(f"{what} 应为整数索引，实际为 {value!r}") from exc


def normalize_by(by):
    key = str(by or "").strip().lower()
    if key not in BY_ALIASES:
        raise StepError(f"定位方式 by 不支持：{by!r}，可用：xpath / css selector / id / name / "
                        "class name / tag name / link text / partial link text")
    return BY_ALIASES[key]


def mask_data(keyword, data):
    """Mask passwords before a step's data reaches logs/reports."""
    if data is None:
        return ""
    text = str(data)
    if keyword == "login":
        text = re.sub(r"(['\"]password['\"]\s*:\s*)['\"][^'\"]*['\"]", r"\1'******'", text)
    return text[:200]


class UiKeywords:
    """One instance per case; variables dict is shared across the run."""

    def __init__(self, driver, env, variables, screenshot_dir=None, case_uid="",
                 find_timeout=10.0, sleep=time.sleep):
        self.driver = driver
        self.env = env
        self.variables = variables
        self.screenshot_dir = Path(screenshot_dir) if screenshot_dir else None
        self.case_uid = case_uid
        self.find_timeout = find_timeout
        self.sleep = sleep
        self.last_screenshot = None  # filename saved by shot / failure capture

    # --- element lookup -------------------------------------------------
    def find(self, step):
        by = normalize_by(step.get("by"))
        value = step.get("value")
        if value is None or str(value) == "":
            raise StepError(f"关键字 {step.get('keyword')} 缺少定位值 value")
        index = parse_index(step.get("index"))
        deadline = time.time() + self.find_timeout
        last_exc = None
        while True:
            try:
                if index is None:
                    return self.driver.find_element(by, str(value))
                elements = self.driver.find_elements(by, str(value))
                if len(elements) > index:
                    return elements[index]
                last_exc = StepError(f"元素组共 {len(elements)} 个，索引 {index} 越界")
            except StepError:
                raise
            except Exception as exc:  # NoSuchElementException etc. -> keep waiting
                last_exc = exc
            if time.time() >= deadline:
                raise StepError(f"元素定位失败（等待 {self.find_timeout:g} 秒）：by={by}，"
                                f"value={value}" + (f"，index={index}" if index is not None else "")
                                + f"（{type(last_exc).__name__}: {str(last_exc)[:160]}）")
            self.sleep(0.2)

    def locate(self, step):
        """Business-keyword style locate; as an Excel keyword it is find()."""
        return self.find(step)

    def _locate(self, by, value):
        return self.find({"keyword": "locate", "by": by, "value": value, "index": None})

    # --- screenshots ----------------------------------------------------
    def _save_screenshot(self, label):
        if self.screenshot_dir is None:
            return None
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^0-9A-Za-z_.-]+", "_", f"{self.case_uid}_{label}")[:120]
        filename = f"{safe}_{int(time.time() * 1000)}.png"
        png = self.driver.get_screenshot_as_png()
        (self.screenshot_dir / filename).write_bytes(png)
        self.last_screenshot = filename
        return filename

    # --- basic keywords -------------------------------------------------
    def open(self, step):
        url = str(step.get("data") or "").strip()
        if not url:
            raise StepError("open 的 data 为空，应填写要打开的 URL")
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url) and not url.startswith("data:"):
            base = (getattr(self.env, "base_url", "") or "").rstrip("/")
            if not base:
                raise StepError(f"open 的 data 是相对路径 {url!r}，但环境未配置 base_url，无法拼接完整 URL")
            url = base + (url if url.startswith("/") else "/" + url)
        self.driver.get(url)
        return f"打开 {url}"

    def click(self, step):
        self.find(step).click()
        return "点击元素"

    def input(self, step):
        data = "" if step.get("data") is None else str(step["data"])
        self.find(step).send_keys(data)
        return f"输入文本（{len(data)} 字符）"

    def clear(self, step):
        self.find(step).clear()
        return "清空输入框"

    def wait(self, step):
        seconds = parse_number(step.get("data"), "wait")
        if seconds < 0:
            raise StepError(f"wait 的 data 不能为负数：{seconds}")
        self.sleep(seconds)
        return f"等待 {seconds:g} 秒"

    def shot(self, step):
        filename = self._save_screenshot(f"step{step.get('step_num')}")
        if filename is None:
            raise StepError("截图失败：未配置截图目录，截图没有保存（不假装成功）")
        return f"截图已保存：{filename}"

    def refresh(self, step):
        self.driver.refresh()
        return "刷新页面"

    def forward(self, step):
        self.driver.forward()
        return "浏览器前进"

    def back(self, step):
        self.driver.back()
        return "浏览器后退"

    def switch_to_window(self, step):
        index = parse_index(step.get("data"), "switch_to_window 的 data")
        if index is None:
            raise StepError("switch_to_window 的 data 应为窗口索引（从 0 开始）")
        handles = self.driver.window_handles
        if not 0 <= index < len(handles):
            raise StepError(f"窗口索引 {index} 越界：当前共 {len(handles)} 个窗口")
        self.driver.switch_to.window(handles[index])
        return f"切换到第 {index} 个窗口"

    def _select(self, step, by_text):
        element = self.find(step)
        wanted0 = "" if step.get("data") is None else str(step["data"])
        if getattr(element, "tag_name", None) == "select":
            # 真 <select> 用 Selenium 原生 Select（与旧框架一致，含 change 事件）
            try:
                from selenium.webdriver.support.select import Select
                select = Select(element)
                if by_text:
                    select.select_by_visible_text(wanted0)
                else:
                    select.select_by_value(wanted0)
                return f"下拉框按{'文本' if by_text else ' value'}选择：{wanted0}"
            except Exception as exc:
                if type(exc).__name__ == "NoSuchElementException":
                    available = [o.text if by_text else o.get_attribute("value")
                                 for o in element.find_elements("tag name", "option")]
                    raise StepError(f"下拉框无此选项：{wanted0!r}，可选：{available}") from exc
                raise
        options = element.find_elements("tag name", "option")
        wanted = "" if step.get("data") is None else str(step["data"])
        for option in options:
            actual = option.text if by_text else option.get_attribute("value")
            if actual == wanted:
                option.click()
                return f"下拉框按{'文本' if by_text else ' value'}选择：{wanted}"
        available = [o.text if by_text else o.get_attribute("value") for o in options]
        raise StepError(f"下拉框无此选项：{wanted!r}，可选：{available}")

    def select_by_text(self, step):
        return self._select(step, by_text=True)

    def select_by_value(self, step):
        return self._select(step, by_text=False)

    def _wait_alert(self):
        deadline = time.time() + self.find_timeout
        while True:
            try:
                alert = self.driver.switch_to.alert
                _ = alert.text  # 无弹窗时真实驱动在这里抛 NoAlertPresentException
                return alert
            except Exception as exc:
                if type(exc).__name__ != "NoAlertPresentException" or time.time() >= deadline:
                    if type(exc).__name__ == "NoAlertPresentException":
                        raise StepError(
                            f"等待 {self.find_timeout:g} 秒仍没有浏览器弹窗") from exc
                    raise
            self.sleep(0.2)

    def accept_alert(self, step):
        self._wait_alert().accept()
        return "接受弹窗"

    def dismiss_alert(self, step):
        self._wait_alert().dismiss()
        return "取消弹窗"

    def scroll_to(self, step):
        position = parse_data_dict(step.get("data"), "scroll_to")
        try:
            x, y = int(position["x"]), int(position["y"])
        except (KeyError, TypeError, ValueError) as exc:
            raise StepError("scroll_to 的 data 应为 {'x': 水平距离, 'y': 垂直距离}（像素）") from exc
        self.driver.execute_script(f"window.scrollTo({x}, {y});")
        return f"滚动到 x={x}, y={y}"

    def execute_js(self, step):
        script = str(step.get("data") or "")
        if not script.strip():
            raise StepError("execute_js 的 data 为空，应填写 JavaScript 代码")
        self.driver.execute_script(script)
        return "执行 JavaScript"

    def double_click(self, step):
        _actions(self.driver).double_click(self.find(step)).perform()
        return "双击元素"

    def right_click(self, step):
        _actions(self.driver).context_click(self.find(step)).perform()
        return "右键点击元素"

    def move_to_element(self, step):
        _actions(self.driver).move_to_element(self.find(step)).perform()
        return "鼠标移动到元素"

    def drag_and_drop(self, step):
        source = self.find(step)
        target_spec = parse_data_dict(step.get("data"), "drag_and_drop")
        if "by" not in target_spec or "value" not in target_spec:
            raise StepError("drag_and_drop 的 data 应为 {'by': 'xpath', 'value': '目标元素定位'}")
        target = self.find({"keyword": "drag_and_drop", "by": target_spec["by"],
                            "value": target_spec["value"], "index": target_spec.get("index")})
        _actions(self.driver).drag_and_drop(source, target).perform()
        return "拖拽元素到目标位置"

    def enter(self, step):
        self.find(step).send_keys(ENTER_KEY)
        return "回车"

    def upload(self, step):
        path = str(step.get("data") or "").strip()
        if not path:
            raise StepError("upload 的 data 为空，应填写服务器本地文件路径")
        absolute = os.path.abspath(path)
        if not os.path.isfile(absolute):
            raise StepError(f"上传文件不存在：{absolute}（相对路径以服务端工作目录 {os.getcwd()} 为准）")
        self.find(step).send_keys(absolute)
        return f"文件上传：{absolute}"

    def switch_to_frame(self, step):
        self.driver.switch_to.frame(self.find(step))
        return "切入 iframe"

    def switch_to_default_content(self, step):
        self.driver.switch_to.default_content()
        return "切回主文档"

    # --- assert keywords (contains semantics, like the old framework) ----
    @staticmethod
    def _expected(step, keyword):
        expected = "" if step.get("data") is None else str(step["data"])
        if expected == "":
            raise StepError(f"{keyword} 的 data（期望包含的文字）不能为空，"
                            "空期望会永远通过、等于没断言")
        return expected

    def assert_url(self, step):
        expected = self._expected(step, "assert_url")
        actual = self.driver.current_url
        if expected not in actual:
            raise StepError(f"当前 URL: {actual} 不包含预期 URL: {expected}")
        return f"当前 URL 包含预期：{expected}"

    def assert_title(self, step):
        expected = self._expected(step, "assert_title")
        actual = self.driver.title
        if expected not in actual:
            raise StepError(f"当前 title: {actual} 不包含预期 title: {expected}")
        return f"当前 title 包含预期：{expected}"

    def assert_text(self, step):
        expected = self._expected(step, "assert_text")
        actual = self.find(step).text
        if expected not in actual:
            raise StepError(f"当前文本: {actual} 不包含预期文本: {expected}")
        return f"元素文本包含预期：{expected}"

    def assert_alert_text(self, step):
        expected = self._expected(step, "assert_alert_text")
        actual = self._wait_alert().text
        if expected not in actual:
            raise StepError(f"弹窗文本: {actual} 不包含预期文本: {expected}")
        return f"弹窗文本包含预期：{expected}"

    def assert_element_exist(self, step):
        self.find(step)
        return "元素存在"

    # --- business keywords ----------------------------------------------
    def login(self, step):
        data = parse_data_dict(step.get("data"), "login")
        for key in ("username", "password"):
            if key not in data:
                raise StepError("login 的 data 应为 {'username': '账号', 'password': '密码', "
                                "'code': '验证码'}，缺少 " + key)
        url = str(data.get("url") or getattr(self.env, "base_url", "") or "").strip()
        if not url:
            raise StepError("login 未配置登录地址：请在环境 base_url 中配置，或在 data 中加 'url' 键")
        self.driver.get(url)
        self._locate("xpath", "//input[@placeholder='账号']").send_keys(str(data["username"]))
        self._locate("xpath", "//input[@placeholder='密码']").send_keys(str(data["password"]))
        self._locate("xpath", "//input[@placeholder='验证码']").send_keys(str(data.get("code", "")))
        self._locate("xpath", "//span[.='登 录']").click()
        return f"登录系统（账号 {data['username']}，密码已脱敏）"

    @staticmethod
    def _extract_spec(step, keyword, example):
        spec = parse_data_dict(step.get("data"), keyword)
        if len(spec) != 1:
            raise StepError(f"{keyword} 的 data 应为单组键值对 {example}")
        (key, what), = spec.items()
        key = str(key).strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise StepError(
                f"{keyword} 保存到的变量名不合法：{key!r}，变量名应为字母/下划线"
                "开头、字母数字下划线组成，建议如 order_no（订单号）、token（令牌），"
                "后续用 {{变量名}} 引用")
        return key, what

    def get_attribute(self, step):
        """提取元素属性保存到变量：data={'变量名': '属性名'}。"""
        key, attribute_name = self._extract_spec(
            step, "get_attribute", "{'保存到的变量名': '属性名'}")
        if attribute_name is None or str(attribute_name).strip() == "":
            raise StepError("get_attribute 的属性名不能为空，如 {'row_id': 'data-id'}；"
                            "要提取元素文本请用 extract_text")
        value = self.find(step).get_attribute(str(attribute_name).strip())
        if value is None:
            raise StepError(f"元素没有属性 {str(attribute_name).strip()!r}，提取不到 {key}；"
                            "检查属性名，或改用 extract_text 提取文本")
        self.variables[key] = value
        return f"提取 {key} = {value!r}（属性 {attribute_name}）"

    def extract_text(self, step):
        """把元素文本保存到变量：data={'变量名': 'text'}（或人话 '文本'）；
        值填属性名时提取该属性（与 get_attribute 同口径）。"""
        key, what = self._extract_spec(
            step, "extract_text", "{'保存到的变量名': 'text'}")
        what_text = "" if what is None else str(what).strip()
        element = self.find(step)
        if what_text in ("", "text", "文本", "inner_text"):
            value = element.text
            self.variables[key] = value
            return f"提取文本 {key} = {value!r}"
        value = element.get_attribute(what_text)
        if value is None:
            raise StepError(f"元素没有属性 {what_text!r}，提取不到 {key}；"
                            "提取文本请把值填 text")
        self.variables[key] = value
        return f"提取 {key} = {value!r}（属性 {what_text}）"


def run_ui_case(case_fields, steps, env, variables, screenshot_dir=None,
                driver_factory=None, find_timeout=10.0, sleep=time.sleep):
    """Run one UI case. Returns status/duration/log/steps/screenshot.

    A fresh browser per case (old framework: function-scoped driver fixture).
    The first failed step stops the case; remaining steps are marked skipped
    (未执行) and a failure screenshot is captured when possible.
    """
    title = str(case_fields.get("title") or case_fields.get("id") or "")
    case_uid = str(case_fields.get("id") or title)
    if case_fields.get("is_true") is False:
        return {"status": "skipped", "duration_ms": 0, "log": ["is_true=False，跳过"],
                "steps": [], "screenshot": None}
    ordered = sorted(steps, key=lambda s: s.get("row_order", 0))
    step_results, log = [], []
    started = time.time()
    driver = None
    status = "passed"
    failure_screenshot = None
    try:
        driver = (driver_factory or create_driver)()
    except BrowserUnavailable as exc:
        return {"status": "failed", "duration_ms": 0,
                "log": [f"浏览器不可用，用例未执行：{exc}"],
                "steps": [{"step_num": s.get("step_num"), "step_name": s.get("step_name"),
                           "keyword": s.get("keyword"), "status": "skipped",
                           "duration_ms": 0, "detail": "浏览器不可用，未执行",
                           "screenshot": None} for s in ordered],
                "screenshot": None}
    keywords = UiKeywords(driver, env, variables, screenshot_dir, case_uid,
                          find_timeout=find_timeout, sleep=sleep)
    try:
        for position, raw_step in enumerate(ordered):
            step = {k: render(v, variables) for k, v in raw_step.items()}
            keyword = str(step.get("keyword") or "").strip()
            label = f"第{step.get('step_num')}步 {step.get('step_name') or ''} [{keyword}]"
            step_started = time.time()
            try:
                if keyword not in KEYWORDS:
                    raise StepError(f"未知关键字：{keyword!r}（共 {len(KEYWORDS)} 个，见「数据 - UI 关键字」一览表）")
                detail = getattr(keywords, keyword)(step) or ""
                if not isinstance(detail, str):
                    detail = (f"找到元素：by={step.get('by')}，value={step.get('value')}"
                              if keyword in ("find", "locate") else f"{keyword} 执行完成")
                step_results.append({
                    "step_num": step.get("step_num"), "step_name": step.get("step_name"),
                    "keyword": keyword, "status": "passed",
                    "duration_ms": int((time.time() - step_started) * 1000),
                    "detail": detail, "screenshot": keywords.last_screenshot
                    if keyword == "shot" else None})
                log.append(f"[passed] {label} {detail}".rstrip())
            except Exception as exc:
                status = "failed"
                message = str(exc) or type(exc).__name__
                try:
                    failure_screenshot = keywords._save_screenshot(
                        f"failed_step{step.get('step_num')}")
                except Exception as shot_exc:
                    log.append(f"失败截图未保存：{type(shot_exc).__name__}: {str(shot_exc)[:160]}")
                step_results.append({
                    "step_num": step.get("step_num"), "step_name": step.get("step_name"),
                    "keyword": keyword, "status": "failed",
                    "duration_ms": int((time.time() - step_started) * 1000),
                    "detail": message, "screenshot": failure_screenshot})
                log.append(f"[failed] {label} 数据({mask_data(keyword, step.get('data'))})")
                log.append(f"  失败原因：{message}")
                if failure_screenshot:
                    log.append(f"  失败截图：{failure_screenshot}")
                for rest in ordered[position + 1:]:
                    step_results.append({
                        "step_num": rest.get("step_num"), "step_name": rest.get("step_name"),
                        "keyword": rest.get("keyword"), "status": "skipped",
                        "duration_ms": 0, "detail": "前一步失败，未执行", "screenshot": None})
                break
    finally:
        try:
            driver.quit()
        except Exception:
            pass
    return {"status": status, "duration_ms": int((time.time() - started) * 1000),
            "log": log, "steps": step_results, "screenshot": failure_screenshot}
