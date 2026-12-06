"""学习任务读端点的 OpenAPI 契约；只读 schema，不连接数据库。"""
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.schemas.learning_run_out import LearningRunRead


def _schema(path: str, method: str = "get") -> dict:
    return app.openapi()["paths"][path][method]["responses"]["200"]["content"]["application/json"]["schema"]


def _ref(schema: dict) -> str:
    return schema["$ref"].rsplit("/", 1)[-1]


def test_run_read_endpoints_declare_response_models():
    runs = _schema("/api/learning/runs")
    assert runs["type"] == "array"
    assert _ref(runs["items"]) == "LearningRunRead"
    assert _ref(_schema("/api/learning/runs/{run_id}")) == "LearningRunRead"
    assert _ref(_schema("/api/learning/attempts/{attempt_id}/result")) == "LearningAttemptResult"


def test_run_read_schema_keeps_summary_and_full_projection_fields():
    schemas = app.openapi()["components"]["schemas"]
    run_fields = schemas["LearningRunRead"]["properties"]
    for name in ("id", "status", "activities", "agent_budget", "next_activity_mode", "tutoring_budget"):
        assert name in run_fields, name
    receipt = schemas["LearningRunReceipt"]
    assert receipt["properties"]["effects"]["additionalProperties"]["enum"] == ["success", "pending"]


def test_summary_projection_does_not_gain_unset_fields():
    payload = {
        "id": "run-1", "course_id": 10, "goal": "目标", "scope": "stack.lifo",
        "minutes": 20, "version": 1, "status": "active", "phase": "learning",
        "gaps": [], "created_at": "2026-12-05T00:00:00", "updated_at": "2026-12-05T00:00:00",
        "planning_requests": 0, "completion_policy": {}, "current_activity_id": None,
        "independent_passed": 0, "proposal": None, "activities": [], "diagnoses": [],
        "tutorings": [], "decisions": [], "explanation": None, "source": None,
        "confirmed_goal": None,
    }
    dumped = LearningRunRead.model_validate(payload).model_dump(exclude_unset=True)
    assert set(dumped) == set(payload)


def test_summary_endpoint_preserves_unset_fields():
    payload = {
        "id": "run-1", "course_id": 10, "goal": "目标", "scope": "stack.lifo",
        "minutes": 20, "version": 1, "status": "active", "phase": "learning",
        "gaps": [], "created_at": "2026-12-05T00:00:00", "updated_at": "2026-12-05T00:00:00",
        "planning_requests": 0, "completion_policy": {}, "current_activity_id": None,
        "independent_passed": 0, "proposal": None, "activities": [], "diagnoses": [],
        "tutorings": [], "decisions": [], "explanation": None, "source": None,
        "confirmed_goal": None,
    }
    app.dependency_overrides[get_current_user] = lambda: {"id": 1, "user_type": "student"}
    app.dependency_overrides[get_db] = lambda: None
    try:
        with patch("app.api.learning_runs.LearningRunService.list_runs",
                   new=AsyncMock(return_value=[payload])):
            response = TestClient(app).get("/api/learning/runs", params={"summary": "true"})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert set(response.json()[0]) == set(payload)
