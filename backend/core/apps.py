import os, sys, threading
from django.apps import AppConfig

class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"
    verbose_name = "自动化测试平台"

    def ready(self):
        # 定时任务调度线程：迁移/测试收集等命令不启动
        if os.environ.get("DISABLE_SCHEDULER") == "1":
            return
        if any(cmd in sys.argv for cmd in ("migrate", "makemigrations", "collectstatic")):
            return
        from . import views
        views.start_scheduler()
