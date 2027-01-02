from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0013_code_tool")]
    operations = [
        migrations.AddField(model_name="keyword", name="code",
                            field=models.TextField(blank=True, default="")),
        migrations.AddField(model_name="notifyconfig", name="dingtalk_template",
                            field=models.TextField(blank=True, default="")),
        migrations.AddField(model_name="notifyconfig", name="wechat_template",
                            field=models.TextField(blank=True, default="")),
    ]
