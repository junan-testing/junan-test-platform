# junan-test-platform

自动化测试平台。把接口 KDT 框架（kdt-excel-pytest）和 Web UI KDT 框架（kdt-ui-auto-framework）的 Excel 用例搬到 Web 平台上维护和执行，Excel 导入导出无损往返，导出文件可直接放回旧框架运行。

当前版本 P0：用例维护、Excel 导入导出、环境管理、接口用例执行与日志。UI 用例执行、通知、定时任务、用户权限未实现（P1/P2）。

## 技术栈

- 后端：FastAPI + SQLAlchemy + Pydantic，开发默认 SQLite，`DATABASE_URL` 可切 PostgreSQL
- 前端：Vue 3 + TypeScript + Vite，自研样式（Apple 风浅色/深色），无组件库皮肤
- 部署：Docker Compose（frontend / backend / PostgreSQL）

## Excel 无损往返

接口用例 22 列、UI 用例 12 列（多 Sheet、步骤行 id 留空），与旧框架字段一一对应。每条用例双层存储：原始单元格值与类型一层，平台结构化字段一层。导出优先原始层，平台内编辑过的字段以编辑值为准。说明性 Sheet（如「断言模版」）原样保留导出。

导入时逐行校验：id 重复、未知关键字、is_true 非布尔等错误定位到 Sheet/行/列返回，合法行正常导入。

## 本地运行

后端：

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python seed.py   # 导入两个旧框架的真实 Excel + 示例环境（路径见 seed.py 参数）
.venv/bin/uvicorn app.main:app --reload --port 8000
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

覆盖：两个真实 Excel 导入→导出逐单元格值+类型对账、导入校验错误定位、用例 CRUD 与编辑后导出覆盖、对本地 Mock HTTP 服务的执行（含变量提取与引用）。

## 目录

```
backend/    FastAPI 后端（app/ 模型、Excel 导入导出、执行器；tests/ 测试；seed.py 种子导入）
frontend/   Vue3 前端（src/App.vue 页面，src/style.css B 版设计 token）
docker-compose.yml
```

## 已知限制

- UI 用例只做维护与导入导出，执行未实现。
- 接口执行：数据库断言/清理、文件上传、验证码 OCR 前置、失败重试未实现；单元格含函数调用的用例执行会明确报错，不会假装通过。
- 执行日志前端轮询刷新，非 SSE 推送。
- 无用户体系与权限；环境密钥在接口返回时脱敏。
