from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [("core", "0012_report_share")]
    operations = [migrations.CreateModel(
        name="CodeTool",
        fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("name", models.CharField(max_length=80)),
            ("description", models.CharField(blank=True, default="", max_length=500)),
            ("kind", models.CharField(default="未分类", max_length=80)),
            ("code", models.TextField(blank=True, default="")),
            ("enabled", models.BooleanField(default=True)),
            ("created_at", models.DateTimeField(auto_now_add=True, null=True)),
            ("updated_at", models.DateTimeField(auto_now=True, null=True)),
            ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="code_tools", to="core.project")),
        ],
        options={"db_table": "code_tools", "unique_together": {("project", "name")}},
    ), migrations.CreateModel(
        name="CodeToolKind",
        fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("name", models.CharField(max_length=80)),
            ("created_at", models.DateTimeField(auto_now_add=True, null=True)),
            ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="code_tool_kinds", to="core.project")),
        ],
        options={"db_table": "code_tool_kinds", "unique_together": {("project", "name")}},
    )]
