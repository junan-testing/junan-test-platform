# 0002: 三期平台化新增（套件/定时/变量/Mock/日志/平台配置 + 项目隔离列）
from django.db import migrations, models

from core.legacy_ops import add_missing_columns, create_missing_legacy_tables
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0001_initial'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
            migrations.AddField(model_name='project', name='description',
                field=models.CharField(blank=True, default='', max_length=500)),
            migrations.AddField(model_name='project', name='created_at',
                field=models.DateTimeField(auto_now_add=True, null=True)),
            migrations.AddField(model_name='environment', name='project',
                field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='environments', to='core.project')),
            migrations.AlterField(model_name='environment', name='name',
                field=models.CharField(max_length=60)),
            migrations.AddField(model_name='run', name='project',
                field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='runs', to='core.project')),
            migrations.AddField(model_name='run', name='suite_id',
                field=models.IntegerField(blank=True, null=True)),
            migrations.AddField(model_name='run', name='trigger',
                field=models.CharField(default='manual', max_length=20)),
            migrations.AddField(model_name='run', name='extracted_vars',
                field=models.JSONField(default=dict)),
            ],
            database_operations=[
                migrations.RunPython(add_missing_columns,
                    migrations.RunPython.noop),
            ],
        ),
        migrations.CreateModel(
            name='Suite',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=120)),
                ('description', models.CharField(blank=True, default='', max_length=500)),
                ('kind', models.CharField(default='api', max_length=20)),
                ('env_name', models.CharField(default='test', max_length=60)),
                ('concurrency', models.IntegerField(default=1)),
                ('features', models.JSONField(default=list)),
                ('stories', models.JSONField(default=list)),
                ('api_case_ids', models.JSONField(default=list)),
                ('ui_case_ids', models.JSONField(default=list)),
                ('created_at', models.DateTimeField(auto_now_add=True, null=True)),
                ('updated_at', models.DateTimeField(auto_now=True, null=True)),
                ('project', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='suites', to='core.project')),
            ],
            options={
                'db_table': 'suites',
            },
        ),
        migrations.CreateModel(
            name='Schedule',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('cron_expr', models.CharField(max_length=120)),
                ('enabled', models.BooleanField(default=True)),
                ('next_run_at', models.DateTimeField(blank=True, null=True)),
                ('last_run_at', models.DateTimeField(blank=True, null=True)),
                ('last_run_id', models.IntegerField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True, null=True)),
                ('suite', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='schedules', to='core.suite')),
            ],
            options={
                'db_table': 'schedules',
            },
        ),
        migrations.CreateModel(
            name='GlobalVariable',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=120)),
                ('value', models.TextField(blank=True, default='')),
                ('description', models.CharField(blank=True, default='', max_length=500)),
                ('is_secret', models.BooleanField(default=False)),
                ('project', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='variables', to='core.project')),
            ],
            options={
                'db_table': 'global_variables',
            },
        ),
        migrations.CreateModel(
            name='MockRule',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(blank=True, default='', max_length=120)),
                ('method', models.CharField(default='GET', max_length=10)),
                ('path', models.CharField(max_length=500)),
                ('status_code', models.IntegerField(default=200)),
                ('headers', models.JSONField(default=dict)),
                ('body', models.TextField(blank=True, default='')),
                ('delay_ms', models.IntegerField(default=0)),
                ('enabled', models.BooleanField(default=True)),
                ('project', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='mock_rules', to='core.project')),
            ],
            options={
                'db_table': 'mock_rules',
            },
        ),
        migrations.CreateModel(
            name='OperationLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('project_id', models.IntegerField(blank=True, db_index=True, null=True)),
                ('entity_type', models.CharField(max_length=40)),
                ('entity_id', models.CharField(blank=True, default='', max_length=60)),
                ('entity_name', models.CharField(blank=True, default='', max_length=300)),
                ('action', models.CharField(max_length=40)),
                ('detail', models.CharField(blank=True, default='', max_length=1000)),
                ('actor', models.CharField(blank=True, default='', max_length=150)),
                ('created_at', models.DateTimeField(auto_now_add=True, null=True)),
            ],
            options={
                'db_table': 'operation_logs',
            },
        ),
        migrations.CreateModel(
            name='PlatformConfig',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('ci_token_hash', models.CharField(blank=True, default='', max_length=128)),
                ('ci_token_created_at', models.DateTimeField(blank=True, null=True)),
                ('redis_host', models.CharField(blank=True, default='', max_length=200)),
                ('redis_port', models.IntegerField(default=6379)),
                ('redis_db', models.IntegerField(default=0)),
                ('redis_username', models.CharField(blank=True, default='', max_length=120)),
                ('redis_password', models.CharField(blank=True, default='', max_length=200)),
            ],
            options={
                'db_table': 'platform_config',
            },
        ),
    ]
