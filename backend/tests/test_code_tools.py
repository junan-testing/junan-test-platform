"""Python 代码工具：校验拦截/沙箱执行/权限/用例引用。"""
from app.code_tools import run_code_tool, validate_code
from core.models import CodeTool

MD5 = "import hashlib\ndef md5_sign(text):\n    return hashlib.md5(str(text).encode()).hexdigest()\n"

def test_validate_blocks_dangerous():
    assert validate_code("md5_sign", MD5) is None
    assert "不允许导入 os" in validate_code("f", "import os\ndef f(x):\n    return x")
    assert "不允许使用 open" in validate_code("f", "def f(x):\n    return open(x)")
    assert "必须定义函数" in validate_code("g", MD5)
    assert "语法错误" in validate_code("f", "def f(:\n")

def test_sandbox_run_and_timeout():
    assert run_code_tool("md5_sign", MD5, ["abc"]) == "900150983cd24fb0d6963f7d28e17f72"
    try:
        run_code_tool("f", "def f():\n    while True:\n        pass", [], timeout=1)
        assert False
    except ValueError as e:
        assert "超时" in str(e)

def test_crud_and_test_api(client):
    pid = client.project.id
    r = client.post("/api/code-tools", json={"project_id": pid, "name": "md5_sign",
        "kind": "encrypt", "description": "MD5签名", "code": MD5})
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    bad = client.post("/api/code-tools", json={"project_id": pid, "name": "evil",
        "code": "import subprocess\ndef evil(x):\n    return x"})
    assert bad.status_code == 422 and "不允许导入" in bad.json()["detail"]
    t = client.post("/api/code-tools/test", json={"project_id": pid,
        "name": "md5_sign", "code": MD5, "args": ["abc"]})
    assert t.json()["result"] == "900150983cd24fb0d6963f7d28e17f72"
    lst = client.get(f"/api/code-tools?project_id={pid}").json()
    assert lst[0]["usage"] == "{{ md5_sign(参数) }}"
    assert client.delete(f"/api/code-tools/{tid}").status_code == 200
    assert CodeTool.objects.count() == 0

def test_custom_kind_rename_delete_and_toggle(client):
    pid = client.project.id
    r = client.post("/api/code-tools", json={"project_id": pid, "name": "rsa_verify",
        "kind": "签名验签", "description": "回调校验", "code": "def rsa_verify(x):\n    return bool(x)\n"})
    assert r.status_code == 200 and r.json()["kind"] == "签名验签"
    tid = r.json()["id"]
    kinds = client.get(f"/api/code-tools/kinds?project_id={pid}").json()
    assert {k["name"]: k["count"] for k in kinds}["签名验签"] == 1
    assert "接口工具函数" in [k["name"] for k in kinds]  # 预置示例
    # 新增空类型 + 改名跟随
    assert client.post("/api/code-tools/kinds", json={"project_id": pid, "name": "造数"}).status_code == 200
    rn = client.put("/api/code-tools/kinds", json={"project_id": pid, "old_name": "签名验签", "new_name": "验签"})
    assert rn.json() == {"name": "验签", "count": 1}
    assert client.get(f"/api/code-tools?project_id={pid}").json()[0]["kind"] == "验签"
    # 删除类型：代码归入未分类，不删代码
    d = client.request("delete", "/api/code-tools/kinds", json_body={"project_id": pid, "name": "验签"})
    assert d.json()["moved_to_uncategorized"] == 1
    assert client.get(f"/api/code-tools?project_id={pid}").json()[0]["kind"] == "未分类"
    # 开关只传 enabled
    off = client.put(f"/api/code-tools/{tid}", json={"enabled": False})
    assert off.json()["enabled"] is False
    # 重复名 / 类型过长
    dup = client.post("/api/code-tools", json={"project_id": pid, "name": "rsa_verify",
        "code": "def rsa_verify(x):\n    return x\n"})
    assert dup.status_code == 422 and "已存在" in dup.json()["detail"]
    long = client.post("/api/code-tools", json={"project_id": pid, "name": "f2",
        "kind": "长" * 81, "code": "def f2(x):\n    return x\n"})
    assert long.status_code == 422 and "80" in long.json()["detail"]

def test_readonly_rejected_and_case_reference(client):
    from tests.conftest import make_user
    from core.models import ApiCase, ProjectMember
    pid = client.project.id
    client.post("/api/code-tools", json={"project_id": pid, "name": "md5_sign",
        "kind": "加密", "code": MD5})
    ApiCase.objects.create(project=client.project, case_uid="api_0001",
        fields={"title": "登录", "data": "{{ md5_sign('abc') }} {{ md5_sign('x') }}"})
    lst = client.get(f"/api/code-tools?project_id={pid}").json()
    assert lst[0]["ref_count"] == 2
    # 变量注入真跑（接口执行同源 _code_tool_vars + Jinja render）
    from core.views import _code_tool_vars
    from app.runner import render
    assert render("{{ md5_sign('abc') }}", _code_tool_vars(pid)) == "900150983cd24fb0d6963f7d28e17f72"
    # 停用后引用明确报错
    tid = lst[0]["id"]
    client.put(f"/api/code-tools/{tid}", json={"enabled": False})
    try:
        render("{{ md5_sign('abc') }}", _code_tool_vars(pid)); assert False
    except Exception as e:
        assert "已停用" in str(e)
    # 只读成员：可看列表，不可维护/试运行/改类型
    user, ro = make_user("reader", role="readonly")
    ProjectMember.objects.create(project=client.project, user=user, role="readonly")
    assert ro.get(f"/api/code-tools?project_id={pid}").status_code == 200
    assert ro.post("/api/code-tools", json={"project_id": pid, "name": "g",
        "code": "def g(x):\n    return x\n"}).status_code == 403
    assert ro.post("/api/code-tools/test", json={"project_id": pid, "name": "md5_sign",
        "code": MD5, "args": ["abc"]}).status_code == 403
    assert ro.put(f"/api/code-tools/{tid}", json={"enabled": True}).status_code == 403
    assert ro.post("/api/code-tools/kinds", json={"project_id": pid, "name": "x"}).status_code == 403
