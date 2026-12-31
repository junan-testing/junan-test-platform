"""填写说明 single source of truth, served at GET /api/tools/field-guide.

The frontend renders this in the 填写说明 page and as per-field help in the
case editors, so wording/examples never drift between the two places.
Examples are taken from the real legacy cases (kdt-excel-pytest /
kdt-ui-auto-framework Excel), with credentials already placeholdered there.
"""

API_FIELDS_GUIDE = [
    {"field": "id", "group": "基本信息", "title": "编号 id",
     "description": "用例唯一编号，导入时重复会报错定位到行。建议用有含义的编号，如 login_001。",
     "example": "login_001"},
    {"field": "feature", "group": "基本信息", "title": "模块 feature",
     "description": "用例所属模块，与场景 story 是两个独立字段，不要合并填写。",
     "example": "登录"},
    {"field": "story", "group": "基本信息", "title": "场景 story",
     "description": "模块下的具体场景，与模块 feature 是两个独立字段。",
     "example": "正常登录"},
    {"field": "order", "group": "基本信息", "title": "执行顺序 order",
     "description": "同一批执行时按 order 从小到大排序（再按行序）。有变量依赖的用例（先登录提取 token，后面用 {{token}}）必须把被依赖的排前面。并行执行时顺序不保证，见并行说明。",
     "example": "1"},
    {"field": "title", "group": "基本信息", "title": "标题 title",
     "description": "一句话说明这条用例验证什么，执行记录与报告里按标题展示。",
     "example": "正常登录获取token"},
    {"field": "method", "group": "请求", "title": "请求方式 method",
     "description": "HTTP 方法：get / post / put / delete / patch，不区分大小写。",
     "example": "post"},
    {"field": "path", "group": "请求", "title": "路径 path",
     "description": "接口路径，与环境 base_url（或 mock_url）拼接成完整 URL。支持 {{变量名}} 引用提取变量。",
     "example": "/auth/login"},
    {"field": "headers", "group": "请求", "title": "请求头 headers",
     "description": "字典格式的请求头。登录后接口常用 x-auth-token 携带提取的 token：值里写 {{token}}。",
     "example": '{"accept":"application/json,text/plain, */*","x-auth-token":"{{token}}"}'},
    {"field": "params", "group": "请求", "title": "URL 参数 params",
     "description": "字典格式的 query 参数，会拼到 URL 后面。数字不用加引号，布尔按接口要求写 true/false 字符串或布尔值。支持 {{变量名}}。",
     "example": '{"pageIndex":1,"pageSize":20,"available":"true"}'},
    {"field": "data", "group": "请求", "title": "表单参数 data",
     "description": "字典格式，以表单（application/x-www-form-urlencoded）发送。值支持 {{变量名}}。函数调用写法（如 get_res_sn_text()）见下方「函数调用与 OCR」说明，平台当前未实现。",
     "example": '{"code":"test_ck_04","name":"测试仓库4"}'},
    {"field": "json", "group": "请求", "title": "JSON 参数 json",
     "description": "字典格式，以 JSON body 发送（Content-Type: application/json）。与 data 二选一，按接口要求填。支持 {{变量名}}。",
     "example": '{"username":"your-username","password":"your-password"}'},
    {"field": "files", "group": "请求", "title": "文件参数 files",
     "description": "文件上传：{\"字段名\": \"服务器本地文件路径\"}，以 multipart 发送；也可写 [\"文件名\", \"路径\"] 指定上传文件名。路径不存在时执行直接报错且不发请求。相对路径以服务端工作目录为准。",
     "example": '{"file": "/data/upload/demo.xlsx"}'},
    {"field": "check", "group": "断言", "title": "校验 check（两种填法）",
     "description": "填法一【单字段】：直接填响应 JSON 里的字段名（如 code），平台递归查找该字段，与 expected 比较相等。填法二【多重断言】：填字典，可组合 status_code（HTTP 状态码）、code（响应 code 字段）、time（响应耗时上限，毫秒）、str（元组，响应文本须包含每个字符串）、type（元组，每项 {check_name 字段名, check_type 类型 int/str/float/bool/list/dict, index 第几个同名字段，填 \"all\" 表示全部}）。多重断言时 expected 留空。",
     "example": '{"status_code":200,"code":200,"str":("data:image/jpeg;base64","success"),"type":({"check_name":"code","check_type":int,"index":0},)}'},
    {"field": "expected", "group": "断言", "title": "预期 expected",
     "description": "只在 check 单字段填法时使用：填该字段的预期值。check 填多重断言字典时这里留空；check 留空只填 expected 时，断言响应文本包含 expected。",
     "example": "200"},
    {"field": "sql_check", "group": "断言", "title": "数据库校验 sql_check",
     "description": "执行后连所选数据源校验（环境页一环境多库：主库/订单库/日志库等；向导里下拉选，不选走默认库。Excel 原始写法在 SQL 前加前缀 /*ds:订单库;shard:{{user_id}}*/，分片库按分片键值路由到物理库表，SQL 里写逻辑表名即可）。单条：直接写一条 SQL。 多条：写元组 (\"SQL1\",\"SQL2\")，与 sql_expected 元组一一对应。判定：预期值包含在查询首行结果中即通过；insert/update/delete 写语句按影响行数判定，可用来做数据清理。sql_check 与 sql_expected 必须同时填，只填一个会如实报错。支持 {{变量名}}。",
     "example": "select name from base_data_store_center where code='test_ck_05';"},
    {"field": "sql_expected", "group": "断言", "title": "数据库预期 sql_expected",
     "description": "与 sql_check 配对。单条填预期值；多条填元组 (\"预期1\",\"预期2\") 与 sql_check 的 SQL 顺序一一对应。",
     "example": '("测试仓库4","系统管理员")'},
    {"field": "jsonExData", "group": "提取", "title": "JSON 提取 jsonExData",
     "description": "{\"变量名\": \"响应字段名\"}：从响应 JSON 递归查找该字段，存入变量，后续用例用 {{变量名}} 引用。最常见是登录后提取 token。",
     "example": '{"token":"token"}'},
    {"field": "sqlExData", "group": "提取", "title": "SQL 提取 sqlExData",
     "description": "{\"变量名\": \"SQL\"}：连环境 MySQL 执行 SQL，把首行整行结果（字典）存入变量，后续用 {{变量名.字段}} 或整体引用。未配置数据库会如实报错。",
     "example": '{"store": "select id, name from base_data_store_center where code=\'test_ck_04\';"}'},
    {"field": "reExData", "group": "提取", "title": "正则提取 reExData",
     "description": "{\"变量名\": \"正则表达式\"}：对响应文本做正则匹配，取第一个捕获组（无捕获组取整段匹配）存入变量。正则里常用 r\"...\" 原始字符串写法。",
     "example": '{"ck_id":r"\'id\': \'(.*?)\'"}'},
    {"field": "variables", "group": "提取", "title": "变量引用 {{变量名}}",
     "description": "前面用例提取的变量（jsonExData/sqlExData/reExData），在后面用例的 path/headers/params/data/json/check/SQL 等任意文本里用 {{变量名}} 引用，执行时替换。变量按执行顺序传递：提取的用例必须排在引用它的用例之前（看 order）。并行执行时变量不跨用例传递，依赖变量的用例请串行。",
     "example": '{"x-auth-token":"{{token}}"}'},
    {"field": "function_call", "group": "请求", "title": "函数调用与 OCR 验证码 get_res_sn_text()",
     "description": "旧框架登录用例在 data 里写 get_res_sn_text()[\"sn\"] 和 get_res_sn_text()[\"text\"]：该函数先请求验证码接口拿到 sn，再 OCR 识别验证码图片文字，返回 {\"sn\": ..., \"text\": ...}。注意调用次数配对：sn 与 text 必须来自同一次验证码请求，旧框架靠函数内部缓存保证两次调用拿到同一组，改写时不要拆成两次独立获取。平台当前状态：函数调用类前置处理未实现，含函数调用的单元格执行时会明确报错、不会假装通过；验证码 OCR 接入在后续规划中。当前替代：把验证码相关用例 is_true 设为停用，或在测试环境使用固定验证码后直接填值。",
     "example": '{"password":"your-password","username":"your-username","sn":get_res_sn_text()["sn"],"captcha":get_res_sn_text()["text"]}',
     "status": "未实现"},
    {"field": "reruns", "group": "执行", "title": "重试 reruns",
     "description": "失败后最多再重试 N 次（0 不重试，上限 20）。每次尝试都写日志；重试前变量恢复到本条执行前状态。单条试运行只执行一次，忽略 reruns。",
     "example": "3"},
    {"field": "is_mock", "group": "执行", "title": "Mock is_mock",
     "description": "true 时请求走环境的 mock_url 而不是 base_url。mock_url 填 builtin 指向平台内建 Mock 服务（Mock 页维护规则，/mock/{path} 按规则返回）；也可填外部 Mock 服务地址。",
     "example": "False"},
    {"field": "is_true", "group": "执行", "title": "启用 is_true",
     "description": "是否执行：true 执行，false 跳过（执行记录记为 skipped）。Excel 里填布尔值 TRUE/FALSE。单条试运行忽略 is_true，点了就执行。",
     "example": "True"},
]

UI_FIELDS_GUIDE = [
    {"field": "id", "group": "基本信息", "title": "编号 id",
     "description": "用例唯一编号，只写在用例首行；后续步骤行 id 留空，表示属于同一条用例。",
     "example": "warehouse_area_001"},
    {"field": "feature", "group": "基本信息", "title": "模块 feature",
     "description": "用例所属模块，与场景 story 是两个独立字段，只写在首行。",
     "example": "仓库"},
    {"field": "story", "group": "基本信息", "title": "场景 story",
     "description": "模块下的具体场景，与模块 feature 是两个独立字段，只写在首行。",
     "example": "新增成功"},
    {"field": "title", "group": "基本信息", "title": "标题 title",
     "description": "用例标题，只写在首行，执行记录与报告按标题展示。",
     "example": "创建仓库_创建仓库成功"},
    {"field": "step_num", "group": "步骤", "title": "步骤序号 step_num",
     "description": "步骤顺序号，执行日志按此标识每一步。调试用等待步骤旧框架写 debug 也可以。",
     "example": "1"},
    {"field": "step_name", "group": "步骤", "title": "步骤名称 step_name",
     "description": "这一步做什么，写给人看的说明，会出现在步骤级执行结果里。",
     "example": "点击仓库/库区菜单"},
    {"field": "keyword", "group": "步骤", "title": "关键动作 keyword",
     "description": "33 个关键字之一：操作（open/click/input/clear/wait/shot/refresh/forward/back/switch_to_window/select_by_text/select_by_value/accept_alert/dismiss_alert/scroll_to/execute_js/double_click/right_click/move_to_element/drag_and_drop/enter/upload/switch_to_frame/switch_to_default_content/find/locate）、断言（assert_url/assert_title/assert_text/assert_alert_text/assert_element_exist）、业务（login/get_attribute）。完整清单见工具页。未知关键字导入时报错。",
     "example": "click"},
    {"field": "by", "group": "步骤", "title": "定位方式 by",
     "description": "元素定位方式：xpath / css selector / id / name / class name / tag name / link text / partial link text。不需要定位的关键字（open/wait/shot/login 等）留空。旧用例以 xpath 为主，如按文本定位 //span[.='新增仓库']、按 placeholder 定位 //input[@placeholder='请输入编号']。",
     "example": "xpath"},
    {"field": "value", "group": "步骤", "title": "元素信息 value",
     "description": "与 by 配对的定位表达式。支持 {{变量名}} 引用 get_attribute 提取的变量。元素定位等待上限 10 秒，超时该步失败并截图。",
     "example": "//span[.='仓库/库区']"},
    {"field": "data", "group": "步骤", "title": "数据 data",
     "description": "关键字的数据：open 填 URL（相对路径会拼环境 base_url）；input 填要输入的文本；wait 填秒数；assert_* 填预期包含的文本/URL/标题；select_by_text/value 填选项文本/value；switch_to_window 填窗口索引（从 0 开始）；scroll_to 填 {'x':0,'y':1000}；drag_and_drop 填 {'by':'xpath','value':'目标定位'}；upload 填服务器本地文件路径；execute_js 填 JS 代码；login/get_attribute 填字典（见下）。支持 {{变量名}}。",
     "example": "TEST-WH7"},
    {"field": "index", "group": "步骤", "title": "组元素索引 index",
     "description": "定位到一组元素时取第几个（从 0 开始），如页面上有多个「确 定」按钮取第 2 个填 1。只定位单个元素时留空。",
     "example": "1"},
    {"field": "is_true", "group": "基本信息", "title": "启用 is_true",
     "description": "是否执行，只写在首行：true 执行，false 跳过。Excel 里填布尔值 TRUE/FALSE。",
     "example": "True"},
    {"field": "login", "group": "业务关键字", "title": "login 登录业务关键字",
     "description": "data 填字典 {'username':'账号','password':'密码','code':'验证码'}。执行时打开环境 base_url（也可在 data 里加 'url' 指定登录页），按 placeholder 定位账号/密码/验证码输入框填写，再点「登 录」。密码在日志与报告中脱敏。code 可留空字符串（测试环境固定验证码场景按实际填）。",
     "example": "{'username': 'your-username', 'password': 'your-password', 'code': '2'}"},
    {"field": "get_attribute", "group": "业务关键字", "title": "get_attribute 提取属性",
     "description": "data 填单组键值对 {'保存到的变量名':'属性名'}：读取 by/value 定位元素的该属性存入变量，后续步骤用 {{变量名}} 引用（常用于动态 id 拼接定位）。",
     "example": "{'row_id': 'data-id'}"},
]

# 33 个关键字逐步填写说明（语义以 ui_runner.UiKeywords 为准）：
# needs_locator=False 时编辑表单不露 by/value；data=None 时不露数据框
# （不用填）；data 有值时给中文标题+说明+真实示例，表单动态显示。
# locator_title 是 value 框的标题（要定位的是什么元素）。
def _kw(keyword, needs_locator, locator_title="", data=None):
    return {"keyword": keyword, "needs_locator": needs_locator,
            "locator_title": locator_title, "data": data}


def _data(title, help_text, example):
    return {"title": title, "help": help_text, "example": example}


KEYWORD_STEP_GUIDE = [
    _kw("open", False, data=_data(
        "要打开的地址", "填完整网址，或相对路径（自动拼环境 base_url）。不用填定位。",
        "/login")),
    _kw("click", True, "要点击的元素定位"),
    _kw("input", True, "要输入的元素定位", _data(
        "要输入的内容", "填要打进输入框的文字，支持 {{变量名}} 引用提取变量。",
        "admin")),
    _kw("clear", True, "要清空的元素定位"),
    _kw("wait", False, data=_data(
        "等待秒数", "只填数字（可带小数），如 2 表示等 2 秒。不用填定位。", "2")),
    _kw("shot", False),
    _kw("refresh", False),
    _kw("forward", False),
    _kw("back", False),
    _kw("switch_to_window", False, data=_data(
        "要切换到的窗口序号", "只填数字，从 0 开始：0 是第一个窗口，1 是第二个。不用填定位。",
        "1")),
    _kw("select_by_text", True, "下拉框元素定位", _data(
        "要选择的选项文字", "填下拉选项在页面上显示的文字，必须和选项文字完全一致。",
        "已启用")),
    _kw("select_by_value", True, "下拉框元素定位", _data(
        "要选择的选项 value", "填选项的 value 属性值（不是页面显示的文字）。", "1")),
    _kw("accept_alert", False),
    _kw("dismiss_alert", False),
    _kw("scroll_to", False, data=_data(
        "滚动到的位置", "填字典 {'x': 左右像素, 'y': 上下像素}，如滚到页面下方填 y=1000。不用填定位。",
        "{'x': 0, 'y': 1000}")),
    _kw("execute_js", False, data=_data(
        "要执行的 JavaScript 代码", "直接填 JS 代码，执行时在当前页面运行。不用填定位。",
        "document.querySelector('.el-button').click()")),
    _kw("double_click", True, "要双击的元素定位"),
    _kw("right_click", True, "要右键点击的元素定位"),
    _kw("move_to_element", True, "鼠标要移到的元素定位"),
    _kw("drag_and_drop", True, "被拖拽的元素定位", _data(
        "拖放目标元素", "本步定位（by/value）是被拖的元素；这里填目标元素字典 {'by': '定位方式', 'value': '目标定位'}。",
        "{'by': 'xpath', 'value': \"//div[text()='目标区域']\"}")),
    _kw("enter", True, "要按回车的元素定位"),
    _kw("upload", True, "文件上传框元素定位", _data(
        "要上传的文件路径", "填服务器本地文件路径，文件必须在运行平台的机器上存在。",
        "/data/upload/demo.xlsx")),
    _kw("switch_to_frame", True, "要切入的 iframe 元素定位"),
    _kw("switch_to_default_content", False),
    _kw("find", True, "要查找的元素定位"),
    _kw("locate", True, "要定位的元素定位"),
    _kw("assert_url", False, data=_data(
        "期望 URL 包含的文字", "当前网址包含这段文字即通过，不用写完整网址。不用填定位。",
        "/warehouse/list")),
    _kw("assert_title", False, data=_data(
        "期望标题包含的文字", "页面标题包含这段文字即通过。不用填定位。", "仓库管理")),
    _kw("assert_text", True, "要检查文字的元素定位", _data(
        "期望元素包含的文字", "定位到的元素文字包含这段即通过，如成功提示。", "新增成功")),
    _kw("assert_alert_text", False, data=_data(
        "期望弹窗包含的文字", "浏览器弹窗文字包含这段即通过。不用填定位。", "新增成功")),
    _kw("assert_element_exist", True, "期望存在的元素定位"),
    _kw("login", False, data=_data(
        "登录账号信息",
        "填字典 {'username': '账号', 'password': '密码', 'code': '验证码'}；登录页不是环境 base_url 时再加 'url'。不用填定位。",
        "{'username': 'your-username', 'password': 'your-password', 'code': '2'}")),
    _kw("get_attribute", True, "要提取属性的元素定位", _data(
        "要提取的属性", "填单组键值对 {'保存到的变量名': '属性名'}，后续步骤用 {{变量名}} 引用。",
        "{'row_id': 'data-id'}")),
]

# 定位方式 by -> value 怎么填（说明+示例），表单随所选 by 动态显示
LOCATOR_BY_GUIDE = {
    "xpath": {"help": "按 XPath 找元素，旧用例以它为主：按文字、按 placeholder 定位最常用。",
              "example": "//button[text()='新增']"},
    "css selector": {"help": "按 CSS 选择器找元素：.类名、#id、标签[属性='值']。",
                     "example": ".el-button--primary"},
    "id": {"help": "按元素 id 属性找，只填 id 值本身，不要带 #。",
           "example": "loginBtn"},
    "name": {"help": "按元素 name 属性找，只填 name 值本身。",
             "example": "username"},
    "class name": {"help": "按单个 class 类名找，只填一个类名，不要带 .。",
                   "example": "el-button"},
    "tag name": {"help": "按 HTML 标签名找，如 button/input；多个时配合组元素索引 index。",
                 "example": "button"},
    "link text": {"help": "按链接完整文字找，只对 <a> 链接有效，文字要完全一致。",
                  "example": "新增仓库"},
    "partial link text": {"help": "按链接文字的一部分找，只对 <a> 链接有效。",
                          "example": "新增"},
}

EXAMPLES = [
    {"title": "成功获取验证码（多重断言）", "kind": "api",
     "description": "check 填多重断言字典：同时断言 HTTP 状态码、响应 code、响应包含图片 base64 前缀与 success、code 字段类型为 int。jsonExData 把 sn 与 image 提取出来备用。",
     "fields": {"method": "get", "path": "/auth/captcha",
                "check": '{"status_code":200,"code":200,"str":("data:image/jpeg;base64","success"),"type":({"check_name":"code","check_type":int,"index":0},)}',
                "jsonExData": '{"sn":"sn","image":"image"}'}},
    {"title": "正常登录（单字段断言 + token 提取）", "kind": "api",
     "description": "check 单字段填法：check=code、expected=200。jsonExData 提取 token，后续用例 headers 里用 {{token}}。data 中的 get_res_sn_text() 是旧框架 OCR 验证码函数，平台当前未实现（见函数调用说明），该用例在平台执行会明确报错。",
     "fields": {"method": "post", "path": "/auth/login",
                "headers": '{"accept":"application/json, text/plain, */*"}',
                "data": '{"password":"your-password","username":"your-username","sn":get_res_sn_text()["sn"],"captcha":get_res_sn_text()["text"]}',
                "check": "code", "expected": "200",
                "jsonExData": '{"token":"token"}'}},
    {"title": "新增仓库（SQL 断言，元组多条）", "kind": "api",
     "description": "接口返回成功不够，还要落库校验：sql_check 元组两条 SQL 分别查仓库表与操作日志，sql_expected 元组一一对应。单条时直接写 SQL 字符串与预期值，如 sql_check=select name ... where code='test_ck_05';、sql_expected=测试仓库5。",
     "fields": {"method": "post", "path": "/basedata/storecenter",
                "headers": '{"accept":"application/json,text/plain, */*","x-auth-token":"{{token}}"}',
                "data": '{"code":"test_ck_04","name":"测试仓库4"}',
                "check": '{"status_code":200,"code":200,"time":100,"str":("success",),"type":({"check_name":"traceId","check_type":str,"index":0},)}',
                "sql_check": "(\"select name from base_data_store_center where code='test_ck_04';\",\"\"\"select create_by from op_logs where extra='{\"code\":\"test_ck_04\",\"name\":\"测试仓库4\"}';\"\"\")",
                "sql_expected": '("测试仓库4","系统管理员")'}},
    {"title": "查询仓库列表（正则提取）", "kind": "api",
     "description": "reExData 用正则从响应文本提取第一个仓库 id 存为 ck_id，下一条「查看仓库信息」params 里用 {\"id\":{{ck_id}}} 引用。",
     "fields": {"method": "get", "path": "/basedata/storecenter/query",
                "params": '{"pageIndex":1,"pageSize":20,"available":"true"}',
                "check": "code", "expected": "200",
                "reExData": '{"ck_id":r"\'id\': \'(.*?)\'"}'}},
    {"title": "UI：登录后新增仓库（步骤示例）", "kind": "ui",
     "description": "首行写 id/feature/story/title/is_true，步骤行只写步骤字段。login 一步完成登录；click/input 靠 xpath 定位；index=1 表示取第 2 个「确 定」按钮；assert_text 断言弹出框包含「新增成功」；shot 截图保存到执行详情。",
     "steps": [
         {"step_num": 1, "step_name": "使用admin登录wms系统", "keyword": "login", "by": "", "value": "",
          "data": "{'username': 'your-username', 'password': 'your-password', 'code': '2'}", "index": ""},
         {"step_num": 2, "step_name": "点击仓库/库区菜单", "keyword": "click", "by": "xpath",
          "value": "//span[.='仓库/库区']", "data": "", "index": ""},
         {"step_num": 3, "step_name": "点击新增仓库按钮", "keyword": "click", "by": "xpath",
          "value": "//span[.='新增仓库']", "data": "", "index": ""},
         {"step_num": 4, "step_name": "输入仓库编号", "keyword": "input", "by": "xpath",
          "value": "//input[@placeholder='请输入编号']", "data": "TEST-WH7", "index": ""},
         {"step_num": 7, "step_name": "点击确定按钮", "keyword": "click", "by": "xpath",
          "value": "//span[.='确 定']", "data": "", "index": 1},
         {"step_num": 8, "step_name": "断言弹出框文本为新增成功", "keyword": "assert_text", "by": "xpath",
          "value": "//div[@role='alert']", "data": "新增成功", "index": ""},
         {"step_num": 9, "step_name": "截图", "keyword": "shot", "by": "", "value": "", "data": "", "index": ""},
     ]},
]

FIELD_GUIDE = {
    "api_fields": API_FIELDS_GUIDE,
    "ui_fields": UI_FIELDS_GUIDE,
    "keyword_steps": KEYWORD_STEP_GUIDE,
    "locator_by": LOCATOR_BY_GUIDE,
    "examples": EXAMPLES,
    "notes": [
        "字典类字段（headers/params/data/json/提取）填 Python/JSON 风格字典，字符串用双引号或单引号均可；元组用圆括号，如 str 断言与 SQL 多条。",
        "变量引用统一写 {{变量名}}，提取在前、引用在后；并行执行不传递变量，有依赖请串行。",
        "函数调用（如 get_res_sn_text() OCR 验证码）平台当前未实现，执行明确报错，不会假装通过。",
    ],
}
