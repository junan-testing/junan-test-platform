# junan-test-platform

个人项目。把接口、Web UI 两套 KDT 框架的 Excel 用例搬到 Web 平台上维护和执行，Excel 导入导出无损往返，导出的文件可以直接放回旧框架运行。

原 README 的详细章节已迁到 [docs/详细说明.md](docs/详细说明.md)。

## 功能

- **Excel 无损往返**：接口用例 22 列、UI 用例 12 列，与旧框架字段一一对应；原始单元格值与类型双层存储，说明性 Sheet 原样保留。导入逐行校验，错误定位到 Sheet / 行 / 列；冲突可选覆盖、跳过、报错。
- **接口执行**：变量提取与 `{{变量名}}` 引用、全局变量、数据库断言/提取（`sql_check` / `sqlExData`）、失败重试、文件上传、单条试运行、慢接口排行、并发执行（1~16，含变量依赖时给出顺序警告）。
- **UI 执行**：Selenium headless Chrome，33 个关键字按旧 UI 框架语义实现，步骤级结果，失败自动截图。
- **套件与定时**：按模块 / 场景 / 勾选用例组套件，cron 定时执行；CI 可通过 `POST /api/ci/run` 触发。
- **报告与通知**：执行详情即报告，可导出自包含 HTML（截图内嵌）；钉钉、企业微信、邮件通知，配置页可发测试消息。
- **多用户多项目**：管理员 / 编辑者 / 只读三档全局角色，项目成员隔离；Token 认证（只存哈希），Django Admin 在 `/admin/`。
- **其他**：环境管理、内置 Mock、批量操作、平台 JSON 备份/恢复、Redis 工具、执行趋势、操作日志、字段填写说明页。

## 技术栈

后端 Django 5（纯 JsonResponse，无 DRF），默认 SQLite，`DATABASE_URL` 可切 PostgreSQL；前端 Vue 3 + TypeScript + Vite。生产用 gunicorn 单 worker（调度与执行线程在进程内）。

## 快速开始

后端：

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver 8000
```

前端：

```bash
cd frontend
npm install
npm run dev   # http://127.0.0.1:5173，/api 代理到 8000
```

首次打开前端创建管理员账号，之后新用户由管理员在「用户管理」创建。

Docker Compose（frontend / backend / PostgreSQL）：

```bash
docker compose up --build   # 前端 http://127.0.0.1:5173
```

跑后端测试：

```bash
cd backend && .venv/bin/python -m pytest tests -q
```

## 已知限制

- Allure 原生报告未实现，当前是平台 HTML 报告导出。
- 验证码 OCR 等函数调用类前置处理未实现（如 data 中的 `get_res_sn_text()`），含函数调用的用例执行会明确报错，不会假装通过。
- UI 执行依赖服务端装有 Chrome/Chromium（可用 `CHROME_BINARY` 指定路径）；Docker 镜像默认未装 Chromium，容器内跑 UI 用例需自行安装。无浏览器时用例如实标记失败并写明原因。
- 测试覆盖里数据库断言用假连接、Redis 工具用假客户端、邮件用假 SMTP；接真实 MySQL、Redis、通知 webhook/SMTP 时需在自己的环境配置后验证（通知可用「发送测试消息」确认）。
- 执行日志前端轮询刷新，非 SSE 推送。
- 平台数据库里存有环境/通知等密钥（接口返回脱敏），数据库文件请按密钥文件保护。

## 许可证

未设置许可证。个人项目，代码仅供查看，保留所有权利。
