"""切环境数据更新：工作台/报告列表按 env_name 过滤。"""
from core.models import Run  # noqa: E402


def test_dashboard_and_runs_filter_by_env(client):
    Run.objects.create(kind="api", env_name="test", status="finished",
                       total=1, passed=1, failed=0, skipped=0)
    staging = Run.objects.create(kind="api", env_name="staging",
                                 status="finished", total=1, passed=0,
                                 failed=1, skipped=0)
    dash = client.get("/api/dashboard?env_name=staging").json()
    assert dash["latest_run"]["id"] == staging.id
    assert [r["env_name"] for r in dash["recent_runs"]] == ["staging"]
    assert [t["run_id"] for t in dash["trend"]] == [staging.id]
    rows = client.get("/api/runs?env_name=staging").json()
    assert [r["id"] for r in rows] == [staging.id]
    reports = client.get("/api/reports?env_name=test").json()
    assert reports and all(r["env_name"] == "test" for r in reports)
    # 不带 env_name 保持原行为（全部环境）
    assert len(client.get("/api/runs").json()) >= 2
