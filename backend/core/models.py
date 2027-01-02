"""Django ORM 模型。db_table 沿用 FastAPI/SQLAlchemy 时期的表名与列名，
旧 platform.db 直接 migrate 幂等补齐（见 README 迁移说明）。"""
from django.conf import settings
from django.db import models


class Project(models.Model):
    name = models.CharField(max_length=120, unique=True)
    description = models.CharField(max_length=500, default="", blank=True)
    sheet_order = models.JSONField(default=list)
    extra_sheets = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        db_table = "projects"

    def __str__(self):
        return self.name


class ApiCase(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="api_cases")
    case_uid = models.CharField(max_length=120, db_index=True)
    sheet = models.CharField(max_length=120, default="Sheet1")
    row_order = models.IntegerField(default=0)
    fields = models.JSONField(default=dict)   # structured current values
    raw = models.JSONField(default=dict)      # raw cells {field:{t,v}} + header row
    edited = models.JSONField(default=list)   # fields edited in platform
    version = models.IntegerField(default=1)  # 并发版本号，表格保存校验

    class Meta:
        db_table = "api_cases"


class UiCase(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="ui_cases")
    case_uid = models.CharField(max_length=120, db_index=True)
    sheet = models.CharField(max_length=120)
    row_order = models.IntegerField(default=0)
    fields = models.JSONField(default=dict)
    raw = models.JSONField(default=dict)
    edited = models.JSONField(default=list)
    version = models.IntegerField(default=1)

    class Meta:
        db_table = "ui_cases"


class UiStep(models.Model):
    case = models.ForeignKey(UiCase, on_delete=models.CASCADE, related_name="steps")
    row_order = models.IntegerField(default=0)
    fields = models.JSONField(default=dict)
    raw = models.JSONField(default=dict)
    edited = models.JSONField(default=list)

    class Meta:
        db_table = "ui_steps"
        ordering = ["row_order", "id"]


class Environment(models.Model):
    # 项目隔离：同名环境可存在于不同项目（项目内唯一由应用层校验）
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True,
                                related_name="environments")
    name = models.CharField(max_length=60)
    base_url = models.CharField(max_length=300, default="", blank=True)
    mock_url = models.CharField(max_length=300, default="", blank=True)
    db_host = models.CharField(max_length=200, default="", blank=True)
    db_port = models.IntegerField(default=3306)
    db_name = models.CharField(max_length=120, default="", blank=True)
    db_user = models.CharField(max_length=120, default="", blank=True)
    db_password = models.CharField(max_length=200, default="", blank=True)

    class Meta:
        db_table = "environments"


class DataSource(models.Model):
    """环境下的数据源（一环境多库）：主库/订单库/日志库等各自一条。

    shard_enabled 时本行是数据源组：logical_name 逻辑库/表名 + 分片规则
    （mod 取模 / range 范围 / hash 哈希）+ 库名模板 order_db_{shard} +
    表名模板 orders_{shard}，执行时按分片键值路由到物理库表。
    用例 SQL 前缀 /*ds:名称;shard:键值*/ 选数据源，不写用默认库。
    密码接口返回脱敏。"""
    environment = models.ForeignKey(Environment, on_delete=models.CASCADE,
                                    related_name="datasources")
    name = models.CharField(max_length=80)
    purpose = models.CharField(max_length=80, default="主库", blank=True)
    db_type = models.CharField(max_length=20, default="mysql")  # mysql/postgresql/redis
    host = models.CharField(max_length=200, default="", blank=True)
    port = models.IntegerField(default=3306)
    db_name = models.CharField(max_length=120, default="", blank=True)
    username = models.CharField(max_length=120, default="", blank=True)
    password = models.CharField(max_length=200, default="", blank=True)
    is_default = models.BooleanField(default=False)
    sort_order = models.IntegerField(default=0)
    # 分库分表（数据源组）
    shard_enabled = models.BooleanField(default=False)
    logical_name = models.CharField(max_length=120, default="", blank=True)
    shard_strategy = models.CharField(max_length=20, default="mod")
    shard_field = models.CharField(max_length=80, default="", blank=True)
    shard_count = models.IntegerField(default=0)
    shard_range_size = models.IntegerField(default=0)
    table_template = models.CharField(max_length=160, default="", blank=True)
    db_template = models.CharField(max_length=160, default="", blank=True)

    class Meta:
        db_table = "data_sources"
        ordering = ["sort_order", "id"]
        unique_together = [("environment", "name")]


class Run(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True,
                                related_name="runs")
    suite_id = models.IntegerField(null=True, blank=True)
    trigger = models.CharField(max_length=20, default="manual")  # manual/suite/schedule/ci
    extracted_vars = models.JSONField(default=dict)
    kind = models.CharField(max_length=20, default="api")
    env_name = models.CharField(max_length=60, default="test")
    status = models.CharField(max_length=20, default="running")
    total = models.IntegerField(default=0)
    passed = models.IntegerField(default=0)
    failed = models.IntegerField(default=0)
    skipped = models.IntegerField(default=0)
    log = models.TextField(default="", blank=True)
    concurrency = models.IntegerField(default=1)
    warning = models.TextField(default="", blank=True)
    notification_log = models.TextField(default="", blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "runs"


class RunResult(models.Model):
    run = models.ForeignKey(Run, on_delete=models.CASCADE, related_name="results")
    case_uid = models.CharField(max_length=120)
    title = models.CharField(max_length=300, default="", blank=True)
    status = models.CharField(max_length=20)
    duration_ms = models.IntegerField(default=0)
    detail = models.TextField(default="", blank=True)
    seq = models.IntegerField(default=0)
    steps = models.JSONField(default=list)
    screenshot = models.CharField(max_length=300, default="", blank=True)

    class Meta:
        db_table = "run_results"


class ReportShare(models.Model):
    """报告只读分享链接：token 只存 SHA-256 哈希（明文只在创建时回一次），
    一条链接只绑一份报告，可设过期、可撤销；打开不需登录、内容脱敏。"""
    run = models.ForeignKey(Run, on_delete=models.CASCADE, related_name="shares")
    token_hash = models.CharField(max_length=128, unique=True, db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL,
                                   related_name="report_shares")
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    view_count = models.IntegerField(default=0)
    last_viewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        db_table = "report_shares"


class NotifyConfig(models.Model):
    """Singleton row (id=1): DingTalk / WeCom / email notification config.
    Secrets only ever returned masked by the API."""
    dingtalk_enabled = models.BooleanField(default=False)
    dingtalk_webhook = models.CharField(max_length=500, default="", blank=True)
    dingtalk_secret = models.CharField(max_length=200, default="", blank=True)
    wechat_enabled = models.BooleanField(default=False)
    wechat_webhook = models.CharField(max_length=500, default="", blank=True)
    email_enabled = models.BooleanField(default=False)
    smtp_host = models.CharField(max_length=200, default="", blank=True)
    smtp_port = models.IntegerField(default=465)
    smtp_user = models.CharField(max_length=200, default="", blank=True)
    smtp_password = models.CharField(max_length=200, default="", blank=True)
    smtp_use_ssl = models.BooleanField(default=True)
    smtp_use_tls = models.BooleanField(default=False)
    email_from = models.CharField(max_length=200, default="", blank=True)
    email_recipients = models.CharField(max_length=500, default="", blank=True)
    report_link = models.CharField(max_length=500, default="", blank=True)
    dingtalk_template = models.TextField(default="", blank=True)
    wechat_template = models.TextField(default="", blank=True)

    class Meta:
        db_table = "notify_config"


class Suite(models.Model):
    """执行计划/套件：按模块 feature / 场景 story / 勾选的用例 id 组合，一键执行。"""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="suites")
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=500, default="", blank=True)
    kind = models.CharField(max_length=20, default="api")  # api / ui / mixed
    env_name = models.CharField(max_length=60, default="test")
    concurrency = models.IntegerField(default=1)
    features = models.JSONField(default=list)
    stories = models.JSONField(default=list)
    api_case_ids = models.JSONField(default=list)
    ui_case_ids = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        db_table = "suites"


class Schedule(models.Model):
    """套件 cron 定时（5 段 cron，自研调度线程见 core/views.py）。"""
    suite = models.ForeignKey(Suite, on_delete=models.CASCADE, related_name="schedules")
    cron_expr = models.CharField(max_length=120)
    enabled = models.BooleanField(default=True)
    next_run_at = models.DateTimeField(null=True, blank=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_run_id = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        db_table = "schedules"


class GlobalVariable(models.Model):
    """全局变量：执行时注入变量池，{{变量名}} 可引用；secret 的值接口返回脱敏。"""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="variables")
    name = models.CharField(max_length=120)
    value = models.TextField(default="", blank=True)
    description = models.CharField(max_length=500, default="", blank=True)
    is_secret = models.BooleanField(default=False)
    # scope=global 全局；scope=env 环境变量（env_name 绑环境，执行注入时覆盖全局同名）
    scope = models.CharField(max_length=20, default="global")
    env_name = models.CharField(max_length=60, default="", blank=True)

    class Meta:
        db_table = "global_variables"


class MockRule(models.Model):
    """内置 Mock 规则：/mock/{path} 按 方法+路径 匹配返回。"""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="mock_rules")
    name = models.CharField(max_length=120, default="", blank=True)
    method = models.CharField(max_length=10, default="GET")  # 或 ANY
    path = models.CharField(max_length=500)  # 如 /user/{id} 或 /order/*
    status_code = models.IntegerField(default=200)
    headers = models.JSONField(default=dict)
    body = models.TextField(default="", blank=True)
    delay_ms = models.IntegerField(default=0)
    enabled = models.BooleanField(default=True)

    class Meta:
        db_table = "mock_rules"


class OperationLog(models.Model):
    """操作日志：用例/环境/套件等增删改记录，含操作人。"""
    project_id = models.IntegerField(null=True, blank=True, db_index=True)
    entity_type = models.CharField(max_length=40)
    entity_id = models.CharField(max_length=60, default="", blank=True)
    entity_name = models.CharField(max_length=300, default="", blank=True)
    action = models.CharField(max_length=40)
    detail = models.CharField(max_length=1000, default="", blank=True)
    actor = models.CharField(max_length=150, default="", blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        db_table = "operation_logs"


class PlatformConfig(models.Model):
    """Singleton row (id=1): Redis 工具连接配置。密钥脱敏返回。"""
    redis_host = models.CharField(max_length=200, default="", blank=True)
    redis_port = models.IntegerField(default=6379)
    redis_db = models.IntegerField(default=0)
    redis_username = models.CharField(max_length=120, default="", blank=True)
    redis_password = models.CharField(max_length=200, default="", blank=True)

    class Meta:
        db_table = "platform_config"


# --- 多用户：全局角色 + 项目成员角色 ---------------------------------------------
ROLE_ADMIN = "admin"
ROLE_EDITOR = "editor"
ROLE_READONLY = "readonly"
ROLE_CHOICES = [(ROLE_ADMIN, "管理员"), (ROLE_EDITOR, "编辑者"), (ROLE_READONLY, "仅查看")]
ROLE_LEVEL = {ROLE_READONLY: 1, ROLE_EDITOR: 2, ROLE_ADMIN: 3}


class UserProfile(models.Model):
    """全局角色：admin 全部+用户管理；editor 用例/环境/执行；readonly 查看+导出。"""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="profile")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_EDITOR)

    class Meta:
        db_table = "user_profiles"


class ProjectMember(models.Model):
    """项目成员关系：非全局管理员只能访问自己加入的项目，权限以项目内角色为准
    （全局仅查看的账号在项目里也只能查看）。"""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="project_memberships")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_EDITOR)
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        db_table = "project_members"
        unique_together = [("project", "user")]


class ApiToken(models.Model):
    """登录 Token（只存 SHA-256 哈希）：前后端分离用 Authorization: Bearer。"""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="api_tokens")
    key_hash = models.CharField(max_length=128, unique=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "api_tokens"


class Keyword(models.Model):
    """UI 关键字（不分内置/自定义，全部增删改查）。

    steps 非空为业务关键字：由已有关键字步骤组合，执行/导出时展开。
    预置 34 个按项目懒初始化（core/assets.ensure_presets）。
    """
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="keywords")
    name = models.CharField(max_length=80)
    category = models.CharField(max_length=20, default="操作")  # 操作/断言/业务
    description = models.CharField(max_length=500, default="", blank=True)
    steps = models.JSONField(default=list)  # [{step_name,keyword,by,value,data,index}]
    code = models.TextField(default="", blank=True)  # 关键字代码（业务/自定义填写，内置为空时展示引擎源码）
    sort_order = models.IntegerField(default=0)

    class Meta:
        db_table = "keywords"
        ordering = ["sort_order", "id"]


class AssertionMethod(models.Model):
    """断言方式：单个怎么断（名称/适用接口UI/运算符/参数定义/说明/启用）。

    code 是填写与执行用的类型键（如 status_code/assert_text），
    params 定义要填的参数 [{key,label,placeholder,required}]，
    填写断言时下拉选方式、按参数定义出输入框。
    """
    project = models.ForeignKey(Project, on_delete=models.CASCADE,
                                related_name="assertion_methods")
    code = models.CharField(max_length=80)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, default="api")  # api/ui
    operator = models.CharField(max_length=30, default="equals")
    params = models.JSONField(default=list)
    description = models.CharField(max_length=500, default="", blank=True)
    enabled = models.BooleanField(default=True)
    sort_order = models.IntegerField(default=0)
    # UI 方式与断言关键字单一数据源：同一行定义两处视图，改一处同步另一处。
    keyword = models.OneToOneField(
        Keyword, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="assertion_method")

    class Meta:
        db_table = "assertion_methods"
        ordering = ["sort_order", "id"]
        unique_together = [("project", "kind", "code")]


class AssertionTemplate(models.Model):
    """多重断言组合：多条断言方式组合成一组，套用到用例再微调（套用后脱钩）。"""
    project = models.ForeignKey(Project, on_delete=models.CASCADE,
                                related_name="assertion_templates")
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, default="api")  # api 接口断言 / ui UI断言，分开管理
    description = models.CharField(max_length=500, default="", blank=True)
    assertions = models.JSONField(default=list)      # api:[{type,value,field?}] ui:[{type=assert_*,value,by?,element?}]
    sql_assertions = models.JSONField(default=list)  # [{sql,expected}]
    used_count = models.IntegerField(default=0)
    # 套用来源记录（删除查引用提示哪些用例套用过）：[{case_uid,title}]
    applied_cases = models.JSONField(default=list)

    class Meta:
        db_table = "assertion_templates"


class AssertionComboItem(models.Model):
    """组合对断言方式的外键引用（assertions JSON 仅作兼容缓存）。

    方式改名时经外键读到新 code/name 自动同步；方式删除后 method 置空，
    snapshot_code/name 保留原样供组合标红缺失，不悄悄失效。
    """
    template = models.ForeignKey(AssertionTemplate, on_delete=models.CASCADE,
                                 related_name="combo_items")
    method = models.ForeignKey(AssertionMethod, null=True, blank=True,
                               on_delete=models.SET_NULL,
                               related_name="combo_items")
    position = models.IntegerField(default=0)
    is_sql = models.BooleanField(default=False)
    values = models.JSONField(default=dict)  # {value,field,by,element,sql,expected,...}
    snapshot_code = models.CharField(max_length=80, default="", blank=True)
    snapshot_name = models.CharField(max_length=120, default="", blank=True)

    class Meta:
        db_table = "assertion_combo_items"
        ordering = ["position", "id"]


class CaseTemplate(models.Model):
    """用例模板：预置登录/查询/新增可改删；套用脱钩，改模板不回写已建用例。"""
    project = models.ForeignKey(Project, on_delete=models.CASCADE,
                                related_name="case_templates")
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, default="api")  # api/ui
    description = models.CharField(max_length=500, default="", blank=True)
    fields = models.JSONField(default=dict)   # 预填字段（api 22 列子集 / ui 基本字段）
    steps = models.JSONField(default=list)    # ui 步骤骨架
    used_count = models.IntegerField(default=0)
    applied_cases = models.JSONField(default=list)

    class Meta:
        db_table = "case_templates"


class CaseIdCounter(models.Model):
    """用例编号计数器：每项目每模块英文名一个，只增不减（删除不回收，永不复用）。"""
    project = models.ForeignKey(Project, on_delete=models.CASCADE,
                                related_name="case_id_counters")
    module_en = models.CharField(max_length=80)
    next_value = models.IntegerField(default=1)

    class Meta:
        db_table = "case_id_counters"
        unique_together = [("project", "module_en")]


class CodeTool(models.Model):
    """自定义工具函数：例如接口工具/UI关键字实现/断言扩展/预处理/加密等，包括但不限于这些。用例 {{ name(args) }} 引用。"""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="code_tools")
    name = models.CharField(max_length=80)  # 函数名，项目内唯一
    description = models.CharField(max_length=500, default="", blank=True)
    kind = models.CharField(max_length=80, default="未分类")  # 自由文本类型，可自定义
    code = models.TextField(default="", blank=True)
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        db_table = "code_tools"
        unique_together = [("project", "name")]


class CodeToolKind(models.Model):
    """代码类型（可自定义）：预置示例只是示例，可新增/改名/删除。"""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="code_tool_kinds")
    name = models.CharField(max_length=80)
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        db_table = "code_tool_kinds"
        unique_together = [("project", "name")]
