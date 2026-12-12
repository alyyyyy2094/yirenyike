"""AgentArts 竞赛网页代理：鉴权、会话映射、字段白名单与错误语义。"""
from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.agentarts_chat import _collect_sources, _project_actions, _project_visual
from app.core.config import settings
from app.core.deps import get_current_user
from app.main import app


@pytest.fixture(autouse=True)
def _restore_dependencies():
    yield
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def authenticated():
    app.dependency_overrides[get_current_user] = lambda: {"id": 66, "user_type": "student"}
    yield
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setattr(settings, "AGENTARTS_DEMO_ENABLED", True)
    monkeypatch.setattr(
        settings,
        "AGENTARTS_INVOKE_URL",
        "https://runtime.example/runtimes/yirenyike-highcode/invocations",
    )
    monkeypatch.setattr(settings, "AGENTARTS_API_KEY", SecretStr("test-api-key"))
    monkeypatch.setattr(settings, "AGENTARTS_RUNTIME_NAME", "yirenyike-highcode")
    monkeypatch.setattr(settings, "AGENTARTS_RUNTIME_IMAGE", "teaching-agent:v8")
    monkeypatch.setattr(settings, "AGENTARTS_TIMEOUT_SECONDS", 5.0)
    yield


def _patch_transport(monkeypatch, handler):
    original = httpx.AsyncClient

    def factory(**kwargs):
        kwargs.pop("transport", None)
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("app.api.agentarts_chat.httpx.AsyncClient", factory)


def _upstream_ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "response": "**BFS 使用队列。**",
            "status": "success",
            "tool_calls": [
                {
                    "name": "read_learning_evidence",
                    "arguments": {"section_uid": "secret-uid"},
                    "result": {"section_name": "6.3 图的遍历"},
                },
                {
                    "name": "simulate_example",
                    "arguments": {"edges": [["A", "B"]]},
                    "result": {"answer": "hidden"},
                    "error": "工具超时",
                },
            ],
            "session_id": "upstream-session",
        },
    )


def test_chat_forwards_only_whitelisted_fields(authenticated, demo, monkeypatch):
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content)
        return _upstream_ok(request)

    _patch_transport(monkeypatch, handler)
    response = TestClient(app).post(
        "/api/agentarts/chat",
        json={"message": "读取我 6.3 的学习证据", "session_id": "demo-1"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {
        "response", "status", "tool_calls", "session_id", "runtime", "sources", "actions",
        "visual", "visual_frames",
    }
    assert payload["actions"] == []
    assert payload["visual"] is None
    assert payload["visual_frames"] == []
    assert payload["response"] == "**BFS 使用队列。**"
    assert payload["status"] == "success"
    assert payload["session_id"] == "demo-1"
    assert payload["tool_calls"] == [
        {"name": "read_learning_evidence", "error": False},
        {"name": "simulate_example", "error": True},
    ]
    assert payload["sources"] == ["6.3 图的遍历"]
    assert payload["runtime"] == {"name": "yirenyike-highcode", "image": "teaching-agent:v8"}
    assert "secret-uid" not in response.text
    assert "hidden" not in response.text
    assert "test-api-key" not in response.text

    assert captured["url"] == "https://runtime.example/runtimes/yirenyike-highcode/invocations"
    headers = captured["headers"]
    assert headers["authorization"] == "Bearer test-api-key"
    assert headers["x-hw-agentarts-session-id"] == "web-u66-demo-1"
    assert captured["body"] == {"message": "读取我 6.3 的学习证据"}


def test_chat_projects_learning_task_action(authenticated, demo, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "response": "已创建正式学习任务。",
            "status": "success",
            "tool_calls": [{
                "name": "start_learning_task",
                "arguments": {"section_uid": "secret-uid"},
                "result": {
                    "id": "run-1", "goal": "练习 6.3 BFS", "status": "active",
                    "activities": [{"content": "hidden"}],
                },
            }],
            "session_id": "upstream",
        })

    _patch_transport(monkeypatch, handler)
    response = TestClient(app).post(
        "/api/agentarts/chat", json={"message": "开始学习 6.3 BFS", "session_id": "demo-1"},
    )
    assert response.status_code == 200
    assert response.json()["actions"] == [{
        "kind": "learning_task", "run_id": "run-1", "goal": "练习 6.3 BFS", "status": "active",
        "label": "打开教学任务", "activity_id": "",
    }]
    assert "hidden" not in response.text and "secret-uid" not in response.text


def test_chat_projects_graph_visual(authenticated, demo, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "response": "BFS 访问顺序：A → B。",
            "status": "success",
            "tool_calls": [{"name": "simulate_example", "result": {"secret": "hidden"}}],
            "visual": {
                "kind": "graph",
                "nodes": ["A", "B"],
                "edges": [{"source": "A", "target": "B", "payload": "hidden"}],
                "active": ["A", "B"],
                "label": "BFS 演算",
                "caption": "BFS 访问顺序：A → B",
            },
            "session_id": "upstream",
        })

    _patch_transport(monkeypatch, handler)
    response = TestClient(app).post(
        "/api/agentarts/chat", json={"message": "用 BFS 演算 A—B", "session_id": "demo-1"},
    )
    assert response.status_code == 200
    assert response.json()["visual"] == {
        "kind": "graph",
        "nodes": ["A", "B"],
        "edges": [{"source": "A", "target": "B", "weight": None}],
        "active": ["A", "B"],
        "directed": False,
        "label": "BFS 演算",
        "caption": "BFS 访问顺序：A → B",
    }
    assert response.json()["visual_frames"] == [response.json()["visual"]]
    assert "hidden" not in response.text


def test_same_client_session_is_namespaced_per_student(authenticated, demo, monkeypatch):
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["x-hw-agentarts-session-id"])
        return _upstream_ok(request)

    _patch_transport(monkeypatch, handler)
    client = TestClient(app)
    assert client.post("/api/agentarts/chat", json={"message": "一", "session_id": "demo-1"}).status_code == 200
    app.dependency_overrides[get_current_user] = lambda: {"id": 67, "user_type": "student"}
    assert client.post("/api/agentarts/chat", json={"message": "二", "session_id": "demo-1"}).status_code == 200
    assert seen == ["web-u66-demo-1", "web-u67-demo-1"]


def test_chat_requires_student_jwt(demo):
    response = TestClient(app).post("/api/agentarts/chat", json={"message": "读取证据"})
    assert response.status_code in (401, 403)


def test_chat_rejects_client_student_id(authenticated, demo):
    response = TestClient(app).post(
        "/api/agentarts/chat",
        json={"message": "读取证据", "student_id": 67},
    )
    assert response.status_code == 422


def test_chat_rejects_invalid_session_and_blank_message(authenticated, demo):
    client = TestClient(app)
    assert client.post(
        "/api/agentarts/chat", json={"message": "读取证据", "session_id": "bad id!"},
    ).status_code == 422
    assert client.post("/api/agentarts/chat", json={"message": "   "}).status_code == 422


def test_disabled_entry_returns_404_without_calling_runtime(authenticated, demo, monkeypatch):
    monkeypatch.setattr(settings, "AGENTARTS_DEMO_ENABLED", False)

    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("关闭时不应调用运行时")

    _patch_transport(monkeypatch, handler)
    response = TestClient(app).post("/api/agentarts/chat", json={"message": "读取证据"})
    assert response.status_code == 404
    assert "未开启" in response.text


def test_missing_runtime_config_returns_readable_503(authenticated, demo, monkeypatch):
    monkeypatch.setattr(settings, "AGENTARTS_INVOKE_URL", "")
    response = TestClient(app).post("/api/agentarts/chat", json={"message": "读取证据"})
    assert response.status_code == 503
    assert "尚未配置" in response.text


@pytest.mark.parametrize(
    ("upstream_status", "expected_status", "expected_text"),
    [
        (401, 502, "鉴权失败"),
        (403, 502, "鉴权失败"),
        (404, 502, "调用地址不存在"),
        (429, 503, "当前繁忙"),
        (502, 503, "暂不可用"),
    ],
)
def test_upstream_http_errors_are_mapped(
    authenticated, demo, monkeypatch, upstream_status, expected_status, expected_text,
):
    _patch_transport(
        monkeypatch,
        lambda request: httpx.Response(upstream_status, json={"error": "upstream"}),
    )
    response = TestClient(app).post("/api/agentarts/chat", json={"message": "读取证据"})
    assert response.status_code == expected_status
    assert expected_text in response.text
    # 不能把运行时的 401/403 原样抛给学生 JWT 前端，否则会触发登出。
    if upstream_status in (401, 403):
        assert response.status_code == 502


def test_runtime_timeout_returns_504(authenticated, demo, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    _patch_transport(monkeypatch, handler)
    response = TestClient(app).post("/api/agentarts/chat", json={"message": "读取证据"})
    assert response.status_code == 504
    assert "超时" in response.text


def test_runtime_unreachable_returns_503(authenticated, demo, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    _patch_transport(monkeypatch, handler)
    response = TestClient(app).post("/api/agentarts/chat", json={"message": "读取证据"})
    assert response.status_code == 503
    assert "不可达" in response.text


def test_invalid_runtime_payload_is_not_success(authenticated, demo, monkeypatch):
    _patch_transport(monkeypatch, lambda request: httpx.Response(200, text="not-json"))
    client = TestClient(app)
    assert client.post("/api/agentarts/chat", json={"message": "读取证据"}).status_code == 502

    _patch_transport(
        monkeypatch,
        lambda request: httpx.Response(200, json={"response": "内部错误", "status": "error"}),
    )
    response = client.post("/api/agentarts/chat", json={"message": "读取证据"})
    assert response.status_code == 502
    assert "内部错误" not in response.text


def test_source_extraction_limits_and_deduplicates():
    sources = _collect_sources([
        {"name": "search_textbook", "result": {"sections": [
            {"section_code": "6.3", "section_title": "图的遍历"},
            {"section_code": "6.3", "section_title": "图的遍历"},
        ]}},
        {"name": "find_reference", "result": {"sources": [{"title": "BFS 导读"}]}},
        {"name": "find_exercise", "result": {"exercises": [{"title": "BFS 练习"}]}},
        {"name": "read_learning_evidence", "result": {"section_name": "6.3 图的遍历"}},
    ])
    assert sources == ["6.3 图的遍历", "BFS 导读", "BFS 练习"]


def test_action_projection_only_exposes_task_identity():
    actions = _project_actions([
        {"name": "start_learning_task", "result": {
            "id": "run-1", "goal": "练习 6.3 BFS", "status": "active", "activities": [{"content": "hidden"}],
        }},
        {"name": "read_learning_task", "result": {"id": "bad id", "goal": "x", "status": "active"}},
        {"name": "search_textbook", "result": {"id": "not-a-task"}},
    ])
    assert actions == [{
        "kind": "learning_task", "run_id": "run-1", "goal": "练习 6.3 BFS", "status": "active",
        "label": "打开教学任务", "activity_id": "",
    }]


def test_visual_projection_only_exposes_graph_whitelist():
    visual = _project_visual({
        "kind": "graph",
        "nodes": ["A", "B", "C"],
        "edges": [
            {"source": "A", "target": "B", "weight": 2, "payload": "hidden"},
            {"source": "A", "target": "X"},
            {"source": "B", "target": "A"},
        ],
        "active": ["A", "X"],
        "directed": True,
        "label": "BFS 演算",
        "caption": "BFS 访问顺序：A → B",
        "secret": "hidden",
    })
    assert visual == {
        "kind": "graph",
        "nodes": ["A", "B", "C"],
        "edges": [
            {"source": "A", "target": "B", "weight": 2.0},
            {"source": "B", "target": "A"},
        ],
        "active": ["A"],
        "directed": True,
        "label": "BFS 演算",
        "caption": "BFS 访问顺序：A → B",
    }
    assert "hidden" not in str(visual)
    assert _project_visual({"kind": "unknown", "nodes": ["A"]}) is None


def test_visual_projection_supports_tree_sequence_and_table():
    tree = _project_visual({
        "kind": "tree",
        "tree_root": "root",
        "tree_nodes": [{"id": "root", "label": "A"}, {"id": "root0", "label": "B", "secret": "hidden"}],
        "tree_edges": [{"from": "root", "to": "root0", "label": "0"}],
        "label": "二叉树",
        "caption": "根 A",
    })
    assert tree == {
        "kind": "tree",
        "tree_root": "root",
        "tree_nodes": [{"id": "root", "label": "A"}, {"id": "root0", "label": "B"}],
        "tree_edges": [{"source": "root", "target": "root0", "label": "0"}],
        "multiway": False,
        "label": "二叉树",
        "caption": "根 A",
    }
    assert "hidden" not in str(tree)

    sequence = _project_visual({
        "kind": "sequence",
        "items": [1, 2, None],
        "pointers": [{"label": "front", "index": 1}, {"label": "bad", "index": 9}],
        "active_indexes": [1, 9],
        "linked": False,
        "label": "循环队列",
    })
    assert sequence == {
        "kind": "sequence",
        "items": ["1", "2", ""],
        "pointers": [{"label": "front", "index": 1}],
        "active_indexes": [1],
        "linked": False,
        "label": "循环队列",
        "caption": "",
    }

    table = _project_visual({
        "kind": "table",
        "headers": ["下标", "0", "1"],
        "rows": [{"label": "next", "cells": [{"value": -1}, {"value": 0, "active": True}]}],
        "label": "KMP",
    })
    assert table == {
        "kind": "table",
        "headers": ["下标", "0", "1"],
        "rows": [{"label": "next", "cells": [{"value": "-1", "active": False}, {"value": "0", "active": True}]}],
        "label": "KMP",
        "caption": "",
    }
    assert _project_visual({"kind": "sequence", "items": []}) is None


def test_visual_projection_supports_hash_matrix_and_multiway_tree():
    tree = _project_visual({
        "kind": "tree",
        "tree_root": "n0",
        "tree_nodes": [{"id": "n0", "label": "2 | 4"}, {"id": "n1", "label": "1 | 3"}],
        "tree_edges": [{"source": "n0", "target": "n1"}],
        "multiway": True,
        "label": "B 树",
    })
    assert tree is not None
    assert tree["multiway"] is True

    hashed = _project_visual({
        "kind": "hash",
        "buckets": [["11", "6", "1"], [], "not-a-bucket"],
        "active_index": 0,
        "label": "散列表",
    })
    assert hashed == {
        "kind": "hash",
        "buckets": [["11", "6", "1"], []],
        "active_index": 0,
        "label": "散列表",
        "caption": "",
    }
    assert "not-a-bucket" not in str(hashed)

    matrix = _project_visual({
        "kind": "matrix",
        "row_count": 3,
        "col_count": 3,
        "cells": [
            {"row": 0, "col": 0, "value": 5},
            {"row": 0, "col": 2, "value": 3, "payload": "隐藏"},
            {"row": 9, "col": 9, "value": 1},
        ],
        "label": "稀疏矩阵",
    })
    assert matrix == {
        "kind": "matrix",
        "row_count": 3,
        "col_count": 3,
        "cells": [
            {"row": 0, "col": 0, "value": "5"},
            {"row": 0, "col": 2, "value": "3"},
        ],
        "label": "稀疏矩阵",
        "caption": "",
    }
    assert "隐藏" not in str(matrix)
