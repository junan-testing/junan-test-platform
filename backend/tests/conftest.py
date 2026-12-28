"""Django 测试 harness：临时 SQLite + migrate 一次，每条测试 flush 后建管理员。
ApiClient 包装 Django test Client，接口与旧 FastAPI TestClient 接近
（.get/.post/.put/.delete(json=, files=, headers=)，响应 .json()/.status_code）。"""
import io
import json
import os

os.environ.setdefault("DATABASE_URL", "sqlite:////tmp/junan_test_platform_django.db")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DISABLE_SCHEDULER", "1")

import django  # noqa: E402
django.setup()

from django.core.management import call_command  # noqa: E402
call_command("migrate", run_syncdb=True, verbosity=0)

import pytest  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import Client  # noqa: E402

from core.models import Project, ProjectMember, UserProfile  # noqa: E402
from core.views import _issue_token  # noqa: E402

User = get_user_model()


class Resp:
    def __init__(self, response):
        self._r = response
        self.status_code = response.status_code
        self.content = response.content
        self.headers = {k.lower(): v for k, v in response.headers.items()}

    @property
    def text(self):
        return self.content.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content.decode("utf-8"))


class ApiClient:
    def __init__(self, token=None):
        self._client = Client()
        self.token = token

    def _headers(self, headers):
        merged = {}
        if self.token:
            merged["HTTP_AUTHORIZATION"] = f"Bearer {self.token}"
        for k, v in (headers or {}).items():
            merged["HTTP_" + k.upper().replace("-", "_")] = v
        return merged

    def request(self, method, path, json_body=None, files=None, headers=None):
        kwargs = self._headers(headers)
        if files:
            data = {}
            for field, spec in files.items():
                name, content = spec[0], spec[1]
                if hasattr(content, "read"):
                    content = content.read()
                data[field] = SimpleUploadedFile(name, content)
            return Resp(getattr(self._client, method)(path, data=data, **kwargs))
        if json_body is not None:
            return Resp(getattr(self._client, method)(
                path, data=json.dumps(json_body),
                content_type="application/json", **kwargs))
        return Resp(getattr(self._client, method)(path, **kwargs))

    def get(self, path, headers=None):
        return self.request("get", path, headers=headers)

    def post(self, path, json=None, files=None, headers=None):
        return self.request("post", path, json_body=json, files=files,
                            headers=headers)

    def put(self, path, json=None, headers=None):
        return self.request("put", path, json_body=json, headers=headers)

    def delete(self, path, headers=None):
        return self.request("delete", path, headers=headers)


def make_user(username, role="editor", password="test-pass-123", superuser=False):
    if superuser:
        user = User.objects.create_superuser(username=username, password=password)
    else:
        user = User.objects.create_user(username=username, password=password)
    UserProfile.objects.create(user=user, role=role)
    return user, ApiClient(_issue_token(user))


@pytest.fixture()
def client():
    """管理员客户端（全局 admin，默认项目成员）。"""
    call_command("flush", verbosity=0, interactive=False)
    user, api = make_user("admin", role="admin", superuser=True)
    project, _ = Project.objects.get_or_create(name="默认项目")
    ProjectMember.objects.create(project=project, user=user, role="admin")
    api.user = user
    api.project = project
    return api


@pytest.fixture()
def anon_client():
    call_command("flush", verbosity=0, interactive=False)
    return ApiClient()
