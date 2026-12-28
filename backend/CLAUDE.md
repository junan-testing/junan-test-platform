# backend

- Django 5 纯 JsonResponse（不引 DRF）；config/ 设置与路由，core/ 模型+views+权限+migrations，app/ 纯逻辑（执行器/Excel/通知/报告/填写说明/cron 解析，原样复用）
- core/models.py：Django ORM，db_table 沿用 FastAPI 时期表名（旧库 migrate --fake-initial 接入）；改模型必须 makemigrations
- core/views.py：全部 API（路径/响应兼容 FastAPI 版）+ 执行线程 + 定时调度线程；权限三档+项目成员在 resolve_project/effective_level
- core/middleware.py：CORS + Token 认证（只存哈希；截图路径允许 query token）
- app/excel_io.py：Excel 解析/生成，改动必须过 tests 的往返对账
- app/runner.py：接口执行（Jinja2 渲染、提取、断言）；禁止 eval，字面量用 ast.literal_eval
- app/ui_runner.py：UI 执行（Selenium headless Chrome，33 关键字，步骤结果+失败截图）；无浏览器如实报错，禁止 eval
- app/notify.py：钉钉/企业微信/邮件通知（密钥脱敏）；app/report.py：HTML 报告；app/field_guide.py：填写说明单一数据源；app/scheduler.py：5 段 cron 解析
- 测试：.venv/bin/python -m pytest tests -q（conftest 建临时库+管理员客户端）
- 本地运行：.venv/bin/python manage.py migrate && .venv/bin/python manage.py runserver 8000
