"""多用户：登录/登出、未登录 401、角色三档、项目成员隔离、管理员管用户。"""
from tests.conftest import ApiClient, make_user
from core.models import Project, ProjectMember


def test_unauthenticated_401(anon_client):
    assert anon_client.get("/api/dashboard").status_code == 401
    assert anon_client.get("/api/cases/api").status_code == 401
    assert anon_client.get("/api/health").status_code == 200
    assert anon_client.get("/api/auth/status").json() == {"has_users": False}


def test_bootstrap_first_admin_then_closed(anon_client):
    r = anon_client.post("/api/auth/bootstrap",
                         json={"username": "leo", "password": "leo-pass-123"})
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    assert r.json()["user"]["role"] == "admin"
    me = ApiClient(token).get("/api/auth/me").json()
    assert me["user"]["username"] == "leo"
    # 已有用户后 bootstrap 关闭
    r2 = anon_client.post("/api/auth/bootstrap",
                          json={"username": "other", "password": "other-pass-1"})
    assert r2.status_code == 409
    # 登录/登出
    login = anon_client.post("/api/auth/login",
                             json={"username": "leo", "password": "leo-pass-123"})
    assert login.status_code == 200
    bad = anon_client.post("/api/auth/login",
                           json={"username": "leo", "password": "wrong"})
    assert bad.status_code == 401
    api = ApiClient(login.json()["token"])
    assert api.get("/api/dashboard").status_code == 200
    api.post("/api/auth/logout", json={})
    assert api.get("/api/dashboard").status_code == 401


def _member_client(client, username, role, project_role=None):
    user, api = make_user(username, role=role)
    if project_role:
        ProjectMember.objects.create(project=client.project, user=user,
                                     role=project_role)
    return user, api


def test_readonly_can_view_export_not_modify(client):
    created = client.post("/api/cases/api", json={"fields": {
        "id": "ro1", "feature": "模块", "story": "场景", "title": "仅查看可见",
        "method": "get", "path": "/a", "is_true": True}}).json()
    _, readonly = _member_client(client, "viewer", "readonly", "readonly")
    assert readonly.get("/api/cases/api").status_code == 200
    assert readonly.get("/api/export/api").status_code == 200
    assert readonly.post("/api/cases/api", json={"fields": {"id": "x"}}).status_code == 403
    assert readonly.put(f"/api/cases/api/{created['id']}",
                        json={"fields": {"title": "改"}}).status_code == 403
    assert readonly.post("/api/runs", json={"case_ids": []}).status_code == 403
    assert readonly.delete(f"/api/cases/api/{created['id']}").status_code == 403
    assert readonly.post("/api/projects", json={"name": "新项目"}).status_code == 403


def test_editor_member_and_non_member_isolation(client):
    _, editor = _member_client(client, "editor1", "editor", "editor")
    r = editor.post("/api/cases/api", json={"fields": {
        "id": "ed1", "feature": "模块", "story": "场景", "title": "编辑者建",
        "method": "get", "path": "/a", "is_true": True}})
    assert r.status_code == 200, r.text
    # 编辑者不能管用户/平台配置
    assert editor.get("/api/users").status_code == 403
    assert editor.put("/api/tools/notify-config", json={}).status_code == 403
    # 非成员看不到项目
    _, outsider = _member_client(client, "outsider", "editor", None)
    assert outsider.get("/api/projects").json() == []
    assert outsider.get("/api/cases/api").status_code == 403
    assert outsider.get(
        f"/api/cases/api?project_id={client.project.id}").status_code == 403
    # 编辑者自建项目自动成为项目管理员
    proj = editor.post("/api/projects", json={"name": "编辑者的项目"}).json()
    assert proj["my_role"] == "admin"
    assert editor.get(f"/api/cases/api?project_id={proj['id']}").status_code == 200


def test_admin_manages_users_and_members(client):
    created = client.post("/api/users", json={
        "username": "newbie", "password": "newbie-pass-1", "role": "editor"})
    assert created.status_code == 200, created.text
    user_id = created.json()["id"]
    assert client.post("/api/users", json={
        "username": "newbie", "password": "x-pass-1234"}).status_code == 409
    users = client.get("/api/users").json()
    assert {u["username"] for u in users} == {"admin", "newbie"}
    # 加入项目为仅查看后可查看
    member = client.post(f"/api/projects/{client.project.id}/members",
                         json={"user_id": user_id, "role": "readonly"})
    assert member.status_code == 200
    login = ApiClient().post("/api/auth/login", json={
        "username": "newbie", "password": "newbie-pass-1"})
    api = ApiClient(login.json()["token"])
    assert api.get("/api/cases/api").status_code == 200
    assert api.post("/api/cases/api", json={"fields": {"id": "y"}}).status_code == 403
    # 改角色/停用/删除
    upd = client.put(f"/api/users/{user_id}", json={"role": "readonly"})
    assert upd.json()["role"] == "readonly"
    assert client.put(f"/api/users/{client.user.id}",
                      json={"role": "editor"}).status_code == 422
    members = client.get(f"/api/projects/{client.project.id}/members").json()
    assert {m["username"] for m in members} == {"admin", "newbie"}
    member_id = [m for m in members if m["username"] == "newbie"][0]["id"]
    assert client.delete(
        f"/api/projects/{client.project.id}/members/{member_id}").json()["ok"]
    assert api.get("/api/cases/api").status_code == 403
    assert client.delete(f"/api/users/{user_id}").json()["ok"]
    assert client.delete(f"/api/users/{client.user.id}").status_code == 422
