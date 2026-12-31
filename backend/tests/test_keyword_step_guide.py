"""关键字逐步填写说明：33 个全覆盖，needs_locator/data 语义与 ui_runner 一致。

Leo 反馈业务组合步骤最后参数「数据 data」填法不明：表单按此数据源动态
显示中文标题+说明+示例，不需要 data/定位的关键字直接隐藏。
"""
from app.excel_io import KEYWORDS
from app.field_guide import FIELD_GUIDE, KEYWORD_STEP_GUIDE, LOCATOR_BY_GUIDE
from app.ui_runner import BY_ALIASES

GUIDE = {g["keyword"]: g for g in KEYWORD_STEP_GUIDE}


def test_guide_covers_exactly_33_keywords():
    assert len(KEYWORD_STEP_GUIDE) == 33
    assert set(GUIDE) == KEYWORDS


def test_no_data_keywords_hide_data_box():
    # click/hover(move_to_element) 等不需要 data：data=None 表单隐藏
    for name in ("click", "clear", "shot", "refresh", "forward", "back",
                 "accept_alert", "dismiss_alert", "double_click", "right_click",
                 "move_to_element", "enter", "switch_to_frame",
                 "switch_to_default_content", "find", "locate",
                 "assert_element_exist"):
        assert GUIDE[name]["data"] is None, name


def test_data_titles_examples_per_keyword():
    assert GUIDE["input"]["data"]["title"] == "要输入的内容"
    assert GUIDE["input"]["data"]["example"] == "admin"
    assert GUIDE["open"]["data"]["title"] == "要打开的地址"
    assert GUIDE["assert_text"]["data"]["title"] == "期望元素包含的文字"
    assert GUIDE["wait"]["data"]["title"] == "等待秒数"
    for g in KEYWORD_STEP_GUIDE:
        if g["data"] is not None:
            assert g["data"]["title"] and g["data"]["help"] and g["data"]["example"], g


def test_locator_needs_match_runner():
    # 不用定位：open/wait/login/assert_url 等（runner 不调用 find）
    for name in ("open", "wait", "shot", "refresh", "forward", "back",
                 "switch_to_window", "accept_alert", "dismiss_alert",
                 "scroll_to", "execute_js", "switch_to_default_content",
                 "assert_url", "assert_title", "assert_alert_text", "login"):
        assert GUIDE[name]["needs_locator"] is False, name
        assert GUIDE[name]["locator_title"] == "", name
    # 要定位：enter 按回车的元素、assert_text 检查文字的元素等
    for name in ("click", "input", "enter", "assert_text", "get_attribute",
                 "drag_and_drop", "upload", "switch_to_frame"):
        assert GUIDE[name]["needs_locator"] is True, name
        assert GUIDE[name]["locator_title"], name
    # 两者都要：drag_and_drop 本步定位被拖元素 + data 填目标
    assert GUIDE["drag_and_drop"]["data"] is not None
    # 两者都不用
    for name in ("shot", "refresh", "accept_alert", "switch_to_default_content"):
        assert GUIDE[name]["needs_locator"] is False and GUIDE[name]["data"] is None


def test_locator_by_guide_covers_all_by_options():
    assert set(LOCATOR_BY_GUIDE) == set(BY_ALIASES.values())
    assert LOCATOR_BY_GUIDE["xpath"]["example"] == "//button[text()='新增']"
    for by, entry in LOCATOR_BY_GUIDE.items():
        assert entry["help"] and entry["example"], by


def test_field_guide_serves_keyword_steps(client):
    data = client.get("/api/tools/field-guide").json()
    assert len(data["keyword_steps"]) == 33
    assert data["locator_by"]["xpath"]["example"] == "//button[text()='新增']"
    assert FIELD_GUIDE["keyword_steps"] is KEYWORD_STEP_GUIDE
