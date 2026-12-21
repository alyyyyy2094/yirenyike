"""宿主无模型联调的离线契约测试：不启动 Docker、浏览器、数据库或模型。"""
from types import SimpleNamespace

import pytest

from tools.visual_runtime_host_probe import (
    HOST_KINDS,
    SYNTHETIC,
    host_invariants,
    model_free_environment,
    normalize_kinds,
    summarize_jobs,
)


def job(kind, status="accepted", slot_count=0, request_id="req"):
    source = {"kind": kind, "id": "source-1"}
    return SimpleNamespace(
        id="job-" + kind, status=status, request_id=request_id,
        payload={"kind": "x", "source": source, "mode": "auto", "instruction": "不得输出"},
        slots=[{"slot_id": "s"}] * slot_count,
    )


def app(uid, kind="workspace"):
    return SimpleNamespace(id="app-" + kind, stu_id=uid, source={"kind": kind, "id": "source-1"}, head=1)


def version(uid):
    return SimpleNamespace(app_id="app-workspace", version=1, stu_id=uid)


def test_normalize_kinds_accepts_registered_modes():
    assert normalize_kinds(list(HOST_KINDS)) == list(HOST_KINDS)


@pytest.mark.parametrize("value", [[], ["workspace-host", "workspace-host"], ["workspace"]])
def test_normalize_kinds_rejects_invalid(value):
    with pytest.raises(ValueError):
        normalize_kinds(value)


def test_model_free_environment_binds_temp_database_and_loopback_services():
    url = "postgresql+asyncpg://postgres:secret@127.0.0.1:55432/postgres"
    env = model_free_environment(url)
    assert env["DATABASE_URL"] == url
    assert env["AI_SERVICE_URL"].startswith("http://127.0.0.1:")
    assert env["PLANNING_AGENT_URL"].startswith("http://127.0.0.1:")
    assert env["AGENTARTS_WORKSPACE_RUNTIME"] == "false"
    assert env["TEACHING_RUNTIME_GENERATED_VISUALS"] == "on"
    assert len(env["SERVICE_TOKEN"]) >= 32
    assert len(env["JWT_SECRET_KEY"]) >= 32
    assert "PLANNING_SERVICE_TOKEN" in env


def test_model_free_environment_rejects_non_loopback_database():
    with pytest.raises(ValueError):
        model_free_environment("postgresql+asyncpg://postgres:secret@example.org:5432/postgres")


def test_summarize_jobs_omits_instruction_and_payload():
    rows = summarize_jobs([job("diagnosis")])
    assert rows == [{
        "job": "job-diagnosis", "status": "accepted", "mode": "auto", "request_id": "req",
        "source_kind": "diagnosis", "source_id": "source-1", "slot_count": 0,
    }]


def test_workspace_host_rejects_any_generated_job():
    failures = host_invariants(
        ["workspace-host"], [job("workspace")], [app(1)], [version(1)], 1, 2,
    )
    assert "工作台宿主不应产生生成任务" in failures


def test_diagnosis_host_allows_one_unconsumed_auto_attempt():
    jobs = [job("diagnosis", request_id="auto:diagnosis:diag-host-1")]
    failures = host_invariants(["diagnosis-host"], jobs, [app(1, "diagnosis")], [], 1, 2)
    assert failures == []


def test_diagnosis_host_rejects_consumed_or_duplicate_attempt():
    jobs = [job("diagnosis", status="ready", slot_count=1), job("diagnosis")]
    failures = host_invariants(["diagnosis-host"], jobs, [], [], 1, 2)
    assert "诊断宿主重复提交主动实验" in failures
    assert "诊断主动实验在无模型预检中被消费或发布" in failures
    assert "诊断任务未经模型却进入终态" in failures


def test_secondary_account_data_is_rejected():
    failures = host_invariants(
        ["workspace-host"], [], [app(1), app(2)], [version(1)], 1, 2,
    )
    assert "第二账号读取到主账号实验" in failures


def test_synthetic_artifact_has_no_external_url_or_parent_access():
    html = SYNTHETIC["artifact_html"]
    assert "http://" not in html and "https://" not in html
    assert "parent." not in html
    assert "LearningUI" in html
