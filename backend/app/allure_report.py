"""Allure 报告：执行结果 -> allure-results，allure CLI 生成报告。

离线单文件优先 Allure 2.14+ 原生 ``allure generate --single-file``
（单 HTML 双击打开）；旧版 CLI 不支持时退回普通多文件生成，
可用 allure-combine 合并（见 docs/报告分享与外网查看.md）。
本机无 allure CLI 时如实降级：allure-results 照常生成可下载，
报告查看用平台自带单文件 HTML，并标注未生成 Allure 报告。
"""
import hashlib
import io
import json
import re
import shutil
import subprocess
import uuid
import zipfile
from pathlib import Path

from .report import assertion_results, failure_reason

MASK = "******"
_SECRET_PATTERNS = [
    # Authorization: Bearer xxx / Bearer xxx
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-+/=]+"), r"\1" + MASK),
    # token/password/secret/cookie/api_key 等键值（: 或 =，含 JSON 引号形式）
    (re.compile(r"(?i)((?:authorization|access[_-]?token|refresh[_-]?token|token|"
                r"password|passwd|pwd|secret|cookie|api[_-]?key|session)"
                r"[\"']?\s*[:=]\s*[\"']?)[^\s\"',;}\]]+"), r"\1" + MASK),
    # webhook / URL 查询串里的 access_token/key/sign
    (re.compile(r"(?i)([?&](?:access_token|key|sign|secret|token)=)[^&\s\"']+"),
     r"\1" + MASK),
]


def redact_text(text):
    """分享/离线导出脱敏：密钥类键值与 Bearer 令牌打码，其余原文保留。"""
    out = "" if text is None else str(text)
    for pattern, repl in _SECRET_PATTERNS:
        out = pattern.sub(repl, out)
    return out


def _epoch_ms(dt):
    return int(dt.timestamp() * 1000) if dt else None


def _status(result):
    return result.status if result.status in ("passed", "failed", "skipped") \
        else "broken"


def build_allure_files(run, results, screenshot_bytes=None, redact=False):
    """返回 {文件名: bytes}：每条用例一个 *-result.json + 附件 + 环境文件。

    screenshot_bytes(filename)->bytes|None，与 HTML 报告同口径读截图。
    """
    files = {}
    base_start = _epoch_ms(run.created_at) or 0
    cursor = base_start
    for result in results:
        uid = str(uuid.uuid5(uuid.NAMESPACE_URL,
                             f"junan-test-platform/run/{run.id}/{result.case_uid}/{result.seq}"))
        duration = int(result.duration_ms or 0)
        start, stop = cursor, cursor + duration
        cursor = stop
        detail = redact_text(result.detail) if redact else (result.detail or "")
        attachments = []
        if detail:
            name = f"{uid}-log.txt"
            files[name] = detail.encode("utf-8")
            attachments.append({"name": "执行日志", "source": name,
                                "type": "text/plain"})
        shot_names = []
        if result.screenshot:
            shot_names.append(result.screenshot)
        for step in (result.steps or []):
            if step.get("screenshot") and step["screenshot"] not in shot_names:
                shot_names.append(step["screenshot"])
        for shot in shot_names:
            data = screenshot_bytes(shot) if screenshot_bytes else None
            if data:
                name = f"{uid}-{Path(shot).name}"
                files[name] = data
                attachments.append({"name": f"截图 {Path(shot).name}",
                                    "source": name, "type": "image/png"})
        steps = []
        if result.steps:
            for step in result.steps:
                s_detail = step.get("detail") or ""
                steps.append({
                    "name": step.get("step_name") or step.get("keyword") or "步骤",
                    "status": step.get("status") if step.get("status") in
                    ("passed", "failed", "skipped") else "broken",
                    "stage": "finished",
                    "statusDetails": {"message": redact_text(s_detail)
                                      if redact else s_detail},
                    "steps": [], "attachments": [], "parameters": [],
                    "start": start, "stop": start + int(step.get("duration_ms") or 0),
                })
        else:
            for a in assertion_results(result, run.kind):
                steps.append({
                    "name": a["name"], "status": a["status"]
                    if a["status"] in ("passed", "failed", "skipped") else "broken",
                    "stage": "finished",
                    "statusDetails": {"message": redact_text(a["detail"])
                                      if redact else a["detail"]},
                    "steps": [], "attachments": [], "parameters": [],
                    "start": start, "stop": stop,
                })
        reason = failure_reason(result, run.kind)
        payload = {
            "uuid": uid,
            "historyId": hashlib.md5(
                f"{run.kind}:{result.case_uid}".encode()).hexdigest(),
            "name": result.title or result.case_uid,
            "fullName": f"{run.kind}.{result.case_uid}",
            "status": _status(result),
            "statusDetails": {"message": redact_text(reason) if redact else reason,
                              "trace": detail if result.status == "failed" else ""},
            "stage": "finished",
            "steps": steps,
            "attachments": attachments,
            "parameters": [{"name": "environment", "value": run.env_name or ""}],
            "labels": [
                {"name": "suite", "value": "UI自动化" if run.kind == "ui" else "接口自动化"},
                {"name": "framework", "value": "junan-test-platform"},
                {"name": "language", "value": "python"},
            ],
            "links": [],
            "start": start, "stop": stop,
        }
        files[f"{uid}-result.json"] = json.dumps(
            payload, ensure_ascii=False).encode("utf-8")
    files["environment.properties"] = (
        f"environment={run.env_name or ''}\nkind={run.kind}\nrun_id={run.id}\n"
    ).encode("utf-8")
    files["executor.json"] = json.dumps({
        "name": "自动化测试平台", "type": "junan-test-platform",
        "buildName": f"run #{run.id}", "buildOrder": run.id,
    }, ensure_ascii=False).encode("utf-8")
    return files


def write_allure_results(directory, run, results, screenshot_bytes=None):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.iterdir():
        if old.is_file():
            old.unlink()
    files = build_allure_files(run, results, screenshot_bytes)
    for name, data in files.items():
        (directory / name).write_bytes(data)
    return directory


def allure_results_zip(run, results, screenshot_bytes=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in build_allure_files(run, results, screenshot_bytes).items():
            zf.writestr(f"allure-results/{name}", data)
    return buf.getvalue()


def allure_cli():
    return shutil.which("allure")


def allure_combine_cli():
    return shutil.which("allure-combine")


def generate_allure_report(results_dir, report_dir, single_file=True):
    """调 allure CLI 生成报告。返回 (ok, single_file_used, message)。

    优先 --single-file（Allure 2.14+，单 HTML 双击打开）；CLI 不支持
    该参数时退回普通多文件生成，旧版可用 allure-combine 合并单文件。
    无 CLI 返回 ok=False，调用方降级平台自带报告并如实标注。
    """
    cli = allure_cli()
    if not cli:
        return False, False, ("本机未安装 allure CLI，未生成 Allure 报告；"
                              "allure-results 已生成可下载，"
                              "当前查看的是平台自带报告（Allure 未生成）")
    results_dir, report_dir = Path(results_dir), Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    attempts = []
    if single_file:
        attempts.append([cli, "generate", "--single-file", "--clean",
                         str(results_dir), "-o", str(report_dir)])
    attempts.append([cli, "generate", "--clean",
                     str(results_dir), "-o", str(report_dir)])
    last = ""
    for i, cmd in enumerate(attempts):
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=180)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, False, f"allure CLI 执行失败：{exc}；已降级平台自带报告"
        if proc.returncode == 0 and (report_dir / "index.html").is_file():
            used_single = single_file and i == 0
            note = ("Allure 单文件报告已生成（--single-file，双击打开）"
                    if used_single else
                    "Allure 报告已生成（多文件；旧版 CLI 可用 allure-combine 合并单文件）")
            return True, used_single, note
        last = (proc.stderr or proc.stdout or "").strip()[-500:]
    return False, False, f"allure CLI 生成失败：{last}；已降级平台自带报告"
