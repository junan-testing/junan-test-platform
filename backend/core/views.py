"""API views（纯 Django JsonResponse，不引 DRF：响应结构沿用 FastAPI 版自定义
dict，DRF serializer 反而要多维护一层；少一个依赖、行为完全可控）。

路径与响应结构与 FastAPI 版兼容 /api/...；新增登录/用户/项目成员接口。
权限：全局角色 admin/editor/readonly + 项目成员角色；非全局管理员只能访问
自己加入的项目。仅查看的账号可查看与导出，编辑者可维护与执行，管理员管用户与平台配置。
"""
import ast
import copy
import hashlib
import json
import os
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import close_old_connections, transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.utils import timezone as dj_timezone
from django.views.decorators.csrf import csrf_exempt

from app.excel_io import (API_FIELDS, KEYWORD_INFO, LOCATOR_ORDER, LOCATORS,
                          METHOD_ORDER, METHODS, UI_FIELDS, build_workbook,
                          parse_workbook, template_workbook,
                          validate_sql_pair)
from app.allure_report import (allure_cli, allure_results_zip,
                               generate_allure_report, redact_text,
                               write_allure_results)
from app.datasources import parse_ds_prefix, preview as ds_preview
from app.code_tools import make_callable, run_code_tool, validate_code
from app.easy_fill import assemble_easy
from app.field_guide import FIELD_GUIDE
from app.notify import MASK, make_summary, mask_webhook, send_notifications
from app.report import (assertion_results, build_html_report, failure_reason,
                        report_summary, run_stats, slow_top)
from app.runner import _jsonable, run_api_case, run_api_case_detailed
from app.scheduler import next_run as cron_next_run
from app.ui_runner import run_ui_case

from .models import (ROLE_ADMIN, ROLE_EDITOR, ROLE_LEVEL, ROLE_READONLY, ApiCase,
                     CaseIdCounter, DataSource,
                     ApiToken, Environment, GlobalVariable, MockRule, NotifyConfig,
                     OperationLog, PlatformConfig, Project, ProjectMember,
                     ReportShare, Run,
                     AssertionTemplate, CaseTemplate, CodeTool, CodeToolKind, Keyword, RunResult, Schedule, Suite,
                     UiCase, UiStep, UserProfile)

User = get_user_model()
SCREENSHOT_DIR = settings.SCREENSHOT_DIR
ALLURE_DIR = settings.ALLURE_DIR
PLATFORM_BASE_URL = settings.PLATFORM_BASE_URL


def err(message, status=400, field=None, **extra):
    """统一错误响应：detail 中文说明；field 指出出错字段（前端可定位标红）。"""
    payload = {"detail": message}
    if field:
        payload["field"] = field
    payload.update(extra)
    return JsonResponse(payload, status=status)


def body_of(request):
    if not request.body:
        return {}
    try:
        data = json.loads(request.body.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


def int_param(request, name):
    raw = request.GET.get(name)
    if raw in (None, ""):
        return None
    try:
        return int(raw)
    except ValueError:
        return None


# --- 权限 -----------------------------------------------------------------------
def global_role(user):
    if not user or not user.is_authenticated:
        return None
    if user.is_superuser:
        return ROLE_ADMIN
    profile = getattr(user, "profile", None)
    return profile.role if profile else ROLE_EDITOR


def effective_level(user, project):
    """0 无权 / 1 查看 / 2 编辑 / 3 管理。全局管理员全项目管理；
    其余以项目成员角色为准，全局查看角色在项目里也只能查看。"""
    role = global_role(user)
    if role == ROLE_ADMIN:
        return 3
    if role is None or project is None:
        return 0
    member = ProjectMember.objects.filter(project=project, user=user).first()
    if not member:
        return 0
    level = ROLE_LEVEL.get(member.role, 1)
    if role == ROLE_READONLY:
        level = min(level, 1)
    return level


def default_project():
    p, _ = Project.objects.get_or_create(name="默认项目")
    return p


def resolve_project(request, project_id, level=1):
    """返回 (project, error_response)。project_id 为空取默认项目（兼容旧调用）。"""
    if project_id:
        p = Project.objects.filter(id=project_id).first()
        if not p:
            return None, err("项目不存在", 404)
    else:
        p = default_project()
    if effective_level(request.user, p) < level:
        return None, err("无权访问该项目（请联系管理员把你加入项目成员）", 403)
    return p, None


def require_global_admin(request):
    if global_role(request.user) != ROLE_ADMIN:
        return err("仅管理员可操作", 403)
    return None


def op_log(project_id, entity_type, entity_id, entity_name, action, detail="", actor=""):
    OperationLog.objects.create(
        project_id=project_id, entity_type=entity_type,
        entity_id=str(entity_id or ""), entity_name=str(entity_name or "")[:300],
        action=action, detail=str(detail or "")[:1000], actor=actor or "")


def actor_of(request):
    user = getattr(request, "user", None)
    return user.username if user and user.is_authenticated else ""


# --- 通用字段校验（错误中文指出字段，不静默改名/改值） -------------------------------
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_HOST_RE = re.compile(r"^[A-Za-z0-9._\-]+$")


def _int_value(value):
    """int 或数字字符串 -> int；布尔/浮点/其他 -> None。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
        return int(value.strip())
    return None


def _check_port(value, label, lo=1, hi=65535, field=None):
    """返回 (int值, error_response)。"""
    port = _int_value(value)
    if port is None or not lo <= port <= hi:
        return None, err(f"{label} 应为 {lo}~{hi} 的整数，实际为 {value!r}，"
                         "请改成如 3306", 422, field=field)
    return port, None


def _check_http_url(value, label, allow_builtin=False, field=None):
    """空放行；非空须 http(s) URL（mock_url 另可 builtin）。返回 error 或 None。"""
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    if allow_builtin and text in ("builtin", "/mock"):
        return None
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc \
            or any(ch.isspace() for ch in text):
        hint = "，或填 builtin 使用平台内置 Mock" if allow_builtin else ""
        return err(f"{label} 应填 http(s):// 开头的完整地址{hint}，"
                   f"实际为 {value!r}，请改成如 https://example.com", 422,
                   field=field)
    return None


def _check_host(value, label, field=None):
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    if "://" in text or not _HOST_RE.fullmatch(text) or ".." in text:
        return err(f"{label} 应填主机名或 IP（不要带 http:// 和端口），"
                   f"实际为 {value!r}，请改成如 smtp.example.com 或 127.0.0.1",
                   422, field=field)
    return None


def _check_email(value, label, field=None):
    text = "" if value is None else str(value).strip()
    if text and not _EMAIL_RE.fullmatch(text):
        return err(f"{label} 应填邮箱地址，实际为 {value!r}，"
                   "请改成如 name@example.com", 422, field=field)
    return None


def _check_email_list(value, label, field=None):
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    for item in re.split(r"[,;，；\s]+", text):
        if item and not _EMAIL_RE.fullmatch(item):
            return err(f"{label} 里有不合法的邮箱：{item!r}，"
                       "多个收件人用逗号分隔，如 a@example.com,b@example.com",
                       422, field=field)
    return None


# --- 用例保存校验与警告（第2轮盲审 D-1/D-2/D-3/D-5/D-7/D-9、附录 P-2） -------------
_VAR_REF_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)")
_FUNC_REF_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def _validate_api_case_fields(fields, changed=None):
    """接口地址/JSON 请求体硬校验。changed 给定时只验改过的字段，
    存量旧写法（如函数调用单元格）不因改标题被误拦。"""
    fields = fields or {}

    def want(key):
        return changed is None or key in changed

    if want("path"):
        path = fields.get("path")
        if path not in (None, ""):
            if not isinstance(path, str) or any(
                    ch.isspace() or ord(ch) < 32 for ch in path) \
                    or "\\" in path or "://" in path \
                    or re.search(r"%(?![0-9A-Fa-f]{2})", path):
                return err(
                    f"接口地址（path）格式不对：{path!r}。不能含空格或非法字符，"
                    "也不要填完整网址（域名在环境 base_url 里配），"
                    "请只填路径如 /auth/login，引用变量可写 /login/{{tenant}}",
                    422, field="path")
    if want("method"):
        method = fields.get("method")
        if method not in (None, "") and str(method).strip().lower() not in METHODS:
            return err(f"请求方式（method）只能是 {'/'.join(METHOD_ORDER)}，"
                       f"实际为 {method!r}", 422, field="method")
    if changed is None or {"sql_check", "sql_expected"} & changed:
        sql_errors = validate_sql_pair(fields)
        if sql_errors:
            return err(sql_errors[0][1], 422, field=sql_errors[0][0])
    if want("json"):
        value = fields.get("json")
        if value not in (None, "") and not isinstance(value, (dict, list)):
            if not isinstance(value, str):
                return err("JSON 请求体（json）应填 JSON 文本，"
                           '如 {"username": "admin"}', 422, field="json")
            text = value.strip()
            if text:
                # 模板占位先换成 0 再解析：{{token}} / {{函数()}} 本身合法
                candidate = re.sub(r"\{\{.*?\}\}", "0", text, flags=re.S)
                detail = ""
                for parser in (json.loads, ast.literal_eval):
                    try:
                        parser(candidate)
                        detail = None
                        break
                    except json.JSONDecodeError as exc:
                        detail = f"第 {exc.lineno} 行第 {exc.colno} 列附近解析失败"
                    except (ValueError, SyntaxError):
                        detail = detail or "解析失败"
                if detail:
                    return err(
                        f"JSON 请求体（json）格式不对：{detail}，"
                        '请检查逗号和引号，如 {"username": "admin"}',
                        422, field="json")
    return None


def _validate_easy_rows(easy):
    """傻瓜式行校验：空期望断言不静默丢弃（D-5）；显式数字类型须是数字（D-6）。"""
    if not isinstance(easy, dict):
        return None
    for i, row in enumerate(easy.get("assertions") or []):
        if not isinstance(row, dict):
            continue
        typ = str(row.get("type") or "").strip()
        field = str(row.get("field") or "").strip()
        if typ == "sql_contains":
            if str(row.get("sql") or "").strip() and not str(
                    row.get("expected") or "").strip():
                return err(f"第 {i + 1} 条断言（SQL 包含）期望值不能为空，"
                           "请填期望包含的文字，或删掉这条断言",
                           422, field="assertions")
            continue
        if not typ and not field:
            continue  # 全空占位行不算断言
        if typ == "field_equals" and not field:
            return err(f"第 {i + 1} 条字段断言还没选字段，"
                       "请选要校验的字段，或删掉这条断言",
                       422, field="assertions")
        value = row.get("value")
        if value is None or str(value).strip() == "":
            return err(f"第 {i + 1} 条断言期望值不能为空，"
                       "请填期望值，或删掉这条断言（空期望不会被悄悄忽略）",
                       422, field="assertions")
    for i, row in enumerate(easy.get("sql_assertions") or []):
        if isinstance(row, dict) and str(row.get("sql") or "").strip() \
                and not str(row.get("expected") or "").strip():
            return err(f"第 {i + 1} 条 SQL 断言期望值不能为空，"
                       "请填期望包含的文字，或删掉这条断言",
                       422, field="sql_assertions")
    for key, label in (("headers", "请求头"), ("params", "url参数"),
                       ("data", "data参数")):
        for i, row in enumerate(easy.get(key) or []):
            if isinstance(row, dict) and row.get("type") == "number":
                value = row.get("value")
                try:
                    float(str(value).strip())
                except (TypeError, ValueError):
                    return err(f"{label}第 {i + 1} 行选了数字类型，"
                               f"值 {value!r} 不是数字；要按文字发送"
                               "（如验证码）请选字符串类型",
                               422, field=key)
    return None


def _template_refs(value, variables=None, functions=None):
    variables = set() if variables is None else variables
    functions = set() if functions is None else functions
    if isinstance(value, str):
        functions.update(_FUNC_REF_RE.findall(value))
        variables.update(_VAR_REF_RE.findall(value))
    elif isinstance(value, dict):
        for item in value.values():
            _template_refs(item, variables, functions)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _template_refs(item, variables, functions)
    return variables, functions


def _source_summary(name, extractors, defined):
    """变量来源一句话（D-7）：多来源明示覆盖规则，未定义明示原样发出。"""
    parts = []
    if extractors:
        parts.append("由" + "、".join(
            f"{e.get('case_uid', '')}「{e.get('title', '')}」"
            for e in extractors) + "提取")
    if defined:
        parts.append("变量管理里有" + "、".join(
            "全局定义" if d.get("scope") != "env"
            else f"环境「{d.get('env_name', '')}」定义"
            for d in defined))
    if not parts:
        return (f"{name} 未定义：没有用例提取它、变量管理里也没有，"
                "运行时会原样发出")
    summary = f"{name} " + "；".join(parts)
    if len(extractors) > 1 or (extractors and defined):
        summary += "；多个来源时运行时按执行顺序后提取的覆盖先提取的（并行不保证顺序）"
    return summary


def _case_warnings(project_id, kind, fields, steps=None, exclude_id=None):
    """保存警告（不阻止保存，响应 warnings 返回 + 操作日志留痕）：
    未定义变量/函数、停用函数、变量多来源、标题重名。"""
    fields = fields or {}
    variables, functions = _template_refs(fields)
    for step in steps or []:
        _template_refs((step or {}).get("fields") or step, variables, functions)
    variables -= functions
    refs = _variable_references(project_id)
    defined = {}
    for v in GlobalVariable.objects.filter(project_id=project_id):
        defined.setdefault(v.name, []).append(
            {"scope": v.scope or "global", "env_name": v.env_name or ""})
    tools = {t.name: t.enabled
             for t in CodeTool.objects.filter(project_id=project_id)}
    own_extracts = set()
    for key in ("jsonExData", "sqlExData", "reExData"):
        own_extracts.update(_dict_keys_of(fields.get(key)))
    warnings = []
    for name in sorted(variables):
        extractors, seen = [], set()
        for entry in refs.get(name, []):
            if entry.get("usage") == "提取目标" \
                    and entry.get("case_uid") not in seen:
                seen.add(entry.get("case_uid"))
                extractors.append(entry)
        if name in own_extracts and not any(
                e.get("title") == (fields.get("title") or "")
                for e in extractors):
            extractors.append({"kind": kind, "case_uid": fields.get("id") or "",
                               "title": fields.get("title") or "本用例",
                               "where": "提取", "usage": "提取目标"})
        if name not in defined and not extractors:
            warnings.append({
                "type": "undefined_variable", "name": name, "field": "variables",
                "message": _source_summary(name, [], [])})
        elif len(extractors) > 1 or (extractors and name in defined):
            warnings.append({
                "type": "multi_source_variable", "name": name,
                "field": "variables", "sources": extractors,
                "defined": defined.get(name, []),
                "message": _source_summary(name, extractors,
                                            defined.get(name, []))})
    for name in sorted(functions):
        if name not in tools:
            warnings.append({
                "type": "undefined_function", "name": name, "field": "variables",
                "message": f"函数 {name} 未定义：自定义工具函数里没有这个函数，"
                           "运行时会失败，请先到工具 → 自定义工具函数里新建或改引用"})
        elif not tools[name]:
            warnings.append({
                "type": "disabled_function", "name": name, "field": "variables",
                "message": f"函数 {name} 已停用：引用它的用例运行时会失败，"
                           "请到工具 → 自定义工具函数里启用或改引用"})
    title = str(fields.get("title") or "").strip()
    if title:
        model = ApiCase if kind == "api" else UiCase
        dup = [c.case_uid for c in model.objects.filter(project_id=project_id)
               if c.id != exclude_id
               and str((c.fields or {}).get("title") or "").strip() == title]
        if dup:
            warnings.append({
                "type": "duplicate_title", "name": title, "field": "title",
                "case_uids": dup,
                "message": f"标题「{title}」与已有用例 {'、'.join(dup)} 重名，"
                           "报告和列表里容易分不清，建议改个能区分的标题"})
    return warnings


def _warnings_detail(warnings):
    return ("保存警告：" + "；".join(w["message"] for w in warnings)
            if warnings else "")


def project_out(p, user=None):
    my_role = None
    if user is not None:
        level = effective_level(user, p)
        my_role = {3: ROLE_ADMIN, 2: ROLE_EDITOR, 1: ROLE_READONLY}.get(level)
    return {"id": p.id, "name": p.name, "description": p.description or "",
            "my_role": my_role,
            "created_at": p.created_at.isoformat() if p.created_at else None}


def api_out(c):
    return {"id": c.id, "project_id": c.project_id, "case_uid": c.case_uid,
            "sheet": c.sheet, "fields": c.fields, "sort_order": c.row_order,
            "version": getattr(c, "version", 1)}


def ui_out(c):
    return {"id": c.id, "project_id": c.project_id, "case_uid": c.case_uid,
            "sheet": c.sheet, "fields": c.fields, "sort_order": c.row_order,
            "version": getattr(c, "version", 1),
            "steps": [{"id": s.id, "fields": s.fields} for s in c.steps.all()]}


DS_FIELDS = ("name", "purpose", "db_type", "host", "port", "db_name",
             "username", "password", "is_default", "sort_order",
             "shard_enabled", "logical_name", "shard_strategy", "shard_field",
             "shard_count", "shard_range_size", "table_template", "db_template")


def ds_out(d):
    out = {"id": d.id, "environment_id": d.environment_id}
    for k in DS_FIELDS:
        out[k] = "******" if (k == "password" and d.password) else getattr(d, k)
    return out


def ensure_datasources(e):
    """存量单库（seed/旧备份直写 env 字段）懒迁移为默认数据源，不丢配置。"""
    if e.id and not e.datasources.exists() and (e.db_host or e.db_name or e.db_user):
        DataSource.objects.create(
            environment=e, name="主库", purpose="主库", db_type="mysql",
            host=e.db_host or "", port=e.db_port or 3306,
            db_name=e.db_name or "", username=e.db_user or "",
            password=e.db_password or "", is_default=True)
    return list(e.datasources.all()) if e.id else []


def _sync_env_legacy(e):
    """默认数据源镜像回 env 旧字段（兼容旧接口/旧测试口径）。"""
    d = e.datasources.filter(is_default=True).first() or e.datasources.first()
    if d:
        e.db_host, e.db_port = d.host, d.port
        e.db_name, e.db_user, e.db_password = d.db_name, d.username, d.password
        e.save(update_fields=["db_host", "db_port", "db_name", "db_user",
                              "db_password"])


def env_out(e):
    sources = ensure_datasources(e)
    return {"id": e.id, "project_id": e.project_id, "name": e.name,
            "base_url": e.base_url, "mock_url": e.mock_url,
            "db_host": e.db_host, "db_port": e.db_port, "db_name": e.db_name,
            "db_user": e.db_user, "db_password": "******" if e.db_password else "",
            "datasources": [ds_out(d) for d in sources]}


def in_project_qs(model, p):
    """项目过滤；默认项目同时包含 project 为空的存量行（迁移前旧数据）。"""
    if p.name == "默认项目":
        return model.objects.filter(Q(project=p) | Q(project__isnull=True))
    return model.objects.filter(project=p)


# --- 认证与用户管理 ---------------------------------------------------------------
def user_out(user):
    memberships = (ProjectMember.objects.filter(user=user)
                   .select_related("project").order_by("project_id"))
    projects = [{"project_id": m.project_id, "project_name": m.project.name,
                 "role": m.role} for m in memberships]
    return {"id": user.id, "username": user.username, "email": user.email or "",
            "role": global_role(user), "is_active": user.is_active,
            "is_superuser": user.is_superuser,
            "projects": projects,
            "project_ids": [p["project_id"] for p in projects],
            "date_joined": user.date_joined.isoformat() if user.date_joined else None}


def _active_admin_ids():
    return {u.id for u in User.objects.filter(is_active=True)
            if global_role(u) == ROLE_ADMIN}


def _issue_token(user):
    token = secrets.token_urlsafe(32)
    ApiToken.objects.create(user=user,
                            key_hash=hashlib.sha256(token.encode()).hexdigest())
    return token


@csrf_exempt
def auth_status(request):
    return JsonResponse({"has_users": User.objects.exists()})


@csrf_exempt
def auth_bootstrap(request):
    """首个管理员创建：仅当系统无任何用户时可用（之后走用户管理）。"""
    if request.method != "POST":
        return err("方法不允许", 405)
    if User.objects.exists():
        return err("系统已有用户，请直接登录；新用户由管理员在用户管理中创建", 409)
    data = body_of(request)
    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "")
    if not username or not password:
        return err("用户名与密码不能为空", 422)
    try:
        validate_password(password)
    except ValidationError as exc:
        return err("；".join(exc.messages), 422)
    user = User.objects.create_superuser(username=username, password=password)
    UserProfile.objects.create(user=user, role=ROLE_ADMIN)
    p = default_project()
    ProjectMember.objects.get_or_create(project=p, user=user,
                                        defaults={"role": ROLE_ADMIN})
    return JsonResponse({"token": _issue_token(user), "user": user_out(user)})


@csrf_exempt
def auth_login(request):
    if request.method != "POST":
        return err("方法不允许", 405)
    data = body_of(request)
    user = authenticate(username=str(data.get("username") or ""),
                        password=str(data.get("password") or ""))
    if user is None or not user.is_active:
        return err("用户名或密码不正确", 401)
    return JsonResponse({"token": _issue_token(user), "user": user_out(user)})


@csrf_exempt
def auth_logout(request):
    token_row = getattr(request, "api_token", None)
    if token_row:
        token_row.delete()
    return JsonResponse({"ok": True})


@csrf_exempt
def auth_me(request):
    return JsonResponse({"user": user_out(request.user)})


@csrf_exempt
def auth_change_password(request):
    if request.method != "POST":
        return err("方法不允许", 405)
    data = body_of(request)
    user = request.user
    if not user.check_password(str(data.get("old_password") or "")):
        return err("原密码不正确", 422)
    new_password = str(data.get("new_password") or "")
    try:
        validate_password(new_password, user)
    except ValidationError as exc:
        return err("；".join(exc.messages), 422)
    user.set_password(new_password)
    user.save()
    ApiToken.objects.filter(user=user).delete()  # 改密后旧 token 全部失效
    return JsonResponse({"token": _issue_token(user), "user": user_out(user)})


@csrf_exempt
def users_view(request):
    """用户管理（管理员）：列表 / 创建。"""
    denied = require_global_admin(request)
    if denied:
        return denied
    if request.method == "GET":
        return JsonResponse([user_out(u) for u in User.objects.order_by("id")],
                            safe=False)
    if request.method == "POST":
        data = body_of(request)
        username = str(data.get("username") or "").strip()
        password = str(data.get("password") or "")
        role = data.get("role") or ROLE_EDITOR
        if role not in ROLE_LEVEL:
            return err("role（全局角色）只能是 admin/editor/readonly", 422)
        if not username or not password:
            return err("用户名与密码不能为空", 422)
        bad = _check_email(data.get("email"), "email（邮箱）")
        if bad:
            return bad
        # 可选加入指定项目：project_id + project_role（不填 project_role 用 role）
        project = None
        project_role = data.get("project_role") or role
        if data.get("project_id") not in (None, ""):
            project = Project.objects.filter(id=data.get("project_id")).first()
            if not project:
                return err(f"project_id 指定的项目不存在：{data.get('project_id')!r}，"
                           "请确认项目 id 后重试", 404)
            if project_role not in ROLE_LEVEL:
                return err("project_role（项目内角色）只能是 "
                           "admin/editor/readonly", 422)
        if User.objects.filter(username=username).exists():
            return err(f"用户 {username} 已存在", 409)
        try:
            validate_password(password)
        except ValidationError as exc:
            return err("；".join(exc.messages), 422)
        with transaction.atomic():
            user = User.objects.create_user(
                username=username, password=password,
                email=str(data.get("email") or "").strip())
            UserProfile.objects.create(user=user, role=role)
            if project is not None:
                ProjectMember.objects.create(project=project, user=user,
                                             role=project_role)
        op_log(None, "user", user.id, user.username, "create",
               f"role={role}" + (f"，加入项目「{project.name}」"
                                  f"（{project_role}）" if project else ""),
               actor=actor_of(request))
        out = user_out(user)
        if project is not None:
            out["project_id"] = project.id
            out["project_role"] = project_role
        return JsonResponse(out)
    return err("方法不允许", 405)


@csrf_exempt
def user_detail(request, user_id):
    denied = require_global_admin(request)
    if denied:
        return denied
    user = User.objects.filter(id=user_id).first()
    if not user:
        return err("用户不存在", 404)
    if request.method == "PUT":
        data = body_of(request)
        old_role, old_active = global_role(user), bool(user.is_active)
        # 乐观校验（防两人同时改互相覆盖）：传了期望值就必须与当前一致
        if "expected_role" in data and data["expected_role"] != old_role:
            return err(f"用户角色已被他人修改：当前为 {old_role}，"
                       f"你打开页面时为 {data['expected_role']}，"
                       "请刷新后确认再改", 409)
        if "expected_is_active" in data and \
                bool(data["expected_is_active"]) != old_active:
            return err("用户启用状态已被他人修改：当前为"
                       f"{'启用' if old_active else '停用'}，请刷新后确认再改", 409)
        role = data.get("role")
        if role is not None and role not in ROLE_LEVEL:
            return err("role 只能是 admin/editor/readonly", 422)
        if "is_active" in data and not isinstance(data["is_active"], bool):
            return err("is_active（是否启用）应填 true/false", 422)
        if "email" in data:
            bad = _check_email(data.get("email"), "email（邮箱）")
            if bad:
                return bad
        if data.get("password"):
            try:
                validate_password(str(data["password"]), user)
            except ValidationError as exc:
                return err("；".join(exc.messages), 422)
        demoting = role is not None and role != ROLE_ADMIN \
            and old_role == ROLE_ADMIN
        deactivating = data.get("is_active") is False and old_active
        if demoting or deactivating:
            last_admin = _active_admin_ids() <= {user.id}
            if user.id == request.user.id:
                if last_admin:
                    return err("不能降级/停用最后一个管理员：请先把其他用户"
                               "设为管理员，再改这个账号", 422)
                return err("不能把自己的管理员角色降级" if demoting
                           else "不能停用自己", 422)
            if last_admin:
                return err("不能降级/停用最后一个管理员：请先把其他用户"
                           "设为管理员，再改这个账号", 409)
        with transaction.atomic():
            if role is not None:
                UserProfile.objects.update_or_create(
                    user=user, defaults={"role": role})
            if "is_active" in data:
                user.is_active = data["is_active"]
            if data.get("password"):
                user.set_password(str(data["password"]))
                ApiToken.objects.filter(user=user).delete()
            if "email" in data:
                user.email = str(data.get("email") or "").strip()
            user.save()
        user._state.fields_cache.pop("profile", None)  # 角色刚改，清关系缓存
        if role is not None and role != old_role:
            op_log(None, "user", user.id, user.username, "role_change",
                   f"全局角色 {old_role} -> {role}", actor=actor_of(request))
        if "is_active" in data and bool(data["is_active"]) != old_active:
            op_log(None, "user", user.id, user.username, "update",
                   f"启用状态 {'启用' if old_active else '停用'} -> "
                   f"{'启用' if data['is_active'] else '停用'}",
                   actor=actor_of(request))
        return JsonResponse(user_out(user))
    if request.method == "DELETE":
        last_admin = _active_admin_ids() <= {user.id} \
            and global_role(user) == ROLE_ADMIN and user.is_active
        if user.id == request.user.id:
            if last_admin:
                return err("不能删除最后一个管理员：请先把其他用户设为管理员，"
                           "再删这个账号", 422)
            return err("不能删除自己", 422)
        if last_admin:
            return err("不能删除最后一个管理员：请先把其他用户设为管理员，"
                       "再删这个账号", 409)
        username = user.username
        user.delete()
        op_log(None, "user", user_id, username, "delete",
               actor=actor_of(request))
        return JsonResponse({"ok": True})
    return err("方法不允许", 405)


# --- 项目与成员 -------------------------------------------------------------------
@csrf_exempt
def projects_view(request):
    if request.method == "GET":
        default_project()
        if global_role(request.user) == ROLE_ADMIN:
            projects = Project.objects.order_by("id")
        else:
            projects = Project.objects.filter(
                members__user=request.user).distinct().order_by("id")
        return JsonResponse([project_out(p, request.user) for p in projects],
                            safe=False)
    if request.method == "POST":
        if global_role(request.user) == ROLE_READONLY:
            return err("当前账号只能查看，不能创建项目", 403)
        data = body_of(request)
        name = str(data.get("name") or "").strip()
        if not name:
            return err("项目名不能为空", 422)
        if Project.objects.filter(name=name).exists():
            return err(f"项目「{name}」已存在", 409)
        p = Project.objects.create(name=name,
                                   description=str(data.get("description") or ""))
        ProjectMember.objects.create(project=p, user=request.user, role=ROLE_ADMIN)
        op_log(p.id, "project", p.id, p.name, "create", actor=actor_of(request))
        return JsonResponse(project_out(p, request.user))
    return err("方法不允许", 405)


@csrf_exempt
def project_detail(request, project_id):
    p, denied = resolve_project(request, project_id, level=3)
    if denied:
        return denied
    if request.method == "PUT":
        data = body_of(request)
        name = str(data.get("name") or "").strip()
        if not name:
            return err("项目名不能为空", 422)
        if Project.objects.filter(name=name).exclude(id=project_id).exists():
            return err(f"项目「{name}」已存在", 409)
        p.name = name
        p.description = str(data.get("description") or "")
        p.save()
        op_log(p.id, "project", p.id, p.name, "update", actor=actor_of(request))
        return JsonResponse(project_out(p, request.user))
    if request.method == "DELETE":
        if p.name == "默认项目":
            return err("默认项目不能删除", 409)
        counts = {"接口用例": ApiCase.objects.filter(project=p).count(),
                  "UI用例": UiCase.objects.filter(project=p).count(),
                  "环境": Environment.objects.filter(project=p).count(),
                  "套件": Suite.objects.filter(project=p).count(),
                  "变量": GlobalVariable.objects.filter(project=p).count(),
                  "Mock规则": MockRule.objects.filter(project=p).count()}
        nonempty = {k: v for k, v in counts.items() if v}
        if nonempty:
            return err("项目下还有数据，不能删除："
                       + "、".join(f"{k} {v} 条" for k, v in nonempty.items())
                       + "。请先清空或导出备份。", 409)
        op_log(None, "project", p.id, p.name, "delete", actor=actor_of(request))
        p.delete()
        return JsonResponse({"ok": True})
    return err("方法不允许", 405)


@csrf_exempt
def project_members(request, project_id):
    """项目成员：查看需项目查看权限以上；增删改需项目管理员（或全局管理员）。"""
    if request.method == "GET":
        p, denied = resolve_project(request, project_id, level=1)
        if denied:
            return denied
        rows = ProjectMember.objects.filter(project=p).select_related("user")
        return JsonResponse([{"id": m.id, "user_id": m.user_id,
                              "username": m.user.username, "role": m.role,
                              "global_role": global_role(m.user)} for m in rows],
                            safe=False)
    p, denied = resolve_project(request, project_id, level=3)
    if denied:
        return denied
    if request.method == "POST":
        data = body_of(request)
        user = User.objects.filter(id=data.get("user_id")).first()
        if not user:
            return err("用户不存在", 404)
        role = data.get("role") or ROLE_EDITOR
        if role not in ROLE_LEVEL:
            return err("role 只能是 admin/editor/readonly", 422)
        member, created = ProjectMember.objects.update_or_create(
            project=p, user=user, defaults={"role": role})
        op_log(p.id, "project_member", member.id, user.username,
               "create" if created else "update", f"role={role}",
               actor=actor_of(request))
        return JsonResponse({"id": member.id, "user_id": user.id,
                             "username": user.username, "role": member.role})
    return err("方法不允许", 405)


@csrf_exempt
def project_member_detail(request, project_id, member_id):
    p, denied = resolve_project(request, project_id, level=3)
    if denied:
        return denied
    member = ProjectMember.objects.filter(id=member_id, project=p).first()
    if not member:
        return err("成员不存在", 404)
    if request.method == "DELETE":
        op_log(p.id, "project_member", member.id, member.user.username, "delete",
               actor=actor_of(request))
        member.delete()
        return JsonResponse({"ok": True})
    return err("方法不允许", 405)


# --- 工作台 / 趋势 ------------------------------------------------------------------
@csrf_exempt
def health(request):
    return JsonResponse({"ok": True})


@csrf_exempt
def dashboard(request):
    p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
    if denied:
        return denied
    runs_qs = in_project_qs(Run, p)
    env_name = request.GET.get("env_name", "")
    if env_name:
        runs_qs = runs_qs.filter(env_name=env_name)
    runs = list(runs_qs.order_by("-id")[:7])
    slow = (RunResult.objects.filter(run__in=runs_qs, duration_ms__gt=0)
            .order_by("-duration_ms")[:10])
    finished = list(runs_qs.filter(status="finished").order_by("-id")[:20])
    trend = [{"run_id": r.id, "kind": r.kind,
              "pass_rate": run_stats(r)["pass_rate"],
              "duration_ms": run_stats(r)["duration_ms"],
              "passed": r.passed, "failed": r.failed, "skipped": r.skipped,
              "created_at": r.created_at.isoformat() if r.created_at else None}
             for r in reversed(finished)]
    # 首页分布与断言统计：接口 / UI 分开算真实数据
    def _dist(cases, steps_by_case=None):
        agg = {}
        for c in cases:
            f = c.fields or {}
            feat = str(f.get("feature") or "未分模块")
            row = agg.setdefault(feat, {"feature": feat, "count": 0, "steps": 0})
            row["count"] += 1
            if steps_by_case is not None:
                row["steps"] += steps_by_case.get(c.id, 0)
        return sorted(agg.values(), key=lambda x: (-x["count"], x["feature"]))

    api_cases = list(in_project_qs(ApiCase, p))
    ui_cases = list(in_project_qs(UiCase, p).prefetch_related("steps"))
    steps_by_case = {c.id: len(c.steps.all()) for c in ui_cases}
    assert_keywords = set(Keyword.objects.filter(
        project=p, category="断言").values_list("name", flat=True)) or {
        k for k, (g, _d) in KEYWORD_INFO.items() if g == "断言"}
    api_assert_cases = sum(
        1 for c in api_cases
        if str((c.fields or {}).get("check") or "").strip()
        or str((c.fields or {}).get("expected") or "").strip())
    api_sql_cases = sum(
        1 for c in api_cases
        if str((c.fields or {}).get("sql_check") or "").strip())
    ui_assert_steps = 0
    ui_assert_cases = 0
    for c in ui_cases:
        hits = sum(1 for st in c.steps.all()
                   if (st.fields or {}).get("keyword") in assert_keywords)
        ui_assert_steps += hits
        ui_assert_cases += 1 if hits else 0
    templates = AssertionTemplate.objects.filter(project=p)
    # 计数同源（P-7）：首页/备份/各列表页都从同一批查询数，不写死种子数
    schedules = Schedule.objects.filter(suite__project=p)
    keyword_count = Keyword.objects.filter(project=p).count() \
        or len(KEYWORD_INFO)  # 预置关键字懒初始化前按预置清单计，与关键字页一致
    refs = _variable_references(p.id)
    defined = {}
    for v in GlobalVariable.objects.filter(project=p):
        defined.setdefault(v.name, []).append(
            {"scope": v.scope or "global", "env_name": v.env_name or ""})
    variable_sources = {}
    for name in sorted(set(refs) | set(defined)):
        extractors, seen = [], set()
        for entry in refs.get(name, []):
            if entry.get("usage") == "提取目标" \
                    and entry.get("case_uid") not in seen:
                seen.add(entry.get("case_uid"))
                extractors.append(entry)
        variable_sources[name] = {
            "defined": defined.get(name, []),
            "extract_sources": extractors,
            "reference_count": sum(1 for e in refs.get(name, [])
                                   if e.get("usage") == "引用"),
            "multi_source": len(extractors) > 1
            or bool(extractors and defined.get(name)),
            "source_summary": _source_summary(
                name, extractors, defined.get(name, []))}
    return JsonResponse({
        "project_id": p.id,
        "api_cases": len(api_cases),
        "ui_cases": len(ui_cases),
        "ui_steps": sum(steps_by_case.values()),
        "environments": in_project_qs(Environment, p).count(),
        "variables": in_project_qs(GlobalVariable, p).count(),
        "suites": Suite.objects.filter(project=p).count(),
        "schedules": schedules.count(),
        "schedules_enabled": schedules.filter(enabled=True).count(),
        "keywords": keyword_count,
        "assertion_templates": templates.count(),
        "case_templates": CaseTemplate.objects.filter(project=p).count(),
        "code_tools": CodeTool.objects.filter(project=p).count(),
        "mock_rules": MockRule.objects.filter(project=p).count(),
        "variable_sources": variable_sources,
        "api_module_dist": _dist(api_cases),
        "ui_module_dist": _dist(ui_cases, steps_by_case),
        "assertion_stats": {
            "api": {"templates": templates.filter(kind="api").count(),
                    "cases_with_assert": api_assert_cases,
                    "sql_cases": api_sql_cases},
            "ui": {"templates": templates.filter(kind="ui").count(),
                   "cases_with_assert": ui_assert_cases,
                   "assert_steps": ui_assert_steps}},
        "latest_run": run_out(runs[0]) if runs else None,
        "recent_runs": [run_out(r) for r in runs],
        "trend": trend,
        "slow_cases": [{"case_uid": x.case_uid, "title": x.title, "status": x.status,
                        "duration_ms": x.duration_ms, "run_id": x.run_id}
                       for x in slow]})


# --- 用例 CRUD ----------------------------------------------------------------------
@csrf_exempt
def list_api_cases(request):
    if request.method == "POST":
        return create_api_case(request)
    p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
    if denied:
        return denied
    q = request.GET.get("q", "")
    feature = request.GET.get("feature", "")
    out = []
    for c in in_project_qs(ApiCase, p).order_by("sheet", "row_order", "id"):
        f = c.fields or {}
        if feature and f.get("feature") != feature:
            continue
        if q and q not in str(f.get("title", "")) + str(f.get("path", "")) + str(f.get("feature", "")):
            continue
        out.append(api_out(c))
    return JsonResponse(out, safe=False)


@csrf_exempt
def list_ui_cases(request):
    if request.method == "POST":
        return create_ui_case(request)
    p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
    if denied:
        return denied
    q = request.GET.get("q", "")
    sheet = request.GET.get("sheet", "")
    feature = request.GET.get("feature", "")
    story = request.GET.get("story", "")
    out = []
    for c in in_project_qs(UiCase, p).order_by("sheet", "row_order", "id"):
        f = c.fields or {}
        if sheet and c.sheet != sheet:
            continue
        if feature and f.get("feature") != feature:
            continue
        if story and f.get("story") != story:
            continue
        if q and q not in (str(f.get("title", "")) + str(f.get("id", ""))
                           + str(f.get("feature", "")) + str(f.get("story", ""))):
            continue
        out.append(ui_out(c))
    return JsonResponse(out, safe=False)



# --- 用例编号：模块英文名_四位自增，永不复用 -------------------------------
MODULE_EN_MAP = {"登录": "login", "商品中心": "product", "商品": "product",
                 "基础信息管理": "basedata", "系统管理": "system",
                 "仓库": "warehouse", "库区": "warehouse_area",
                 "物料分类管理": "item_type", "物料管理": "item"}


def module_en_of(feature, provided=""):
    """模块英文名：前端新建模块时填/改；缺省按已知映射或英文 slug 取。"""
    raw = str(provided or "").strip().lower()
    raw = re.sub(r"[^a-z0-9_]+", "_", raw).strip("_")
    if raw:
        return raw
    feature = str(feature or "").strip()
    if feature in MODULE_EN_MAP:
        return MODULE_EN_MAP[feature]
    slug = re.sub(r"[^a-z0-9_]+", "_", feature.lower()).strip("_")
    return slug or "case"


def _bump_counter(project, uid):
    m = re.fullmatch(r"(.+)_(\d{4,})", str(uid or ""))
    if not m:
        return
    counter, _ = CaseIdCounter.objects.get_or_create(
        project=project, module_en=m.group(1))
    if counter.next_value <= int(m.group(2)):
        counter.next_value = int(m.group(2)) + 1
        counter.save(update_fields=["next_value"])


def allocate_case_id(project, feature, provided_en=""):
    """分配新编号：计数器只增不减，删除不回收；同时避开存量/导入编号。"""
    module_en = module_en_of(feature, provided_en)
    with transaction.atomic():
        counter, _ = CaseIdCounter.objects.select_for_update().get_or_create(
            project=project, module_en=module_en)
        n = counter.next_value
        existing = set(ApiCase.objects.filter(project=project)
                       .values_list("case_uid", flat=True)) | set(
            UiCase.objects.filter(project=project)
            .values_list("case_uid", flat=True))
        while f"{module_en}_{n:04d}" in existing:
            n += 1
        counter.next_value = n + 1
        counter.save(update_fields=["next_value"])
    return f"{module_en}_{n:04d}"


def preview_case_id(request):
    """选模块即预览将分配的编号（不占号）：与 allocate_case_id 同口径。"""
    p, denied = resolve_project(request, request.GET.get("project_id"), level=1)
    if denied:
        return denied
    module_en = module_en_of(request.GET.get("feature"),
                             request.GET.get("module_en"))
    counter = CaseIdCounter.objects.filter(
        project=p, module_en=module_en).first()
    n = counter.next_value if counter else 1
    existing = set(ApiCase.objects.filter(project=p)
                   .values_list("case_uid", flat=True)) | set(
        UiCase.objects.filter(project=p).values_list("case_uid", flat=True))
    while f"{module_en}_{n:04d}" in existing:
        n += 1
    return JsonResponse({"case_uid": f"{module_en}_{n:04d}",
                         "module_en": module_en})


@csrf_exempt
def create_api_case(request):
    data = body_of(request)
    p, denied = resolve_project(request, data.get("project_id"), level=2)
    if denied:
        return denied
    bad = _validate_easy_rows(data.get("easy"))
    if bad:
        return bad
    fields_in = assemble_easy(data.get("fields") or {}, data.get("easy"))
    bad = _validate_api_case_fields(fields_in)
    if bad:
        return bad
    # 编号按模块英文名分配，忽略传入 id
    uid = allocate_case_id(p, fields_in.get("feature"), data.get("module_en"))
    fields = {f: fields_in.get(f) for f in API_FIELDS}
    fields["id"] = uid
    # 新增无默认值：未填的业务字段保持空（开关 is_true/is_mock 按传入语义）
    c = ApiCase.objects.create(
        project=p, case_uid=uid, sheet="Sheet1",
        row_order=10000 + ApiCase.objects.filter(project=p).count(),
        fields=fields, raw={"cells": {}, "header_row": []},
        edited=[f for f in API_FIELDS if fields.get(f) is not None])
    warnings = _case_warnings(p.id, "api", fields, exclude_id=c.id)
    op_log(p.id, "api_case", c.id, fields.get("title") or uid, "create",
           _warnings_detail(warnings), actor=actor_of(request))
    return JsonResponse({**api_out(c), "warnings": warnings})


@csrf_exempt
def update_api_case(request, case_id):
    if request.method == "DELETE":
        return delete_case(request, "api", case_id)
    c = ApiCase.objects.filter(id=case_id).first()
    if not c:
        return err("用例不存在", 404)
    _, denied = resolve_project(request, c.project_id, level=2)
    if denied:
        return denied
    _data = body_of(request)
    bad = _validate_easy_rows(_data.get("easy"))
    if bad:
        return bad
    fields_in = assemble_easy({**(c.fields or {}), **(_data.get("fields") or {})},
                              _data.get("easy"))
    fields_in["id"] = c.case_uid  # 编辑保留原编号
    changed = {k for k in ("path", "json", "method", "sql_check",
                           "sql_expected")
               if k in (_data.get("fields") or {})
               and fields_in.get(k) != (c.fields or {}).get(k)}
    bad = _validate_api_case_fields(fields_in, changed=changed)
    if bad:
        return bad
    edited = set(c.edited or [])
    new_fields = dict(c.fields or {})
    for k, v in fields_in.items():
        if k in API_FIELDS and new_fields.get(k) != v:
            new_fields[k] = v
            edited.add(k)
    c.fields = new_fields
    c.edited = sorted(edited)
    c.version = (c.version or 1) + 1
    c.save()
    warnings = _case_warnings(c.project_id, "api", new_fields, exclude_id=c.id)
    op_log(c.project_id, "api_case", c.id, new_fields.get("title") or c.case_uid,
           "update", _warnings_detail(warnings), actor=actor_of(request))
    return JsonResponse({**api_out(c), "warnings": warnings})


@csrf_exempt
def create_ui_case(request):
    data = body_of(request)
    p, denied = resolve_project(request, data.get("project_id"), level=2)
    if denied:
        return denied
    f = data.get("fields") or {}
    uid = allocate_case_id(p, f.get("feature"), data.get("module_en"))
    f = {**f, "id": uid}
    c = UiCase.objects.create(
        project=p, case_uid=uid, sheet=f.get("sheet") or "Sheet1",
        row_order=10000 + UiCase.objects.filter(project=p).count(),
        fields={k: f.get(k) for k in ("id", "feature", "story", "title", "is_true")},
        raw={"cells": {}, "header_row": []},
        edited=["id", "feature", "story", "title", "is_true"])
    for i, s in enumerate(f.get("steps") or []):
        src = s.get("fields") or s
        sf = {k: src.get(k) for k in
              ("step_num", "step_name", "keyword", "by", "value", "data", "index")}
        UiStep.objects.create(case=c, row_order=10000 + i, fields=sf,
                              raw={"cells": {}}, edited=list(sf.keys()))
    warnings = _case_warnings(
        p.id, "ui", c.fields,
        steps=[{"fields": s.fields} for s in c.steps.all()], exclude_id=c.id)
    op_log(p.id, "ui_case", c.id, c.fields.get("title") or uid, "create",
           _warnings_detail(warnings), actor=actor_of(request))
    return JsonResponse({**ui_out(c), "warnings": warnings})


@csrf_exempt
def update_ui_case(request, case_id):
    if request.method == "DELETE":
        return delete_case(request, "ui", case_id)
    c = UiCase.objects.filter(id=case_id).first()
    if not c:
        return err("用例不存在", 404)
    _, denied = resolve_project(request, c.project_id, level=2)
    if denied:
        return denied
    fields_in = body_of(request).get("fields") or {}
    fields_in["id"] = c.case_uid  # 编辑保留原编号
    edited = set(c.edited or [])
    new_fields = dict(c.fields or {})
    for k in ("id", "feature", "story", "title", "is_true"):
        if k in fields_in and new_fields.get(k) != fields_in[k]:
            new_fields[k] = fields_in[k]
            edited.add(k)
    c.fields = new_fields
    c.edited = sorted(edited)
    c.version = (c.version or 1) + 1
    c.save()
    if fields_in.get("steps") is not None:
        keep_ids = []
        for i, step_data in enumerate(fields_in.get("steps") or []):
            src = step_data.get("fields") or step_data
            s = UiStep.objects.filter(id=step_data.get("id"), case=c).first() \
                if step_data.get("id") else None
            sf = {k: src.get(k) for k in
                  ("step_num", "step_name", "keyword", "by", "value", "data", "index")}
            if sf.get("step_num") in (None, ""):
                sf["step_num"] = i + 1
            if s:
                se = set(s.edited or [])
                for k, v in sf.items():
                    if (s.fields or {}).get(k) != v:
                        se.add(k)
                s.fields = {**(s.fields or {}), **sf}
                s.edited = sorted(se)
                s.row_order = 10000 + i
                s.save()
            else:
                s = UiStep.objects.create(case=c, row_order=10000 + i, fields=sf,
                                          raw={"cells": {}}, edited=list(sf.keys()))
            keep_ids.append(s.id)
        c.steps.exclude(id__in=keep_ids).delete()
    if fields_in.get("sheet"):
        c.sheet = fields_in["sheet"]
        c.save()
    warnings = _case_warnings(
        c.project_id, "ui", new_fields,
        steps=[{"fields": s.fields} for s in c.steps.all()], exclude_id=c.id)
    op_log(c.project_id, "ui_case", c.id, new_fields.get("title") or c.case_uid,
           "update", _warnings_detail(warnings), actor=actor_of(request))
    return JsonResponse({**ui_out(c), "warnings": warnings})



# --- Excel 表格视图逐行保存 ---------------------------------------------------
API_SIMPLE = ("feature", "story", "order", "title", "method", "path",
              "headers", "params", "data", "json", "files", "check", "expected",
              "sql_check", "sql_expected", "jsonExData", "sqlExData", "reExData",
              "reruns", "is_mock", "is_true")
UI_SIMPLE = ("feature", "story", "title", "is_true")
STEP_SIMPLE = ("step_name", "keyword", "by", "value", "data", "index")


@csrf_exempt
def sheet_save_cases(request, kind):
    """表格视图保存：逐行校验，好行先存、错行标红返回；版本号防并发覆盖。

    简单字段点格改、复杂字段贴格提示填，均在此保存（编号 id 不可改）。
    UI 步骤删行传 deleted_step_ids，保存后步号自动重排。
    """
    if kind not in ("api", "ui"):
        return err("kind 只能是 api/ui", 404)
    if request.method != "POST":
        return err("方法不允许", 405)
    data = body_of(request)
    p, denied = resolve_project(request, data.get("project_id"), level=2)
    if denied:
        return denied
    from .assets import known_keywords
    kw_set = known_keywords(p) if kind == "ui" else set()
    model = ApiCase if kind == "api" else UiCase
    saved, errors, warnings = [], [], []
    for row in data.get("rows") or []:
        c = model.objects.filter(id=row.get("id"), project=p).first()
        if not c:
            errors.append({"id": row.get("id"), "field": "id",
                           "message": "用例不存在或不在当前项目"})
            continue
        if row.get("version") is not None and int(row["version"]) != (c.version or 1):
            errors.append({"id": c.id, "case_uid": c.case_uid, "field": "version",
                           "message": "这条用例刚被别人改过，请刷新后再改"})
            continue
        fields_in = row.get("fields") or {}
        merged = {**(c.fields or {}), **fields_in}
        row_errs = []
        def rerr(field, msg):
            row_errs.append({"id": c.id, "case_uid": c.case_uid,
                             "field": field, "message": msg})
        for req in (("feature", "title", "method", "path") if kind == "api"
                    else ("feature", "title")):
            if merged.get(req) is None or not str(merged[req]).strip():
                rerr(req, f"{req} 必填，不能为空")
        if kind == "api":
            if merged.get("method") and str(merged["method"]).strip().lower() not in METHODS:
                rerr("method", f"请求方式只能是 {'/'.join(METHOD_ORDER)}，"
                               f"实际为 {merged['method']!r}")
            for nf in ("order", "reruns"):
                v = merged.get(nf)
                if v not in (None, ""):
                    try:
                        if int(v) < 0:
                            raise ValueError
                        merged[nf] = int(v)
                    except (TypeError, ValueError):
                        rerr(nf, f"{nf} 必须是大于等于 0 的整数")
            # 改过的地址/JSON 请求体同向导保存口径拦截（D-1/D-2）
            changed = {k for k in ("path", "json", "method", "sql_check",
                                   "sql_expected") if k in fields_in
                       and fields_in[k] != (c.fields or {}).get(k)}
            bad = _validate_api_case_fields(merged, changed=changed)
            if bad:
                payload = json.loads(bad.content)
                rerr(payload.get("field") or "path", payload["detail"])
            # 校验字段填了、期望值空着：不静默当没断言（D-5）
            check = str(merged.get("check") or "").strip()
            if check and not check.startswith("{") \
                    and merged.get("expected") in (None, "") \
                    and ("check" in fields_in or "expected" in fields_in):
                rerr("expected", "断言期望值不能为空：已填校验字段，"
                                 "请填期望值，或清空校验字段")
        steps_in = row.get("steps") or []
        if kind == "ui":
            for st in steps_in:
                kw = (st.get("fields") or {}).get("keyword")
                if kw is not None and kw not in kw_set:
                    rerr("keyword", f"未知关键字：{kw}（只能下拉选已有关键字）")
                by_val = (st.get("fields") or {}).get("by")
                if by_val is not None and str(by_val).strip() \
                        and str(by_val).strip() not in LOCATORS:
                    rerr("by", f"定位方式只能是 {'/'.join(LOCATOR_ORDER)}，"
                               f"实际为 {by_val!r}")
        if row_errs:
            errors.extend(row_errs)
            continue
        changes = []
        simple = API_SIMPLE if kind == "api" else UI_SIMPLE
        edited = set(c.edited or [])
        for k in simple:
            if k in fields_in and (c.fields or {}).get(k) != fields_in[k]:
                changes.append(f"{k}: {(c.fields or {}).get(k)!r} -> {fields_in[k]!r}")
                edited.add(k)
        c.fields = {k: merged.get(k) for k in (c.fields or {})} | {
            k: merged[k] for k in simple if k in merged}
        c.fields["id"] = c.case_uid
        c.edited = sorted(edited)
        if kind == "ui":
            for sid in row.get("deleted_step_ids") or []:
                gone = c.steps.filter(id=sid).first()
                if gone:
                    changes.append(f"删步骤 {(gone.fields or {}).get('step_name') or sid}")
                    gone.delete()
            for st in steps_in:
                sf_in = {k: v for k, v in (st.get("fields") or {}).items()
                         if k in STEP_SIMPLE}
                step = c.steps.filter(id=st.get("id")).first() if st.get("id") else None
                if step:
                    se = set(step.edited or [])
                    for k, v in sf_in.items():
                        if (step.fields or {}).get(k) != v:
                            changes.append(
                                f"步{step.id}.{k}: {(step.fields or {}).get(k)!r} -> {v!r}")
                            se.add(k)
                    step.fields = {**(step.fields or {}), **sf_in}
                    step.edited = sorted(se)
                    step.save()
                elif sf_in:
                    UiStep.objects.create(
                        case=c, row_order=10000 + c.steps.count(),
                        fields={"step_num": c.steps.count() + 1, **sf_in},
                        raw={"cells": {}}, edited=list(sf_in.keys()))
                    changes.append(f"加步骤 {sf_in.get('step_name') or ''}")
            for i, step in enumerate(c.steps.all()):
                if (step.fields or {}).get("step_num") != i + 1:
                    step.fields = {**(step.fields or {}), "step_num": i + 1}
                    step.edited = sorted(set(step.edited or []) | {"step_num"})
                    step.save()
        c.version = (c.version or 1) + 1
        c.save()
        row_warnings = _case_warnings(
            p.id, kind, c.fields,
            steps=[{"fields": s.fields} for s in c.steps.all()]
            if kind == "ui" else None,
            exclude_id=c.id)
        warnings.extend({"id": c.id, "case_uid": c.case_uid, **w}
                        for w in row_warnings)
        if changes or row_warnings:
            detail = "；".join(changes)
            if row_warnings:
                detail = (detail + "；" if detail else "") \
                    + _warnings_detail(row_warnings)
            op_log(p.id, f"{kind}_case", c.id,
                   c.fields.get("title") or c.case_uid, "sheet_update",
                   detail[:1000], actor=actor_of(request))
        saved.append(api_out(c) if kind == "api" else ui_out(c))
    return JsonResponse({"saved": saved, "errors": errors,
                         "warnings": warnings})

# --- 批量操作：复制 / 批量删除 / 批量启停 ---------------------------------------------
def _case_model(kind):
    return ApiCase if kind == "api" else UiCase if kind == "ui" else None


def _suites_referencing(kind, case_ids, project_id):
    """勾选引用了这些用例的套件（D-4 删除前警告/阻止用）。"""
    key = "api_case_ids" if kind == "api" else "ui_case_ids"
    wanted = set(case_ids)
    return [s for s in Suite.objects.filter(project_id=project_id).order_by("id")
            if wanted & set(getattr(s, key) or [])]


def _suite_ref_block(kind, cases):
    """被套件引用时返回 409（列套件名），未被引用返回 None。"""
    suites = _suites_referencing(kind, [c.id for c in cases],
                                 cases[0].project_id)
    if not suites:
        return None, []
    names = "、".join(f"「{s.name}」" for s in suites)
    titles = "、".join(str((c.fields or {}).get("title") or c.case_uid)
                       for c in cases[:5])
    return err(f"用例「{titles}」被套件 {names} 引用，删除后套件会出现"
               "已不存在的引用。请先到套件里移除勾选，或确认删除"
               "（确认后会自动从套件里清理引用）",
               409, field="suite_refs", requires_confirm=True,
               suites=[{"id": s.id, "name": s.name} for s in suites]), suites


def _clean_suite_refs(kind, case_ids, suites):
    key = "api_case_ids" if kind == "api" else "ui_case_ids"
    gone = set(case_ids)
    for s in suites:
        setattr(s, key, [i for i in (getattr(s, key) or []) if i not in gone])
        s.save(update_fields=[key, "updated_at"])


@csrf_exempt
def copy_case(request, kind, case_id):
    model = _case_model(kind)
    if model is None:
        return err("kind 只能是 api/ui", 404)
    c = model.objects.filter(id=case_id).first()
    if not c:
        return err("用例不存在", 404)
    _, denied = resolve_project(request, c.project_id, level=2)
    if denied:
        return denied
    candidate = allocate_case_id(c.project, (c.fields or {}).get("feature"))
    fields = copy.deepcopy(c.fields or {})
    fields["id"] = candidate
    title = str(fields.get("title") or "").strip()
    if title and not title.endswith("（副本）"):
        fields["title"] = title + "（副本）"  # 副本不与原用例重名（D-9）
    edited = sorted(set(c.edited or []) | {"id", "title"})
    if kind == "api":
        clone = ApiCase.objects.create(
            project_id=c.project_id, case_uid=candidate, sheet=c.sheet,
            row_order=(c.row_order or 0) + 1, fields=fields,
            raw=copy.deepcopy(c.raw), edited=edited)
        out = api_out(clone)
    else:
        clone = UiCase.objects.create(
            project_id=c.project_id, case_uid=candidate, sheet=c.sheet,
            row_order=(c.row_order or 0) + 1, fields=fields,
            raw=copy.deepcopy(c.raw), edited=edited)
        for st in c.steps.all():
            UiStep.objects.create(case=clone, row_order=st.row_order,
                                  fields=copy.deepcopy(st.fields),
                                  raw=copy.deepcopy(st.raw),
                                  edited=list(st.edited or []))
        out = ui_out(clone)
    op_log(c.project_id, f"{kind}_case", clone.id,
           fields.get("title") or candidate, "copy", f"复制自 {c.case_uid}",
           actor=actor_of(request))
    return JsonResponse(out)


@csrf_exempt
def batch_cases(request, kind):
    model = _case_model(kind)
    if model is None:
        return err("kind 只能是 api/ui", 404)
    data = body_of(request)
    action = data.get("action")
    if action not in ("delete", "enable", "disable"):
        return err("action 只能是 delete/enable/disable", 422)
    cases = list(model.objects.filter(id__in=data.get("ids") or []))
    if not cases:
        return err("未选中任何用例", 422)
    _, denied = resolve_project(request, cases[0].project_id, level=2)
    if denied:
        return denied
    names = "、".join(str((c.fields or {}).get("title") or c.case_uid)
                      for c in cases[:5])
    suites = []
    if action == "delete" and not data.get("confirm"):
        blocked, suites = _suite_ref_block(kind, cases)
        if blocked:
            return blocked
    elif action == "delete":
        suites = _suites_referencing(kind, [c.id for c in cases],
                                     cases[0].project_id)
    for c in cases:
        if action == "delete":
            c.delete()
        else:
            fields = dict(c.fields or {})
            fields["is_true"] = action == "enable"
            c.fields = fields
            c.edited = sorted(set(c.edited or []) | {"is_true"})
            c.save(update_fields=["fields", "edited"])
    if action == "delete" and suites:
        _clean_suite_refs(kind, [c.id for c in cases], suites)
    detail = f"{len(cases)} 条"
    if suites:
        detail += "；已从套件清理引用：" + "、".join(s.name for s in suites)
    op_log(cases[0].project_id, f"{kind}_case", "", names, f"batch_{action}",
           detail, actor=actor_of(request))
    return JsonResponse({"action": action, "count": len(cases)})


@csrf_exempt
def reorder_cases(request, kind):
    """拖拽排序持久化：按传入 id 顺序占用原有排序槽位（筛选子集拖拽不扰动其余）。
    接口同步写 fields.order（Excel order 列），UI 写 row_order；ID 不变。"""
    model = _case_model(kind)
    if model is None:
        return err("kind 只能是 api/ui", 404)
    data = body_of(request)
    ids = [i for i in (data.get("ids") or []) if isinstance(i, int)]
    if not ids:
        return err("ids 不能为空", 422)
    cases = {c.id: c for c in model.objects.filter(id__in=ids)}
    if len(cases) != len(set(ids)):
        return err("存在不存在的用例", 404)
    project_id = next(iter(cases.values())).project_id
    if any(c.project_id != project_id for c in cases.values()):
        return err("不能跨项目排序", 422)
    _, denied = resolve_project(request, project_id, level=2)
    if denied:
        return denied
    slots = sorted(c.row_order or 0 for c in cases.values())
    if len(set(slots)) != len(slots):
        base = min(slots) if slots else 10000
        slots = [base + i for i in range(len(ids))]
    order_slots = []
    if kind == "api":
        order_slots = sorted(
            (c.fields or {}).get("order") if isinstance(
                (c.fields or {}).get("order"), (int, float)) else 0
            for c in cases.values())
        if len(set(order_slots)) != len(order_slots):
            order_slots = list(range(1, len(ids) + 1))
    with transaction.atomic():
        for i, case_id in enumerate(ids):
            case = cases[case_id]
            case.row_order = slots[i]
            if kind == "api":
                case.fields = {**(case.fields or {}), "order": order_slots[i]}
                case.edited = sorted(set(case.edited or []) | {"order"})
            case.save()
    op_log(project_id, f"{kind}_case", "", "", "reorder",
           f"拖拽排序 {len(ids)} 条", actor=actor_of(request))
    return JsonResponse({"ok": True, "ids": ids})


@csrf_exempt
def delete_case(request, kind, case_id):
    model = _case_model(kind)
    if model is None:
        return err("kind 只能是 api/ui", 404)
    c = model.objects.filter(id=case_id).first()
    if not c:
        return err("用例不存在", 404)
    _, denied = resolve_project(request, c.project_id, level=2)
    if denied:
        return denied
    confirm = body_of(request).get("confirm") \
        or request.GET.get("confirm") in ("1", "true")
    suites = _suites_referencing(kind, [c.id], c.project_id)
    if suites and not confirm:
        blocked, _ = _suite_ref_block(kind, [c])
        return blocked
    detail = ""
    if suites:
        detail = "确认删除并已从套件清理引用：" + "、".join(
            s.name for s in suites)
        _clean_suite_refs(kind, [c.id], suites)
    op_log(c.project_id, f"{kind}_case", c.id,
           (c.fields or {}).get("title") or c.case_uid, "delete",
           detail, actor=actor_of(request))
    c.delete()
    return JsonResponse({"ok": True})


# --- Excel 导入导出 -------------------------------------------------------------------
@csrf_exempt
def import_excel(request):
    """conflict: error（默认，整批不导入返回 409）/ overwrite / skip。"""
    if request.method != "POST":
        return err("方法不允许", 405)
    conflict = request.GET.get("conflict", "error")
    if conflict not in ("error", "overwrite", "skip"):
        return err("conflict 只能是 error/overwrite/skip", 422)
    p, denied = resolve_project(request, int_param(request, "project_id"), level=2)
    if denied:
        return denied
    upload = request.FILES.get("file")
    if not upload:
        return err("未上传文件", 422)
    from .assets import known_keywords
    parsed = parse_workbook(upload.read(), keywords=known_keywords(p))
    for item in parsed["api_cases"] + parsed["ui_cases"]:
        if not item["case_uid"]:
            item["case_uid"] = allocate_case_id(
                p, (item["fields"] or {}).get("feature"))
            item["fields"]["id"] = item["case_uid"]
    conflicts = []
    for item in parsed["api_cases"]:
        if ApiCase.objects.filter(project=p, case_uid=item["case_uid"]).exists():
            conflicts.append({"kind": "api", "case_uid": item["case_uid"],
                              "sheet": item["sheet"]})
    for item in parsed["ui_cases"]:
        if UiCase.objects.filter(project=p, case_uid=item["case_uid"]).exists():
            conflicts.append({"kind": "ui", "case_uid": item["case_uid"],
                              "sheet": item["sheet"]})
    if conflicts and conflict == "error":
        return JsonResponse({
            "detail": f"{len(conflicts)} 条用例编号已存在，未导入任何数据；"
                      "可选择覆盖或跳过冲突后重试",
            "conflicts": conflicts, "kind": parsed["kind"],
            "imported": {"api": 0, "ui": 0}, "skipped": 0, "overwritten": 0,
            "errors": parsed["errors"], "sheets": parsed["sheet_order"]}, status=409)
    if parsed["sheet_order"]:
        merged = list(p.sheet_order or [])
        for sh in parsed["sheet_order"]:
            if sh not in merged:
                merged.append(sh)
        p.sheet_order = merged
    if parsed["extra_sheets"]:
        extra = {e["name"]: e for e in (p.extra_sheets or [])}
        for e in parsed["extra_sheets"]:
            extra[e["name"]] = e
        p.extra_sheets = list(extra.values())
    p.save()
    imported = {"api": 0, "ui": 0}
    skipped = overwritten = 0
    for item in parsed["api_cases"]:
        existing = ApiCase.objects.filter(project=p, case_uid=item["case_uid"]).first()
        if existing and conflict == "skip":
            skipped += 1
            continue
        if existing:
            existing.fields, existing.raw, existing.edited = \
                item["fields"], item["raw"], []
            existing.sheet, existing.row_order = item["sheet"], item["row_order"]
            existing.version = (existing.version or 1) + 1
            existing.save()
            overwritten += 1
        else:
            ApiCase.objects.create(project=p, **item)
        imported["api"] += 1
    for item in parsed["ui_cases"]:
        steps = item.pop("steps")
        existing = UiCase.objects.filter(project=p, case_uid=item["case_uid"]).first()
        if existing and conflict == "skip":
            skipped += 1
            continue
        if existing:
            existing.fields, existing.raw, existing.edited = \
                item["fields"], item["raw"], []
            existing.sheet, existing.row_order = item["sheet"], item["row_order"]
            existing.version = (existing.version or 1) + 1
            existing.save()
            existing.steps.all().delete()
            target = existing
            overwritten += 1
        else:
            target = UiCase.objects.create(project=p, **item)
        for st in steps:
            UiStep.objects.create(case=target, **st)
        imported["ui"] += 1
    for item in parsed["api_cases"] + parsed["ui_cases"]:
        _bump_counter(p, item["case_uid"])
    op_log(p.id, "api_case" if parsed["kind"] == "api" else "ui_case", "",
           upload.name, "import",
           f"导入接口 {imported['api']} / UI {imported['ui']}，跳过 {skipped}，覆盖 {overwritten}",
           actor=actor_of(request))
    return JsonResponse({"kind": parsed["kind"], "imported": imported,
                         "skipped": skipped, "overwritten": overwritten,
                         "conflicts": conflicts, "errors": parsed["errors"],
                         "sheets": parsed["sheet_order"]})


def _export_steps(project, case):
    """业务关键字导出时展开为原始步骤行（Excel 12 列不变）；普通步保留原始层。"""
    from .assets import expand_steps
    raw_steps = list(case.steps.all())
    plain = [dict(s.fields or {}) for s in raw_steps]
    expanded = expand_steps(project, plain)
    if len(expanded) == len(plain) and all(
            a.get("keyword") == b.get("keyword")
            for a, b in zip(expanded, plain)):
        return [{"row_order": s.row_order, "fields": s.fields,
                 "raw": s.raw, "edited": s.edited} for s in raw_steps]
    return [{"row_order": 10000 + i, "fields": f, "raw": {"cells": {}},
             "edited": list(f.keys())} for i, f in enumerate(expanded)]


@csrf_exempt
def export_excel(request, kind):
    if kind not in ("api", "ui"):
        return err("kind 只能是 api/ui", 404)
    p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
    if denied:
        return denied
    if kind == "api":
        cases = [{"sheet": c.sheet, "row_order": c.row_order, "fields": c.fields,
                  "raw": c.raw, "edited": c.edited}
                 for c in in_project_qs(ApiCase, p)]
    else:
        cases = [{"sheet": c.sheet, "row_order": c.row_order, "fields": c.fields,
                  "raw": c.raw, "edited": c.edited,
                  "steps": _export_steps(p, c)}
                 for c in in_project_qs(UiCase, p)]
    data = build_workbook(kind, cases, p.extra_sheets, p.sheet_order)
    response = HttpResponse(
        data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="{kind}_cases.xlsx"'
    return response


@csrf_exempt
def template_excel(request, kind):
    if kind not in ("api", "ui"):
        return err("kind 只能是 api/ui", 404)
    response = HttpResponse(
        template_workbook(kind),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="{kind}_template.xlsx"'
    return response


# --- 环境 ---------------------------------------------------------------------------
ENV_FIELDS = ("name", "base_url", "mock_url", "db_host", "db_port", "db_name",
              "db_user", "db_password")


def _apply_env(e, data):
    for k in ENV_FIELDS:
        if k not in data:
            continue
        if k == "db_password" and data[k] == "******":
            continue
        setattr(e, k, data[k])


def _validate_env(data, existing=None):
    """环境字段校验：base_url/mock_url 地址、db_port 范围、名称非空。
    返回 (清洗后的 data, error)。名称原样保留，不静默改名。"""
    data = dict(data)
    name = data.get("name", getattr(existing, "name", ""))
    if name is not None and not str(name).strip():
        return None, err("环境名称（name）不能为空", 422, field="name")
    for field, label, builtin in (
            ("base_url", "base_url（被测地址）", False),
            ("mock_url", "mock_url（Mock 地址）", True)):
        if field in data:
            bad = _check_http_url(data.get(field), label,
                                  allow_builtin=builtin, field=field)
            if bad:
                return None, bad
            data[field] = str(data.get(field) or "").strip()
    if "db_port" in data and data["db_port"] not in (None, ""):
        port, bad = _check_port(data["db_port"], "db_port（数据库端口）", field="db_port")
        if bad:
            return None, bad
        data["db_port"] = port
    elif "db_port" in data:
        data.pop("db_port")  # 空端口保持原值/默认，不写坏数据
    return data, None


@csrf_exempt
def environments_view(request):
    if request.method == "GET":
        p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
        if denied:
            return denied
        return JsonResponse([env_out(e) for e in
                             in_project_qs(Environment, p).order_by("id")],
                            safe=False)
    if request.method == "POST":
        data = body_of(request)
        p, denied = resolve_project(request, data.get("project_id"), level=2)
        if denied:
            return denied
        e = Environment.objects.filter(project=p, name=data.get("name")).first()
        created = e is None
        data, bad = _validate_env(data, e)
        if bad:
            return bad
        if created:
            e = Environment(project=p, name=data.get("name") or "")
        _apply_env(e, data)
        e.save()
        _sync_default_from_legacy(e, data)
        op_log(p.id, "environment", e.id, e.name,
               "create" if created else "update", actor=actor_of(request))
        return JsonResponse(env_out(e))
    return err("方法不允许", 405)


@csrf_exempt
def environment_detail(request, env_id):
    e = Environment.objects.filter(id=env_id).first()
    if not e:
        return err("环境不存在", 404)
    _, denied = resolve_project(request, e.project_id, level=2)
    if denied:
        return denied
    if request.method == "PUT":
        data = body_of(request)
        data, bad = _validate_env(data, e)
        if bad:
            return bad
        if "name" in data and Environment.objects.filter(
                project_id=e.project_id,
                name=data.get("name")).exclude(id=env_id).exists():
            return err(f"环境名「{data.get('name')}」在本项目已存在，"
                       "请换一个环境名称", 409)
        _apply_env(e, data)
        e.save()
        _sync_default_from_legacy(e, data)
        op_log(e.project_id, "environment", e.id, e.name, "update",
               actor=actor_of(request))
        return JsonResponse(env_out(e))
    if request.method == "DELETE":
        # 被套件（env_name 引用）/其定时任务引用的环境不直接删，提示影响
        suites = Suite.objects.filter(project_id=e.project_id,
                                      env_name=e.name).order_by("id")
        if suites.exists():
            names = "、".join(s.name for s in suites)
            sched_count = Schedule.objects.filter(suite__in=suites).count()
            detail = f"环境 {e.name} 被套件「{names}」引用"
            if sched_count:
                detail += f"，含 {sched_count} 个定时任务"
            return err(detail + "，请先修改套件环境或删除套件后再删环境", 409)
        op_log(e.project_id, "environment", e.id, e.name, "delete",
               actor=actor_of(request))
        e.delete()
        return JsonResponse({"ok": True})
    return err("方法不允许", 405)


@csrf_exempt
def environment_db_test(request, env_id):
    e = Environment.objects.filter(id=env_id).first()
    if not e:
        return err("环境不存在", 404)
    _, denied = resolve_project(request, e.project_id, level=1)
    if denied:
        return denied
    sources = ensure_datasources(e)
    if not sources:
        return JsonResponse({"ok": False, "message": "未配置数据源"})
    d = next((x for x in sources if x.is_default), sources[0])
    return JsonResponse(_test_datasource(d))


def _sync_default_from_legacy(e, data):
    """旧口径带 db_* 保存环境时，同步/新建默认数据源（兼容存量调用）。"""
    if not any(k in data for k in ("db_host", "db_port", "db_name", "db_user",
                                   "db_password")):
        return
    ensure_datasources(e)
    d = e.datasources.filter(is_default=True).first() or e.datasources.first()
    if d is None:
        if not (e.db_host or e.db_name or e.db_user):
            return
        d = DataSource(environment=e, name="主库", purpose="主库",
                       is_default=True)
    d.host, d.port = e.db_host or "", e.db_port or 3306
    d.db_name, d.username = e.db_name or "", e.db_user or ""
    if data.get("db_password") != "******":
        d.password = e.db_password or ""
    d.save()


def _apply_ds(d, data):
    for k in DS_FIELDS:
        if k not in data:
            continue
        if k == "password" and data[k] == "******":
            continue
        setattr(d, k, data[k])
    if d.db_type not in ("mysql", "postgresql", "redis"):
        d.db_type = "mysql"
    if d.shard_strategy not in ("mod", "range", "hash"):
        d.shard_strategy = "mod"
    for k in ("port", "shard_count", "shard_range_size", "sort_order"):
        try:
            setattr(d, k, int(getattr(d, k) or 0))
        except (TypeError, ValueError):
            setattr(d, k, 0)
    if not d.port:
        d.port = {"mysql": 3306, "postgresql": 5432, "redis": 6379}[d.db_type]


def _set_default_ds(d):
    if d.is_default:
        d.environment.datasources.exclude(id=d.id).update(is_default=False)
    elif not d.environment.datasources.filter(is_default=True).exists():
        d.is_default = True
        d.save(update_fields=["is_default"])


def _ds_references(d):
    """查引用该数据源的用例/组合（SQL 前缀 ds:名称 或行内 datasource）。"""
    env = d.environment
    refs = []
    for c in ApiCase.objects.filter(project_id=env.project_id):
        f = c.fields or {}
        hit = False
        for key in ("sql_check", "sqlExData"):
            text = str(f.get(key) or "")
            if f"ds:{d.name}" in text or f"ds: {d.name}" in text:
                hit = True
        if hit:
            refs.append(f"{c.case_uid} {f.get('title') or ''}".strip())
    for t in AssertionTemplate.objects.filter(project_id=env.project_id):
        if any(str(r.get("datasource") or "") == d.name
               for r in (t.sql_assertions or []) if isinstance(r, dict)):
            refs.append(f"多重断言组合「{t.name}」")
    return refs


def _validate_datasource_required(data, existing=None):
    """空数据源不保存假数据（P-5）：主机必填，MySQL/PostgreSQL 库名必填
    （分片组可用 db_template 代替固定库名；Redis 不要求库名）。
    按合并后最终值校验，PUT 只拨默认开关等局部更新不受影响。"""
    def final(key, default=""):
        return data.get(key, getattr(existing, key, default))

    name = str(final("name") or "").strip()
    host = str(final("host") or "").strip()
    if not host:
        return err(f"数据源「{name}」的主机（host）不能为空，"
                   "请填真实主机名或 IP，如 127.0.0.1；"
                   "留空不会保存成默认地址", 422, field="host")
    bad = _check_host(host, "host（数据源主机）", field="host")
    if bad:
        return bad
    db_type = final("db_type", "mysql") or "mysql"
    if db_type in ("mysql", "postgresql") \
            and not str(final("db_name") or "").strip() \
            and not (final("shard_enabled")
                     and str(final("db_template") or "").strip()):
        return err(f"数据源「{name}」的库名（db_name）不能为空，"
                   "请填真实库名，如 order_db；留空不会保存成默认库名",
                   422, field="db_name")
    return None


@csrf_exempt
def datasources_view(request, env_id):
    e = Environment.objects.filter(id=env_id).first()
    if not e:
        return err("环境不存在", 404)
    if request.method == "GET":
        _, denied = resolve_project(request, e.project_id, level=1)
        if denied:
            return denied
        return JsonResponse([ds_out(d) for d in ensure_datasources(e)],
                            safe=False)
    if request.method == "POST":
        _, denied = resolve_project(request, e.project_id, level=2)
        if denied:
            return denied
        data = body_of(request)
        name = str(data.get("name") or "").strip()
        if not name:
            return err("数据源名称（name）不能为空，请填如 订单库", 422, field="name")
        if e.datasources.filter(name=name).exists():
            return err(f"数据源「{name}」在环境「{e.name}」已存在", 409)
        if data.get("port") not in (None, ""):
            _, bad = _check_port(data["port"], "port（数据源端口）", field="port")
            if bad:
                return bad
        if data.get("db_type") and data["db_type"] not in (
                "mysql", "postgresql", "redis"):
            return err(f"db_type（数据库类型）只能填 mysql/postgresql/redis，"
                       f"实际为 {data['db_type']!r}，不会自动改成 mysql",
                       422, field="db_type")
        if data.get("shard_strategy") and data["shard_strategy"] not in (
                "mod", "range", "hash"):
            return err("shard_strategy（分片方式）只能填 mod（取模）/"
                       "range（范围）/hash（哈希），"
                       f"实际为 {data['shard_strategy']!r}",
                       422, field="shard_strategy")
        bad = _validate_datasource_required(data)
        if bad:
            return bad
        d = DataSource(environment=e, name=name)
        _apply_ds(d, data)
        if not e.datasources.exists():
            d.is_default = True
        d.save()
        _set_default_ds(d)
        _sync_env_legacy(e)
        op_log(e.project_id, "datasource", d.id, d.name, "create",
               f"环境 {e.name}", actor=actor_of(request))
        return JsonResponse(ds_out(d))
    return err("方法不允许", 405)


@csrf_exempt
def datasource_detail(request, ds_id):
    d = DataSource.objects.filter(id=ds_id).select_related("environment").first()
    if not d:
        return err("数据源不存在", 404)
    e = d.environment
    _, denied = resolve_project(request, e.project_id, level=2)
    if denied:
        return denied
    if request.method == "PUT":
        data = body_of(request)
        new_name = str(data.get("name") or d.name).strip()
        if e.datasources.filter(name=new_name).exclude(id=ds_id).exists():
            return err(f"数据源「{new_name}」在环境「{e.name}」已存在", 409)
        if data.get("port") not in (None, ""):
            _, bad = _check_port(data["port"], "port（数据源端口）", field="port")
            if bad:
                return bad
        if data.get("db_type") and data["db_type"] not in (
                "mysql", "postgresql", "redis"):
            return err(f"db_type（数据库类型）只能填 mysql/postgresql/redis，"
                       f"实际为 {data['db_type']!r}，不会自动改成 mysql",
                       422, field="db_type")
        if data.get("shard_strategy") and data["shard_strategy"] not in (
                "mod", "range", "hash"):
            return err("shard_strategy（分片方式）只能填 mod（取模）/"
                       "range（范围）/hash（哈希），"
                       f"实际为 {data['shard_strategy']!r}",
                       422, field="shard_strategy")
        bad = _validate_datasource_required(data, existing=d)
        if bad:
            return bad
        refs = _ds_references(d) if new_name != d.name else []
        _apply_ds(d, data)
        d.save()
        _set_default_ds(d)
        _sync_env_legacy(e)
        op_log(e.project_id, "datasource", d.id, d.name, "update",
               f"环境 {e.name}" + (f"；改名影响引用 {len(refs)} 处，用例 SQL 前缀需同步改名" if refs else ""),
               actor=actor_of(request))
        out = ds_out(d)
        if refs:
            out["rename_warning"] = (f"原名称被 {len(refs)} 处引用："
                                     + "、".join(refs[:10])
                                     + "，用例 SQL 前缀 ds:旧名 需改为新名")
        return JsonResponse(out)
    if request.method == "DELETE":
        refs = _ds_references(d)
        if refs:
            return err(f"数据源「{d.name}」被 {len(refs)} 处引用："
                       + "、".join(refs[:10])
                       + (" 等" if len(refs) > 10 else "")
                       + "，请先改用例的数据源选择后再删", 409)
        was_default = d.is_default
        name = d.name
        op_log(e.project_id, "datasource", d.id, name, "delete",
               f"环境 {e.name}", actor=actor_of(request))
        d.delete()
        if was_default:
            nxt = e.datasources.first()
            if nxt:
                nxt.is_default = True
                nxt.save(update_fields=["is_default"])
        _sync_env_legacy(e)
        return JsonResponse({"ok": True})
    return err("方法不允许", 405)


@csrf_exempt
def datasource_test(request, ds_id):
    d = DataSource.objects.filter(id=ds_id).select_related("environment").first()
    if not d:
        return err("数据源不存在", 404)
    _, denied = resolve_project(request, d.environment.project_id, level=1)
    if denied:
        return denied
    return JsonResponse(_test_datasource(d))


def _test_datasource(d):
    if not d.host:
        return {"ok": False, "message": f"数据源「{d.name}」未配置主机"}
    # 分片组用分片 0 的物理库测连接
    db_name = d.db_name
    if d.shard_enabled and d.db_template:
        db_name = d.db_template.replace("{shard}", "0")
    try:
        if d.db_type == "redis":
            import redis as redis_lib
            conn = redis_lib.Redis(host=d.host, port=d.port or 6379,
                                   username=d.username or None,
                                   password=d.password or None,
                                   socket_connect_timeout=5)
            try:
                conn.ping()
                version = conn.info("server").get("redis_version", "")
            finally:
                conn.close()
            return {"ok": True, "message": f"连接成功，Redis {version}"}
        if d.db_type == "postgresql":
            import psycopg2
            conn = psycopg2.connect(host=d.host, port=d.port or 5432,
                                    user=d.username or "",
                                    password=d.password or "",
                                    dbname=db_name or None, connect_timeout=5)
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT version()")
                    version = str(cur.fetchone()[0])[:60]
            finally:
                conn.close()
            return {"ok": True, "message": f"连接成功，{version}"}
        import pymysql
        conn = pymysql.connect(host=d.host, port=d.port or 3306,
                               user=d.username or "", password=d.password or "",
                               database=db_name or None, connect_timeout=5)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT VERSION()")
                version = cur.fetchone()[0]
        finally:
            conn.close()
        return {"ok": True, "message": f"连接成功，MySQL {version}"}
    except Exception as exc:
        message = str(exc).replace(d.password, "******") if d.password else str(exc)
        return {"ok": False, "message": f"连接失败：{message}"}


@csrf_exempt
def datasource_preview(request):
    """分片路由预览（不连库）：传 datasource_id 或内联配置 + shard_key + sql。"""
    data = body_of(request)
    if data.get("datasource_id"):
        d = DataSource.objects.filter(id=data["datasource_id"]).select_related(
            "environment").first()
        if not d:
            return err("数据源不存在", 404)
        _, denied = resolve_project(request, d.environment.project_id, level=1)
        if denied:
            return denied
        cfg = {k: getattr(d, k) for k in DS_FIELDS}
    else:
        cfg = {k: data.get(k) for k in DS_FIELDS}
    try:
        return JsonResponse(ds_preview(cfg, data.get("shard_key") or "",
                                       data.get("sql") or ""))
    except ValueError as exc:
        return err(str(exc), 422)


# --- 工具：关键字 / 填写说明 / 通知 -----------------------------------------------------
@csrf_exempt
def tools_keywords(request):
    from .assets import keywords_view
    return keywords_view(request)


@csrf_exempt
def tools_field_guide(request):
    return JsonResponse(FIELD_GUIDE)


def notify_config():
    config, _ = NotifyConfig.objects.get_or_create(id=1)
    return config


def notify_out(c):
    return {"dingtalk_enabled": bool(c.dingtalk_enabled),
            "dingtalk_webhook": mask_webhook(c.dingtalk_webhook),
            "dingtalk_secret": MASK if c.dingtalk_secret else "",
            "wechat_enabled": bool(c.wechat_enabled),
            "wechat_webhook": mask_webhook(c.wechat_webhook),
            "email_enabled": bool(c.email_enabled),
            "smtp_host": c.smtp_host, "smtp_port": c.smtp_port,
            "smtp_user": c.smtp_user,
            "smtp_password": MASK if c.smtp_password else "",
            "smtp_use_ssl": bool(c.smtp_use_ssl), "smtp_use_tls": bool(c.smtp_use_tls),
            "email_from": c.email_from, "email_recipients": c.email_recipients,
            "report_link": c.report_link,
            "dingtalk_template": c.dingtalk_template,
            "wechat_template": c.wechat_template}


NOTIFY_FIELDS = ("dingtalk_enabled", "dingtalk_webhook", "dingtalk_secret",
                 "wechat_enabled", "wechat_webhook", "email_enabled", "smtp_host",
                 "smtp_port", "smtp_user", "smtp_password", "smtp_use_ssl",
                 "smtp_use_tls", "email_from", "email_recipients", "report_link",
                 "dingtalk_template", "wechat_template")


def _validate_notify(data, config):
    """通知配置校验：webhook 地址、邮箱列表、smtp host/port。
    脱敏回填值（******）跳过；启用渠道时对应配置不能为空。"""
    def final(key):
        value = data.get(key, getattr(config, key))
        return value
    for key, label in (("dingtalk_webhook", "dingtalk_webhook（钉钉 Webhook 地址）"),
                       ("wechat_webhook", "wechat_webhook（企业微信 Webhook 地址）")):
        value = final(key)
        if value and MASK in str(value):
            continue
        bad = _check_http_url(value, label, field=key)
        if bad:
            return bad
    for key, enabled_key, label in (
            ("dingtalk_webhook", "dingtalk_enabled", "钉钉 Webhook 地址"),
            ("wechat_webhook", "wechat_enabled", "企业微信 Webhook 地址")):
        if final(enabled_key) and not str(final(key) or "").strip():
            return err(f"已启用通知但{label}为空，请先填写{label}再保存",
                       422, field=key)
    bad = _check_host(final("smtp_host"), "smtp_host（邮件服务器）",
                      field="smtp_host")
    if bad:
        return bad
    if "smtp_port" in data and data["smtp_port"] not in (None, ""):
        port, bad = _check_port(data["smtp_port"], "smtp_port（邮件服务器端口）",
                                field="smtp_port")
        if bad:
            return bad
        data["smtp_port"] = port
    elif "smtp_port" in data:
        data.pop("smtp_port")
    bad = _check_email(final("email_from"), "email_from（发件邮箱）",
                       field="email_from")
    if bad:
        return bad
    bad = _check_email_list(final("email_recipients"),
                            "email_recipients（收件邮箱）",
                            field="email_recipients")
    if bad:
        return bad
    if final("email_enabled"):
        if not str(final("smtp_host") or "").strip():
            return err("已启用邮件通知但 smtp_host（邮件服务器）为空，"
                       "请先填写如 smtp.example.com", 422, field="smtp_host")
        if not str(final("email_recipients") or "").strip():
            return err("已启用邮件通知但 email_recipients（收件邮箱）为空，"
                       "请先填写收件邮箱", 422, field="email_recipients")
    return None


@csrf_exempt
def notify_config_view(request):
    config = notify_config()
    if request.method == "GET":
        return JsonResponse(notify_out(config))
    if request.method == "PUT":
        denied = require_global_admin(request)
        if denied:
            return denied
        data = body_of(request)
        bad = _validate_notify(data, config)
        if bad:
            return bad
        for key in NOTIFY_FIELDS:
            if key not in data:
                continue
            value = data[key]
            if key in ("dingtalk_secret", "smtp_password") and value == MASK:
                continue
            if key in ("dingtalk_webhook", "wechat_webhook") and MASK in str(value):
                continue
            setattr(config, key, value)
        config.save()
        op_log(None, "notify_config", config.id, "通知配置", "update",
               actor=actor_of(request))
        return JsonResponse(notify_out(config))
    return err("方法不允许", 405)


@csrf_exempt
def notify_config_test(request):
    denied = require_global_admin(request)
    if denied:
        return denied
    config = notify_config()
    if not (config.dingtalk_enabled or config.wechat_enabled or config.email_enabled):
        return JsonResponse({"ok": False, "results": [],
                             "message": "未启用任何通知渠道，请先勾选启用并保存配置，再发送测试消息"})
    probe = Run(kind="api", env_name="通知测试", total=1, passed=1, failed=0, skipped=0)
    summary = make_summary(probe, config.report_link)
    summary["env_name"] = "通知测试（测试消息）"
    channel = body_of(request).get("channel") or ""
    results = send_notifications(config, summary,
                                 channels=[channel] if channel else None)
    return JsonResponse({"ok": bool(results) and all(r["ok"] for r in results),
                         "results": results,
                         "message": "；".join(r["message"] for r in results)})


# --- 执行引擎 -------------------------------------------------------------------------
def _screenshot_url(run_id, filename):
    return f"/api/runs/{run_id}/screenshots/{filename}" if filename else None


def _allure_dirs(run_id):
    base = ALLURE_DIR / f"run_{run_id}"
    return base / "allure-results", base / "allure-report"


def _shot_reader(run_id):
    shot_dir = SCREENSHOT_DIR / f"run_{run_id}"

    def read_shot(filename):
        path = shot_dir / Path(filename).name
        return path.read_bytes() if path.is_file() else None
    return read_shot


def _ensure_allure_results(run):
    results = sorted(run.results.all(), key=lambda x: (x.seq or 0, x.id))
    results_dir, _ = _allure_dirs(run.id)
    write_allure_results(results_dir, run, results, _shot_reader(run.id))
    return results, results_dir


def allure_status(run):
    results_dir, report_dir = _allure_dirs(run.id)
    cli = bool(allure_cli())
    return {
        "cli_available": cli,
        "results_ready": results_dir.is_dir()
        and any(results_dir.glob("*-result.json")),
        "report_ready": (report_dir / "index.html").is_file(),
        "message": ("Allure CLI 可用，可生成 Allure 报告（含 --single-file 离线单文件）"
                    if cli else
                    "本机未安装 allure CLI：allure-results 可下载，"
                    "报告查看/离线导出降级为平台自带单文件 HTML"),
    }


def run_out(r):
    if not r:
        return None
    stats = run_stats(r)
    results = sorted(r.results.all(), key=lambda x: (x.seq or 0, x.id))
    return {"id": r.id, "kind": r.kind, "env_name": r.env_name, "status": r.status,
            "project_id": r.project_id, "suite_id": r.suite_id,
            "trigger": r.trigger or "manual",
            "extracted_vars": r.extracted_vars or {},
            "total": r.total, "passed": r.passed, "failed": r.failed,
            "skipped": r.skipped, "pass_rate": stats["pass_rate"],
            "duration_ms": stats["duration_ms"],
            "concurrency": r.concurrency or 1, "warning": r.warning or "",
            "notification_log": r.notification_log or "", "log": r.log,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            "slow_top": slow_top(results) if r.kind != "ui" else [],
            "allure": allure_status(r),
            "results": [{"id": x.id, "case_uid": x.case_uid, "title": x.title,
                         "status": x.status, "duration_ms": x.duration_ms,
                         "detail": x.detail,
                         "assertions": assertion_results(x, r.kind),
                         "failure_reason": failure_reason(x, r.kind),
                         "steps": [{**step,
                                    "screenshot_url": _screenshot_url(
                                        r.id, step.get("screenshot"))}
                                   for step in (x.steps or [])],
                         "screenshot": x.screenshot or None,
                         "screenshot_url": _screenshot_url(r.id, x.screenshot)}
                        for x in results]}


def _global_vars(project_id, env_name=""):
    """注入顺序：全局变量 -> 环境变量覆盖同名（提取变量执行中再覆盖）。"""
    out = {v.name: v.value for v in GlobalVariable.objects.filter(
        project_id=project_id, scope="global")}
    if env_name:
        out.update({v.name: v.value for v in GlobalVariable.objects.filter(
            project_id=project_id, scope="env", env_name=env_name)})
    return out


def _resolve_env(env, project_id):
    """mock_url 填 builtin//mock 时指向平台内置 Mock 服务（按项目隔离规则）。"""
    if (getattr(env, "mock_url", "") or "").strip() in ("builtin", "/mock"):
        clone = copy.copy(env)
        clone.mock_url = f"{PLATFORM_BASE_URL}/mock/p/{project_id}"
        return clone
    return env


def _attach_datasources(env):
    if env.id:
        env.datasource_list = [{k: getattr(d, k) for k in ("id",) + DS_FIELDS}
                           for d in ensure_datasources(env)]
    else:
        env.datasource_list = []
    return env


def _find_env(project_id, env_name):
    env = (Environment.objects.filter(project_id=project_id, name=env_name).first()
           or Environment(name=env_name, project_id=project_id))
    return _resolve_env(_attach_datasources(env), project_id)


@csrf_exempt
def debug_api_case(request):
    """单条试运行：直接执行编辑表单当前内容，不建执行记录、不落库，只执行一次。"""
    data = body_of(request)
    p, denied = resolve_project(request, data.get("project_id"), level=2)
    if denied:
        return denied
    env_name = data.get("env_name") or "test"
    env = Environment.objects.filter(project=p, name=env_name).first()
    if not env:
        return err(f"环境「{env_name}」不存在，请先在环境页创建", 404)
    env = _resolve_env(_attach_datasources(env), p.id)
    fields_in = assemble_easy(data.get("fields") or {}, data.get("easy"))
    fields = {f: fields_in.get(f) for f in API_FIELDS}
    variables = {**_global_vars(p.id, env_name), **_code_tool_vars(p.id), **dict(data.get("variables") or {})}
    result = run_api_case_detailed(fields, env, variables, force=True, retries=0)
    if fields.get("reruns"):
        result["log"] = [f"试运行只执行一次，忽略 reruns={fields['reruns']}"] + result["log"]
    return JsonResponse(result)


def dependency_warning(cases):
    extractors, referrers = [], []
    for c in cases:
        f = c.fields or {}
        if any(str(f.get(k) or "").strip()
               for k in ("jsonExData", "sqlExData", "reExData")):
            extractors.append(str(f.get("title") or c.case_uid))
        if "{{" in " ".join(str(v) for v in f.values() if v is not None):
            referrers.append(str(f.get("title") or c.case_uid))
    if not extractors and not referrers:
        return ""
    parts = []
    if extractors:
        parts.append("含变量提取：" + "、".join(extractors[:5]))
    if referrers:
        parts.append("含变量引用 {{...}}：" + "、".join(referrers[:5]))
    return ("并行执行时变量不跨用例传递、顺序不保证；本次用例存在顺序依赖（"
            + "；".join(parts) + "），引用变量的用例可能因变量未提取而失败，建议串行执行。")


def _record_result(run, seq, case_uid, title, status, ms, detail_lines,
                   steps=None, screenshot=""):
    status = status if status in ("passed", "failed", "skipped") else "failed"
    run.total += 1
    setattr(run, status, getattr(run, status) + 1)
    RunResult.objects.create(
        run=run, case_uid=case_uid, title=title, status=status, duration_ms=ms,
        detail="\n".join(detail_lines), seq=seq, steps=steps or [],
        screenshot=screenshot or "")
    return status


def _finish_run(run, lines, extracted=None):
    if extracted is not None:
        run.extracted_vars = _jsonable(extracted)
    run.status = "finished"
    run.finished_at = dj_timezone.now()
    run.log = "\n".join(lines)
    run.save()
    try:
        config = notify_config()
        if config.dingtalk_enabled or config.wechat_enabled or config.email_enabled:
            summary = make_summary(run, config.report_link)
            results = send_notifications(config, summary)
            notes = [r["message"] for r in results] or ["无已启用通知渠道，未发送"]
        else:
            notes = ["通知未启用（工具页可配置钉钉/企业微信/邮件），未发送"]
    except Exception as exc:
        notes = [f"通知发送异常：{exc}"]
    run.notification_log = "\n".join(notes)
    lines.extend("通知：" + n for n in notes)
    run.log = "\n".join(lines)
    run.save()
    try:  # 执行完成即生成 allure-results；失败不影响执行结果本身
        _ensure_allure_results(run)
    except Exception as exc:
        run.log = run.log + f"\nAllure 结果生成失败：{exc}（报告页可重试生成）"
        run.save(update_fields=["log"])


def _extracted_diff(initial, variables):
    return {k: v for k, v in variables.items()
            if k not in initial or initial[k] != v}


def _execute_api(run_id, case_ids, env_name, concurrency=1, variables=None,
                 initial_lines=None, finish=True):
    close_old_connections()
    try:
        run = Run.objects.get(id=run_id)
        env = _find_env(run.project_id, env_name)
        query = ApiCase.objects.filter(project_id=run.project_id)
        cases = list(query.filter(id__in=case_ids)) if case_ids else list(query)
        if case_ids:
            order = {cid: i for i, cid in enumerate(case_ids)}
            cases.sort(key=lambda c: order.get(c.id, 0))
        else:
            cases.sort(key=lambda c: (str((c.fields or {}).get("order") or 0),
                                      c.row_order))
        variables = dict(variables or {})
        variables.update(_code_tool_vars(run.project_id))
        initial = dict(variables)
        lines = list(initial_lines or [])
        if run.warning and not initial_lines:
            lines.append("⚠ " + run.warning)
        seq_base = run.total
        if concurrency > 1:
            lines.append(f"并行执行：并发数 {concurrency}（变量不跨用例传递，全局变量每条注入）")
            snapshots = [(i, c.case_uid,
                          str((c.fields or {}).get("title") or c.case_uid),
                          str((c.fields or {}).get("feature", "")),
                          dict(c.fields or {}))
                         for i, c in enumerate(cases)]

            def work(item):
                seq, uid, title, feature, fields = item
                case_vars = dict(initial)
                try:
                    result = run_api_case_detailed(fields, env, case_vars)
                    return (seq, uid, title, feature, result["status"],
                            result["duration_ms"], result["log"],
                            result["extracted"])
                except Exception as exc:
                    return seq, uid, title, feature, "failed", 0, \
                        [f"执行异常: {exc}"], {}

            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                futures = [pool.submit(work, item) for item in snapshots]
                for future in as_completed(futures):
                    seq, uid, title, feature, status, ms, detail, extracted = \
                        future.result()
                    variables.update(extracted)
                    _record_result(run, seq_base + seq, uid, title, status, ms, detail)
                    lines.append(f"[{status}] {feature} / {title}")
                    lines.extend("  " + d for d in detail)
                    run.log = "\n".join(lines)
                    run.save()
        else:
            for seq, c in enumerate(cases):
                try:
                    status, ms, detail = run_api_case(c.fields or {}, env, variables)
                except Exception as exc:
                    status, ms, detail = "failed", 0, [f"执行异常: {exc}"]
                title = str((c.fields or {}).get("title") or c.case_uid)
                _record_result(run, seq_base + seq, c.case_uid, title, status, ms,
                               detail)
                lines.append(f"[{status}] {(c.fields or {}).get('feature','')} / {title}")
                lines.extend("  " + d for d in detail)
                run.log = "\n".join(lines)
                run.save()
        extracted = _extracted_diff(initial, variables)
        if finish:
            _finish_run(run, lines, extracted)
        return variables, lines, extracted
    finally:
        close_old_connections()


def _execute_ui(run_id, case_ids, env_name, variables=None,
                initial_lines=None, finish=True, extracted_before=None):
    close_old_connections()
    try:
        run = Run.objects.get(id=run_id)
        env = _find_env(run.project_id, env_name)
        query = UiCase.objects.filter(project_id=run.project_id)
        cases = list(query.filter(id__in=case_ids)) if case_ids else list(query)
        if case_ids:
            order = {cid: i for i, cid in enumerate(case_ids)}
            cases.sort(key=lambda c: order.get(c.id, 0))
        else:
            cases.sort(key=lambda c: (c.sheet, c.row_order))
        shot_dir = SCREENSHOT_DIR / f"run_{run_id}"
        variables = dict(variables or {})
        variables.update(_code_tool_vars(run.project_id))
        initial = dict(variables)
        lines = list(initial_lines or [])
        if run.warning and not initial_lines:
            lines.append("⚠ " + run.warning)
        seq_base = run.total
        for seq, c in enumerate(cases):
            from .assets import expand_steps
            steps = expand_steps(
                run.project, [dict(st.fields or {}) for st in c.steps.all()])
            try:
                result = run_ui_case(c.fields or {}, steps, env, variables,
                                     screenshot_dir=shot_dir)
            except Exception as exc:
                result = {"status": "failed", "duration_ms": 0,
                          "log": [f"执行异常: {exc}"], "steps": [],
                          "screenshot": None}
            title = str((c.fields or {}).get("title") or c.case_uid)
            _record_result(run, seq_base + seq, c.case_uid, title, result["status"],
                           result["duration_ms"], result["log"],
                           steps=result["steps"],
                           screenshot=result["screenshot"] or "")
            lines.append(f"[{result['status']}] {(c.fields or {}).get('feature','')} / {title}")
            lines.extend("  " + d for d in result["log"])
            run.log = "\n".join(lines)
            run.save()
        extracted = {**(extracted_before or {}),
                     **_extracted_diff(initial, variables)}
        if finish:
            _finish_run(run, lines, extracted)
        return variables, lines, extracted
    finally:
        close_old_connections()


def _execute_suite(run_id, api_ids, ui_ids, env_name, concurrency, variables):
    variables, lines, extracted = {}, [], {}
    if api_ids:
        variables, lines, extracted = _execute_api(
            run_id, api_ids, env_name, concurrency, variables=variables,
            finish=not ui_ids)
    if ui_ids:
        _execute_ui(run_id, ui_ids, env_name, variables=variables,
                    initial_lines=lines, finish=True,
                    extracted_before=extracted)


def _start_run(*, project_id, kind, api_ids, ui_ids, env_name, concurrency=1,
               suite_id=None, trigger="manual"):
    warning = ""
    if concurrency > 1 and kind in ("api", "mixed"):
        query = ApiCase.objects.filter(project_id=project_id)
        cases = list(query.filter(id__in=api_ids)) if api_ids else list(query)
        warning = dependency_warning(cases)
    if ui_ids and concurrency > 1 and not api_ids:
        warning = "UI 用例固定串行执行（每条用例独立浏览器），已忽略并发数设置。"
        concurrency = 1
    run = Run.objects.create(kind=kind, env_name=env_name, concurrency=concurrency,
                             warning=warning, project_id=project_id,
                             suite_id=suite_id, trigger=trigger)
    variables = _global_vars(project_id, env_name)
    if kind == "ui":
        threading.Thread(target=_execute_ui, args=(run.id, ui_ids, env_name),
                         kwargs={"variables": variables}, daemon=True).start()
    elif kind == "api":
        threading.Thread(target=_execute_api,
                         args=(run.id, api_ids, env_name, concurrency),
                         kwargs={"variables": variables}, daemon=True).start()
    else:
        threading.Thread(target=_execute_suite,
                         args=(run.id, api_ids, ui_ids, env_name, concurrency,
                               variables), daemon=True).start()
    return run


@csrf_exempt
def runs_view(request):
    if request.method == "GET":
        p, denied = resolve_project(request, int_param(request, "project_id"),
                                    level=1)
        if denied:
            return denied
        qs = in_project_qs(Run, p).order_by("-id")
        env_name = request.GET.get("env_name", "")
        if env_name:
            qs = qs.filter(env_name=env_name)
        return JsonResponse([run_out(r) for r in qs[:50]], safe=False)
    if request.method == "POST":
        data = body_of(request)
        kind = data.get("kind") or "api"
        concurrency = data.get("concurrency") or 1
        if kind not in ("api", "ui"):
            return err("kind 只能是 api/ui", 422)
        if not 1 <= concurrency <= 16:
            return err("并发数 concurrency 应在 1~16 之间（1 为串行）", 422)
        p, denied = resolve_project(request, data.get("project_id"), level=2)
        if denied:
            return denied
        env_name = data.get("env_name") or "test"
        running = (Run.objects.filter(project=p, kind__in=(kind, "mixed"),
                                      env_name=env_name, status="running")
                   .order_by("-id").first())
        if running:
            label = "接口" if kind == "api" else "UI"
            return err(f"{env_name} 环境{label}用例正在后台执行中"
                       f"（执行 #{running.id}），等它跑完再执行；"
                       "切换到其他环境可另行执行", 409)
        model = ApiCase if kind == "api" else UiCase
        case_ids = data.get("case_ids") or []
        if case_ids:
            ids = [c.id for c in model.objects.filter(project=p, id__in=case_ids)]
            ids.sort(key=lambda cid: case_ids.index(cid))
        else:
            ids = []  # 空 = 本项目全部（执行器按 order/行序排序）
        run = _start_run(project_id=p.id, kind=kind,
                         api_ids=ids if kind == "api" else [],
                         ui_ids=ids if kind == "ui" else [],
                         env_name=env_name,
                         concurrency=concurrency)
        op_log(p.id, "run", run.id, f"执行 #{run.id}", "create",
               f"{kind} 环境 {run.env_name}", actor=actor_of(request))
        return JsonResponse(run_out(run))
    return err("方法不允许", 405)


def _run_for_read(request, run_id):
    run = Run.objects.filter(id=run_id).first()
    if not run:
        return None, err("执行记录不存在", 404)
    _, denied = resolve_project(request, run.project_id, level=1)
    if denied:
        return None, denied
    return run, None


@csrf_exempt
def run_detail(request, run_id):
    run, denied = _run_for_read(request, run_id)
    if denied:
        return denied
    return JsonResponse(run_out(run))


def reports_view(request):
    """报告列表：接口/UI 分开筛，只回摘要（详情走 /api/reports/<id>）。"""
    p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
    if denied:
        return denied
    kind = request.GET.get("kind", "")
    if kind and kind not in ("api", "ui"):
        return err("kind 只能是 api/ui", 422)
    qs = in_project_qs(Run, p).order_by("-id")
    env_name = request.GET.get("env_name", "")
    if env_name:
        qs = qs.filter(env_name=env_name)
    if kind:
        # 接口+UI（mixed）报告两类都含，接口/UI 筛选下都出现，与前端页签一致
        qs = qs.filter(kind__in=(kind, "mixed"))
    return JsonResponse([report_summary(r) for r in qs[:100]], safe=False)


def report_detail_view(request, run_id):
    run, denied = _run_for_read(request, run_id)
    if denied:
        return denied
    return JsonResponse(run_out(run))


@csrf_exempt
def _masked_report_copies(run, results):
    """分享/发领导版：脱敏副本，不动库里原文；通知记录不外发。"""
    run_copy = copy.copy(run)
    run_copy.log = redact_text(run.log)
    run_copy.warning = redact_text(run.warning)
    run_copy.notification_log = ""
    run_copy.extracted_vars = {}
    out = []
    for x in results:
        c = copy.copy(x)
        c.detail = redact_text(x.detail)
        c.steps = [{**st, "detail": redact_text(st.get("detail"))}
                   for st in (x.steps or [])]
        out.append(c)
    return run_copy, out


def _single_file_html(run, results, masked=False, note=""):
    if masked:
        run, results = _masked_report_copies(run, results)
    html_text = build_html_report(run, results, _shot_reader(run.id))
    if note:  # 降级标注写进文件本身，领导打开也看得见
        html_text = html_text.replace(
            "</h1>", f"</h1><p class='warn'>⚠ {note}</p>", 1)
    return html_text


def run_report(request, run_id):
    """单文件 HTML 导出（截图内嵌，双击打开）；masked=1 为脱敏版发领导。"""
    run, denied = _run_for_read(request, run_id)
    if denied:
        return denied
    results = sorted(run.results.all(), key=lambda x: (x.seq or 0, x.id))
    masked = request.GET.get("masked") in ("1", "true")
    response = HttpResponse(_single_file_html(run, results, masked=masked),
                            content_type="text/html; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="run_{run_id}_report.html"'
    return response


@csrf_exempt
def run_screenshot(request, run_id, filename):
    run, denied = _run_for_read(request, run_id)
    if denied:
        return denied
    if not re.fullmatch(r"[0-9A-Za-z_.-]+\.png", filename):
        return err("截图不存在", 404)
    path = SCREENSHOT_DIR / f"run_{run_id}" / filename
    if not path.is_file():
        return err("截图不存在", 404)
    return HttpResponse(path.read_bytes(), content_type="image/png")


# --- Allure 报告与分享链接 ---------------------------------------------------------
@csrf_exempt
def report_allure(request, run_id):
    """GET 状态 / POST 生成（allure-results + CLI 报告，--single-file 优先）。"""
    run, denied = _run_for_read(request, run_id)
    if denied:
        return denied
    if request.method == "GET":
        return JsonResponse(allure_status(run))
    if request.method != "POST":
        return err("方法不允许", 405)
    _, denied = resolve_project(request, run.project_id, level=2)
    if denied:
        return denied
    _, results_dir = _ensure_allure_results(run)
    _, report_dir = _allure_dirs(run.id)
    ok, single, message = generate_allure_report(results_dir, report_dir)
    return JsonResponse({**allure_status(run), "generated": ok,
                         "single_file": single, "message": message})


def report_allure_results_zip(request, run_id):
    run, denied = _run_for_read(request, run_id)
    if denied:
        return denied
    results = sorted(run.results.all(), key=lambda x: (x.seq or 0, x.id))
    response = HttpResponse(
        allure_results_zip(run, results, _shot_reader(run.id)),
        content_type="application/zip")
    response["Content-Disposition"] = \
        f'attachment; filename="run_{run_id}_allure-results.zip"'
    return response


def report_allure_offline(request, run_id):
    """导出离线 Allure 单文件 HTML：CLI --single-file 优先；
    无 CLI/生成失败降级平台单文件 HTML，文件内标注降级。脱敏。"""
    run, denied = _run_for_read(request, run_id)
    if denied:
        return denied
    results, results_dir = _ensure_allure_results(run)
    _, report_dir = _allure_dirs(run.id)
    ok, single, message = generate_allure_report(results_dir, report_dir)
    index = report_dir / "index.html"
    if ok and single and index.is_file():
        body = index.read_bytes()
    elif ok and index.is_file():
        body = _single_file_html(
            run, results, masked=True,
            note="Allure CLI 为旧版不支持 --single-file，本文件为平台单文件报告；"
                 "Allure 多文件报告已生成，可用 allure-combine 合并单文件。")
    else:
        body = _single_file_html(
            run, results, masked=True,
            note=f"{message}。本文件为平台自带单文件报告（脱敏）。")
    response = HttpResponse(body, content_type="text/html; charset=utf-8")
    response["Content-Disposition"] = \
        f'attachment; filename="run_{run_id}_allure_offline.html"'
    return response


def report_allure_file(request, run_id, path="index.html"):
    """托管已生成的 Allure 报告静态文件（登录+项目权限，防路径穿越）。"""
    run, denied = _run_for_read(request, run_id)
    if denied:
        return denied
    _, report_dir = _allure_dirs(run.id)
    target = (report_dir / path).resolve()
    if report_dir.resolve() not in target.parents and target != report_dir.resolve():
        return err("报告文件不存在", 404)
    if not target.is_file():
        return err("Allure 报告未生成（先在报告页点「生成 Allure 报告」；"
                   "无 allure CLI 时用平台自带报告）", 404)
    types = {".html": "text/html; charset=utf-8",
             ".js": "application/javascript", ".css": "text/css",
             ".json": "application/json", ".png": "image/png",
             ".svg": "image/svg+xml", ".woff": "font/woff",
             ".woff2": "font/woff2", ".ttf": "font/ttf"}
    return HttpResponse(target.read_bytes(),
                        content_type=types.get(target.suffix.lower(),
                                               "application/octet-stream"))


def _share_out(share):
    now = dj_timezone.now()
    state = ("revoked" if share.revoked_at else
             "expired" if share.expires_at and share.expires_at <= now else "active")
    return {"id": share.id, "run_id": share.run_id, "state": state,
            "expires_at": share.expires_at.isoformat() if share.expires_at else None,
            "revoked_at": share.revoked_at.isoformat() if share.revoked_at else None,
            "view_count": share.view_count,
            "last_viewed_at": share.last_viewed_at.isoformat()
            if share.last_viewed_at else None,
            "created_by": share.created_by.username if share.created_by else "",
            "created_at": share.created_at.isoformat() if share.created_at else None}


@csrf_exempt
def report_shares(request, run_id):
    """分享链接管理：GET 列表（不回 token）/ POST 创建（token 只回这一次）。"""
    run, denied = _run_for_read(request, run_id)
    if denied:
        return denied
    if request.method == "GET":
        return JsonResponse([_share_out(s) for s in
                             run.shares.order_by("-id")[:50]], safe=False)
    if request.method != "POST":
        return err("方法不允许", 405)
    _, denied = resolve_project(request, run.project_id, level=2)
    if denied:  # 仅查看不能把报告分享到外网
        return denied
    days = body_of(request).get("expires_days", 7)
    if days is not None and (not isinstance(days, int) or isinstance(days, bool)
                             or not 1 <= days <= 365):
        return err("expires_days 应为 1~365 的天数，或 null 表示永不过期", 422)
    token = secrets.token_urlsafe(32)
    share = ReportShare.objects.create(
        run=run, created_by=request.user,
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        expires_at=dj_timezone.now() + timedelta(days=days) if days else None)
    op_log(run.project_id, "report_share", share.id, f"报告 #{run.id}",
           "create", f"分享链接有效期 {days} 天" if days else "分享链接永不过期",
           actor=actor_of(request))
    return JsonResponse({**_share_out(share),
                         "url": request.build_absolute_uri(f"/share/report/{token}"),
                         "note": "链接只显示这一次；任何拿到链接的人可免登录看这一份脱敏报告"})


@csrf_exempt
def report_share_revoke(request, run_id, share_id):
    if request.method != "DELETE":
        return err("方法不允许", 405)
    run, denied = _run_for_read(request, run_id)
    if denied:
        return denied
    _, denied = resolve_project(request, run.project_id, level=2)
    if denied:
        return denied
    share = ReportShare.objects.filter(id=share_id, run=run).first()
    if not share:
        return err("分享链接不存在", 404)
    if not share.revoked_at:
        share.revoked_at = dj_timezone.now()
        share.save(update_fields=["revoked_at"])
        op_log(run.project_id, "report_share", share.id, f"报告 #{run.id}",
               "revoke", actor=actor_of(request))
    return JsonResponse(_share_out(share))


def shared_report(request, token):
    """公开只读分享页：免登录，只看 token 绑定的那一份脱敏报告。

    无效/过期/撤销一律同一种 404，不泄露报告是否存在；内网原访问不变，
    外网能否打开取决于部署方式（见 docs/报告分享与外网查看.md）。
    """
    share = ReportShare.objects.select_related("run").filter(
        token_hash=hashlib.sha256(token.encode()).hexdigest()).first()
    now = dj_timezone.now()
    if (not share or share.revoked_at
            or (share.expires_at and share.expires_at <= now)):
        response = HttpResponse(
            "<!DOCTYPE html><html lang='zh-CN'><meta charset='utf-8'>"
            "<title>链接已失效</title><body style='font-family:sans-serif;"
            "max-width:640px;margin:80px auto;padding:0 16px'>"
            "<h1>链接不存在或已失效</h1><p>请联系分享人重新生成报告链接。</p>"
            "</body></html>", content_type="text/html; charset=utf-8", status=404)
    else:
        run = share.run
        results = sorted(run.results.all(), key=lambda x: (x.seq or 0, x.id))
        share.view_count += 1
        share.last_viewed_at = now
        share.save(update_fields=["view_count", "last_viewed_at"])
        response = HttpResponse(
            _single_file_html(run, results, masked=True,
                              note="分享版报告（脱敏，只读）"),
            content_type="text/html; charset=utf-8")
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response


# --- 执行计划/套件 ----------------------------------------------------------------------
def resolve_suite_cases(suite):
    api_ids, ui_ids = [], []
    if suite.kind in ("api", "mixed"):
        picked = set(suite.api_case_ids or [])
        cases = sorted(ApiCase.objects.filter(project_id=suite.project_id),
                       key=lambda c: (str((c.fields or {}).get("order") or 0),
                                      c.row_order))
        for c in cases:
            f = c.fields or {}
            if (c.id in picked or f.get("feature") in (suite.features or [])
                    or f.get("story") in (suite.stories or [])):
                api_ids.append(c.id)
    if suite.kind in ("ui", "mixed"):
        picked = set(suite.ui_case_ids or [])
        cases = sorted(UiCase.objects.filter(project_id=suite.project_id),
                       key=lambda c: (c.sheet, c.row_order))
        for c in cases:
            f = c.fields or {}
            if (c.id in picked or f.get("feature") in (suite.features or [])
                    or f.get("story") in (suite.stories or [])):
                ui_ids.append(c.id)
    return api_ids, ui_ids


def suite_out(suite):
    api_ids, ui_ids = resolve_suite_cases(suite)
    # 悬空引用如实列出（存量数据），计数与解析结果同源（P-7）
    missing_api = [i for i in (suite.api_case_ids or [])
                   if not ApiCase.objects.filter(
                       id=i, project_id=suite.project_id).exists()]
    missing_ui = [i for i in (suite.ui_case_ids or [])
                  if not UiCase.objects.filter(
                      id=i, project_id=suite.project_id).exists()]
    warnings = []
    if not api_ids and not ui_ids:
        warnings.append({
            "type": "empty_suite", "field": "api_case_ids",
            "message": f"套件「{suite.name}」当前解析到 0 条用例，"
                       "请勾选用例或检查模块/场景选择，空套件执行没有意义"})
    if missing_api or missing_ui:
        warnings.append({
            "type": "missing_cases", "field": "api_case_ids",
            "message": "套件里有已不存在的用例引用（接口 "
                       f"{missing_api}、UI {missing_ui}），请重新勾选保存清理"})
    return {"id": suite.id, "project_id": suite.project_id, "name": suite.name,
            "description": suite.description or "", "kind": suite.kind,
            "env_name": suite.env_name, "concurrency": suite.concurrency or 1,
            "features": suite.features or [], "stories": suite.stories or [],
            "api_case_ids": suite.api_case_ids or [],
            "ui_case_ids": suite.ui_case_ids or [],
            "resolved_api_count": len(api_ids), "resolved_ui_count": len(ui_ids),
            "case_count": len(api_ids) + len(ui_ids),
            "missing_api_case_ids": missing_api,
            "missing_ui_case_ids": missing_ui,
            "warnings": warnings,
            "created_at": suite.created_at.isoformat() if suite.created_at else None,
            "updated_at": suite.updated_at.isoformat() if suite.updated_at else None}


def _validate_suite(data, project_id):
    if not str(data.get("name") or "").strip():
        return err("套件名不能为空", 422, field="name")
    kind = data.get("kind") or "api"
    if kind not in ("api", "ui", "mixed"):
        return err("kind 只能是 api/ui/mixed", 422, field="kind")
    if not 1 <= (data.get("concurrency") or 1) <= 16:
        return err("并发数 concurrency 应在 1~16 之间", 422,
                   field="concurrency")
    # 空套件拦截（D-8）：没勾用例也没按模块/场景选，不保存
    picked = []
    if kind in ("api", "mixed"):
        picked += list(data.get("api_case_ids") or [])
    if kind in ("ui", "mixed"):
        picked += list(data.get("ui_case_ids") or [])
    selected = picked or [f for f in data.get("features") or []
                          if str(f).strip()] \
        or [s for s in data.get("stories") or [] if str(s).strip()]
    if not selected:
        return err("套件还没有勾选任何用例，也没有按模块/场景选，"
                   "请至少选一条用例再保存（空套件执行没有意义）",
                   422, field="api_case_ids")
    for model, ids, label in ((ApiCase, data.get("api_case_ids") or [], "接口"),
                              (UiCase, data.get("ui_case_ids") or [], "UI")):
        if ids:
            found = set(model.objects.filter(project_id=project_id, id__in=ids)
                        .values_list("id", flat=True))
            missing = [i for i in ids if i not in found]
            if missing:
                return err(f"{label}用例 id {missing} 不在本项目中", 422)
    return None


def _apply_suite(suite, data):
    suite.name = str(data.get("name") or "").strip()
    suite.description = data.get("description") or ""
    suite.kind = data.get("kind") or "api"
    suite.env_name = data.get("env_name") or "test"
    suite.concurrency = data.get("concurrency") or 1
    suite.features = [f for f in data.get("features") or [] if str(f).strip()]
    suite.stories = [s for s in data.get("stories") or [] if str(s).strip()]
    suite.api_case_ids = data.get("api_case_ids") or []
    suite.ui_case_ids = data.get("ui_case_ids") or []


@csrf_exempt
def suites_view(request):
    if request.method == "GET":
        p, denied = resolve_project(request, int_param(request, "project_id"),
                                    level=1)
        if denied:
            return denied
        return JsonResponse([suite_out(s) for s in
                             Suite.objects.filter(project=p).order_by("id")],
                            safe=False)
    if request.method == "POST":
        data = body_of(request)
        p, denied = resolve_project(request, data.get("project_id"), level=2)
        if denied:
            return denied
        invalid = _validate_suite(data, p.id)
        if invalid:
            return invalid
        suite = Suite(project=p, name=str(data.get("name")).strip())
        _apply_suite(suite, data)
        suite.save()
        op_log(p.id, "suite", suite.id, suite.name, "create", actor=actor_of(request))
        return JsonResponse(suite_out(suite))
    return err("方法不允许", 405)


@csrf_exempt
def suite_detail(request, suite_id):
    suite = Suite.objects.filter(id=suite_id).first()
    if not suite:
        return err("套件不存在", 404)
    _, denied = resolve_project(request, suite.project_id, level=2)
    if denied:
        return denied
    if request.method == "PUT":
        data = body_of(request)
        invalid = _validate_suite(data, suite.project_id)
        if invalid:
            return invalid
        _apply_suite(suite, data)
        suite.save()
        op_log(suite.project_id, "suite", suite.id, suite.name, "update",
               actor=actor_of(request))
        return JsonResponse(suite_out(suite))
    if request.method == "DELETE":
        op_log(suite.project_id, "suite", suite.id, suite.name, "delete",
               actor=actor_of(request))
        suite.delete()  # 定时任务级联删除
        return JsonResponse({"ok": True})
    return err("方法不允许", 405)


def _run_suite(suite, env_name="", concurrency=0, trigger="suite"):
    """返回 (run, error_response)。"""
    api_ids, ui_ids = resolve_suite_cases(suite)
    if not api_ids and not ui_ids:
        return None, err(f"套件「{suite.name}」没有选中任何用例"
                         "（勾选用例或按模块/场景选），未执行", 422)
    kind = suite.kind
    if kind == "mixed" and not ui_ids:
        kind = "api"
    if kind == "mixed" and not api_ids:
        kind = "ui"
    run = _start_run(project_id=suite.project_id, kind=kind, api_ids=api_ids,
                     ui_ids=ui_ids, env_name=env_name or suite.env_name,
                     concurrency=concurrency or suite.concurrency or 1,
                     suite_id=suite.id, trigger=trigger)
    return run, None


@csrf_exempt
def suite_run(request, suite_id):
    suite = Suite.objects.filter(id=suite_id).first()
    if not suite:
        return err("套件不存在", 404)
    _, denied = resolve_project(request, suite.project_id, level=2)
    if denied:
        return denied
    data = body_of(request)
    concurrency = data.get("concurrency") or 0
    if concurrency and not 1 <= concurrency <= 16:
        return err("并发数 concurrency 应在 1~16 之间", 422)
    run, failed = _run_suite(suite, data.get("env_name") or "", concurrency)
    if failed:
        return failed
    op_log(suite.project_id, "run", run.id, f"执行 #{run.id}", "create",
           f"套件「{suite.name}」", actor=actor_of(request))
    return JsonResponse(run_out(run))


# --- 定时任务 ---------------------------------------------------------------------------
def schedule_out(sch):
    suite = sch.suite
    skipped = (OperationLog.objects.filter(
        entity_type="schedule", entity_id=str(sch.id),
        action="trigger_skipped").order_by("-id").first())
    return {"id": sch.id, "suite_id": sch.suite_id,
            "suite_name": suite.name if suite else "(套件已删除)",
            "project_id": suite.project_id if suite else None,
            "cron_expr": sch.cron_expr, "enabled": bool(sch.enabled),
            # cron 按服务器本地时区解释（app/scheduler），同套件运行中跳过本次
            "timezone": "服务器本地时区",
            "timezone_name": datetime.now().astimezone().tzname() or "",
            "overlap_policy": "跳过重叠",
            "last_skipped_at": (skipped.created_at.isoformat()
                                if skipped and skipped.created_at else None),
            "last_skip_reason": skipped.detail if skipped else "",
            "next_run_at": (sch.next_run_at.isoformat()
                            if sch.enabled and sch.next_run_at else None),
            "last_run_at": sch.last_run_at.isoformat() if sch.last_run_at else None,
            "last_run_id": sch.last_run_id}


def _cron_next_or_err(expr):
    try:
        return cron_next_run(expr), None
    except ValueError as exc:
        return None, err(str(exc), 422)


@csrf_exempt
def schedules_view(request):
    if request.method == "GET":
        p, denied = resolve_project(request, int_param(request, "project_id"),
                                    level=1)
        if denied:
            return denied
        rows = (Schedule.objects.filter(suite__project=p)
                .select_related("suite").order_by("id"))
        return JsonResponse([schedule_out(s) for s in rows], safe=False)
    if request.method == "POST":
        data = body_of(request)
        suite = Suite.objects.filter(id=data.get("suite_id")).first()
        if not suite:
            return err("套件不存在", 404)
        _, denied = resolve_project(request, suite.project_id, level=2)
        if denied:
            return denied
        nxt, invalid = _cron_next_or_err(data.get("cron_expr") or "")
        if invalid:
            return invalid
        sch = Schedule.objects.create(
            suite=suite, cron_expr=str(data.get("cron_expr")).strip(),
            enabled=bool(data.get("enabled", True)), next_run_at=nxt)
        op_log(suite.project_id, "schedule", sch.id, suite.name, "create",
               data.get("cron_expr"), actor=actor_of(request))
        return JsonResponse(schedule_out(sch))
    return err("方法不允许", 405)


@csrf_exempt
def schedule_detail(request, schedule_id):
    sch = Schedule.objects.filter(id=schedule_id).select_related("suite").first()
    if not sch:
        return err("定时任务不存在", 404)
    _, denied = resolve_project(request, sch.suite.project_id, level=2)
    if denied:
        return denied
    if request.method == "PUT":
        data = body_of(request)
        suite = Suite.objects.filter(id=data.get("suite_id")).first()
        if not suite:
            return err("套件不存在", 404)
        nxt, invalid = _cron_next_or_err(data.get("cron_expr") or "")
        if invalid:
            return invalid
        sch.suite = suite
        sch.cron_expr = str(data.get("cron_expr")).strip()
        sch.enabled = bool(data.get("enabled", True))
        sch.next_run_at = nxt
        sch.save()
        op_log(suite.project_id, "schedule", sch.id, suite.name, "update",
               f"{data.get('cron_expr')} enabled={sch.enabled}",
               actor=actor_of(request))
        return JsonResponse(schedule_out(sch))
    if request.method == "DELETE":
        op_log(sch.suite.project_id, "schedule", sch.id, sch.suite.name, "delete",
               actor=actor_of(request))
        sch.delete()
        return JsonResponse({"ok": True})
    return err("方法不允许", 405)


_scheduler_lock = threading.Lock()
_scheduler_started = False


def run_due_schedules(now=None):
    """触发到期定时任务（调度线程每 15 秒调用；测试可直接调用）。"""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    triggered = []
    with _scheduler_lock:
        close_old_connections()
        try:
            due = list(Schedule.objects.filter(
                enabled=True, next_run_at__isnull=False, next_run_at__lte=now)
                .select_related("suite"))
            for sch in due:
                suite = sch.suite
                sch.last_run_at = now
                try:
                    sch.next_run_at = cron_next_run(sch.cron_expr, after=now)
                except ValueError:
                    sch.enabled = False
                sch.save()
                if not suite:
                    continue
                running = (Run.objects.filter(suite_id=suite.id,
                                              status="running")
                           .order_by("-id").first())
                if running:
                    # 防重叠：同套件还在跑就跳过本次（下次时刻已推进），并记录
                    op_log(suite.project_id, "schedule", sch.id, suite.name,
                           "trigger_skipped",
                           f"套件已有运行中的执行 #{running.id}，"
                           "本次定时跳过（跳过重叠）", actor="schedule")
                    continue
                run, failed = _run_suite(suite, trigger="schedule")
                if run:
                    sch.last_run_id = run.id
                    sch.save(update_fields=["last_run_id"])
                    triggered.append(run.id)
                    op_log(suite.project_id, "schedule", sch.id, suite.name,
                           "trigger", f"定时触发执行 #{run.id}", actor="schedule")
                else:
                    detail = json.loads(failed.content).get("detail", "")
                    op_log(suite.project_id, "schedule", sch.id, suite.name,
                           "trigger_failed", detail, actor="schedule")
        finally:
            close_old_connections()
    return triggered


def _scheduler_loop():
    while True:
        time.sleep(15)
        try:
            run_due_schedules()
        except Exception as exc:
            print(f"[scheduler] {exc}")


def start_scheduler():
    global _scheduler_started
    if _scheduler_started or os.environ.get("DISABLE_SCHEDULER") == "1":
        return
    _scheduler_started = True
    threading.Thread(target=_scheduler_loop, daemon=True,
                     name="suite-scheduler").start()


# --- 全局变量 ---------------------------------------------------------------------------


def _dict_keys_of(value):
    """字典形单元格的键（提取目标变量名）；解析不了返回空。"""
    if isinstance(value, dict):
        return [str(k) for k in value]
    if not isinstance(value, str) or not value.strip().startswith("{"):
        return []
    for parser in (json.loads, ast.literal_eval):
        try:
            parsed = parser(value)
        except (ValueError, SyntaxError):
            continue
        if isinstance(parsed, dict):
            return [str(k) for k in parsed]
    return []


def _variable_references(project_id):
    """扫描项目内 api/ui 用例：{{变量名}} 引用 + 提取目标，返回 {变量名: [引用]}。"""
    refs = {}

    def add(name, entry):
        bucket = refs.setdefault(name, [])
        if entry not in bucket:
            bucket.append(entry)

    def scan_value(value, base, where):
        if isinstance(value, str):
            for name in _VAR_REF_RE.findall(value):
                add(name, {**base, "where": where, "usage": "引用"})
        elif isinstance(value, dict):
            for item in value.values():
                scan_value(item, base, where)
        elif isinstance(value, (list, tuple)):
            for item in value:
                scan_value(item, base, where)

    for case in ApiCase.objects.filter(project_id=project_id):
        fields = case.fields or {}
        base = {"kind": "api", "case_id": case.id, "case_uid": case.case_uid,
                "title": fields.get("title") or case.case_uid}
        for field, value in fields.items():
            scan_value(value, base, field)
            if field in ("jsonExData", "sqlExData", "reExData"):
                for name in _dict_keys_of(value):
                    add(name, {**base, "where": field, "usage": "提取目标"})
    ui_cases = (UiCase.objects.filter(project_id=project_id)
                .prefetch_related("steps"))
    for case in ui_cases:
        fields = case.fields or {}
        base = {"kind": "ui", "case_id": case.id, "case_uid": case.case_uid,
                "title": fields.get("title") or case.case_uid}
        for field, value in fields.items():
            scan_value(value, base, field)
        for i, step in enumerate(case.steps.all()):
            step_fields = step.fields or {}
            where = f"步骤{step_fields.get('step_num') or i + 1}"
            for field, value in step_fields.items():
                scan_value(value, base, f"{where}.{field}")
            if step_fields.get("keyword") in ("get_attribute", "extract_text"):
                for name in _dict_keys_of(step_fields.get("data")):
                    add(name, {**base, "where": where, "usage": "提取目标"})
    return refs


def variable_out(v, refs=None):
    if refs is None:
        refs = _variable_references(v.project_id).get(v.name, [])
    extractors, seen = [], set()
    for entry in refs:
        if entry.get("usage") == "提取目标" \
                and entry.get("case_uid") not in seen:
            seen.add(entry.get("case_uid"))
            extractors.append(entry)
    defined = [{"scope": x.scope or "global", "env_name": x.env_name or ""}
               for x in GlobalVariable.objects.filter(
                   project_id=v.project_id, name=v.name)]
    return {"id": v.id, "project_id": v.project_id, "name": v.name,
            "value": MASK if (v.is_secret and v.value) else (v.value or ""),
            "description": v.description or "", "is_secret": bool(v.is_secret),
            "scope": v.scope or "global", "env_name": v.env_name or "",
            "reference_count": len(refs), "references": refs,
            # 多来源提示数据（D-7）：谁提取、是否与变量管理定义并存
            "extract_sources": extractors,
            "defined": defined,
            "multi_source": len(extractors) > 1
            or bool(extractors and defined),
            "source_summary": _source_summary(v.name, extractors, defined)}


@csrf_exempt
def variables_view(request):
    if request.method == "GET":
        p, denied = resolve_project(request, int_param(request, "project_id"),
                                    level=1)
        if denied:
            return denied
        qs = GlobalVariable.objects.filter(project=p)
        scope = request.GET.get("scope") or ""
        if scope:
            qs = qs.filter(scope=scope)
        env_name = request.GET.get("env_name") or ""
        if env_name:
            qs = qs.filter(env_name=env_name)
        all_refs = _variable_references(p.id)
        return JsonResponse(
            [variable_out(v, all_refs.get(v.name, []))
             for v in qs.order_by("id")], safe=False)
    if request.method == "POST":
        data = body_of(request)
        p, denied = resolve_project(request, data.get("project_id"), level=2)
        if denied:
            return denied
        name = str(data.get("name") or "")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            return err(f"变量名（name）不合法：{name!r}。建议用英文小写加下划线，"
                       "如 order_no（订单号）、token（令牌）；"
                       "须字母/下划线开头，后续步骤用 {{变量名}} 引用", 422)
        scope = data.get("scope") or "global"
        if scope not in ("global", "env"):
            return err(f"scope（变量范围）只能填 global（全局）或 env（某个环境），"
                       f"实际为 {scope!r}，不会自动改成 global", 422)
        env_name = str(data.get("env_name") or "") if scope == "env" else ""
        if scope == "env" and not env_name:
            return err("环境变量必须选择所属环境", 422)
        if GlobalVariable.objects.filter(project=p, name=name, scope=scope,
                                         env_name=env_name).exists():
            where = f"环境「{env_name}」" if scope == "env" else "全局"
            return err(f"变量「{name}」在{where}已存在，"
                       "请换一个变量名或改已有变量", 409)
        v = GlobalVariable.objects.create(
            project=p, name=name, value=data.get("value") or "",
            description=data.get("description") or "",
            is_secret=bool(data.get("is_secret")), scope=scope,
            env_name=env_name)
        op_log(p.id, "variable", v.id, v.name, "create", actor=actor_of(request))
        return JsonResponse(variable_out(v))
    return err("方法不允许", 405)


@csrf_exempt
def variable_detail(request, variable_id):
    v = GlobalVariable.objects.filter(id=variable_id).first()
    if not v:
        return err("变量不存在", 404)
    _, denied = resolve_project(request, v.project_id, level=2)
    if denied:
        return denied
    if request.method == "PUT":
        data = body_of(request)
        name = str(data.get("name") or "")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            return err(f"变量名（name）不合法：{name!r}。建议用英文小写加下划线，"
                       "如 order_no（订单号）、token（令牌）；"
                       "须字母/下划线开头，后续步骤用 {{变量名}} 引用", 422)
        scope = data.get("scope") or (v.scope or "global")
        if scope not in ("global", "env"):
            return err(f"scope（变量范围）只能填 global（全局）或 env（某个环境），"
                       f"实际为 {scope!r}，不会自动改成 global", 422)
        env_name = str(data.get("env_name") or "") if scope == "env" else ""
        if scope == "env" and not env_name:
            return err("环境变量必须选择所属环境", 422)
        if GlobalVariable.objects.filter(project_id=v.project_id, name=name,
                                         scope=scope, env_name=env_name) \
                .exclude(id=variable_id).exists():
            where = f"环境「{env_name}」" if scope == "env" else "全局"
            return err(f"变量「{name}」在{where}已存在，"
                       "请换一个变量名或改已有变量", 409)
        v.name = name
        v.scope, v.env_name = scope, env_name
        v.description = data.get("description") or ""
        v.is_secret = bool(data.get("is_secret"))
        if not (v.is_secret and data.get("value") == MASK):
            v.value = data.get("value") or ""
        v.save()
        op_log(v.project_id, "variable", v.id, v.name, "update",
               actor=actor_of(request))
        return JsonResponse(variable_out(v))
    if request.method == "DELETE":
        op_log(v.project_id, "variable", v.id, v.name, "delete",
               actor=actor_of(request))
        v.delete()
        return JsonResponse({"ok": True})
    return err("方法不允许", 405)


@csrf_exempt
def latest_extracted(request):
    p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
    if denied:
        return denied
    run = (in_project_qs(Run, p).filter(status="finished").order_by("-id").first())
    if not run:
        return JsonResponse({"run_id": None, "finished_at": None, "variables": {}})
    return JsonResponse({
        "run_id": run.id, "kind": run.kind, "env_name": run.env_name,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "variables": run.extracted_vars or {}})


# --- Mock 规则与内置 Mock 服务 -------------------------------------------------------------
def _mock_hit_stats(rule_ids):
    """从操作日志算命中次数/最近命中（无迁移）。{rule_id: (count, last_at)}"""
    stats = {}
    logs = (OperationLog.objects.filter(entity_type="mock_rule", action="hit",
                                        entity_id__in=[str(i) for i in rule_ids])
            .order_by("id"))
    for log in logs:
        count, _ = stats.get(int(log.entity_id), (0, None))
        stats[int(log.entity_id)] = (count + 1, log.created_at)
    return stats


def mock_rule_out(r, stats=None):
    if stats is None:
        stats = _mock_hit_stats([r.id])
    hit_count, last_hit_at = stats.get(r.id, (0, None))
    return {"id": r.id, "project_id": r.project_id, "name": r.name or "",
            "method": r.method, "path": r.path, "status_code": r.status_code,
            "headers": r.headers or {}, "body": r.body or "",
            "delay_ms": r.delay_ms or 0, "enabled": bool(r.enabled),
            "hit_count": hit_count,
            "last_hit_at": last_hit_at.isoformat() if last_hit_at else None}


def _validate_mock_rule(data):
    method = data.get("method") or "GET"
    if not isinstance(method, str) or method.upper() not in \
            ("GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS", "ANY"):
        return err("method（请求方式）只能是 "
                   "GET/POST/PUT/DELETE/PATCH/HEAD/OPTIONS/ANY，"
                   f"实际为 {method!r}", 422)
    path = data.get("path")
    if not isinstance(path, str) or not path.strip():
        return err("path（路径）不能为空，如 /user/{id}", 422)
    if any(ch.isspace() for ch in path.strip()) or "?" in path or "#" in path:
        return err(f"path（路径）不能含空格、? 或 #，实际为 {path!r}，"
                   "请改成如 /user/{id}", 422)
    status = _int_value(data.get("status_code", 200))
    if status is None or not 100 <= status <= 599:
        return err("status_code（返回状态码）应为 100~599 的整数，"
                   f"实际为 {data.get('status_code')!r}，请改成如 200", 422)
    data["status_code"] = status
    delay = _int_value(data.get("delay_ms", 0))
    if delay is None or not 0 <= delay <= 5000:
        return err("delay_ms（延迟毫秒）应为 0~5000 的整数，"
                   f"实际为 {data.get('delay_ms')!r}", 422)
    data["delay_ms"] = delay
    headers = data.get("headers")
    if headers is not None:
        if not isinstance(headers, dict):
            return err("headers（响应头）应填对象，如 "
                       "{\"Content-Type\":\"application/json\"}，"
                       f"实际为 {type(headers).__name__}", 422)
        for key, value in headers.items():
            if not str(key).strip() or isinstance(value, (dict, list)):
                return err(f"headers（响应头）里 {key!r} 的值应填文字，"
                           f"实际为 {value!r}", 422)
    body = data.get("body")
    if body is not None and not isinstance(body, str):
        return err("body（响应内容）应填文字：JSON 如 {\"code\":200}，"
                   f"或纯文本；实际为 {type(body).__name__}", 422)
    if isinstance(body, str) and body.strip()[:1] in "{[":
        try:
            json.loads(body)
        except ValueError:
            return err("body（响应内容）以 { 或 [ 开头必须是合法 JSON，"
                       "请检查引号（JSON 要用双引号）、逗号、括号；"
                       "纯文本不要以 { 或 [ 开头", 422)
    return None



# --- 自定义工具函数 ---------------------------------------------------------
# 范围开放：例如接口工具函数/UI 关键字实现/断言提取扩展/数据预处理/加密解密等，
# 包括但不限于这些；类型是自由文本，可自定义。UI 关键字实现类代码目前只作
# 参数引用与试运行，不替换 UI 执行引擎内置关键字实现（界面明说此边界）。
CODE_TOOL_PRESET_KINDS = ["接口工具函数", "UI 关键字实现", "断言/提取扩展",
                          "数据预处理", "加密", "解密"]

def _ensure_code_kinds(project):
    for name in CODE_TOOL_PRESET_KINDS:
        CodeToolKind.objects.get_or_create(project=project, name=name)
    # 已有代码用到的类型也补进类型表（保存即建类）
    for name in CodeTool.objects.filter(project=project).values_list("kind", flat=True).distinct():
        if name:
            CodeToolKind.objects.get_or_create(project=project, name=name)

def _code_tool_references(project_id, name):
    """{{ name(...) }} 模板引用清单（附录 P-1）：只数模板引用，
    普通文字里的 name( 不算；接口/UI 用例字段与步骤、模板都扫。"""
    pat = re.compile(r"\{\{\s*" + re.escape(name) + r"\s*\(")
    refs = []

    def scan(value, base, where):
        count = len(pat.findall(json.dumps(value or {}, ensure_ascii=False))) \
            if not isinstance(value, str) else len(pat.findall(value))
        if count:
            refs.append({**base, "where": where, "count": count})

    for case in ApiCase.objects.filter(project_id=project_id):
        fields = case.fields or {}
        base = {"kind": "api", "case_id": case.id, "case_uid": case.case_uid,
                "title": fields.get("title") or case.case_uid}
        for field, value in fields.items():
            scan(value, base, field)
    for case in UiCase.objects.filter(
            project_id=project_id).prefetch_related("steps"):
        fields = case.fields or {}
        base = {"kind": "ui", "case_id": case.id, "case_uid": case.case_uid,
                "title": fields.get("title") or case.case_uid}
        for field, value in fields.items():
            scan(value, base, field)
        for i, step in enumerate(case.steps.all()):
            step_fields = step.fields or {}
            where = f"步骤{step_fields.get('step_num') or i + 1}"
            for field, value in step_fields.items():
                scan(value, base, f"{where}.{field}")
    for tpl in CaseTemplate.objects.filter(project_id=project_id):
        base = {"kind": "case_template", "case_id": tpl.id,
                "case_uid": "", "title": tpl.name}
        scan(tpl.fields, base, "fields")
        scan(tpl.steps, base, "steps")
    for tpl in AssertionTemplate.objects.filter(project_id=project_id):
        base = {"kind": "assertion_template", "case_id": tpl.id,
                "case_uid": "", "title": tpl.name}
        scan(tpl.assertions, base, "assertions")
        scan(tpl.sql_assertions, base, "sql_assertions")
    return refs


def _code_tool_ref_count(project_id, name):
    return sum(r["count"] for r in _code_tool_references(project_id, name))

def _code_tool_vars(project_id):
    out = {}
    for t in CodeTool.objects.filter(project_id=project_id):
        if t.enabled:
            out[t.name] = make_callable(t)
        else:
            def _disabled(*a, _n=t.name, **k):
                raise ValueError(f"自定义工具函数 {_n} 已停用：到工具 → 自定义工具函数里启用后再执行，或改用例引用")
            out[t.name] = _disabled
    return out

def _code_tool_out(t, ref_count=None, warnings=None):
    references = _code_tool_references(t.project_id, t.name)
    return {"id": t.id, "name": t.name, "description": t.description,
            "kind": t.kind, "code": t.code, "enabled": t.enabled,
            "ref_count": sum(r["count"] for r in references)
            if ref_count is None else ref_count,
            "references": references,
            "warnings": warnings or [],
            "usage": "{{ " + t.name + "(参数) }}"}

def _clean_kind(data):
    kind = str(data.get("kind") or "").strip() or "未分类"
    return kind[:80] if len(kind) <= 80 else None

def _validate_code_tool(data, project, exclude_id=None):
    name = str(data.get("name") or "").strip()
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", name):
        return err("函数名（name）：字母或下划线开头，只含字母数字下划线，"
                   "如 md5_sign", 422, field="name")
    if CodeTool.objects.filter(project=project, name=name).exclude(id=exclude_id).exists():
        return err(f"函数名 {name} 已存在，请换一个函数名", 422, field="name")
    if _clean_kind(data) is None:
        return err("类型名（kind）太长（最多 80 字），改短一点",
                   422, field="kind")
    bad = validate_code(name, str(data.get("code") or ""))
    if bad:
        return err(bad, 422, field="code")
    return None

@csrf_exempt
def code_tools_view(request):
    if request.method == "GET":
        p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
        if denied:
            return denied
        _ensure_code_kinds(p)
        return JsonResponse([_code_tool_out(t) for t in
                             CodeTool.objects.filter(project=p).order_by("id")], safe=False)
    if request.method == "POST":
        data = body_of(request)
        p, denied = resolve_project(request, data.get("project_id"), level=2)
        if denied:
            return denied
        invalid = _validate_code_tool(data, p)
        if invalid:
            return invalid
        kind = _clean_kind(data)
        CodeToolKind.objects.get_or_create(project=p, name=kind)
        t = CodeTool.objects.create(
            project=p, name=str(data["name"]).strip(),
            description=str(data.get("description") or "")[:500],
            kind=kind, code=str(data.get("code") or ""),
            enabled=bool(data.get("enabled", True)))
        op_log(p.id, "code_tool", t.id, t.name, "create", actor=actor_of(request))
        return JsonResponse(_code_tool_out(t))
    return err("方法不允许", 405)

@csrf_exempt
def code_tool_detail(request, tool_id):
    t = CodeTool.objects.filter(id=tool_id).first()
    if not t:
        return err("这段代码不存在（可能已被删除）", 404)
    _, denied = resolve_project(request, t.project_id, level=2)
    if denied:
        return denied
    if request.method == "PUT":
        data = body_of(request)
        # 只拨启用开关时可只传 enabled
        if set(data) <= {"enabled"}:
            t.enabled = bool(data.get("enabled"))
            t.save(update_fields=["enabled", "updated_at"])
            warnings = []
            refs = _code_tool_references(t.project_id, t.name)
            if not t.enabled and refs:
                warnings.append({
                    "type": "disabled_referenced", "name": t.name,
                    "references": refs,
                    "message": f"函数 {t.name} 已停用，但仍被 "
                               + "、".join(f"「{r['title']}」" for r in refs[:5])
                               + " 引用，这些用例运行时会失败"})
            op_log(t.project_id, "code_tool", t.id, t.name,
                   "enable" if t.enabled else "disable",
                   _warnings_detail(warnings), actor=actor_of(request))
            return JsonResponse(_code_tool_out(t, warnings=warnings))
        invalid = _validate_code_tool(data, t.project, exclude_id=t.id)
        if invalid:
            return invalid
        old_name = t.name
        old_refs = _code_tool_references(t.project_id, old_name) \
            if str(data["name"]).strip() != old_name else []
        t.name = str(data["name"]).strip()
        t.description = str(data.get("description") or "")[:500]
        t.kind = _clean_kind(data)
        CodeToolKind.objects.get_or_create(project=t.project, name=t.kind)
        t.code = str(data.get("code") or "")
        t.enabled = bool(data.get("enabled", True))
        t.save()
        warnings = []
        if old_refs:
            warnings.append({
                "type": "renamed_referenced", "name": old_name,
                "references": old_refs,
                "message": f"函数已从 {old_name} 改名为 {t.name}，但仍有 "
                           + "、".join(f"「{r['title']}」" for r in old_refs[:5])
                           + f" 引用旧名 {{{{{old_name}(...)}}}}，请同步改引用"})
        if not t.enabled:
            refs = _code_tool_references(t.project_id, t.name)
            if refs:
                warnings.append({
                    "type": "disabled_referenced", "name": t.name,
                    "references": refs,
                    "message": f"函数 {t.name} 已停用，但仍被 "
                               + "、".join(f"「{r['title']}」" for r in refs[:5])
                               + " 引用，这些用例运行时会失败"})
        op_log(t.project_id, "code_tool", t.id, t.name, "update",
               _warnings_detail(warnings), actor=actor_of(request))
        return JsonResponse(_code_tool_out(t, warnings=warnings))
    if request.method == "DELETE":
        refs = _code_tool_references(t.project_id, t.name)
        confirm = body_of(request).get("confirm") \
            or request.GET.get("confirm") in ("1", "true")
        if refs and not confirm:
            return err(f"函数 {t.name} 仍被 "
                       + "、".join(f"「{r['title']}」" for r in refs[:5])
                       + " 引用，删除后这些用例运行时会失败。"
                       "请先改引用，或确认删除",
                       409, field="references", requires_confirm=True,
                       references=refs)
        detail = ("确认删除，仍有引用：" + "、".join(
            r["title"] for r in refs[:5])) if refs else ""
        op_log(t.project_id, "code_tool", t.id, t.name, "delete",
               detail, actor=actor_of(request))
        t.delete()
        return JsonResponse({"ok": True})
    return err("方法不允许", 405)

@csrf_exempt
def code_tool_kinds_view(request):
    """类型管理：列表（含在用数）/新增/改名（代码自动跟随）/删除（代码归入未分类）。"""
    if request.method == "GET":
        p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
        if denied:
            return denied
        _ensure_code_kinds(p)
        counts = {}
        for k in CodeTool.objects.filter(project=p).values_list("kind", flat=True):
            counts[k] = counts.get(k, 0) + 1
        return JsonResponse([{"name": k.name, "count": counts.get(k.name, 0)}
                             for k in CodeToolKind.objects.filter(project=p).order_by("id")],
                            safe=False)
    data = body_of(request)
    p, denied = resolve_project(request, data.get("project_id"), level=2)
    if denied:
        return denied
    _ensure_code_kinds(p)
    if request.method == "POST":
        name = str(data.get("name") or "").strip()
        if not name or len(name) > 80:
            return err("类型名必填，最多 80 字", 422)
        _, created = CodeToolKind.objects.get_or_create(project=p, name=name)
        if created:
            op_log(p.id, "code_tool_kind", None, name, "create",
                   actor=actor_of(request))
        return JsonResponse({"name": name, "count": CodeTool.objects.filter(project=p, kind=name).count(),
                             "created": created})
    if request.method == "PUT":  # 改名
        old = str(data.get("old_name") or "").strip()
        new = str(data.get("new_name") or "").strip()
        if not old or not new or len(new) > 80:
            return err("新类型名必填，最多 80 字", 422)
        if old != new and CodeToolKind.objects.filter(project=p, name=new).exists():
            return err(f"类型「{new}」已存在，换一个名字", 422)
        kind = CodeToolKind.objects.filter(project=p, name=old).first()
        if not kind:
            return err(f"类型「{old}」不存在", 404)
        with transaction.atomic():
            kind.name = new
            kind.save(update_fields=["name"])
            moved = CodeTool.objects.filter(project=p, kind=old).update(kind=new)
        op_log(p.id, "code_tool_kind", kind.id, f"{old}→{new}", "rename", actor=actor_of(request))
        return JsonResponse({"name": new, "count": moved})
    if request.method == "DELETE":
        name = str(data.get("name") or "").strip()
        kind = CodeToolKind.objects.filter(project=p, name=name).first()
        if not kind:
            return err(f"类型「{name}」不存在", 404)
        with transaction.atomic():
            moved = CodeTool.objects.filter(project=p, kind=name).update(kind="未分类")
            if moved:
                CodeToolKind.objects.get_or_create(project=p, name="未分类")
            kind.delete()
        op_log(p.id, "code_tool_kind", None, name, "delete", actor=actor_of(request))
        return JsonResponse({"ok": True, "moved_to_uncategorized": moved})
    return err("方法不允许", 405)

@csrf_exempt
def code_tool_test(request):
    """试运行：编辑者以上，沙箱执行未保存/已保存代码，args 为 JSON 数组。"""
    if request.method != "POST":
        return err("方法不允许", 405)
    data = body_of(request)
    p, denied = resolve_project(request, data.get("project_id"), level=2)
    if denied:
        return denied
    name = str(data.get("name") or "").strip()
    args = data.get("args") or []
    if not isinstance(args, list):
        return err("试运行参数填 JSON 数组，如 [\"abc\"]", 422)
    try:
        result = run_code_tool(name, str(data.get("code") or ""), args)
    except ValueError as e:
        return err(str(e), 422)
    return JsonResponse({"result": result})

def _apply_mock_rule(r, data):
    r.name = data.get("name") or ""
    r.method = str(data.get("method") or "GET").upper()
    r.path = "/" + str(data.get("path")).strip().lstrip("/")
    r.status_code = data.get("status_code") or 200
    r.headers = data.get("headers") or {}
    r.body = data.get("body") or ""
    r.delay_ms = data.get("delay_ms") or 0
    r.enabled = bool(data.get("enabled", True))


@csrf_exempt
def mock_rules_view(request):
    if request.method == "GET":
        p, denied = resolve_project(request, int_param(request, "project_id"),
                                    level=1)
        if denied:
            return denied
        rules = list(MockRule.objects.filter(project=p).order_by("id"))
        stats = _mock_hit_stats([r.id for r in rules])
        return JsonResponse([mock_rule_out(r, stats) for r in rules],
                            safe=False)
    if request.method == "POST":
        data = body_of(request)
        p, denied = resolve_project(request, data.get("project_id"), level=2)
        if denied:
            return denied
        invalid = _validate_mock_rule(data)
        if invalid:
            return invalid
        r = MockRule(project=p, path="/")
        _apply_mock_rule(r, data)
        r.save()
        op_log(p.id, "mock_rule", r.id, f"{r.method} {r.path}", "create",
               actor=actor_of(request))
        return JsonResponse(mock_rule_out(r))
    return err("方法不允许", 405)


@csrf_exempt
def mock_rule_detail(request, rule_id):
    r = MockRule.objects.filter(id=rule_id).first()
    if not r:
        return err("Mock 规则不存在", 404)
    _, denied = resolve_project(request, r.project_id, level=2)
    if denied:
        return denied
    if request.method == "PUT":
        data = body_of(request)
        invalid = _validate_mock_rule(data)
        if invalid:
            return invalid
        _apply_mock_rule(r, data)
        r.save()
        op_log(r.project_id, "mock_rule", r.id, f"{r.method} {r.path}", "update",
               actor=actor_of(request))
        return JsonResponse(mock_rule_out(r))
    if request.method == "DELETE":
        op_log(r.project_id, "mock_rule", r.id, f"{r.method} {r.path}", "delete",
               actor=actor_of(request))
        r.delete()
        return JsonResponse({"ok": True})
    return err("方法不允许", 405)


MOCK_METHODS = ("GET", "POST", "PUT", "DELETE", "PATCH", "HEAD",
                "OPTIONS", "ANY")


def _mock_config_obj(project):
    """现有规则 -> JSON 配置格式（同方法+路径多条时取第一条，
    与 /mock 服务命中顺序一致）。"""
    obj = {}
    for r in MockRule.objects.filter(project=project).order_by("id"):
        key = f"{r.method} {str(r.path).lstrip('/')}"
        if key in obj:
            continue
        body = (r.body or "").strip()
        try:
            response = json.loads(body) if body else {}
        except (ValueError, TypeError):
            response = r.body or ""
        obj[key] = {"status_code": r.status_code, "response": response}
    return obj


def _parse_mock_config(raw):
    """校验 JSON 配置，返回 (entries, error_response)。
    entries: [(method, path, status_code, body_text)]"""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except ValueError as exc:
            return None, err(f"Mock JSON 格式不对：{exc}，检查逗号和引号", 422)
    if not isinstance(raw, dict):
        return None, err("Mock JSON 最外层要是一个对象，如 "
                         '{"GET user/query": {"status_code": 200, '
                         '"response": {"code": 200}}}', 422)
    entries = []
    for key, value in raw.items():
        parts = str(key).strip().split(None, 1)
        if len(parts) != 2 or parts[0].upper() not in MOCK_METHODS:
            return None, err(f"条目「{key}」的键要写成「请求方式 路径」，"
                             "如 \"GET basedata/storecenter/query\"，请求方式只能是 "
                             + "/".join(MOCK_METHODS), 422)
        method, path = parts[0].upper(), parts[1].strip().lstrip("/")
        if not path or any(ch.isspace() for ch in path) or "?" in path \
                or "#" in path:
            return None, err(f"条目「{key}」的路径不能含空格、? 或 #，"
                             "如 basedata/storecenter/query", 422)
        if not isinstance(value, dict):
            return None, err(f"条目「{key}」的值要是一个对象，含 "
                             "status_code 和 response", 422)
        status = _int_value(value.get("status_code", 200))
        if status is None or not 100 <= status <= 599:
            return None, err(f"条目「{key}」的 status_code 应为 100~599 "
                             f"的整数，实际为 {value.get('status_code')!r}", 422)
        response = value.get("response", {})
        body = response if isinstance(response, str) else json.dumps(
            response, ensure_ascii=False)
        entries.append((method, "/" + path, status, body))
    return entries, None


@csrf_exempt
def mock_config_view(request):
    """Mock JSON 配置：GET 读现有全部配置，
    PUT 按 JSON 同步规则（新增/编辑/删除），保存立即生效。"""
    if request.method == "GET":
        p, denied = resolve_project(request, int_param(request, "project_id"),
                                    level=1)
        if denied:
            return denied
        obj = _mock_config_obj(p)
        return JsonResponse({
            "filename": "mock-config.json", "count": len(obj), "config": obj,
            "content": json.dumps(obj, ensure_ascii=False, indent=2)})
    if request.method == "PUT":
        data = body_of(request)
        p, denied = resolve_project(request, data.get("project_id"), level=2)
        if denied:
            return denied
        entries, invalid = _parse_mock_config(
            data.get("content", data.get("config")))
        if invalid:
            return invalid
        created = updated = deleted = 0
        with transaction.atomic():
            existing = {}
            for r in MockRule.objects.filter(project=p).order_by("id"):
                existing.setdefault((r.method, r.path), r)
            keep = set()
            for method, path, status, body in entries:
                keep.add((method, path))
                r = existing.get((method, path))
                if r is None:
                    MockRule.objects.create(
                        project=p, method=method, path=path,
                        status_code=status, body=body, enabled=True)
                    created += 1
                elif r.status_code != status or (r.body or "") != body:
                    # 只改 JSON 里有的两项，名称/响应头/延迟/启用保留原值
                    r.status_code, r.body = status, body
                    r.save(update_fields=["status_code", "body"])
                    updated += 1
            for (method, path), r in existing.items():
                if (method, path) not in keep:
                    r.delete()
                    deleted += 1
        op_log(p.id, "mock_rule", None, "Mock JSON 配置", "update",
               f"JSON 配置同步：新增 {created}、修改 {updated}、删除 {deleted}",
               actor=actor_of(request))
        obj = _mock_config_obj(p)
        return JsonResponse({
            "filename": "mock-config.json", "count": len(obj), "config": obj,
            "content": json.dumps(obj, ensure_ascii=False, indent=2),
            "created": created, "updated": updated, "deleted": deleted})
    return err("方法不允许", 405)


def _mock_path_match(rule_path, request_path):
    rule = [seg for seg in rule_path.strip("/").split("/") if seg != ""]
    req = [seg for seg in request_path.strip("/").split("/") if seg != ""]
    for i, seg in enumerate(rule):
        if seg == "*":
            return True
        if i >= len(req):
            return False
        if seg.startswith("{") and seg.endswith("}"):
            continue
        if seg != req[i]:
            return False
    return len(req) == len(rule)


def _mock_response(project_id, method, path):
    rules = MockRule.objects.filter(project_id=project_id, enabled=True).order_by("id")
    for r in rules:
        if r.method not in ("ANY", method):
            continue
        if _mock_path_match(r.path, path):
            try:
                op_log(project_id, "mock_rule", r.id,
                       f"{method} /{path.strip('/')}", "hit",
                       f"命中规则「{r.name or r.path}」"
                       f"（{r.method} {r.path}）-> {r.status_code}",
                       actor="mock")
            except Exception:
                pass  # 命中日志失败不影响 Mock 响应本身
            if r.delay_ms:
                time.sleep(min(r.delay_ms, 5000) / 1000)
            headers = {str(k): str(v) for k, v in (r.headers or {}).items()}
            try:
                response = JsonResponse(json.loads(r.body), status=r.status_code,
                                        safe=False)
            except (ValueError, TypeError):
                content_type = headers.pop("Content-Type",
                                           "text/plain; charset=utf-8")
                response = HttpResponse(r.body or "", status=r.status_code,
                                        content_type=content_type)
            for k, v in headers.items():
                response[k] = v
            return response
    return JsonResponse(
        {"error": f"无匹配的 Mock 规则: {method} /{path.strip('/')}",
         "hint": "在「Mock」页新增规则；is_mock 用例把环境 mock_url 填 builtin 即指向本服务"},
        status=404)


@csrf_exempt
def mock_by_project(request, project_id, path):
    return _mock_response(project_id, request.method, path)


@csrf_exempt
def mock_default_project(request, path):
    p = default_project()
    project_id = int_param(request, "project_id") or p.id
    return _mock_response(project_id, request.method, path)


# --- 平台数据备份/恢复 ---------------------------------------------------------------------
def _backup_project(p):
    suite_qs = Suite.objects.filter(project=p)
    api_cases = [{"case_uid": c.case_uid, "sheet": c.sheet,
                  "row_order": c.row_order, "fields": c.fields,
                  "raw": c.raw, "edited": c.edited}
                 for c in ApiCase.objects.filter(project=p)]
    ui_cases = [{"case_uid": c.case_uid, "sheet": c.sheet,
                 "row_order": c.row_order, "fields": c.fields,
                 "raw": c.raw, "edited": c.edited,
                 "steps": [{"row_order": st.row_order, "fields": st.fields,
                            "raw": st.raw, "edited": st.edited}
                           for st in c.steps.all()]}
                for c in UiCase.objects.filter(project=p)]
    environments = [env_out(e) for e in Environment.objects.filter(project=p)]
    variables = [{"name": v.name,
                  "value": MASK if (v.is_secret and v.value) else (v.value or ""),
                  "description": v.description or "",
                  "is_secret": bool(v.is_secret)}
                 for v in GlobalVariable.objects.filter(project=p)]
    return {
        "name": p.name, "description": p.description or "",
        "sheet_order": p.sheet_order or [], "extra_sheets": p.extra_sheets or [],
        "counts": {"api_cases": len(api_cases), "ui_cases": len(ui_cases),
                   "ui_steps": sum(len(c["steps"]) for c in ui_cases),
                   "environments": len(environments),
                   "suites": suite_qs.count(), "variables": len(variables)},
        "api_cases": api_cases,
        "ui_cases": ui_cases,
        "environments": environments,
        "suites": [{"name": s.name, "description": s.description or "",
                    "kind": s.kind, "env_name": s.env_name,
                    "concurrency": s.concurrency or 1,
                    "features": s.features or [], "stories": s.stories or [],
                    "api_case_uids": list(ApiCase.objects.filter(
                        id__in=s.api_case_ids or []).values_list("case_uid", flat=True)),
                    "ui_case_uids": list(UiCase.objects.filter(
                        id__in=s.ui_case_ids or []).values_list("case_uid", flat=True))}
                   for s in suite_qs],
        "variables": variables,
        "mock_rules": [mock_rule_out(r) for r in MockRule.objects.filter(project=p)],
        "schedules": [{"suite_name": sch.suite.name, "cron_expr": sch.cron_expr,
                       "enabled": bool(sch.enabled)}
                      for sch in Schedule.objects.filter(suite__in=suite_qs)
                      .select_related("suite")],
        "members": [{"username": m.user.username, "role": m.role}
                    for m in ProjectMember.objects.filter(project=p)
                    .select_related("user")],
    }


@csrf_exempt
def backup_export(request):
    if request.GET.get("all_projects") in ("1", "true"):
        denied = require_global_admin(request)
        if denied:
            return denied
        projects = list(Project.objects.order_by("id"))
    else:
        p, denied = resolve_project(request, int_param(request, "project_id"),
                                    level=1)
        if denied:
            return denied
        projects = [p]
    data = {"format": "junan-test-platform-backup", "version": 1,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "note": "环境数据库密码与 secret 变量已脱敏（******），恢复后需重新填写",
            "projects": [_backup_project(p) for p in projects]}
    response = HttpResponse(json.dumps(data, ensure_ascii=False, indent=2),
                            content_type="application/json")
    response["Content-Disposition"] = 'attachment; filename="platform_backup.json"'
    return response


@csrf_exempt
def backup_import(request):
    data = body_of(request)
    mode = data.get("mode") or "create_new"
    if mode not in ("create_new", "overwrite"):
        return err("mode 只能是 create_new/overwrite", 422)
    backup = data.get("backup") or {}
    if backup.get("format") != "junan-test-platform-backup" \
            or not backup.get("projects"):
        return err("不是有效的备份文件（format/projects 不符）", 422)
    if mode == "overwrite":
        denied = require_global_admin(request)
        if denied:
            return denied
    elif global_role(request.user) == ROLE_READONLY:
        return err("当前账号只能查看，不能恢复备份", 403)
    restored, warnings = [], []
    for item in backup["projects"]:
        name = str(item.get("name") or "恢复的项目")
        existing = Project.objects.filter(name=name).first()
        if existing and mode == "overwrite":
            p = existing
            for model in (Suite, MockRule, GlobalVariable, Environment,
                          ApiCase, UiCase):
                model.objects.filter(project=p).delete()
        else:
            if existing:
                base, n = f"{name}（恢复）", 2
                name = base
                while Project.objects.filter(name=name).exists():
                    name = f"{base}{n}"
                    n += 1
            p = Project.objects.create(name=name)
            ProjectMember.objects.create(project=p, user=request.user,
                                         role=ROLE_ADMIN)
        p.description = item.get("description") or ""
        p.sheet_order = item.get("sheet_order") or []
        p.extra_sheets = item.get("extra_sheets") or []
        p.save()
        api_id_by_uid, ui_id_by_uid = {}, {}
        for c in item.get("api_cases") or []:
            row = ApiCase.objects.create(
                project=p, case_uid=c["case_uid"],
                sheet=c.get("sheet") or "Sheet1", row_order=c.get("row_order") or 0,
                fields=c.get("fields") or {}, raw=c.get("raw") or {},
                edited=c.get("edited") or [])
            api_id_by_uid[row.case_uid] = row.id
        for c in item.get("ui_cases") or []:
            row = UiCase.objects.create(
                project=p, case_uid=c["case_uid"],
                sheet=c.get("sheet") or "Sheet1", row_order=c.get("row_order") or 0,
                fields=c.get("fields") or {}, raw=c.get("raw") or {},
                edited=c.get("edited") or [])
            ui_id_by_uid[row.case_uid] = row.id
            for st in c.get("steps") or []:
                UiStep.objects.create(case=row, row_order=st.get("row_order") or 0,
                                      fields=st.get("fields") or {},
                                      raw=st.get("raw") or {},
                                      edited=st.get("edited") or [])
        for e in item.get("environments") or []:
            password = e.get("db_password") or ""
            if password == MASK:
                password = ""
                warnings.append(f"环境「{e.get('name')}」数据库密码为脱敏值，恢复后为空，请重新填写")
            env_row = Environment.objects.create(
                project=p, name=e.get("name") or "test",
                base_url=e.get("base_url") or "", mock_url=e.get("mock_url") or "",
                db_host=e.get("db_host") or "", db_port=e.get("db_port") or 3306,
                db_name=e.get("db_name") or "", db_user=e.get("db_user") or "",
                db_password=password)
            for ds in e.get("datasources") or []:
                ds_pw = ds.get("password") or ""
                if ds_pw == MASK:
                    ds_pw = ""
                    warnings.append(f"数据源「{ds.get('name')}」密码为脱敏值，恢复后为空，请重新填写")
                row = DataSource(environment=env_row,
                                 name=ds.get("name") or "主库")
                _apply_ds(row, {**ds, "password": ds_pw})
                row.save()
        suite_id_by_name = {}
        for s in item.get("suites") or []:
            suite = Suite.objects.create(
                project=p, name=s.get("name") or "套件",
                description=s.get("description") or "", kind=s.get("kind") or "api",
                env_name=s.get("env_name") or "test",
                concurrency=s.get("concurrency") or 1,
                features=s.get("features") or [], stories=s.get("stories") or [],
                api_case_ids=[api_id_by_uid[u] for u in s.get("api_case_uids") or []
                              if u in api_id_by_uid],
                ui_case_ids=[ui_id_by_uid[u] for u in s.get("ui_case_uids") or []
                             if u in ui_id_by_uid])
            suite_id_by_name[suite.name] = suite.id
        for v in item.get("variables") or []:
            value = v.get("value") or ""
            if v.get("is_secret") and value == MASK:
                value = ""
                warnings.append(f"secret 变量「{v.get('name')}」为脱敏值，恢复后为空，请重新填写")
            GlobalVariable.objects.create(
                project=p, name=v.get("name") or "", value=value,
                description=v.get("description") or "",
                is_secret=bool(v.get("is_secret")))
        for r in item.get("mock_rules") or []:
            MockRule.objects.create(
                project=p, name=r.get("name") or "", method=r.get("method") or "GET",
                path=r.get("path") or "/", status_code=r.get("status_code") or 200,
                headers=r.get("headers") or {}, body=r.get("body") or "",
                delay_ms=r.get("delay_ms") or 0,
                enabled=bool(r.get("enabled", True)))
        for sch in item.get("schedules") or []:
            suite_id = suite_id_by_name.get(sch.get("suite_name"))
            if not suite_id:
                warnings.append(f"定时任务指向的套件「{sch.get('suite_name')}」不存在，已跳过")
                continue
            try:
                nxt = cron_next_run(sch.get("cron_expr") or "")
            except ValueError:
                warnings.append(f"定时任务 cron「{sch.get('cron_expr')}」不合法，已跳过")
                continue
            Schedule.objects.create(suite_id=suite_id, cron_expr=sch["cron_expr"],
                                    enabled=bool(sch.get("enabled", True)),
                                    next_run_at=nxt)
        for m in item.get("members") or []:
            member_user = User.objects.filter(username=m.get("username")).first()
            if member_user and m.get("role") in ROLE_LEVEL:
                ProjectMember.objects.update_or_create(
                    project=p, user=member_user, defaults={"role": m["role"]})
            elif m.get("username"):
                warnings.append(f"成员「{m.get('username')}」在本系统不存在，未恢复成员关系")
        op_log(p.id, "project", p.id, p.name, "backup_import",
               f"mode={mode} 接口 {len(api_id_by_uid)} / UI {len(ui_id_by_uid)}",
               actor=actor_of(request))
        restored.append({"project_id": p.id, "name": p.name,
                         "api_cases": len(api_id_by_uid),
                         "ui_cases": len(ui_id_by_uid)})
    return JsonResponse({"restored": restored, "warnings": warnings})


# --- Redis 工具 -------------------------------------------------------------------------
def platform_config():
    config, _ = PlatformConfig.objects.get_or_create(id=1)
    return config


def redis_config_out(c):
    return {"redis_host": c.redis_host or "", "redis_port": c.redis_port or 6379,
            "redis_db": c.redis_db or 0, "redis_username": c.redis_username or "",
            "redis_password": MASK if c.redis_password else ""}


@csrf_exempt
def redis_config_view(request):
    config = platform_config()
    if request.method == "GET":
        return JsonResponse(redis_config_out(config))
    if request.method == "PUT":
        denied = require_global_admin(request)
        if denied:
            return denied
        data = body_of(request)
        bad = _check_host(data.get("redis_host"), "redis_host（Redis 主机）",
                          field="redis_host")
        if bad:
            return bad
        port = 6379
        if data.get("redis_port") not in (None, ""):
            port, bad = _check_port(data["redis_port"],
                                    "redis_port（Redis 端口）",
                                    field="redis_port")
            if bad:
                return bad
        db = _int_value(data.get("redis_db", 0))
        if db is None or not 0 <= db <= 15:
            return err("redis_db（Redis 库号）应为 0~15 的整数，"
                       f"实际为 {data.get('redis_db')!r}", 422,
                       field="redis_db")
        config.redis_host = str(data.get("redis_host") or "").strip()
        config.redis_port = port
        config.redis_db = db
        config.redis_username = data.get("redis_username") or ""
        if data.get("redis_password") != MASK:
            config.redis_password = data.get("redis_password") or ""
        config.save()
        op_log(None, "redis_config", config.id, "Redis 配置", "update",
               actor=actor_of(request))
        return JsonResponse(redis_config_out(config))
    return err("方法不允许", 405)


REDIS_CLIENT_FACTORY = None  # 测试可注入假客户端工厂；生产走 redis 库


def _redis_client(config):
    if REDIS_CLIENT_FACTORY is not None:
        return REDIS_CLIENT_FACTORY(config)
    import redis
    return redis.Redis(host=config.redis_host, port=config.redis_port or 6379,
                       db=config.redis_db or 0,
                       username=config.redis_username or None,
                       password=config.redis_password or None,
                       decode_responses=True, socket_connect_timeout=5,
                       socket_timeout=5)


def _redis_error(config, exc):
    if isinstance(exc, ImportError):
        return "redis 库未安装，请在后端执行 pip install redis 后重试"
    message = str(exc)
    if config.redis_password:
        message = message.replace(config.redis_password, MASK)
    return f"Redis 连接/操作失败：{message}"


@csrf_exempt
def redis_test(request):
    config = platform_config()
    if not config.redis_host:
        return JsonResponse({"ok": False, "message": "未配置 Redis 主机，请先填写并保存"})
    try:
        client = _redis_client(config)
        client.ping()
        info = {}
        try:
            info = {"redis_version": client.info("server").get("redis_version")}
        except Exception:
            pass
        return JsonResponse({"ok": True,
                             "message": f"连接成功 {config.redis_host}:{config.redis_port}/{config.redis_db}",
                             **info})
    except Exception as exc:
        return JsonResponse({"ok": False, "message": _redis_error(config, exc)})


@csrf_exempt
def redis_keys(request):
    config = platform_config()
    if not config.redis_host:
        return JsonResponse({"ok": False, "message": "未配置 Redis 主机，请先填写并保存",
                             "keys": []})
    data = body_of(request)
    limit = max(1, min(data.get("limit") or 50, 200))
    try:
        client = _redis_client(config)
        keys = []
        for key in client.scan_iter(match=data.get("pattern") or "*", count=100):
            key = key.decode() if isinstance(key, bytes) else str(key)
            ktype = client.type(key)
            ktype = ktype.decode() if isinstance(ktype, bytes) else str(ktype)
            preview = ""
            if ktype == "string":
                value = client.get(key)
                preview = (value.decode("utf-8", "replace")
                           if isinstance(value, bytes) else str(value or ""))[:200]
            keys.append({"key": key, "type": ktype, "ttl": client.ttl(key),
                         "value_preview": preview})
            if len(keys) >= limit:
                break
        return JsonResponse({"ok": True,
                             "message": f"匹配 {len(keys)} 个 key（上限 {limit}）",
                             "keys": keys})
    except Exception as exc:
        return JsonResponse({"ok": False, "message": _redis_error(config, exc),
                             "keys": []})




# --- 操作日志 -----------------------------------------------------------------------------
@csrf_exempt
def operation_logs(request):
    p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
    if denied:
        return denied
    if global_role(request.user) == ROLE_ADMIN:
        # 全局操作（用户/通知/Redis 配置）project 为空，管理员在日志页也要看得到
        query = OperationLog.objects.filter(
            Q(project_id=p.id) | Q(project_id__isnull=True))
    else:
        query = OperationLog.objects.filter(project_id=p.id)
    entity_type = request.GET.get("entity_type", "")
    if entity_type:
        query = query.filter(entity_type=entity_type)
    q = request.GET.get("q", "").strip()
    if q:
        query = query.filter(Q(entity_name__icontains=q)
                             | Q(detail__icontains=q)
                             | Q(entity_type__icontains=q)
                             | Q(action__icontains=q))
    limit = max(1, min(int(request.GET.get("limit") or 100), 500))
    rows = query.order_by("-id")[:limit]
    return JsonResponse([{"id": r.id, "project_id": r.project_id,
                          "entity_type": r.entity_type, "entity_id": r.entity_id,
                          "entity_name": r.entity_name, "action": r.action,
                          "detail": r.detail, "actor": r.actor or "",
                          "created_at": r.created_at.isoformat()
                          if r.created_at else None} for r in rows], safe=False)


# --- 前端静态托管（单服务部署） -------------------------------------------------------------
def frontend_index(request, path=""):
    index = settings.STATIC_DIR / "index.html"
    if index.is_file():
        return HttpResponse(index.read_bytes(), content_type="text/html; charset=utf-8")
    return JsonResponse({"detail": "前端未构建：cd frontend && npm run build，"
                                   "或开发期用 Vite dev server（/api 代理到后端）"},
                        status=404)


def frontend_asset(request, path):
    target = (settings.STATIC_DIR / path).resolve()
    if settings.STATIC_DIR.resolve() in target.parents and target.is_file():
        import mimetypes
        return HttpResponse(target.read_bytes(),
                            content_type=mimetypes.guess_type(str(target))[0]
                            or "application/octet-stream")
    return frontend_index(request, path)
