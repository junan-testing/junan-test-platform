"""Mock JSON 配置：读现有/新增/编辑/删除同步/校验。"""
import json


def test_mock_config_roundtrip_and_sync(client):
    # 先建一条旧规则，JSON 里应能看到（管理之前配置）
    client.post("/api/mock-rules", json={
        "name": "查仓库", "method": "GET",
        "path": "/basedata/storecenter/query", "status_code": 200,
        "body": '{"code": 200, "id": "2012017849282990080"}'})
    cfg = client.get("/api/mock-config").json()
    assert cfg["filename"] == "mock-config.json" and cfg["count"] == 1
    assert cfg["config"]["GET basedata/storecenter/query"] == {
        "status_code": 200,
        "response": {"code": 200, "id": "2012017849282990080"}}
    assert json.loads(cfg["content"]) == cfg["config"]

    # JSON 新增一条 + 编辑旧条 response，保存后 /mock 立即按新配置返回
    new = {
        "GET basedata/storecenter/query": {
            "status_code": 201, "response": {"code": 201}},
        "GET system/user/query": {
            "status_code": 200, "response": {"code": 200, "user_id": 110}},
    }
    out = client.put("/api/mock-config",
                     json={"content": json.dumps(new)}).json()
    assert (out["created"], out["updated"], out["deleted"]) == (1, 1, 0)
    r = client.get("/mock/basedata/storecenter/query")
    assert r.status_code == 201 and r.json() == {"code": 201}
    assert client.get("/mock/system/user/query").json()["user_id"] == 110
    # 名称等 JSON 外字段保留
    rules = client.get("/api/mock-rules").json()
    assert {x["name"] for x in rules} == {"查仓库", ""}

    # 删条目保存即删规则
    out = client.put("/api/mock-config", json={"config": {
        "GET system/user/query": new["GET system/user/query"]}}).json()
    assert out["deleted"] == 1
    assert client.get("/mock/basedata/storecenter/query").status_code == 404


def test_mock_config_validation(client):
    bad = client.put("/api/mock-config", json={"content": "{不是JSON"})
    assert bad.status_code == 422 and "JSON" in bad.json()["detail"]
    bad = client.put("/api/mock-config", json={"config": {
        "FETCH user/query": {"status_code": 200, "response": {}}}})
    assert bad.status_code == 422 and "请求方式" in bad.json()["detail"]
    bad = client.put("/api/mock-config", json={"config": {
        "GET user/query": {"status_code": 999, "response": {}}}})
    assert bad.status_code == 422 and "status_code" in bad.json()["detail"]
    # 校验失败不改现有配置
    assert client.get("/api/mock-config").json()["count"] == 0
