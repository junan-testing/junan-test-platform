"""测试报告查看：列表分接口/UI、详情断言/失败原因/慢接口、HTML导出保留。"""
from core.models import Run, RunResult  # noqa: E402


def _seed():
    api = Run.objects.create(kind="api", env_name="test", status="finished",
                             total=2, passed=1, failed=1, skipped=0, log="log")
    RunResult.objects.create(run=api, case_uid="login_0001", title="登录", status="passed",
                             duration_ms=300, detail="POST /auth/login -> 200 (300ms)", seq=0)
    RunResult.objects.create(run=api, case_uid="warehouse_0001", title="新增仓库",
                             status="failed", duration_ms=2500, seq=1,
                             detail="POST /basedata -> 200\n断言失败: code 500 != 200\n断言失败: 响应不包含: 测试仓库")
    ui = Run.objects.create(kind="ui", env_name="test", status="finished",
                            total=1, passed=0, failed=1, skipped=0, log="log")
    RunResult.objects.create(run=ui, case_uid="warehouse_area_001", title="创建仓库",
                             status="failed", duration_ms=1200, seq=0,
                             detail="步骤失败", screenshot="a_failed.png",
                             steps=[{"step_num": 3, "step_name": "断言文本", "keyword": "assert_text",
                                     "status": "failed", "duration_ms": 500,
                                     "detail": "页面不包含仓库", "screenshot": "a_failed.png"}])
    return api, ui


def test_reports_list_split_by_kind(client):
    api, ui = _seed()
    all_rows = client.get("/api/reports").json()
    assert {r["id"] for r in all_rows} >= {api.id, ui.id}
    api_rows = client.get("/api/reports?kind=api").json()
    assert api_rows and all(r["kind"] == "api" for r in api_rows)
    assert api_rows[0]["pass_rate"] == 50.0
    ui_rows = client.get("/api/reports?kind=ui").json()
    assert ui_rows and all(r["kind"] == "ui" for r in ui_rows)
    assert client.get("/api/reports?kind=x").status_code == 422
    assert "results" not in api_rows[0]  # 列表只摘要


def test_report_detail_assertions_failure_slow(client):
    api, ui = _seed()
    d = client.get(f"/api/reports/{api.id}").json()
    assert d["pass_rate"] == 50.0 and d["slow_top"][0]["case_uid"] == "warehouse_0001"
    failed = [r for r in d["results"] if r["status"] == "failed"][0]
    assert len(failed["assertions"]) == 2
    assert "code 500 != 200" in failed["failure_reason"]
    passed = [r for r in d["results"] if r["status"] == "passed"][0]
    assert passed["assertions"][0]["status"] == "passed" and passed["failure_reason"] == ""
    du = client.get(f"/api/reports/{ui.id}").json()
    assert du["results"][0]["assertions"][0]["keyword"] == "assert_text"
    assert du["results"][0]["screenshot_url"].endswith("a_failed.png")
    assert du["slow_top"] == []
    assert client.get("/api/reports/999999").status_code == 404


def test_report_html_export_kept_with_assertions_and_slow(client):
    api, _ = _seed()
    resp = client.get(f"/api/runs/{api.id}/report.html")
    assert resp.status_code == 200 and "attachment" in resp.headers["content-disposition"]
    assert "断言结果" in resp.text and "慢接口 Top" in resp.text
    assert "code 500 != 200" in resp.text


def test_same_env_run_not_duplicated_other_env_allowed(client):
    # 后台执行中：同项目+同类型+同环境再执行被拦（409），不新建报告
    busy = Run.objects.create(project=client.project, kind="api",
                              env_name="test", status="running")
    dup = client.post("/api/runs", json={"case_ids": [], "env_name": "test",
                                         "kind": "api"})
    assert dup.status_code == 409 and "后台执行中" in dup.json()["detail"]
    assert Run.objects.filter(project=client.project, kind="api",
                              env_name="test").count() == 1
    # 切到其他环境可另行执行，报告按启动环境记录
    other = client.post("/api/runs", json={"case_ids": [],
                                           "env_name": "staging",
                                           "kind": "api"})
    assert other.status_code == 200
    assert other.json()["env_name"] == "staging"
    # 同环境 UI 是另一类执行，不被接口的后台任务挡住
    ui = client.post("/api/runs", json={"case_ids": [], "env_name": "test",
                                        "kind": "ui"})
    assert ui.status_code == 200 and ui.json()["env_name"] == "test"
    busy.delete()
