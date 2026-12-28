"""旧 FastAPI/SQLAlchemy 库接入的幂等迁移操作：
缺表才建、缺列才加、environments.name 全局唯一才去掉。
任意时期旧库（甚至缺 notify_config/并发列的早期库）直接 `manage.py migrate`
即可补齐，存量数据无损；全新库则正常建表。"""
from django.db import connection


def create_missing_legacy_tables(apps, schema_editor):
    # 用真实模型建缺表（可能含三期新列，提前建无害，0002 补列时会跳过已存在列）
    from core import models as core_models
    existing = set(connection.introspection.table_names())
    for model_name in ("Project", "Environment", "ApiCase", "UiCase", "UiStep",
                       "Run", "RunResult", "NotifyConfig"):
        model = getattr(core_models, model_name)
        if model._meta.db_table not in existing:
            schema_editor.create_model(model)


def _add_column_if_missing(schema_editor, model, field_name):
    columns = {c.name for c in connection.introspection.get_table_description(
        connection.cursor(), model._meta.db_table)}
    field = model._meta.get_field(field_name)
    if field.column in columns:
        return
    # raw ALTER 带正确默认值（JSON 列用 schema_editor.add_field 时存量行
    # 会触发 JSON_VALID CHECK 失败）；FK 列只加整数列，约束由应用层保证
    import json as _json
    from django.db import models as dj_models
    if isinstance(field, dj_models.ForeignKey):
        col_type = "bigint" if connection.vendor == "postgresql" else "integer"
        default = ""
    else:
        col_type = field.db_type(connection)
        value = field.get_default()
        if isinstance(field, dj_models.JSONField):
            default = f" DEFAULT '{_json.dumps(value)}'"
        elif isinstance(field, dj_models.BooleanField):
            default = f" DEFAULT {1 if value else 0}"
        elif isinstance(field, (dj_models.IntegerField,)):
            default = f" DEFAULT {int(value or 0)}"
        elif isinstance(field, (dj_models.CharField, dj_models.TextField)):
            default = f" DEFAULT '{value or ''}'"
        else:
            default = ""
    with connection.cursor() as cursor:
        cursor.execute(f'ALTER TABLE "{model._meta.db_table}" '
                       f'ADD COLUMN "{field.column}" {col_type}{default}')


def add_missing_columns(apps, schema_editor):
    """补齐一/二/三期后加的列（旧库缺哪列补哪列）。"""
    plan = {
        "Project": ["description", "created_at"],
        "Environment": ["project"],
        "Run": ["concurrency", "warning", "notification_log",
                "project", "suite_id", "trigger", "extracted_vars"],
        "RunResult": ["seq", "steps", "screenshot"],
    }
    from core import models as core_models
    for model_name, fields in plan.items():
        model = getattr(core_models, model_name)
        for field_name in fields:
            _add_column_if_missing(schema_editor, model, field_name)
    _drop_env_name_unique(apps, schema_editor)


def _drop_env_name_unique(apps, schema_editor):
    """旧库 environments.name 全局唯一，多项目后改项目内唯一（应用层校验）。"""
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT conname FROM pg_constraint
                WHERE conrelid = 'environments'::regclass AND contype = 'u'
            """)
            for (name,) in cursor.fetchall():
                cursor.execute(f'ALTER TABLE environments DROP CONSTRAINT "{name}"')
        return
    # SQLite：查 PRAGMA 找 name 单列唯一索引，有则重建表去掉
    with connection.cursor() as cursor:
        cursor.execute("PRAGMA index_list(environments)")
        has_unique = False
        for row in cursor.fetchall():
            if not row[2]:
                continue
            cursor.execute(f"PRAGMA index_info({row[1]})")
            if [r[2] for r in cursor.fetchall()] == ["name"]:
                has_unique = True
                break
        if not has_unique:
            return
        cursor.execute("PRAGMA table_info(environments)")
        cols = [(r[1], r[2], r[5]) for r in cursor.fetchall()]  # name, type, pk
        col_defs = ", ".join(
            f'"{name}" {type_}' + (" PRIMARY KEY" if pk else "")
            for name, type_, pk in cols)
        collist = ", ".join(f'"{name}"' for name, _, _ in cols)
        cursor.execute(f"CREATE TABLE environments_new ({col_defs})")
        cursor.execute(f"INSERT INTO environments_new ({collist}) "
                       f"SELECT {collist} FROM environments")
        cursor.execute("DROP TABLE environments")
        cursor.execute("ALTER TABLE environments_new RENAME TO environments")
