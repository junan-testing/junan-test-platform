# junan-test-platform

自动化测试平台。把接口 KDT 框架（kdt-excel-pytest）和 Web UI KDT 框架（kdt-ui-auto-framework）的 Excel 用例搬到 Web 平台上维护和执行，Excel 导入导出无损往返，导出文件可直接放回旧框架运行。

当前版本：多用户登录与权限（管理员/编辑者/只读 + 项目成员）、多项目、用例维护、Excel 导入导出、环境管理、接口与 UI 用例执行、报告与通知、执行套件与 cron 定时、全局变量、内置 Mock、批量操作、导入冲突处理、平台备份/恢复、Redis 工具、执行趋势、操作日志、CI 触发。二期：UI 执行（Selenium headless Chrome 33 关键字、步骤级结果、失败截图）、HTML 报告、通知（钉钉/企业微信/邮件）、接口并行、填写说明。一期：数据库断言/提取、失败重试、文件上传、单条试运行、慢接口排行。Allure 原生报告未实现（待接）。

## 技术栈

- 后端：Django 5（ORM + migrations + auth + Admin，纯 JsonResponse 无 DRF），默认 SQLite 落 `backend/data/platform.db`，`DATABASE_URL` 可切 PostgreSQL；生产 gunicorn 单 worker（调度/执行线程在进程内）
- 前端：Vue 3 + TypeScript + Vite，自研样式（Apple 风浅色/深色），无组件库皮肤
- 部署：Docker Compose（frontend / backend / PostgreSQL）

后端 2026-12-29 由 FastAPI 迁移到 Django 5（真实公司业务多用户场景：Django auth/Admin/ORM migrations 成熟）。选型：纯 Django JsonResponse 不引 DRF——响应结构沿用原自定义 dict，DRF serializer 反而多一层维护，少一个依赖更稳；认证用 Token（Authorization: Bearer，只存哈希）而非 Session——前后端分离免 CSRF/跨域 Cookie，代价是前端保管 token（登出撤销、改密全失效缓解）；Django Admin 仍走 Session。API 路径与响应结构与 FastAPI 版兼容，执行器/Excel/通知/报告逻辑原样复用，只换 Web/ORM 层。

## 多用户与权限

- 首次访问前端创建管理员账号（系统无用户时）；之后新用户由管理员在「用户管理」创建。登录 Token 存浏览器 localStorage，接口带 `Authorization: Bearer`；未登录 401。
- 全局角色三档：管理员（全部 + 用户管理 + 平台配置：通知/Redis/CI token）、编辑者（用例/环境/套件/执行）、只读（查看 + 导出）。
- 项目成员：非全局管理员只能访问自己加入的项目，权限以项目内角色为准（全局只读封顶只读）；项目管理员可维护成员。创建项目者自动成为该项目管理员。
- Django Admin 在 `/admin/`（Session 登录，需超级用户），主要模型均已注册。
- 旧 FastAPI 版数据库接入：表名/列名沿用，`cd backend && .venv/bin/python manage.py migrate` 即可（迁移幂等：缺表才建、缺列才加，自动补三期与多用户表），旧数据归默认项目、无损保留；再到前端创建管理员并把成员加入项目。

## 三期平台化

- 执行套件：按模块 feature / 场景 story / 勾选用例组合（接口/UI/混合），一键执行；cron 定时（5 段，自研调度线程，启停与下次执行时间展示，服务器本地时区）。
- 全局变量：执行时注入变量池 `{{变量名}}`，secret 脱敏；变量页可看最近一次执行提取变量。
- 内置 Mock：规则 CRUD（路径支持 `{参数}` 与 `*`），`/mock/{path}` 按规则返回；环境 mock_url 填 `builtin` 时 is_mock 用例指向本服务（按项目隔离）。
- 批量复制/删除/启停；导入冲突可选覆盖/跳过/报错（默认报错整批不导入）。
- 多项目隔离用例/环境/套件/变量/Mock/执行记录；平台 JSON 备份/恢复（密钥脱敏，恢复需重填）。
- Redis 工具（连接配置/测试/key 查看）、工作台执行趋势（纯 SVG）、操作日志（含操作人）、CI 触发 `POST /api/ci/run`（X-CI-Token，工具页生成、只存哈希）。

## Excel 无损往返

接口用例 22 列、UI 用例 12 列（多 Sheet、步骤行 id 留空），与旧框架字段一一对应。每条用例双层存储：原始单元格值与类型一层，平台结构化字段一层。导出优先原始层，平台内编辑过的字段以编辑值为准。说明性 Sheet（如「断言模版」）原样保留导出。

导入时逐行校验：id 重复、未知关键字、is_true 非布尔等错误定位到 Sheet/行/列返回，合法行正常导入。

## 接口执行

- 数据库断言 `sql_check`/`sql_expected`：单条 SQL，或元组多条一一对应；预期值包含在查询首行结果中即通过（与旧框架语义一致）。写语句（insert/update/delete）按影响行数断言，可做数据清理。`sqlExData` 为 `{"变量名": "SQL"}`，整行结果提取进变量。连接用所选环境的 MySQL 配置；未配置或连接失败时用例如实标记失败并写明原因，不会假装通过。
- 失败重试 `reruns`：失败后最多再重试 N 次，日志逐次记录。
- 文件上传 `files`：`{"字段名": "服务器本地文件路径"}`（或 `["文件名", "路径"]`），以 multipart 发送；路径不存在执行报错且不发请求。相对路径以服务端工作目录为准。
- 单条试运行：接口编辑页「试运行」直接执行当前表单内容，返回响应、断言结果与提取变量，不保存、不建执行记录，只执行一次。
- 慢接口：每条结果记录请求耗时，执行详情与工作台展示耗时 Top 排行。

## UI 执行

- UI 用例页勾选 + 选环境执行（也可全部执行/单条执行），执行记录以类型列区分接口/UI。每条用例独立启动 headless Chrome，33 个关键字（基础/断言/业务，含 login 登录、get_attribute 提取）按旧 kdt-ui-auto-framework 语义实现：断言为包含判定，元素定位等待 10 秒，变量用 `{{变量名}}` 在步骤间引用；字典类 data 用字面量解析，不用 eval。login 打开环境 base_url（或 data 里加 `url`），按账号/密码/验证码 placeholder 定位填写，密码日志脱敏。
- 步骤级结果（每步状态/耗时/失败原因）在执行详情展示；失败步自动截图，`shot` 关键字也截图，截图存 `backend/data/screenshots/run_<id>/` 并在详情与 HTML 报告中展示。
- 运行条件：后端需 `pip install selenium`（已在 requirements）且机器上有 Chrome/Chromium；可用环境变量 `CHROME_BINARY` 指定浏览器路径。无浏览器或启动失败时用例如实标记失败并写明原因，不会假装通过。Docker 镜像默认未装 Chromium，容器内跑 UI 执行需自行在镜像中安装 chromium 并设置 `CHROME_BINARY`。

## 报告与通知

- 执行详情即完整报告：通过率、通过/失败/跳过、总耗时、每条用例失败原因、UI 步骤明细与截图；「导出 HTML 报告」下载自包含 HTML 文件（截图内嵌）。Allure 原生格式成本较高，当前未接，标注待接。
- 通知管理在工具页：钉钉（webhook + 可选加签 secret）、企业微信 webhook、邮件 SMTP（主机/端口/账号/密码/SSL 或 STARTTLS/收件人），消息格式沿用旧 send_message.py（概述：时间、成功/失败/跳过、报告链接）。配置页可「发送测试消息」（全部已启用或单渠道）。执行完成后自动按配置发送汇总，发送成功/失败如实记录在执行详情通知记录中，不改变执行结果。webhook token、secret、SMTP 密码只存平台数据库，接口返回脱敏（`******` 表示不修改）；数据库文件含密钥，请按密钥文件保护。

## 并行执行

- 接口用例页可配置并发数（1~16，默认 1 串行），勾选或全部执行均可并行（线程池）。并行时变量不跨用例传递、完成顺序不保证；本次用例含变量提取（jsonExData/sqlExData/reExData）或 `{{变量}}` 引用时，执行前给出顺序依赖提示（页面消息 + 执行记录警告）。UI 用例固定串行。
- 填写说明：导航「填写说明」页按字段逐项说明 + 可复制的真实用例示例（验证码多重断言、登录单字段+token 提取、新增仓库 SQL 断言、仓库列表正则提取、UI 步骤与 login）；接口/UI 编辑表单特殊字段旁有 ? 帮助入口。内容单一数据源 `GET /api/tools/field-guide`。

## 数据持久化

平台自身数据（项目、用例、环境、执行记录）存数据库，三种方式任选其一：

1. 本地 SQLite（默认）：文件在 `backend/data/platform.db`，与启动工作目录无关，启动时自动建目录；该目录已 gitignore，重启/更新代码不丢数据。备份就是复制这个文件（建议停服务后复制，或用 `sqlite3 backend/data/platform.db ".backup backup.db"` 热备）；恢复时把备份文件放回原路径再启动。
2. 本地 PostgreSQL：`docker compose up` 自带 PostgreSQL，数据在命名卷 `pgdata`；backend 另挂 `backend-data` 卷到 `/app/data`，切回 SQLite 时数据同样持久。备份用 `pg_dump`，恢复用 `psql` 导入。
3. 云数据库：设置环境变量 `DATABASE_URL=postgresql://用户:密码@主机:端口/库名` 指向云厂商 PostgreSQL 即可，平台启动自动建表；备份恢复走云厂商的快照/备份功能。连接串含密码，只放环境变量，不要写进仓库。

切换数据库不会自动迁移旧数据；需要保留时先按上面方式备份，再导入新库（SQLite ↔ PostgreSQL 可用 pgloader 等工具，或重新导入 Excel 用例）。

## 本地运行

后端：

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python manage.py migrate
.venv/bin/python seed.py   # 导入两个旧框架的真实 Excel + 示例环境（路径见 seed.py 参数）
.venv/bin/python manage.py runserver 8000   # 首次打开前端创建管理员账号
```

前端：

```bash
cd frontend
npm install
npm run dev   # http://127.0.0.1:5173，/api 代理到 8000
```

Docker Compose：

```bash
docker compose up --build   # 前端 http://127.0.0.1:5173，后端 http://127.0.0.1:8000/docs
```

## 测试

```bash
cd backend && .venv/bin/python -m pytest tests -q
```

覆盖：两个真实 Excel 导入→导出逐单元格值+类型对账、导入校验错误定位与冲突三模式、用例 CRUD/批量/复制与编辑后导出覆盖、对本地 Mock HTTP 服务的执行（含变量提取/全局变量注入）、数据库断言/提取（假连接注入）、失败重试、文件上传、单条试运行、慢接口排行、UI 33 关键字分发/参数解析（假 driver）与真 headless Chrome 执行（本机有浏览器时）、步骤失败截图、通知脱敏/钉钉加签/邮件（假 SMTP）/测试消息、HTML 报告导出、接口并行与依赖警告、填写说明接口、套件/定时到期触发/Mock 规则/多项目隔离/备份恢复/Redis 工具（假客户端）/趋势/操作日志/CI 触发、登录权限（未登录 401、只读不能改、成员隔离、管理员管用户）、旧 FastAPI 库 migrate 幂等迁移。

## 目录

```
backend/    Django 后端（config/ 设置与路由；core/ 模型、views、权限、migrations；app/ 执行器与 Excel 等纯逻辑；tests/ 测试；seed.py 种子导入）
frontend/   Vue3 前端（src/App.vue 页面，src/style.css B 版设计 token）
docker-compose.yml
```

## 已知限制

- 接口执行：验证码 OCR 等函数调用类前置处理未实现（如 data 中的 get_res_sn_text()）；含函数调用的用例执行会明确报错，不会假装通过，填写说明中有详细说明与替代办法。
- Allure 原生报告待接；当前为平台 HTML 报告导出。
- 环境/通知/Redis/CI 密钥在接口返回时脱敏；登录 token 只存哈希。
- 执行日志前端轮询刷新，非 SSE 推送。
- UI 执行依赖服务端 Chrome/Chromium（见 UI 执行一节）；通知真发送需配置真实 webhook/SMTP 后用「发送测试消息」验证。
