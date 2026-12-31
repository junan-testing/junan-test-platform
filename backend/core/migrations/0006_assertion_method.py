from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("core", "0005_assertion_template_kind")]
    operations = [
        migrations.CreateModel(
            name="AssertionMethod",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=80)),
                ("name", models.CharField(max_length=120)),
                ("kind", models.CharField(default="api", max_length=10)),
                ("operator", models.CharField(default="equals", max_length=30)),
                ("params", models.JSONField(default=list)),
                ("description", models.CharField(blank=True, default="", max_length=500)),
                ("enabled", models.BooleanField(default=True)),
                ("sort_order", models.IntegerField(default=0)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="assertion_methods", to="core.project")),
            ],
            options={"db_table": "assertion_methods", "ordering": ["sort_order", "id"]},
        ),
        migrations.AlterUniqueTogether(name="assertionmethod", unique_together={("project", "kind", "code")}),
    ]
