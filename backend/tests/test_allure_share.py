"""Allure 生成/离线单文件 + 报告分享链接（过期/撤销/脱敏/越权）。"""
import io
import json
import zipfile
from datetime import timedelta

from django.utils import timezone

from app.allure_report import build_allure_files, redact_text
from core.models import Project, ReportShare, Run, RunResult
from tests.conftest import ApiClient, make_user
from core.models import ProjectMember


def _seed(secret="tok-secret-123"):
    run = Run.objects.create(kind="api", env_name="test", status="finished",
                             total=2, passed=1, failed=1, skipped=0,
                             log=f"Authorization: Bearer {secret}\npassword=hunter2")
    RunResult.objects.create(run=run, case_uid="login_0001", title="登录",
                             status="passed", duration_ms=300, seq=0,
                             detail=f"token={secret} 登录成功")
    RunResult.objects.create(run=run, case_uid="warehouse_0001", title="新增仓库",
                             status="failed", duration_ms=900, seq=1,
                             detail="断言失败: code 500 != 200")
    other = Run.objects.create(kind="ui", env_name="test", status="finished",
                               total=1, passed=1, failed=0, skipped=0, log="other")
    RunResult.objects.create(run=other, case_uid="ui_0001", title="别的报告",
                             status="passed", duration_ms=10, seq=0, detail="x")
    return run, other


def test_allure_results_files_and_zip(client):
    run, _ = _seed()
    files = build_allure_files(run, list(run.results.all()))
    results = [n for n in files if n.endswith("-result.json")]
    assert len(results) == 2 and "environment.properties" in files
    payload = json.loads(files[results[0]])
    assert payload["status"] in ("passed", "failed")
    assert payload["labels"] and payload["start"] is not None
    resp = client.get(f"/api/reports/{run.id}/allure-results.zip")
    assert resp.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(resp.content)).namelist()
    assert sum(n.endswith("-result.json") for n in names) == 2


def test_allure_status_and_generate_degrades_without_cli(client, monkeypatch):
    run, _ = _seed()
    import core.views as views
    monkeypatch.setattr(views, "allure_cli", lambda: None)
    monkeypatch.setattr("app.allure_report.shutil.which", lambda _: None)
    st = client.get(f"/api/reports/{run.id}/allure").json()
    assert st["cli_available"] is False and "降级" in st["message"]
    gen = client.post(f"/api/reports/{run.id}/allure").json()
    assert gen["generated"] is False and gen["results_ready"] is True
    assert "未安装 allure CLI" in gen["message"]
    detail = client.get(f"/api/reports/{run.id}").json()
    assert detail["allure"]["results_ready"] is True


def test_allure_offline_single_file_masked_and_labelled(client, monkeypatch):
    run, _ = _seed()
    monkeypatch.setattr("app.allure_report.shutil.which", lambda _: None)
    resp = client.get(f"/api/reports/{run.id}/allure-offline.html")
    assert resp.status_code == 200 and "attachment" in resp.headers["content-disposition"]
    assert "tok-secret-123" not in resp.text and "hunter2" not in resp.text
    assert "平台自带单文件报告" in resp.text  # 降级标注在文件内
    assert "新增仓库" in resp.text


def test_share_link_view_expire_revoke(client):
    run, other = _seed()
    created = client.post(f"/api/reports/{run.id}/shares",
                          json={"expires_days": 7}).json()
    url = created["url"]
    token = url.rsplit("/", 1)[1]
    assert created["state"] == "active" and created["expires_at"]
    # 库里只有哈希，没有明文
    share = ReportShare.objects.get(id=created["id"])
    assert token not in share.token_hash and len(share.token_hash) == 64
    anon = ApiClient()
    page = anon.get(f"/share/report/{token}")
    assert page.status_code == 200
    assert "新增仓库" in page.text and "别的报告" not in page.text  # 只看这一份
    assert "tok-secret-123" not in page.text and "hunter2" not in page.text  # 脱敏
    assert page.headers["x-robots-tag"].startswith("noindex")
    # 列表不回 token
    rows = client.get(f"/api/reports/{run.id}/shares").json()
    assert rows and token not in json.dumps(rows)
    # 撤销后失效
    assert client.delete(
        f"/api/reports/{run.id}/shares/{created['id']}").json()["state"] == "revoked"
    assert anon.get(f"/share/report/{token}").status_code == 404
    # 过期失效
    c2 = client.post(f"/api/reports/{run.id}/shares",
                     json={"expires_days": 1}).json()
    ReportShare.objects.filter(id=c2["id"]).update(
        expires_at=timezone.now() - timedelta(minutes=1))
    assert anon.get("/share/report/" + c2["url"].rsplit("/", 1)[1]).status_code == 404
    # 永不过期 + 参数校验
    c3 = client.post(f"/api/reports/{run.id}/shares", json={"expires_days": None}).json()
    assert c3["expires_at"] is None
    assert client.post(f"/api/reports/{run.id}/shares",
                       json={"expires_days": 0}).status_code == 422
    assert client.post(f"/api/reports/{run.id}/shares",
                       json={"expires_days": "7"}).status_code == 422


def test_share_link_tamper_and_privilege(client):
    run, other = _seed()
    anon = ApiClient()
    # 伪造/篡改 token 一律 404，与不存在同响应
    assert anon.get("/share/report/not-a-real-token").status_code == 404
    created = client.post(f"/api/reports/{run.id}/shares", json={}).json()
    token = created["url"].rsplit("/", 1)[1]
    assert anon.get(f"/share/report/{token}x").status_code == 404
    # 分享页没有改报告/看别的报告的入口：带 run 参数也不换报告
    page = anon.get(f"/share/report/{token}?run_id={other.id}")
    assert "别的报告" not in page.text
    # 未登录不能创建/列分享
    assert anon.post(f"/api/reports/{run.id}/shares", json={}).status_code == 401
    assert anon.get(f"/api/reports/{run.id}/shares").status_code == 401
    # 非项目成员不能给别人的报告建分享；仅查看成员也不能
    outsider, outsider_client = make_user("outsider", role="editor")
    assert outsider_client.post(
        f"/api/reports/{run.id}/shares", json={}).status_code in (403, 404)
    viewer, viewer_client = make_user("viewer", role="readonly")
    ProjectMember.objects.create(project=client.project, user=viewer, role="readonly")
    run.project = client.project
    run.save(update_fields=["project"])
    assert viewer_client.get(f"/api/reports/{run.id}").status_code == 200
    assert viewer_client.post(
        f"/api/reports/{run.id}/shares", json={}).status_code == 403
    # 撤销别人的 share id（挂在别的 run 下）404
    assert client.delete(
        f"/api/reports/{other.id}/shares/{created['id']}").status_code == 404


def test_redact_text_patterns():
    text = ("Authorization: Bearer abc.def-123 token=xyz password: p@ss "
            "https://oapi.dingtalk.com/robot/send?access_token=deadbeef&x=1 "
            '{"secret": "shh", "code": 200}')
    out = redact_text(text)
    for secret in ("abc.def-123", "xyz", "p@ss", "deadbeef", "shh"):
        assert secret not in out
    assert '"code": 200' in out
