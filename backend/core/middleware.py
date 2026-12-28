"""CORS（开发期前端跨端口）与 Token 认证中间件。

选 Token 而非 Session：前后端分离部署（Vite dev / 静态托管 / CI 调用），
Authorization: Bearer 免 CSRF 与跨域 Cookie 问题；代价是前端需保管 token，
故库里只存哈希、登出即撤销、密码修改后旧 token 全部失效。
Django Admin 仍走 Session 登录。
"""
import hashlib

from django.http import JsonResponse
from django.utils import timezone

# 无需登录的路径前缀：健康检查、登录/首个管理员创建、CI（自带 token 校验）、
# 内置 Mock（被测系统调用）、Admin（Session）、静态与前端页面
PUBLIC_PREFIXES = ("/api/health", "/api/auth/login", "/api/auth/bootstrap",
                   "/api/auth/status", "/api/ci/run", "/mock/", "/admin/",
                   "/static/")


class CorsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "OPTIONS":
            response = JsonResponse({})
        else:
            response = self.get_response(request)
        response["Access-Control-Allow-Origin"] = "*"
        response["Access-Control-Allow-Headers"] = "Authorization, Content-Type, X-CI-Token"
        response["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, PATCH, OPTIONS"
        return response


class TokenAuthMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if path.startswith("/api/") and not path.startswith(PUBLIC_PREFIXES):
            user = self._user_from_token(request)
            if user is None:
                return JsonResponse({"detail": "未登录或登录已失效，请重新登录"},
                                    status=401)
            request.user = user
        return self.get_response(request)

    @staticmethod
    def _user_from_token(request):
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        elif "/screenshots/" in request.path:
            # <img> 无法带 Authorization 头，仅截图路径允许 query token
            token = request.GET.get("token", "")
        else:
            return None
        if not token:
            return None
        from .models import ApiToken
        row = (ApiToken.objects.select_related("user")
               .filter(key_hash=hashlib.sha256(token.encode()).hexdigest()).first())
        if not row or not row.user.is_active:
            return None
        if not row.last_used_at or (timezone.now() - row.last_used_at).total_seconds() > 300:
            row.last_used_at = timezone.now()
            row.save(update_fields=["last_used_at"])
        request.api_token = row
        return row.user
