from django.contrib import admin
from django.urls import path, re_path

from core import assets, views

urlpatterns = [
    path("admin/", admin.site.urls),
    # 认证与用户
    path("api/health", views.health),
    path("api/auth/status", views.auth_status),
    path("api/auth/bootstrap", views.auth_bootstrap),
    path("api/auth/login", views.auth_login),
    path("api/auth/logout", views.auth_logout),
    path("api/auth/me", views.auth_me),
    path("api/auth/change-password", views.auth_change_password),
    path("api/users", views.users_view),
    path("api/users/<int:user_id>", views.user_detail),
    # 项目与成员
    path("api/projects", views.projects_view),
    path("api/projects/<int:project_id>", views.project_detail),
    path("api/projects/<int:project_id>/members", views.project_members),
    path("api/projects/<int:project_id>/members/<int:member_id>",
         views.project_member_detail),
    # 工作台/用例
    path("api/dashboard", views.dashboard),
    path("api/cases/api", views.list_api_cases),
    path("api/cases/ui", views.list_ui_cases),
    path("api/cases/api/debug", views.debug_api_case),
    path("api/cases/api/create", views.create_api_case),
    path("api/cases/ui/create", views.create_ui_case),
    # 兼容 FastAPI 版 POST /api/cases/api 建用例（前端新版用 /create 区分列表）
    path("api/cases/<str:kind>/batch", views.batch_cases),
    path("api/cases/<str:kind>/reorder", views.reorder_cases),
    path("api/cases/<str:kind>/<int:case_id>/copy", views.copy_case),
    re_path(r"^api/cases/api/(?P<case_id>\d+)$", views.update_api_case),
    re_path(r"^api/cases/ui/(?P<case_id>\d+)$", views.update_ui_case),
    path("api/cases/<str:kind>/<int:case_id>/delete", views.delete_case),
    # 导入导出
    path("api/import", views.import_excel),
    path("api/export/<str:kind>", views.export_excel),
    path("api/template/<str:kind>", views.template_excel),
    # 环境
    path("api/environments", views.environments_view),
    path("api/environments/<int:env_id>", views.environment_detail),
    path("api/environments/<int:env_id>/db-test", views.environment_db_test),
    # 工具
    path("api/tools/keywords", views.tools_keywords),
    path("api/tools/field-guide", views.tools_field_guide),
    path("api/tools/notify-config", views.notify_config_view),
    path("api/tools/notify-config/test", views.notify_config_test),
    path("api/tools/redis-config", views.redis_config_view),
    path("api/tools/redis/test", views.redis_test),
    path("api/tools/redis/keys", views.redis_keys),
    path("api/tools/ci-token", views.ci_token_view),
    path("api/tools/ci-token/generate", views.ci_token_generate),
    path("api/ci/run", views.ci_run),
    # 执行
    path("api/runs", views.runs_view),
    path("api/runs/<int:run_id>", views.run_detail),
    path("api/runs/<int:run_id>/report.html", views.run_report),
    path("api/runs/<int:run_id>/screenshots/<str:filename>", views.run_screenshot),
    # 套件/定时/变量/Mock/备份/日志
    path("api/suites", views.suites_view),
    path("api/suites/<int:suite_id>", views.suite_detail),
    path("api/suites/<int:suite_id>/run", views.suite_run),
    path("api/schedules", views.schedules_view),
    path("api/schedules/<int:schedule_id>", views.schedule_detail),
    path("api/variables", views.variables_view),
    # 数据资产：关键字/断言模板/用例模板（增删改查+引用影响）
    path("api/keywords", assets.keywords_view),
    path("api/keywords/restore", assets.keyword_restore),
    path("api/keywords/<int:keyword_id>", assets.keyword_detail),
    path("api/keywords/<int:keyword_id>/impact", assets.keyword_impact),
    path("api/assertion-templates", assets.assertion_templates_view),
    path("api/assertion-templates/<int:template_id>",
         assets.assertion_template_detail),
    path("api/case-templates", assets.case_templates_view),
    path("api/case-templates/from-case", assets.case_template_from_case),
    path("api/case-templates/<int:template_id>", assets.case_template_detail),
    path("api/templates/<str:entity>/<int:template_id>/impact",
         assets.template_impact),
    path("api/templates/<str:entity>/<int:template_id>/apply",
         assets.template_apply),
    path("api/cases/api/easy-parse", assets.easy_parse),
    path("api/variables/latest-extracted", views.latest_extracted),
    path("api/variables/<int:variable_id>", views.variable_detail),
    path("api/mock-rules", views.mock_rules_view),
    path("api/mock-rules/<int:rule_id>", views.mock_rule_detail),
    path("api/backup/export", views.backup_export),
    path("api/backup/import", views.backup_import),
    path("api/operation-logs", views.operation_logs),
    # 内置 Mock 服务（公开，被测系统/is_mock 用例调用）
    re_path(r"^mock/p/(?P<project_id>\d+)/(?P<path>.*)$", views.mock_by_project),
    re_path(r"^mock/(?P<path>.*)$", views.mock_default_project),
    # 前端静态托管（单服务部署）：assets 与 SPA 回退
    re_path(r"^(?P<path>assets/.*)$", views.frontend_asset),
    re_path(r"^(?P<path>.*)$", views.frontend_index),
]
