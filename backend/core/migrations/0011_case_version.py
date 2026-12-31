from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0010_role_label_view_only")]
    operations = [
        migrations.AddField("apicase", "version",
                            models.IntegerField(default=1)),
        migrations.AddField("uicase", "version",
                            models.IntegerField(default=1)),
    ]
