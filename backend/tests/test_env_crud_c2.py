"""C2 分组列表：环境增删改 + 删除引用校验。"""


def test_environment_crud_and_password_mask(client):
    r = client.post("/api/environments", json={
        "name": "c2env", "base_url": "http://127.0.0.1:9000",
        "mock_url": "builtin", "db_host": "127.0.0.1", "db_port": 3306,
        "db_name": "example_db", "db_user": "your-db-user",
        "db_password": "example-pass"})
    assert r.status_code == 200, r.text
    env = r.json()
    assert env["db_password"] == "******"  # 脱敏不回显
    # 编辑：****** 表示不修改密码
    r = client.put(f"/api/environments/{env['id']}", json={
        "name": "c2env2", "base_url": "http://127.0.0.1:9001",
        "db_password": "******"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "c2env2"
    # 删除无引用环境成功
    assert client.delete(f"/api/environments/{env['id']}").json()["ok"]
    assert client.get("/api/environments").json() == [] or all(
        e["id"] != env["id"] for e in client.get("/api/environments").json())


def test_environment_delete_blocked_when_suite_references(client):
    env = client.post("/api/environments", json={
        "name": "refenv", "base_url": "http://127.0.0.1:9000"}).json()
    suite = client.post("/api/suites", json={
        "name": "引用套件", "kind": "api", "env_name": "refenv",
        "features": ["登录"]}).json()
    client.post("/api/schedules", json={
        "suite_id": suite["id"], "cron_expr": "0 9 * * *", "enabled": True})
    r = client.delete(f"/api/environments/{env['id']}")
    assert r.status_code == 409, r.text
    assert "引用套件" in r.json()["detail"]
    assert "定时任务" in r.json()["detail"]
    # 环境仍在；删套件后可删
    assert any(e["id"] == env["id"]
               for e in client.get("/api/environments").json())
    assert client.delete(f"/api/suites/{suite['id']}").json()["ok"]
    assert client.delete(f"/api/environments/{env['id']}").json()["ok"]
