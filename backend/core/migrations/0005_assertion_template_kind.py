from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0004_easy_fill_assets')]
    operations = [
        migrations.AddField(
            model_name='assertiontemplate',
            name='kind',
            field=models.CharField(default='api', max_length=10),
        ),
    ]
