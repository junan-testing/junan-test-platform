"""数据资产 API：关键字 / 断言方式 / 多重断言组合 / 用例模板增删改查 + 引用影响。

关键字不分内置/自定义：预置 33 个按项目懒初始化后与新增的一视同仁。
删除/改名前查引用，提示受影响用例编号+名称+步号；影响分级
（≤10 列全 / 11–50 按模块折叠 / >50 汇总+影响清单分页导出）。
删除前把定义+引用关系备份进操作日志，可按日志恢复。
只读角色不能改（resolve_project level=2）。
"""
import csv
import io
import json

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from app.easy_fill import parse_assertions, parse_easy, parse_sql_assertions
from app.excel_io import KEYWORD_INFO

from .models import (ApiCase, AssertionMethod, AssertionTemplate, CaseTemplate,
                     Keyword, OperationLog, UiCase)
from .views import actor_of, body_of, err, int_param, op_log, resolve_project

CATEGORIES = ("操作", "断言", "业务")

# 断言方式预置：①单个怎么断；多重断言组合在 AssertionTemplate（②组合套用）
ASSERTION_METHOD_PRESETS = [
    # code, name, kind, operator, params, description
    ("status_code", "状态码等于", "api", "equals",
     [{"key": "value", "label": "期望状态码", "placeholder": "200", "required": True}],
     "HTTP 状态码等于期望值"),
    ("code", "code 等于", "api", "equals",
     [{"key": "value", "label": "期望 code", "placeholder": "200", "required": True}],
     "响应业务 code 等于期望值"),
    ("contains", "响应包含", "api", "contains",
     [{"key": "value", "label": "期望包含的文字", "placeholder": "success", "required": True}],
     "响应内容包含期望文字"),
    ("time", "耗时小于", "api", "less_than",
     [{"key": "value", "label": "耗时上限(ms)", "placeholder": "1000", "required": True}],
     "请求耗时小于上限毫秒"),
    ("field_equals", "字段等于", "api", "equals",
     [{"key": "field", "label": "字段名", "placeholder": "如 name", "required": True},
      {"key": "value", "label": "期望值", "placeholder": "期望值", "required": True}],
     "响应字段等于期望值"),
    ("field_type", "字段类型", "api", "type",
     [{"key": "field", "label": "字段名", "placeholder": "如 name", "required": True},
      {"key": "value", "label": "期望类型", "placeholder": "str/int/list/dict/bool/float", "required": True}],
     "响应字段类型符合期望"),
    ("sql_contains", "SQL 包含", "api", "sql_contains",
     [{"key": "sql", "label": "SQL 查询", "placeholder": "select name from ...", "required": True},
      {"key": "expected", "label": "期望包含", "placeholder": "期望包含的值", "required": True}],
     "执行 SQL 查库，结果包含期望值"),
    ("assert_text", "文本断言", "ui", "contains",
     [{"key": "by", "label": "定位方式 by", "placeholder": "xpath", "required": True},
      {"key": "element", "label": "元素信息", "placeholder": "如 //*[contains(text(),'保存成功')]", "required": True},
      {"key": "value", "label": "期望包含的文字", "placeholder": "保存成功", "required": True}],
     "元素文本包含期望文字"),
    ("assert_element_exist", "元素存在", "ui", "exists",
     [{"key": "by", "label": "定位方式 by", "placeholder": "xpath", "required": True},
      {"key": "element", "label": "元素信息", "placeholder": "元素定位", "required": True}],
     "页面元素存在"),
    ("assert_url", "URL 断言", "ui", "contains",
     [{"key": "value", "label": "期望包含的 URL 片段", "placeholder": "/home", "required": True}],
     "当前 URL 包含期望片段"),
    ("assert_title", "标题断言", "ui", "contains",
     [{"key": "value", "label": "期望包含的标题", "placeholder": "首页", "required": True}],
     "页面标题包含期望文字"),
    ("assert_alert_text", "弹窗文本", "ui", "contains",
     [{"key": "value", "label": "期望包含的文字", "placeholder": "确定", "required": True}],
     "弹窗文字包含期望文字"),
]
OPERATORS = ("equals", "contains", "less_than", "type", "exists", "sql_contains")


def ensure_presets(project):
    """预置关键字/断言方式/多重断言组合/用例模板懒初始化（每项目一次，可改可删）。"""
    if not Keyword.objects.filter(project=project).exists():
        Keyword.objects.bulk_create([
            Keyword(project=project, name=name,
                    category="操作" if group == "基础" else group,
                    description=desc, sort_order=i)
            for i, (name, (group, desc)) in enumerate(KEYWORD_INFO.items())])
    if not AssertionMethod.objects.filter(project=project).exists():
        AssertionMethod.objects.bulk_create([
            AssertionMethod(project=project, code=code, name=name, kind=kind,
                            operator=operator, params=params,
                            description=desc, sort_order=i)
            for i, (code, name, kind, operator, params, desc)
            in enumerate(ASSERTION_METHOD_PRESETS)])
    if not AssertionTemplate.objects.filter(project=project).exists():
        AssertionTemplate.objects.bulk_create([
            AssertionTemplate(
                project=project, name="登录成功断言",
                description="状态码+code+包含+耗时多重断言",
                assertions=[{"type": "status_code", "value": "200"},
                            {"type": "code", "value": "200"},
                            {"type": "contains", "value": "success"},
                            {"type": "time", "value": "1000"}]),
            AssertionTemplate(
                project=project, name="页面文本断言", kind="ui",
                description="UI：元素文本包含期望文字（套用后改定位与期望）",
                assertions=[{"type": "assert_text", "value": "保存成功",
                             "by": "xpath", "element": "//*[contains(text(),'保存成功')]"}]),
            AssertionTemplate(
                project=project, name="页面跳转断言", kind="ui",
                description="UI：URL 与标题包含期望（多重）",
                assertions=[{"type": "assert_url", "value": "/home"},
                            {"type": "assert_title", "value": "首页"}]),
            AssertionTemplate(
                project=project, name="新增落库断言",
                description="code 断言 + SQL 查名称/操作日志（SQL 按实际表改）",
                assertions=[{"type": "code", "value": "200"}],
                sql_assertions=[
                    {"sql": "select name from your_table where name='{{name}}'",
                     "expected": "{{name}}"},
                    {"sql": "select operator from your_log order by id desc limit 1",
                     "expected": "系统管理员"}]),
        ])
    if not CaseTemplate.objects.filter(project=project).exists():
        CaseTemplate.objects.bulk_create([
            CaseTemplate(project=project, name="登录类", kind="api",
                         description="POST 登录，断言 code=200 并提取 token",
                         fields={"method": "post", "path": "/auth/login",
                                 "check": "{'code': 200}",
                                 "jsonExData": "{'token': 'token'}"}),
            CaseTemplate(project=project, name="查询类", kind="api",
                         description="GET 查询，断言状态码与 code",
                         fields={"method": "get", "path": "",
                                 "check": "{'status_code': 200, 'code': 200}"}),
            CaseTemplate(project=project, name="新增类", kind="api",
                         description="POST 新增，断言 code=200，可加 SQL 落库断言",
                         fields={"method": "post", "path": "",
                                 "check": "{'code': 200}"}),
        ])


# --- 引用影响 -------------------------------------------------------------------
def keyword_refs(project, name):
    """[{case_id, case_uid, title, feature, sheet, steps:[步号]}]"""
    refs = []
    cases = (UiCase.objects.filter(project=project)
             .prefetch_related("steps").order_by("sheet", "row_order", "id"))
    for case in cases:
        hits = [s.fields.get("step_num") or (i + 1)
                for i, s in enumerate(case.steps.all())
                if (s.fields or {}).get("keyword") == name]
        if hits:
            f = case.fields or {}
            refs.append({"case_id": case.id, "case_uid": case.case_uid,
                         "title": f.get("title") or case.case_uid,
                         "feature": f.get("feature") or "",
                         "sheet": case.sheet, "steps": hits})
    return refs


def impact_payload(refs):
    """分级影响汇总：前端按 tier 渲染（列全/模块折叠/汇总+清单页）。"""
    total_cases = len(refs)
    total_steps = sum(len(r["steps"]) for r in refs)
    by_module = {}
    for r in refs:
        by_module.setdefault(r["feature"] or "未分模块", []).append(r)
    modules = [{"feature": name, "case_count": len(items),
                "step_count": sum(len(x["steps"]) for x in items)}
               for name, items in sorted(by_module.items(),
                                         key=lambda kv: -len(kv[1]))]
    tier = "full" if total_cases <= 10 else "fold" if total_cases <= 50 else "summary"
    return {"tier": tier, "total_cases": total_cases,
            "total_steps": total_steps, "module_count": len(modules),
            "modules": modules,
            "refs": refs if tier != "summary" else refs[:0]}


def _page_refs(refs, request):
    q = (request.GET.get("q") or "").strip()
    feature = request.GET.get("feature") or ""
    if feature:
        refs = [r for r in refs if r["feature"] == feature]
    if q:
        refs = [r for r in refs if q in r["case_uid"] or q in r["title"]]
    page = max(int_param(request, "page") or 1, 1)
    size = min(max(int_param(request, "page_size") or 50, 1), 200)
    start = (page - 1) * size
    return {"total": len(refs), "page": page, "page_size": size,
            "refs": refs[start:start + size]}


def _refs_csv(refs, filename):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["用例编号", "用例名称", "模块", "Sheet", "步号"])
    for r in refs:
        writer.writerow([r["case_uid"], r["title"], r["feature"], r["sheet"],
                         "、".join(str(s) for s in r["steps"])])
    resp = HttpResponse("﻿" + buf.getvalue(),
                        content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


# --- 关键字 ---------------------------------------------------------------------
def keyword_out(kw, refs=None):
    out = {"id": kw.id, "project_id": kw.project_id, "name": kw.name,
           "category": kw.category, "description": kw.description or "",
           "steps": kw.steps or [], "sort_order": kw.sort_order}
    if refs is not None:
        out["ref_case_count"] = len(refs)
        out["ref_step_count"] = sum(len(r["steps"]) for r in refs)
    return out


def _validate_keyword(data, project, exclude_id=None):
    name = str(data.get("name") or "").strip()
    if not name:
        return None, err("关键字名称不能为空", 422)
    if data.get("category") not in CATEGORIES:
        return None, err("分类只能是 操作/断言/业务", 422)
    qs = Keyword.objects.filter(project=project, name=name)
    if exclude_id:
        qs = qs.exclude(id=exclude_id)
    if qs.exists():
        return None, err(f"关键字 {name} 已存在", 409)
    steps = data.get("steps") or []
    if not isinstance(steps, list):
        return None, err("业务关键字步骤应为列表", 422)
    for step in steps:
        if not isinstance(step, dict) or not str(step.get("keyword") or "").strip():
            return None, err("业务关键字每步必须填 keyword", 422)
        if str(step["keyword"]).strip() == name:
            return None, err("业务关键字不能引用自己（会死循环）", 422)
    return name, None


@csrf_exempt
def keywords_view(request):
    if request.method == "GET":
        p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
        if denied:
            return denied
        ensure_presets(p)
        q = (request.GET.get("q") or "").strip()
        category = request.GET.get("category") or ""
        out = []
        for kw in Keyword.objects.filter(project=p):
            if category and kw.category != category:
                continue
            if q and q not in kw.name and q not in (kw.description or ""):
                continue
            out.append(keyword_out(kw, keyword_refs(p, kw.name)))
        groups = [{"group": c,
                   "keywords": [k for k in out if k["category"] == c]}
                  for c in CATEGORIES]
        return JsonResponse({"total": len(out), "keywords": out,
                             "groups": [g for g in groups if g["keywords"]]})
    if request.method == "POST":
        data = body_of(request)
        p, denied = resolve_project(request, data.get("project_id"), level=2)
        if denied:
            return denied
        ensure_presets(p)
        name, bad = _validate_keyword(data, p)
        if bad:
            return bad
        kw = Keyword.objects.create(
            project=p, name=name, category=data["category"],
            description=data.get("description") or "",
            steps=data.get("steps") or [],
            sort_order=Keyword.objects.filter(project=p).count())
        op_log(p.id, "keyword", kw.id, kw.name, "create", actor=actor_of(request))
        return JsonResponse(keyword_out(kw, []))
    return err("方法不允许", 405)


@csrf_exempt
def keyword_detail(request, keyword_id):
    kw = Keyword.objects.filter(id=keyword_id).first()
    if not kw:
        return err("关键字不存在", 404)
    if request.method == "GET":
        _, denied = resolve_project(request, kw.project_id, level=1)
        if denied:
            return denied
        refs = keyword_refs(kw.project, kw.name)
        return JsonResponse({**keyword_out(kw, refs),
                             "impact": impact_payload(refs)})
    _, denied = resolve_project(request, kw.project_id, level=2)
    if denied:
        return denied
    if request.method == "PUT":
        data = body_of(request)
        name, bad = _validate_keyword(data, kw.project, exclude_id=kw.id)
        if bad:
            return bad
        refs = keyword_refs(kw.project, kw.name)
        renamed = name != kw.name
        if renamed and refs and not data.get("confirm_rename"):
            return JsonResponse(
                {"detail": f"改名会影响 {len(refs)} 条用例，请确认",
                 "impact": impact_payload(refs)}, status=409)
        old_name = kw.name
        kw.name, kw.category = name, data["category"]
        kw.description = data.get("description") or ""
        kw.steps = data.get("steps") or []
        kw.save()
        synced = 0
        if renamed and data.get("sync_refs", True):
            for case in UiCase.objects.filter(project=kw.project).prefetch_related("steps"):
                for step in case.steps.all():
                    if (step.fields or {}).get("keyword") == old_name:
                        step.fields = {**step.fields, "keyword": name}
                        step.edited = sorted(set(step.edited or []) | {"keyword"})
                        step.save()
                        synced += 1
        op_log(kw.project_id, "keyword", kw.id, kw.name, "update",
               detail=f"改名 {old_name}->{name}，同步引用 {synced} 步" if renamed else "",
               actor=actor_of(request))
        return JsonResponse({**keyword_out(kw, keyword_refs(kw.project, kw.name)),
                             "synced_steps": synced})
    if request.method == "DELETE":
        refs = keyword_refs(kw.project, kw.name)
        data = body_of(request)
        if refs and not data.get("confirm"):
            return JsonResponse(
                {"detail": f"关键字 {kw.name} 被 {len(refs)} 条用例引用，"
                           "删除后执行时会报未知关键字，请确认影响清单",
                 "impact": impact_payload(refs)}, status=409)
        if len(refs) > 50 and not data.get("viewed_impact"):
            return JsonResponse(
                {"detail": "影响超过 50 条用例，请先查看影响清单再删除",
                 "impact": impact_payload(refs)}, status=409)
        backup = {"keyword": keyword_out(kw), "refs": refs}
        op_log(kw.project_id, "keyword", kw.id, kw.name, "delete",
               detail=json.dumps(backup, ensure_ascii=False)[:1000],
               actor=actor_of(request))
        # 完整备份单独存一条（detail 长度受限，恢复以此为准）
        OperationLog.objects.create(
            project_id=kw.project_id, entity_type="keyword_backup",
            entity_id=str(kw.id), entity_name=kw.name, action="backup",
            detail=json.dumps(backup, ensure_ascii=False),
            actor=actor_of(request))
        kw.delete()
        return JsonResponse({"ok": True, "impact": impact_payload(refs),
                             "backup": backup})
    return err("方法不允许", 405)


@csrf_exempt
def keyword_impact(request, keyword_id):
    kw = Keyword.objects.filter(id=keyword_id).first()
    if not kw:
        return err("关键字不存在", 404)
    _, denied = resolve_project(request, kw.project_id, level=1)
    if denied:
        return denied
    refs = keyword_refs(kw.project, kw.name)
    if request.GET.get("export") == "csv":
        return _refs_csv(refs, f"keyword_{kw.name}_impact.csv")
    return JsonResponse({"keyword": kw.name, "impact": impact_payload(refs),
                         **_page_refs(refs, request)})


@csrf_exempt
def keyword_restore(request):
    """按删前备份恢复关键字定义（引用关系在用例步骤里，恢复定义即恢复执行）。"""
    data = body_of(request)
    backup = data.get("backup") or {}
    definition = backup.get("keyword") or {}
    p, denied = resolve_project(request, data.get("project_id"), level=2)
    if denied:
        return denied
    if not definition.get("name"):
        # 从操作日志最近一条备份恢复
        log = (OperationLog.objects.filter(project_id=p.id,
                                           entity_type="keyword_backup")
               .order_by("-id").first())
        if not log:
            return err("没有可恢复的关键字备份", 404)
        definition = (json.loads(log.detail) or {}).get("keyword") or {}
    if Keyword.objects.filter(project=p, name=definition["name"]).exists():
        return err(f"关键字 {definition['name']} 已存在，无需恢复", 409)
    kw = Keyword.objects.create(
        project=p, name=definition["name"],
        category=definition.get("category") or "操作",
        description=definition.get("description") or "",
        steps=definition.get("steps") or [],
        sort_order=definition.get("sort_order") or 0)
    op_log(p.id, "keyword", kw.id, kw.name, "restore", actor=actor_of(request))
    return JsonResponse(keyword_out(kw, keyword_refs(p, kw.name)))


def expand_steps(project, steps, _depth=0):
    """业务关键字展开为原始步骤（执行/导出用）；未知关键字原样保留如实报错。"""
    if _depth > 5:
        return steps
    ensure_presets(project)
    composed = {kw.name: kw.steps for kw in
                Keyword.objects.filter(project=project) if kw.steps}
    out = []
    for step in steps:
        sub = composed.get(str(step.get("keyword") or ""))
        if sub:
            expanded = []
            for i, s in enumerate(sub):
                merged = {**s}
                # 调用步的 data 透传给组合内未填 data 的步（如登录账号）
                if not merged.get("data") and step.get("data"):
                    merged["data"] = step["data"]
                merged["step_name"] = merged.get("step_name") or step.get("step_name")
                expanded.append(merged)
            out.extend(expand_steps(project, expanded, _depth + 1))
        else:
            out.append(step)
    for i, step in enumerate(out, start=1):
        step = dict(step)
        step["step_num"] = i
        out[i - 1] = step
    return out


def known_keywords(project):
    ensure_presets(project)
    return set(Keyword.objects.filter(project=project)
               .values_list("name", flat=True))


# --- 断言方式（①单个怎么断） -----------------------------------------------------
def assertion_method_out(m, refs=None):
    out = {"id": m.id, "project_id": m.project_id, "code": m.code,
           "name": m.name, "kind": m.kind, "operator": m.operator,
           "params": m.params or [], "description": m.description or "",
           "enabled": m.enabled, "sort_order": m.sort_order}
    if refs is not None:
        out["ref_case_count"] = len(refs)
        out["ref_step_count"] = sum(len(r["steps"]) for r in refs)
    return out


def assertion_method_refs(project, method):
    """哪些用例的断言在用这个方式：接口查断言行/SQL断言，UI 查断言步。"""
    refs = []
    if method.kind == "api":
        for case in ApiCase.objects.filter(project=project).order_by("row_order", "id"):
            rows = parse_assertions(case.fields or {})
            hits = [i + 1 for i, r in enumerate(rows) if r.get("type") == method.code]
            if method.code == "sql_contains":
                hits += [len(rows) + i + 1 for i, _ in
                         enumerate(parse_sql_assertions(case.fields or {}))]
            if hits:
                f = case.fields or {}
                refs.append({"case_id": case.id, "case_uid": case.case_uid,
                             "title": f.get("title") or case.case_uid,
                             "feature": f.get("feature") or "",
                             "sheet": case.sheet, "steps": hits})
    else:
        for case in (UiCase.objects.filter(project=project)
                     .prefetch_related("steps").order_by("sheet", "row_order", "id")):
            hits = [s.fields.get("step_num") or (i + 1)
                    for i, s in enumerate(case.steps.all())
                    if (s.fields or {}).get("keyword") == method.code]
            if hits:
                f = case.fields or {}
                refs.append({"case_id": case.id, "case_uid": case.case_uid,
                             "title": f.get("title") or case.case_uid,
                             "feature": f.get("feature") or "",
                             "sheet": case.sheet, "steps": hits})
    return refs


def _validate_assertion_method(data, project, exclude_id=None):
    name = str(data.get("name") or "").strip()
    code = str(data.get("code") or "").strip()
    kind = data.get("kind") if data.get("kind") in ("api", "ui") else ""
    if not name:
        return None, err("断言方式名称不能为空", 422)
    if not code:
        return None, err("断言方式编码 code 不能为空", 422)
    if not kind:
        return None, err("适用范围只能是 api/ui", 422)
    if data.get("operator") not in OPERATORS:
        return None, err(f"运算符只能是 {'/'.join(OPERATORS)}", 422)
    params = data.get("params") or []
    if not isinstance(params, list) or any(
            not isinstance(x, dict) or not str(x.get("key") or "").strip()
            or not str(x.get("label") or "").strip() for x in params):
        return None, err("参数定义应为 [{key,label,placeholder,required}]", 422)
    qs = AssertionMethod.objects.filter(project=project, kind=kind, code=code)
    if exclude_id:
        qs = qs.exclude(id=exclude_id)
    if qs.exists():
        return None, err(f"{'接口' if kind == 'api' else 'UI'}断言方式 {code} 已存在", 409)
    return (name, code, kind), None


def _apply_assertion_method(m, data, parsed):
    m.name, m.code, m.kind = parsed
    m.operator = data["operator"]
    m.params = data.get("params") or []
    m.description = data.get("description") or ""
    m.enabled = bool(data.get("enabled", True))


@csrf_exempt
def assertion_methods_view(request):
    if request.method == "GET":
        p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
        if denied:
            return denied
        ensure_presets(p)
        qs = AssertionMethod.objects.filter(project=p)
        kind = request.GET.get("kind") or ""
        if kind:
            qs = qs.filter(kind=kind)
        if request.GET.get("enabled") == "1":
            qs = qs.filter(enabled=True)
        q = (request.GET.get("q") or "").strip()
        out = [assertion_method_out(m, assertion_method_refs(p, m)) for m in qs
               if not q or q in m.name or q in m.code or q in (m.description or "")]
        return JsonResponse({"total": len(out), "methods": out})
    if request.method == "POST":
        data = body_of(request)
        p, denied = resolve_project(request, data.get("project_id"), level=2)
        if denied:
            return denied
        ensure_presets(p)
        parsed, bad = _validate_assertion_method(data, p)
        if bad:
            return bad
        m = AssertionMethod(project=p,
                            sort_order=AssertionMethod.objects.filter(project=p).count())
        _apply_assertion_method(m, data, parsed)
        m.save()
        op_log(p.id, "assertion_method", m.id, m.name, "create",
               actor=actor_of(request))
        return JsonResponse(assertion_method_out(m, []))
    return err("方法不允许", 405)


@csrf_exempt
def assertion_method_detail(request, method_id):
    m = AssertionMethod.objects.filter(id=method_id).first()
    if not m:
        return err("断言方式不存在", 404)
    if request.method == "GET":
        _, denied = resolve_project(request, m.project_id, level=1)
        if denied:
            return denied
        refs = assertion_method_refs(m.project, m)
        return JsonResponse({**assertion_method_out(m, refs),
                             "impact": impact_payload(refs)})
    _, denied = resolve_project(request, m.project_id, level=2)
    if denied:
        return denied
    if request.method == "PUT":
        data = body_of(request)
        parsed, bad = _validate_assertion_method(data, m.project, exclude_id=m.id)
        if bad:
            return bad
        refs = assertion_method_refs(m.project, m)
        renamed = parsed[1] != m.code or parsed[2] != m.kind
        if renamed and refs and not data.get("confirm_rename"):
            return JsonResponse(
                {"detail": f"改编码/适用范围会影响 {len(refs)} 条用例，请确认",
                 "impact": impact_payload(refs)}, status=409)
        _apply_assertion_method(m, data, parsed)
        m.save()
        op_log(m.project_id, "assertion_method", m.id, m.name, "update",
               actor=actor_of(request))
        return JsonResponse(assertion_method_out(
            m, assertion_method_refs(m.project, m)))
    if request.method == "DELETE":
        refs = assertion_method_refs(m.project, m)
        data = body_of(request)
        if refs and not data.get("confirm"):
            return JsonResponse(
                {"detail": f"断言方式「{m.name}」被 {len(refs)} 条用例的断言引用，"
                           "删除后这些断言无法再选此方式，请确认影响清单",
                 "impact": impact_payload(refs)}, status=409)
        if len(refs) > 50 and not data.get("viewed_impact"):
            return JsonResponse(
                {"detail": "影响超过 50 条用例，请先查看影响清单再删除",
                 "impact": impact_payload(refs)}, status=409)
        backup = {"method": assertion_method_out(m), "refs": refs}
        op_log(m.project_id, "assertion_method", m.id, m.name, "delete",
               detail=json.dumps(backup, ensure_ascii=False)[:1000],
               actor=actor_of(request))
        OperationLog.objects.create(
            project_id=m.project_id, entity_type="assertion_method_backup",
            entity_id=str(m.id), entity_name=m.name, action="backup",
            detail=json.dumps(backup, ensure_ascii=False),
            actor=actor_of(request))
        m.delete()
        return JsonResponse({"ok": True, "impact": impact_payload(refs),
                             "backup": backup})
    return err("方法不允许", 405)


@csrf_exempt
def assertion_method_impact(request, method_id):
    m = AssertionMethod.objects.filter(id=method_id).first()
    if not m:
        return err("断言方式不存在", 404)
    _, denied = resolve_project(request, m.project_id, level=1)
    if denied:
        return denied
    refs = assertion_method_refs(m.project, m)
    if request.GET.get("export") == "csv":
        return _refs_csv(refs, f"assertion_method_{m.code}_impact.csv")
    return JsonResponse({"method": m.name, "code": m.code,
                         "impact": impact_payload(refs),
                         **_page_refs(refs, request)})


@csrf_exempt
def assertion_method_restore(request):
    data = body_of(request)
    backup = data.get("backup") or {}
    definition = backup.get("method") or {}
    p, denied = resolve_project(request, data.get("project_id"), level=2)
    if denied:
        return denied
    if not definition.get("code"):
        log = (OperationLog.objects.filter(
            project_id=p.id, entity_type="assertion_method_backup")
            .order_by("-id").first())
        if not log:
            return err("没有可恢复的断言方式备份", 404)
        definition = (json.loads(log.detail) or {}).get("method") or {}
    if AssertionMethod.objects.filter(
            project=p, kind=definition.get("kind") or "api",
            code=definition["code"]).exists():
        return err(f"断言方式 {definition['code']} 已存在，无需恢复", 409)
    m = AssertionMethod(project=p, sort_order=definition.get("sort_order") or 0)
    _apply_assertion_method(m, definition, (definition.get("name") or definition["code"],
                                            definition["code"],
                                            definition.get("kind") or "api"))
    m.save()
    op_log(p.id, "assertion_method", m.id, m.name, "restore",
           actor=actor_of(request))
    return JsonResponse(assertion_method_out(m, assertion_method_refs(p, m)))


# --- 多重断言组合 / 用例模板（同构 CRUD） ---------------------------------------------
def _template_refs(template):
    return [{"case_id": c.get("case_id"), "case_uid": c.get("case_uid", ""),
             "title": c.get("title", ""), "feature": c.get("feature", ""),
             "sheet": "", "steps": []}
            for c in (template.applied_cases or [])]


def assertion_template_out(t):
    refs = _template_refs(t)
    return {"id": t.id, "project_id": t.project_id, "name": t.name,
            "kind": getattr(t, "kind", "api") or "api",
            "description": t.description or "",
            "assertions": t.assertions or [],
            "sql_assertions": t.sql_assertions or [],
            "used_count": t.used_count, "ref_case_count": len(refs),
            "applied_cases": t.applied_cases or []}


def case_template_out(t):
    refs = _template_refs(t)
    return {"id": t.id, "project_id": t.project_id, "name": t.name,
            "kind": t.kind, "description": t.description or "",
            "fields": t.fields or {}, "steps": t.steps or [],
            "used_count": t.used_count, "ref_case_count": len(refs),
            "applied_cases": t.applied_cases or []}


def _crud_templates(request, model, out_fn, apply_fn, entity):
    if request.method == "GET":
        p, denied = resolve_project(request, int_param(request, "project_id"), level=1)
        if denied:
            return denied
        ensure_presets(p)
        qs = model.objects.filter(project=p).order_by("id")
        kind = request.GET.get("kind") or ""
        if kind and hasattr(model, "kind"):
            qs = qs.filter(kind=kind)
        return JsonResponse([out_fn(t) for t in qs], safe=False)
    if request.method == "POST":
        data = body_of(request)
        p, denied = resolve_project(request, data.get("project_id"), level=2)
        if denied:
            return denied
        ensure_presets(p)
        if not str(data.get("name") or "").strip():
            return err("模板名称不能为空", 422)
        template = model(project=p)
        apply_fn(template, data)
        template.save()
        op_log(p.id, entity, template.id, template.name, "create",
               actor=actor_of(request))
        return JsonResponse(out_fn(template))
    return err("方法不允许", 405)


def _crud_template_detail(request, model, out_fn, apply_fn, entity, template_id):
    template = model.objects.filter(id=template_id).first()
    if not template:
        return err("模板不存在", 404)
    if request.method == "GET":
        _, denied = resolve_project(request, template.project_id, level=1)
        if denied:
            return denied
        refs = _template_refs(template)
        return JsonResponse({**out_fn(template), "impact": impact_payload(refs)})
    _, denied = resolve_project(request, template.project_id, level=2)
    if denied:
        return denied
    if request.method == "PUT":
        data = body_of(request)
        if not str(data.get("name") or "").strip():
            return err("模板名称不能为空", 422)
        apply_fn(template, data)
        template.save()
        op_log(template.project_id, entity, template.id, template.name,
               "update", actor=actor_of(request))
        return JsonResponse(out_fn(template))
    if request.method == "DELETE":
        refs = _template_refs(template)
        data = body_of(request)
        if refs and not data.get("confirm"):
            return JsonResponse(
                {"detail": f"模板「{template.name}」曾被 {len(refs)} 条用例套用，"
                           "删除不影响已建用例，只影响以后套用，请确认",
                 "impact": impact_payload(refs)}, status=409)
        if len(refs) > 50 and not data.get("viewed_impact"):
            return JsonResponse(
                {"detail": "套用记录超过 50 条，请先查看影响清单再删除",
                 "impact": impact_payload(refs)}, status=409)
        op_log(template.project_id, entity, template.id, template.name,
               "delete", detail=json.dumps(
                   {"template": out_fn(template), "refs": refs},
                   ensure_ascii=False)[:1000], actor=actor_of(request))
        template.delete()
        return JsonResponse({"ok": True, "impact": impact_payload(refs)})
    return err("方法不允许", 405)


def _apply_assertion_template(t, data):
    t.name = str(data["name"]).strip()
    t.kind = data.get("kind") if data.get("kind") in ("api", "ui") else "api"
    t.description = data.get("description") or ""
    t.assertions = data.get("assertions") or []
    t.sql_assertions = data.get("sql_assertions") or []


def _apply_case_template(t, data):
    t.name = str(data["name"]).strip()
    t.kind = data.get("kind") if data.get("kind") in ("api", "ui") else "api"
    t.description = data.get("description") or ""
    t.fields = data.get("fields") or {}
    t.steps = data.get("steps") or []


@csrf_exempt
def assertion_templates_view(request):
    return _crud_templates(request, AssertionTemplate, assertion_template_out,
                           _apply_assertion_template, "assertion_template")


@csrf_exempt
def assertion_template_detail(request, template_id):
    return _crud_template_detail(request, AssertionTemplate,
                                 assertion_template_out,
                                 _apply_assertion_template,
                                 "assertion_template", template_id)


@csrf_exempt
def case_templates_view(request):
    return _crud_templates(request, CaseTemplate, case_template_out,
                           _apply_case_template, "case_template")


@csrf_exempt
def case_template_detail(request, template_id):
    return _crud_template_detail(request, CaseTemplate, case_template_out,
                                 _apply_case_template, "case_template",
                                 template_id)


@csrf_exempt
def template_impact(request, entity, template_id):
    model = (AssertionTemplate if entity == "assertion" else
             CaseTemplate if entity == "case" else None)
    if model is None:
        return err("entity 只能是 assertion/case", 404)
    template = model.objects.filter(id=template_id).first()
    if not template:
        return err("模板不存在", 404)
    _, denied = resolve_project(request, template.project_id, level=1)
    if denied:
        return denied
    refs = _template_refs(template)
    if request.GET.get("export") == "csv":
        return _refs_csv(refs, f"template_{template.id}_impact.csv")
    return JsonResponse({"template": template.name,
                         "impact": impact_payload(refs),
                         **_page_refs(refs, request)})


@csrf_exempt
def template_apply(request, entity, template_id):
    """记录套用来源（删除查引用用）；套用本身在前端预填，脱钩不回写。"""
    model = (AssertionTemplate if entity == "assertion" else
             CaseTemplate if entity == "case" else None)
    if model is None:
        return err("entity 只能是 assertion/case", 404)
    template = model.objects.filter(id=template_id).first()
    if not template:
        return err("模板不存在", 404)
    _, denied = resolve_project(request, template.project_id, level=2)
    if denied:
        return denied
    data = body_of(request)
    template.used_count += 1
    applied = list(template.applied_cases or [])
    record = {"case_id": data.get("case_id"),
              "case_uid": str(data.get("case_uid") or ""),
              "title": str(data.get("title") or ""),
              "feature": str(data.get("feature") or "")}
    if record["case_uid"] and not any(
            c.get("case_uid") == record["case_uid"] for c in applied):
        applied.append(record)
    template.applied_cases = applied
    template.save()
    out = (assertion_template_out if entity == "assertion"
           else case_template_out)(template)
    return JsonResponse(out)


@csrf_exempt
def case_template_from_case(request):
    """从现有用例存为模板。"""
    data = body_of(request)
    p, denied = resolve_project(request, data.get("project_id"), level=2)
    if denied:
        return denied
    ensure_presets(p)
    kind, case_id = data.get("kind"), data.get("case_id")
    name = str(data.get("name") or "").strip()
    if not name:
        return err("模板名称不能为空", 422)
    if kind == "api":
        case = ApiCase.objects.filter(id=case_id, project=p).first()
        if not case:
            return err("用例不存在", 404)
        fields = {k: v for k, v in (case.fields or {}).items()
                  if k not in ("id", "title")}
        template = CaseTemplate.objects.create(
            project=p, name=name, kind="api",
            description=data.get("description") or "", fields=fields)
    elif kind == "ui":
        case = UiCase.objects.filter(id=case_id, project=p).first()
        if not case:
            return err("用例不存在", 404)
        fields = {k: v for k, v in (case.fields or {}).items()
                  if k not in ("id", "title")}
        steps = [{"fields": dict(s.fields or {})} for s in case.steps.all()]
        template = CaseTemplate.objects.create(
            project=p, name=name, kind="ui",
            description=data.get("description") or "", fields=fields,
            steps=steps)
    else:
        return err("kind 只能是 api/ui", 422)
    op_log(p.id, "case_template", template.id, template.name, "create",
           detail=f"从{kind}用例 {case.case_uid} 存为模板",
           actor=actor_of(request))
    return JsonResponse(case_template_out(template))


@csrf_exempt
def easy_parse(request):
    """原始字段 -> 傻瓜式行（编辑回填单一数据源）。"""
    data = body_of(request)
    _, denied = resolve_project(request, data.get("project_id"), level=1)
    if denied:
        return denied
    return JsonResponse(parse_easy(data.get("fields") or {}))
