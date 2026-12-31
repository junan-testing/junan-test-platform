"""一环境多数据源：存量单库配置迁移为默认数据源（主库），不丢配置。"""
from django.db import migrations, models
import django.db.models.deletion


def legacy_to_default_datasource(apps, schema_editor):
    Environment = apps.get_model("core", "Environment")
    DataSource = apps.get_model("core", "DataSource")
    for e in Environment.objects.all():
        if DataSource.objects.filter(environment=e).exists():
            continue
        if not (e.db_host or e.db_name or e.db_user):
            continue
        DataSource.objects.create(
            environment=e, name="主库", purpose="主库", db_type="mysql",
            host=e.db_host or "", port=e.db_port or 3306,
            db_name=e.db_name or "", username=e.db_user or "",
            password=e.db_password or "", is_default=True)


class Migration(migrations.Migration):
    dependencies = [("core", "0006_assertion_method")]
    operations = [
        migrations.CreateModel(
            name="DataSource",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=80)),
                ("purpose", models.CharField(blank=True, default="主库", max_length=80)),
                ("db_type", models.CharField(default="mysql", max_length=20)),
                ("host", models.CharField(blank=True, default="", max_length=200)),
                ("port", models.IntegerField(default=3306)),
                ("db_name", models.CharField(blank=True, default="", max_length=120)),
                ("username", models.CharField(blank=True, default="", max_length=120)),
                ("password", models.CharField(blank=True, default="", max_length=200)),
                ("is_default", models.BooleanField(default=False)),
                ("sort_order", models.IntegerField(default=0)),
                ("shard_enabled", models.BooleanField(default=False)),
                ("logical_name", models.CharField(blank=True, default="", max_length=120)),
                ("shard_strategy", models.CharField(default="mod", max_length=20)),
                ("shard_field", models.CharField(blank=True, default="", max_length=80)),
                ("shard_count", models.IntegerField(default=0)),
                ("shard_range_size", models.IntegerField(default=0)),
                ("table_template", models.CharField(blank=True, default="", max_length=160)),
                ("db_template", models.CharField(blank=True, default="", max_length=160)),
                ("environment", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="datasources", to="core.environment")),
            ],
            options={"db_table": "data_sources", "ordering": ["sort_order", "id"]},
        ),
        migrations.AlterUniqueTogether(name="datasource", unique_together={("environment", "name")}),
        migrations.RunPython(legacy_to_default_datasource, migrations.RunPython.noop),
    ]
