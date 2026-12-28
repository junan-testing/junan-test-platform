# backend

- app/models.py：SQLAlchemy 模型（双层存储：fields 结构化 + raw 原始单元格）
- app/excel_io.py：Excel 解析/生成，改动必须过 tests 的往返对账
- app/runner.py：接口执行（Jinja2 渲染、提取、断言）；禁止 eval，字面量用 ast.literal_eval
- app/main.py：API 路由；执行在后台线程，日志前端轮询
- 测试：.venv/bin/python -m pytest tests -q
