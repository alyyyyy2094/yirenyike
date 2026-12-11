"""AgentArts 正式任务桥：服务令牌、演示学生白名单、字段投影与写入口复用。"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import get_db
from app.main import app

TOKEN = "ci-service-token-0123456789abcdef0123456789abcdef"
URL = "/api/internal/agentarts/workbench/runs"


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


def _run():
    return {
        "id": "run-1",
        "course_id": 1,
        "goal": "练习 6.3 BFS",
        "scope": "node:section-6-3",
        "minutes": 20,
        "version": 1,
        "status": "active",
        "phase": "learning",
        "current_activity_id": "activity-1",
        "section_uid": "section-6-3",
        "activities": [{
            "id": "activity-1",
            "title": "6.3 主教材",
            "mode": "learn",
            "status": "in_progress",
            "content": {"answer": "hidden"},
        }],
        "planning_input": {"secret": "hidden"},
    }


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
    response = TestClient(app).post(
        URL, json=_payload(), headers={"X-Service-Token": TOKEN, "X-Student-ID": "66"},
    )
    assert response.status_code == 404


def test_create_projects_run_and_hides_payloads(bridge):
    with patch("app.api.agentarts_workbench.LearningWriteEntry") as entry:
        entry.return_value.create_run = AsyncMock(return_value=_run())
        response = TestClient(app).post(
            URL, json=_payload(), headers={"X-Service-Token": TOKEN, "X-Student-ID": "66"},
        )
    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {
        "id", "course_id", "goal", "scope", "minutes", "version", "status",
        "phase", "current_activity_id", "section_uid", "activities",
    }
    assert payload["activities"] == [{
        "id": "activity-1", "title": "6.3 主教材", "mode": "learn", "status": "in_progress",
    }]
    assert "hidden" not in response.text
    entry.return_value.create_run.assert_awaited_once()
    assert entry.return_value.create_run.await_args.args[0] == 66


def test_create_rejects_client_extra_fields(bridge):
    response = TestClient(app).post(
        URL,
        json=_payload(student_id=67, answer="hidden"),
        headers={"X-Service-Token": TOKEN, "X-Student-ID": "66"},
    )
    assert response.status_code == 422


def test_read_and_control_use_learning_run_service(bridge):
    with patch("app.api.agentarts_workbench.LearningRunService") as service:
        service.return_value.read = AsyncMock(return_value=_run())
        response = TestClient(app).get(
            "/api/internal/agentarts/workbench/runs/run-1",
            headers={"X-Service-Token": TOKEN, "X-Student-ID": "66"},
        )
    assert response.status_code == 200
    assert response.json()["id"] == "run-1"

    with patch("app.api.agentarts_workbench.LearningWriteEntry") as entry:
        entry.return_value.control_run = AsyncMock(return_value={**_run(), "status": "paused"})
        response = TestClient(app).post(
            "/api/internal/agentarts/workbench/runs/run-1/commands",
            json={"request_id": "req-agentarts-2", "expected_version": 1, "action": "pause"},
            headers={"X-Service-Token": TOKEN, "X-Student-ID": "66"},
        )
    assert response.status_code == 200
    assert response.json()["status"] == "paused"
