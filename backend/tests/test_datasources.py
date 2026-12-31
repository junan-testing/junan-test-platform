"""一环境多数据源 + 分库分表：CRUD/默认库/删除引用/分片路由/执行选源。"""
import ast
from types import SimpleNamespace

import pytest

from app.datasources import parse_ds_prefix, preview, route, shard_index
from app.easy_fill import assemble_easy, parse_easy
from app.runner import DbSession


def make_env(client, name="multi"):
    return client.post("/api/environments", json={
        "name": name, "base_url": "http://127.0.0.1:9000",
        "db_host": "127.0.0.1", "db_port": 3306, "db_name": "main_db",
        "db_user": "u", "db_password": "secret-pass"}).json()


def test_legacy_single_db_becomes_default_datasource(client):
    env = make_env(client)
    assert len(env["datasources"]) == 1
    ds = env["datasources"][0]
    assert ds["name"] == "主库" and ds["is_default"] and ds["db_name"] == "main_db"
    assert ds["password"] == "******"
    # 环境列表也带数据源
    listed = [e for e in client.get("/api/environments").json()
              if e["id"] == env["id"]][0]
    assert listed["datasources"][0]["host"] == "127.0.0.1"


def test_datasource_crud_default_and_shard_config(client):
    env = make_env(client)
    r = client.post(f"/api/environments/{env['id']}/datasources", json={
        "name": "订单库", "purpose": "订单库", "db_type": "mysql",
        "host": "10.0.0.2", "port": 3306, "username": "order_u",
        "password": "order-pass", "shard_enabled": True,
        "logical_name": "orders", "shard_strategy": "mod",
        "shard_field": "user_id", "shard_count": 4,
        "table_template": "orders_{shard}",
        "db_template": "order_db_{shard}"})
    assert r.status_code == 200, r.text
    ds = r.json()
    assert ds["password"] == "******" and not ds["is_default"]
    # 重名拦截
    assert client.post(f"/api/environments/{env['id']}/datasources",
                       json={"name": "订单库"}).status_code == 409
    # 设为默认：旧默认被清，env 旧字段镜像
    r = client.put(f"/api/datasources/{ds['id']}",
                   json={"name": "订单库", "is_default": True,
                         "password": "******"})
    assert r.json()["is_default"]
    env2 = [e for e in client.get("/api/environments").json()
            if e["id"] == env["id"]][0]
    defaults = [d for d in env2["datasources"] if d["is_default"]]
    assert len(defaults) == 1 and defaults[0]["name"] == "订单库"
    assert env2["db_host"] == "10.0.0.2"
    # 路由预览：user_id=1001, 4 分片 -> 分片 1
    r = client.post("/api/datasources/preview", json={
        "datasource_id": ds["id"], "shard_key": "1001",
        "sql": "select * from orders where user_id=1001"})
    body = r.json()
    assert body["shard"] == 1 and body["db_name"] == "order_db_1"
    assert body["table_name"] == "orders_1"
    assert "orders_1" in body["sql"]
    # 测试连接（无真实库，如实失败不假装成功）
    r = client.post(f"/api/datasources/{ds['id']}/test")
    assert r.json()["ok"] is False


def test_datasource_delete_blocked_when_case_references(client):
    env = make_env(client)
    ds = client.post(f"/api/environments/{env['id']}/datasources", json={
        "name": "日志库", "purpose": "日志库", "host": "10.0.0.3",
        "db_name": "log_db"}).json()
    case = client.post("/api/cases/api/create", json={
        "fields": {"feature": "日志", "story": "查询", "title": "查日志落库",
                   "method": "get", "path": "/logs"},
        "easy": {"sql_assertions": [{
            "sql": "select count(*) from op_logs", "expected": "1",
            "datasource": "日志库", "shard_key": ""}]}})
    assert case.status_code == 200, case.text
    fields = case.json()["fields"]
    assert fields["sql_check"].startswith("/*ds:日志库*/")
    r = client.delete(f"/api/datasources/{ds['id']}")
    assert r.status_code == 409
    assert "查日志落库" in r.json()["detail"]


def test_shard_strategies():
    base = {"name": "订单库", "shard_enabled": True, "shard_count": 4,
            "logical_name": "orders", "table_template": "orders_{shard}",
            "db_template": "order_db_{shard}", "db_name": ""}
    assert shard_index({**base, "shard_strategy": "mod"}, "1001") == 1
    assert shard_index({**base, "shard_strategy": "range",
                        "shard_range_size": 1000}, "2500") == 2
    assert shard_index({**base, "shard_strategy": "range",
                        "shard_range_size": 1000}, "99999") == 3  # 封顶
    h1 = shard_index({**base, "shard_strategy": "hash"}, "user_abc")
    assert h1 == shard_index({**base, "shard_strategy": "hash"}, "user_abc")
    assert 0 <= h1 < 4
    with pytest.raises(ValueError):
        shard_index({**base, "shard_strategy": "mod"}, "")
    r = route({**base, "shard_strategy": "mod"}, "8",
              "select * from orders_detail join orders on 1=1")
    assert r["sql"] == "select * from orders_detail join orders_0 on 1=1"
    assert preview({**base, "shard_strategy": "mod"}, "9")["summary"] \
        .startswith("分片 1")


def test_easy_fill_datasource_roundtrip():
    easy = {"sql_assertions": [{"sql": "select * from orders",
                                "expected": "ok", "datasource": "订单库",
                                "shard_key": "{{user_id}}"}],
            "extracts": [{"type": "sql", "name": "row",
                          "expression": "select id from orders",
                          "datasource": "订单库", "shard_key": "1001"}]}
    fields = assemble_easy({}, easy)
    assert fields["sql_check"] == \
        "/*ds:订单库;shard:{{user_id}}*/ select * from orders"
    assert ast.literal_eval(fields["sqlExData"])["row"].startswith(
        "/*ds:订单库;shard:1001*/")
    back = parse_easy(fields)
    assert back["sql_assertions"][0]["datasource"] == "订单库"
    assert back["sql_assertions"][0]["shard_key"] == "{{user_id}}"
    assert back["sql_assertions"][0]["sql"] == "select * from orders"
    assert back["extracts"][0]["datasource"] == "订单库"
    assert parse_ds_prefix("select 1") == ("", "", "select 1")


class FakeCursor:
    def __init__(self, conn):
        self.conn, self.description, self.rowcount = conn, [("c",)], 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def execute(self, sql):
        self.conn.executed.append(sql)

    def fetchone(self):
        return {"v": 1}


class FakeConn:
    def __init__(self, kwargs):
        self.kwargs, self.executed = kwargs, []

    def cursor(self):
        return FakeCursor(self)

    def close(self):
        pass


def test_runner_picks_datasource_and_routes_shard():
    conns = []

    def connect(**kwargs):
        conn = FakeConn(kwargs)
        conns.append(conn)
        return conn

    env = SimpleNamespace(name="test", base_url="", mock_url="",
                          db_host="", db_port=3306, db_name="",
                          db_user="", db_password="",
                          datasource_list=[
                              {"name": "主库", "db_type": "mysql",
                               "host": "h1", "port": 3306, "db_name": "main_db",
                               "username": "u", "password": "p",
                               "is_default": True, "shard_enabled": False},
                              {"name": "订单库", "db_type": "mysql",
                               "host": "h2", "port": 3306, "db_name": "",
                               "username": "u2", "password": "p2",
                               "is_default": False, "shard_enabled": True,
                               "logical_name": "orders",
                               "shard_strategy": "mod", "shard_field": "user_id",
                               "shard_count": 4,
                               "table_template": "orders_{shard}",
                               "db_template": "order_db_{shard}"}])
    db = DbSession(env, connect)
    assert db.execute_one("select 1 from t") == {"v": 1}
    assert conns[0].kwargs["host"] == "h1"
    assert conns[0].kwargs["database"] == "main_db"
    db.execute_one("/*ds:订单库;shard:1001*/ select * from orders")
    assert conns[1].kwargs["host"] == "h2"
    assert conns[1].kwargs["database"] == "order_db_1"
    assert conns[1].executed == ["select * from orders_1"]
    with pytest.raises(Exception) as exc:
        db.execute_one("/*ds:不存在库*/ select 1")
    assert "不存在" in str(exc.value)
    db.close()
