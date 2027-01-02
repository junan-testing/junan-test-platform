"""UI 关键字本体补全 + 一览表同源（Leo 2027-01-02）。

不变量：注册表 34 个 = UiKeywords 方法（不多不少）= Excel 校验清单
= 填写说明 = 一览 API；每个都有分类/用途/参数示例。
"""
import inspect
from types import SimpleNamespace

import pytest

from app.excel_io import KEYWORD_INFO, KEYWORDS
from app.field_guide import KEYWORD_STEP_GUIDE
from app.ui_keywords import UI_KEYWORDS, builtin_keyword_overview
from app.ui_runner import StepError, UiKeywords, run_ui_case

ENV = SimpleNamespace(name="test", base_url="http://example.test/wms")


def test_registry_matches_implementation_exactly():
    names = [k["name"] for k in UI_KEYWORDS]
    assert len(names) == 34 and len(set(names)) == 34
    methods = {n for n, _ in inspect.getmembers(UiKeywords, inspect.isfunction)
               if not n.startswith("_")}
    assert methods == set(names), methods ^ set(names)
    assert KEYWORDS == set(names)
    assert KEYWORD_INFO == {k["name"]: (k["category"], k["description"])
                            for k in UI_KEYWORDS}
    assert [g["keyword"] for g in KEYWORD_STEP_GUIDE] == names
    for k in UI_KEYWORDS:
        assert k["category"] in ("操作", "断言", "业务")
        assert k["description"] and k["param_example"]
        assert k["implementation"] if "implementation" in k else True
    overview = builtin_keyword_overview()
    assert len(overview) == 34
    assert all(k["builtin"] and k["implementation"] == "平台内置实现"
               for k in overview)


def test_overview_api_same_source(client):
    data = client.get("/api/keywords").json()
    assert data["builtin_total"] == 34
    assert [k["name"] for k in data["builtin_keywords"]] == \
        [k["name"] for k in UI_KEYWORDS]
    login = next(k for k in data["builtin_keywords"] if k["name"] == "login")
    assert login["category"] == "业务" and "username" in login["param_example"]
    row = next(k for k in data["keywords"] if k["name"] == "click")
    assert row["builtin"] is True and row["param_example"]


class _El:
    def __init__(self, text="", attrs=None):
        self.text, self.attrs = text, attrs or {}

    def get_attribute(self, name):
        return self.attrs.get(name)


class _Driver:
    current_url = "http://example.test/wms/home"
    title = "WMS 首页"

    def __init__(self, el=None):
        self.el = el or _El(text="新增成功", attrs={"data-id": "7"})

    def find_element(self, by, value):
        return self.el

    def find_elements(self, by, value):
        return [self.el]


def _kw(driver=None, variables=None, tmp=None):
    return UiKeywords(driver or _Driver(), ENV, variables if variables is not None else {},
                      screenshot_dir=tmp, case_uid="c1", find_timeout=0.1,
                      sleep=lambda s: None)


def _step(keyword, data=None, by="xpath", value="//div"):
    return {"step_num": 1, "step_name": "步", "keyword": keyword,
            "by": by, "value": value, "data": data, "index": None}


def test_empty_expected_assert_never_fake_passes():
    kw = _kw()
    for name in ("assert_url", "assert_title", "assert_text", "assert_alert_text"):
        with pytest.raises(StepError, match="不能为空"):
            getattr(kw, name)(_step(name, data=""))


def test_shot_without_dir_fails_honestly():
    with pytest.raises(StepError, match="截图没有保存"):
        _kw().shot(_step("shot", by=None, value=None))


def test_get_attribute_missing_attr_fails():
    kw = _kw()
    with pytest.raises(StepError, match="没有属性"):
        kw.get_attribute(_step("get_attribute", data="{'row_id': 'nope'}"))
    with pytest.raises(StepError, match="没有属性"):
        kw.extract_text(_step("extract_text", data="{'row_id': 'nope'}"))
    assert kw.variables == {}


def test_alert_waits_then_clear_error():
    class NoAlert(Exception):
        pass
    NoAlert.__name__ = "NoAlertPresentException"

    class Switch:
        @property
        def alert(self):
            raise NoAlert("no alert")
    driver = _Driver()
    driver.switch_to = Switch()
    with pytest.raises(StepError, match="没有浏览器弹窗"):
        _kw(driver).accept_alert(_step("accept_alert", by=None, value=None))


def test_find_locate_detail_is_text_for_report(tmp_path):
    driver = _Driver()
    driver.quit = lambda: None
    driver.get_screenshot_as_png = lambda: b"\x89PNG"
    steps = [dict(_step("find"), row_order=1), dict(_step("locate"), row_order=2)]
    result = run_ui_case({"id": "ui_1", "title": "找元素", "is_true": True},
                         steps, ENV, {}, screenshot_dir=tmp_path,
                         driver_factory=lambda: driver)
    assert result["status"] == "passed"
    assert all(isinstance(s["detail"], str) and "找到元素" in s["detail"]
               for s in result["steps"])
