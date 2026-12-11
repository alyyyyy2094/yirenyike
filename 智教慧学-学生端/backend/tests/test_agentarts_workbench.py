"""AgentArts 正式任务桥：服务令牌、演示学生白名单、字段投影与完整任务生命周期。"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import get_db
from app.main import app

TOKEN = "ci-service-token-0123456789abcdef0123456789abcdef"
URL = "/api/internal/agentarts/workbench/runs"
HEADERS = {"X-Service-Token": TOKEN, "X-Student-ID": "66"}


@pytest.fixture(autouse=True)
def _restore_overrides():
    yield
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def bridge(monkeypatch):
    monkeypatch.setattr(settings, "AGENTARTS_WORKBENCH_ENABLED", True)
    monkeypatch.setattr(settings, "AGENTARTS_DEMO_STUDENT_ID", 66)
    app.dependency_overrides[get_db] = lambda: AsyncMock()
    yield


def _payload(**extra):
    return {
        "request_id": "req-agentarts-1",
        "course_id": 1,
        "goal": "练习 6.3 BFS",
        "scope": "node:section-6-3",
        "scope_confirmed": True,
        "minutes": 20,
        **extra,
    }


def _run(**extra):
    return {
        "id": "run-1",
        "course_id": 1,
        "goal": "练习 6.3 BFS",
        "scope": "node:section-6-3",
        "minutes": 20,
        "version": 1,
        "status": "awaiting_confirmation",
        "phase": "awaiting_confirmation",
        "current_activity_id": None,
        "section_uid": "section-6-3",
        "proposal": {
            "decision_id": "decision-1",
            "goal_summary": "学习 6.3",
            "activities": [{"mode": "learn", "title": "6.3 主教材"}],
        },
        "completion_policy": {"required_distinct_new_variants": 2, "completion_mode": "verified"},
        "independent_passed": 0,
        "can_resume_verification": False,
        "activities": [],
        **extra,
    }


def _active_run(**extra):
    return _run(
        status="active",
        phase="activities",
        current_activity_id="activity-1",
        proposal=None,
        activities=[{
            "id": "activity-1",
            "position": 0,
            "mode": "practice",
            "status": "in_progress",
            "title": "6.3 BFS 练习",
            "attempt": {
                "id": "attempt-1", "status": "open", "correct": None,
                "assisted": False, "answer_saved": False,
            },
            "content": {"question_answer": "hidden"},
        }],
        **extra,
    )


def test_bridge_requires_service_token_and_demo_student(bridge):
    client = TestClient(app)
    assert client.post(URL, json=_payload()).status_code == 401
    assert client.post(
        URL, json=_payload(), headers={"X-Service-Token": TOKEN},
    ).status_code == 401
    assert client.post(
        URL, json=_payload(), headers={"X-Service-Token": TOKEN, "X-Student-ID": "67"},
    ).status_code == 403


def test_bridge_disabled_returns_404(bridge, monkeypatch):
    monkeypatch.setattr(settings, "AGENTARTS_WORKBENCH_ENABLED", False)
    response = TestClient(app).post(URL, json=_payload(), headers=HEADERS)
    assert response.status_code == 404


def test_create_projects_run_and_hides_payloads(bridge):
    with patch("app.api.agentarts_workbench.LearningWriteEntry") as entry:
        entry.return_value.create_run = AsyncMock(return_value=_run())
        response = TestClient(app).post(URL, json=_payload(), headers=HEADERS)
    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == "run-1"
    assert payload["proposal"]["decision_id"] == "decision-1"
    assert payload["completion_required"] == 2
    assert "hidden" not in response.text
    entry.return_value.create_run.assert_awaited_once()
    assert entry.return_value.create_run.await_args.args[0] == 66


def test_create_rejects_client_extra_fields(bridge):
    response = TestClient(app).post(
        URL, json=_payload(student_id=67, answer="hidden"), headers=HEADERS,
    )
    assert response.status_code == 422


def test_read_and_list_runs_use_task_service(bridge):
    with patch("app.api.agentarts_workbench.LearningRunService") as service:
        service.return_value.read = AsyncMock(return_value=_run())
        response = TestClient(app).get(f"{URL}/run-1", headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["id"] == "run-1"

    with patch("app.api.agentarts_workbench.LearningRunService") as service:
        service.return_value.list_runs = AsyncMock(return_value=[_run(), _active_run()])
        response = TestClient(app).get(f"{URL}?limit=5&resumable=true", headers=HEADERS)
    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == ["run-1", "run-1"]


def test_current_run_reads_latest_resumable(bridge):
    with patch("app.api.agentarts_workbench.LearningRunService") as service:
        service.return_value.list_runs = AsyncMock(return_value=[{"id": "run-1", "status": "active"}])
        service.return_value.read = AsyncMock(return_value=_active_run())
        response = TestClient(app).get("/api/internal/agentarts/workbench/current", headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["current_activity_id"] == "activity-1"
    assert response.json()["activities"][0]["attempt"]["id"] == "attempt-1"


def test_confirm_fills_decision_id(bridge):
    with patch("app.api.agentarts_workbench.LearningRunService") as service, \
            patch("app.api.agentarts_workbench.LearningWriteEntry") as entry:
        service.return_value.read = AsyncMock(return_value=_run())
        entry.return_value.control_run = AsyncMock(return_value=_active_run())
        response = TestClient(app).post(
            f"{URL}/run-1/commands",
            json={"request_id": "req-confirm-1", "expected_version": 1, "action": "confirm"},
            headers=HEADERS,
        )
    assert response.status_code == 200
    body = entry.return_value.control_run.await_args.args[2]
    assert body.decision_id == "decision-1"
    assert response.json()["run"]["status"] == "active"


def test_enter_returns_content_and_activity(bridge):
    with patch("app.api.agentarts_workbench.LearningRunService") as service, \
            patch("app.api.agentarts_workbench.LearningWriteEntry") as entry:
        service.return_value.read = AsyncMock(return_value=_active_run())
        entry.return_value.enter_activity = AsyncMock(return_value={
            "run": _active_run(),
            "content": {
                "question_description": "BFS 的下一顶点是谁？",
                "question_options": ["A", "B", "C", "D"],
                "answer": "hidden",
            },
            "notice": "",
        })
        response = TestClient(app).post(f"{URL}/run-1/enter", headers=HEADERS)
    assert response.status_code == 200
    payload = response.json()
    assert payload["content"]["question_description"] == "BFS 的下一顶点是谁？"
    assert payload["run"]["activities"][0]["attempt"]["id"] == "attempt-1"
    assert "hidden" not in response.text


def test_answer_submits_student_answer_and_projects_feedback(bridge):
    with patch("app.api.agentarts_workbench.LearningRunService") as service, \
            patch("app.api.agentarts_workbench.LearningWriteEntry") as entry:
        service.return_value.read = AsyncMock(return_value=_active_run())
        entry.return_value.submit_attempt = AsyncMock(return_value={
            "run": _active_run(),
            "receipt": {"id": "attempt-1", "status": "graded", "correct": False,
                        "assisted": False, "answer_saved": True},
            "explanation": "队列顺序不对",
            "diagnosis": {"focus": "wrong", "explanation": "应先进先出", "next_action": "review_rule"},
        })
        response = TestClient(app).post(
            f"{URL}/run-1/answer", json={"answer": "B"}, headers=HEADERS,
        )
    assert response.status_code == 200
    body = entry.return_value.submit_attempt.await_args.args[2]
    assert body.answer == "B"
    payload = response.json()
    assert payload["receipt"]["correct"] is False
    assert payload["diagnosis"]["focus"] == "wrong"


def test_hint_tutor_diagnose_and_acknowledge(bridge):
    with patch("app.api.agentarts_workbench.LearningRunService") as service, \
            patch("app.api.agentarts_workbench.LearningWriteEntry") as entry, \
            patch("app.api.agentarts_workbench.LearningTutoringService") as tutor, \
            patch("app.api.agentarts_workbench.LearningDiagnosisService") as diagnosis:
        service.return_value.read = AsyncMock(return_value=_active_run())
        entry.return_value.help_attempt = AsyncMock(return_value={
            "run": _active_run(), "hint": "先检查队列头部",
        })
        hint = TestClient(app).post(f"{URL}/run-1/hint", headers=HEADERS)
        assert hint.status_code == 200
        assert hint.json()["hint"] == "先检查队列头部"

        tutor.return_value.request = AsyncMock(return_value={
            "run": {**_active_run(), "tutorings": [{
                "id": "tutoring-1", "status": "completed",
                "result": {"text": "BFS 使用队列", "citations": [{"title": "教材 6.3"}]},
            }]},
        })
        tutored = TestClient(app).post(
            f"{URL}/run-1/tutor",
            json={"question": "为什么用队列", "request_kind": "explanation"},
            headers=HEADERS,
        )
        assert tutored.status_code == 200
        assert tutored.json()["tutoring"]["answer"] == "BFS 使用队列"
        assert tutored.json()["tutoring"]["citations"] == ["教材 6.3"]

        diagnosis.return_value.request = AsyncMock(return_value={
            "run": {**_active_run(), "diagnoses": [{
                "id": "diagnosis-1", "status": "completed",
                "result": {"summary": "队列顺序错误", "next_action": "review_rule"},
            }]},
        })
        diagnosed = TestClient(app).post(f"{URL}/run-1/diagnose", headers=HEADERS)
        assert diagnosed.status_code == 200
        assert diagnosed.json()["diagnosis"]["summary"] == "队列顺序错误"

        entry.return_value.acknowledge_activity = AsyncMock(return_value=_active_run())
        acknowledged = TestClient(app).post(f"{URL}/run-1/acknowledge", headers=HEADERS)
        assert acknowledged.status_code == 200
        assert acknowledged.json()["run"]["id"] == "run-1"
