"""断言瘦身：UI 方式↔断言关键字外键 + 组合引用改方式外键，存量回填不丢。"""
from django.db import migrations, models
import django.db.models.deletion


def backfill(apps, schema_editor):
    Keyword = apps.get_model("core", "Keyword")
    Method = apps.get_model("core", "AssertionMethod")
    Template = apps.get_model("core", "AssertionTemplate")
    Item = apps.get_model("core", "AssertionComboItem")
    # UI 方式按 code=关键字名 关联已有断言关键字
    for m in Method.objects.filter(kind="ui", keyword__isnull=True):
        kw = Keyword.objects.filter(
            project_id=m.project_id, name=m.code, category="断言").first()
        if kw and not Method.objects.filter(keyword=kw).exists():
            m.keyword = kw
            m.save(update_fields=["keyword"])
    # 组合 JSON 行回填为外键引用行（assertions + sql_assertions）
    for t in Template.objects.all():
        if Item.objects.filter(template=t).exists():
            continue
        pos = 0
        for row in (t.assertions or []):
            if not isinstance(row, dict):
                continue
            code = str(row.get("type") or "")
            m = Method.objects.filter(
                project_id=t.project_id, kind=t.kind or "api",
                code=code).first()
            Item.objects.create(
                template=t, method=m, position=pos, is_sql=False,
                values={k: v for k, v in row.items()
                        if k not in ("type", "method_id")},
                snapshot_code=code,
                snapshot_name=m.name if m else code)
            pos += 1
        for row in (t.sql_assertions or []):
            if not isinstance(row, dict):
                continue
            m = Method.objects.filter(
                project_id=t.project_id, kind="api",
                code="sql_contains").first()
            Item.objects.create(
                template=t, method=m, position=pos, is_sql=True,
                values=dict(row), snapshot_code="sql_contains",
                snapshot_name=m.name if m else "SQL 包含")
            pos += 1


class Migration(migrations.Migration):
    dependencies = [("core", "0007_datasource")]
    operations = [
        migrations.AddField(
            model_name="assertionmethod", name="keyword",
            field=models.OneToOneField(
                blank=True, null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="assertion_method", to="core.keyword")),
        migrations.CreateModel(
            name="AssertionComboItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True,
                                           serialize=False, verbose_name="ID")),
                ("position", models.IntegerField(default=0)),
                ("is_sql", models.BooleanField(default=False)),
                ("values", models.JSONField(default=dict)),
                ("snapshot_code", models.CharField(blank=True, default="",
                                                   max_length=80)),
                ("snapshot_name", models.CharField(blank=True, default="",
                                                   max_length=120)),
                ("method", models.ForeignKey(
                    blank=True, null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name="combo_items", to="core.assertionmethod")),
                ("template", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="combo_items", to="core.assertiontemplate")),
            ],
            options={"db_table": "assertion_combo_items",
                     "ordering": ["position", "id"]},
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
