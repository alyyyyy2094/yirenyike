"""AgentArts 竞赛学生网页的服务端代理。

浏览器只携带本人学生 JWT 调用本接口；AgentArts 运行时地址与 API Key 只从
backend 环境变量读取。本接口只投影回答、状态、工具名、来源、会话和运行详情，
不把工具参数、工具原始结果、模型私有推理或云凭据返回给页面。
"""
from __future__ import annotations

import json
import logging
import math
import re
import uuid
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, SecretStr

from app.core.config import settings
from app.core.deps import get_current_user
from app.core.observability import request_id_headers, trace_headers

router = APIRouter()
logger = logging.getLogger(__name__)

_MAX_RESPONSE_BYTES = 300_000
_MAX_TOOL_CALLS = 16
_MAX_SOURCES = 8
_TOOL_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")


class AgentArtsChatRequest(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=48,
        pattern=r"^[A-Za-z0-9._:-]+$",
    )


class AgentArtsToolCallOut(BaseModel):
    name: str
    error: bool = False


class AgentArtsRuntimeOut(BaseModel):
    name: str
    image: str


class AgentArtsActionOut(BaseModel):
    kind: Literal["learning_task"]
    run_id: str
    goal: str
    status: str
    label: str = ""
    activity_id: str = ""


class AgentArtsVisualEdgeOut(BaseModel):
    source: str
    target: str
    weight: float | None = None


class AgentArtsGraphVisualOut(BaseModel):
    kind: Literal["graph"]
    nodes: list[str]
    edges: list[AgentArtsVisualEdgeOut]
    active: list[str] = Field(default_factory=list)
    directed: bool = False
    label: str = ""
    caption: str = ""


class AgentArtsTreeVisualNodeOut(BaseModel):
    id: str
    label: str = ""


class AgentArtsTreeVisualEdgeOut(BaseModel):
    source: str
    target: str
    label: str = ""


class AgentArtsTreeVisualOut(BaseModel):
    kind: Literal["tree"]
    tree_root: str
    tree_nodes: list[AgentArtsTreeVisualNodeOut]
    tree_edges: list[AgentArtsTreeVisualEdgeOut]
    multiway: bool = False
    label: str = ""
    caption: str = ""


class AgentArtsVisualPointerOut(BaseModel):
    label: str
    index: int


class AgentArtsSequenceVisualOut(BaseModel):
    kind: Literal["sequence"]
    items: list[str]
    pointers: list[AgentArtsVisualPointerOut] = Field(default_factory=list)
    active_indexes: list[int] = Field(default_factory=list)
    linked: bool = False
    label: str = ""
    caption: str = ""


class AgentArtsVisualTableCellOut(BaseModel):
    value: str
    active: bool = False


class AgentArtsVisualTableRowOut(BaseModel):
    label: str
    cells: list[AgentArtsVisualTableCellOut]


class AgentArtsTableVisualOut(BaseModel):
    kind: Literal["table"]
    headers: list[str]
    rows: list[AgentArtsVisualTableRowOut]
    label: str = ""
    caption: str = ""


class AgentArtsHashVisualOut(BaseModel):
    kind: Literal["hash"]
    buckets: list[list[str]]
    active_index: int | None = None
    label: str = ""
    caption: str = ""


class AgentArtsMatrixCellOut(BaseModel):
    row: int
    col: int
    value: str


class AgentArtsMatrixVisualOut(BaseModel):
    kind: Literal["matrix"]
    row_count: int
    col_count: int
    cells: list[AgentArtsMatrixCellOut]
    label: str = ""
    caption: str = ""


AgentArtsVisualOut = (
    AgentArtsGraphVisualOut | AgentArtsTreeVisualOut
    | AgentArtsSequenceVisualOut | AgentArtsTableVisualOut
    | AgentArtsHashVisualOut | AgentArtsMatrixVisualOut
)


class AgentArtsChatResponse(BaseModel):
    response: str
    status: Literal["success"]
    tool_calls: list[AgentArtsToolCallOut]
    session_id: str
    runtime: AgentArtsRuntimeOut
    sources: list[str]
    actions: list[AgentArtsActionOut]
    visual: AgentArtsVisualOut | None = None
    visual_frames: list[AgentArtsVisualOut] = Field(default_factory=list)


def _upstream_session_id(user_id: int, session_id: str) -> str:
    """把浏览器会话名收束到当前学生命名空间，避免不同账号共用上游会话。"""
    return f"web-u{user_id}-{session_id}"[:128]


def _clean_label(value: object, limit: int = 120) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def _visual_value(value: object, limit: int = 40) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())[:limit]


def _project_tool_calls(raw: object) -> list[dict[str, object]]:
    """只保留工具名与是否报错，丢弃参数、结果和任何内部载荷。"""
    items = raw if isinstance(raw, list) else []
    projected: list[dict[str, object]] = []
    for item in items:
        if len(projected) >= _MAX_TOOL_CALLS:
            break
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not isinstance(name, str):
            continue
        name = name.strip()
        if not _TOOL_NAME_PATTERN.fullmatch(name):
            continue
        projected.append({"name": name, "error": bool(item.get("error"))})
    return projected


def _collect_sources(raw: object) -> list[str]:
    """从工具结果中提取可展示来源；只保留短标题，不透传原文或参数。"""
    items = raw if isinstance(raw, list) else []
    sources: list[str] = []

    def add(label: object, limit: int = 120) -> None:
        text = _clean_label(label, limit)
        if text:
            sources.append(text)

    for item in items:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        result = item.get("result")
        if not isinstance(result, dict):
            continue
        if name == "read_learning_evidence":
            add(result.get("section_name"))
        elif name == "search_textbook":
            hits = result.get("sections")
            for hit in hits if isinstance(hits, list) else []:
                if not isinstance(hit, dict):
                    continue
                code = _clean_label(hit.get("section_code"), 24)
                title = _clean_label(hit.get("section_title") or hit.get("title"), 96)
                add(f"{code} {title}".strip())
        elif name == "find_reference":
            entries = result.get("sources")
            for entry in entries if isinstance(entries, list) else []:
                if isinstance(entry, dict):
                    add(entry.get("title") or entry.get("name"))
        elif name == "find_exercise":
            entries = result.get("exercises")
            for entry in entries if isinstance(entries, list) else []:
                if isinstance(entry, dict):
                    add(entry.get("title") or entry.get("name"))
        elif name == "tutor_learning_task":
            tutoring = result.get("tutoring")
            if isinstance(tutoring, dict):
                for title in tutoring.get("citations") or []:
                    add(title)

    return list(dict.fromkeys(sources))[:_MAX_SOURCES]


_TASK_TOOLS = {
    "start_learning_task", "read_learning_task", "list_learning_tasks",
    "control_learning_task", "enter_learning_activity", "acknowledge_learning_activity",
    "answer_learning_activity", "hint_learning_activity", "tutor_learning_task",
    "diagnose_learning_task", "retry_learning_activity", "warmup_learning_activity",
    "replace_learning_activity", "recover_learning_task",
}


def _run_action_label(run: dict[str, Any], content: dict[str, Any] | None, tool_name: str = "") -> str:
    status = str(run.get("status") or "")
    if status == "awaiting_confirmation":
        return "查看待确认安排"
    if content and content.get("question_description"):
        return "查看当前题目"
    if status in ("completed", "ended"):
        return "查看任务回执"
    if tool_name == "acknowledge_learning_activity":
        return "查看下一步"
    current = run.get("current_activity_id")
    for item in run.get("activities") or []:
        if isinstance(item, dict) and item.get("id") == current:
            if item.get("mode") in ("practice", "independent_check"):
                return "查看当前题目"
            if item.get("mode") == "learn":
                return "查看当前活动"
    return "打开教学任务"


def _project_actions(raw: object) -> list[dict[str, str]]:
    """把正式任务工具结果投影成可打开的任务动作，不带题面、答案或账本。"""
    items = raw if isinstance(raw, list) else []
    actions: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        if not isinstance(item, dict) or item.get("name") not in _TASK_TOOLS:
            continue
        result = item.get("result")
        if not isinstance(result, dict):
            continue
        runs = result.get("runs") if item.get("name") == "list_learning_tasks" else None
        candidates = runs if isinstance(runs, list) else [result]
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            run = candidate.get("run") if isinstance(candidate.get("run"), dict) else candidate
            run_id = str(run.get("id") or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", run_id):
                continue
            content = candidate.get("content") if isinstance(candidate.get("content"), dict) else None
            label = _run_action_label(run, content, str(item.get("name") or ""))
            key = (run_id, label)
            if key in seen:
                continue
            seen.add(key)
            # 同一轮先读后写时，后面的最新状态覆盖前面的快照。
            actions = [row for row in actions if row.get("run_id") != run_id]
            actions.append({
                "kind": "learning_task",
                "run_id": run_id,
                "goal": _clean_label(run.get("goal"), 200),
                "status": _clean_label(run.get("status"), 40),
                "label": label,
                "activity_id": _clean_label(run.get("current_activity_id"), 80),
            })
            if len(actions) >= 3:
                break
    deleted = _deleted_run_ids(raw)
    return [row for row in actions if row.get("run_id") not in deleted]


def _deleted_run_ids(raw: object) -> set[str]:
    items = raw if isinstance(raw, list) else []
    deleted: set[str] = set()
    for item in items:
        if not isinstance(item, dict) or item.get("name") != "delete_learning_task":
            continue
        result = item.get("result")
        if isinstance(result, dict) and result.get("deleted"):
            run_id = str(result.get("run_id") or "").strip()
            if run_id:
                deleted.add(run_id)
    return deleted


def _project_graph_visual(raw: dict[str, object]) -> dict[str, object] | None:
    nodes: list[str] = []
    for item in raw.get("nodes") if isinstance(raw.get("nodes"), list) else []:
        node = _clean_label(item, 40)
        if node and node not in nodes:
            nodes.append(node)
        if len(nodes) >= 20:
            break
    if not nodes:
        return None
    edges: list[dict[str, object]] = []
    for item in raw.get("edges") if isinstance(raw.get("edges"), list) else []:
        if not isinstance(item, dict):
            continue
        source = _clean_label(item.get("source"), 40)
        target = _clean_label(item.get("target"), 40)
        if source not in nodes or target not in nodes:
            continue
        edge: dict[str, object] = {"source": source, "target": target}
        weight = item.get("weight")
        if isinstance(weight, (int, float)) and math.isfinite(float(weight)):
            edge["weight"] = float(weight)
        edges.append(edge)
        if len(edges) >= 40:
            break
    if not edges:
        return None
    active = []
    for item in raw.get("active") if isinstance(raw.get("active"), list) else []:
        node = str(item or "")
        if node in nodes and node not in active:
            active.append(node)
    return {
        "kind": "graph",
        "nodes": nodes,
        "edges": edges,
        "active": active,
        "directed": bool(raw.get("directed")),
        "label": _clean_label(raw.get("label"), 80),
        "caption": _clean_label(raw.get("caption"), 240),
    }


def _project_tree_visual(raw: dict[str, object]) -> dict[str, object] | None:
    raw_nodes = raw.get("tree_nodes") if isinstance(raw.get("tree_nodes"), list) else []
    nodes = []
    for item in raw_nodes[:15]:
        if not isinstance(item, dict):
            continue
        node_id = _clean_label(item.get("id"), 40)
        if node_id:
            nodes.append({"id": node_id, "label": _clean_label(item.get("label"), 40)})
    ids = {node["id"] for node in nodes}
    if not nodes:
        return None
    edges = []
    for item in raw.get("tree_edges") if isinstance(raw.get("tree_edges"), list) else []:
        if not isinstance(item, dict):
            continue
        source = _clean_label(item.get("source") or item.get("from"), 40)
        target = _clean_label(item.get("target") or item.get("to"), 40)
        if source in ids and target in ids:
            edges.append({"source": source, "target": target, "label": _clean_label(item.get("label"), 20)})
        if len(edges) >= 20:
            break
    if not edges:
        return None
    root = _clean_label(raw.get("tree_root"), 40)
    if root not in ids:
        root = nodes[0]["id"]
    return {
        "kind": "tree",
        "tree_root": root,
        "tree_nodes": nodes,
        "tree_edges": edges,
        "multiway": bool(raw.get("multiway")),
        "label": _clean_label(raw.get("label"), 80),
        "caption": _clean_label(raw.get("caption"), 240),
    }


def _project_sequence_visual(raw: dict[str, object]) -> dict[str, object] | None:
    items = []
    for item in raw.get("items") if isinstance(raw.get("items"), list) else []:
        items.append(_visual_value(item, 40))
        if len(items) >= 16:
            break
    if not items:
        return None
    pointers = []
    for item in raw.get("pointers") if isinstance(raw.get("pointers"), list) else []:
        if not isinstance(item, dict):
            continue
        index = item.get("index")
        label = _clean_label(item.get("label"), 20)
        if isinstance(index, int) and 0 <= index < len(items) and label:
            pointers.append({"label": label, "index": index})
        if len(pointers) >= 4:
            break
    active = []
    for item in raw.get("active_indexes") if isinstance(raw.get("active_indexes"), list) else []:
        if isinstance(item, int) and 0 <= item < len(items) and item not in active:
            active.append(item)
    return {
        "kind": "sequence",
        "items": items,
        "pointers": pointers,
        "active_indexes": active[:8],
        "linked": bool(raw.get("linked")),
        "label": _clean_label(raw.get("label"), 80),
        "caption": _clean_label(raw.get("caption"), 240),
    }


def _project_table_visual(raw: dict[str, object]) -> dict[str, object] | None:
    headers = [
        _clean_label(item, 20)
        for item in (raw.get("headers") if isinstance(raw.get("headers"), list) else [])[:12]
    ]
    rows = []
    for row in (raw.get("rows") if isinstance(raw.get("rows"), list) else [])[:12]:
        if not isinstance(row, dict):
            continue
        cells = []
        for cell in (row.get("cells") if isinstance(row.get("cells"), list) else [])[:12]:
            if isinstance(cell, dict):
                cells.append({
                    "value": _visual_value(cell.get("value"), 20),
                    "active": bool(cell.get("active")),
                })
        if cells:
            rows.append({"label": _clean_label(row.get("label"), 40), "cells": cells})
    if not headers or not rows:
        return None
    return {
        "kind": "table",
        "headers": headers,
        "rows": rows,
        "label": _clean_label(raw.get("label"), 80),
        "caption": _clean_label(raw.get("caption"), 240),
    }


def _project_hash_visual(raw: dict[str, object]) -> dict[str, object] | None:
    buckets = []
    for bucket in (raw.get("buckets") if isinstance(raw.get("buckets"), list) else [])[:16]:
        if not isinstance(bucket, list):
            continue
        keys = [_visual_value(key, 20) for key in bucket[:8]]
        buckets.append(keys)
    if not buckets:
        return None
    active = raw.get("active_index")
    active_index = int(active) if isinstance(active, int) and 0 <= active < len(buckets) else None
    return {
        "kind": "hash",
        "buckets": buckets,
        "active_index": active_index,
        "label": _clean_label(raw.get("label"), 80),
        "caption": _clean_label(raw.get("caption"), 240),
    }


def _project_matrix_visual(raw: dict[str, object]) -> dict[str, object] | None:
    rows = raw.get("row_count")
    cols = raw.get("col_count")
    if not isinstance(rows, int) or not isinstance(cols, int) or not (1 <= rows <= 12) or not (1 <= cols <= 12):
        return None
    cells = []
    seen = set()
    for item in raw.get("cells") if isinstance(raw.get("cells"), list) else []:
        if not isinstance(item, dict):
            continue
        row, col = item.get("row"), item.get("col")
        if not isinstance(row, int) or not isinstance(col, int) or not (0 <= row < rows) or not (0 <= col < cols):
            continue
        if (row, col) in seen:
            continue
        seen.add((row, col))
        cells.append({"row": row, "col": col, "value": _visual_value(item.get("value"), 20)})
        if len(cells) >= 144:
            break
    if not cells:
        return None
    return {
        "kind": "matrix",
        "row_count": rows,
        "col_count": cols,
        "cells": cells,
        "label": _clean_label(raw.get("label"), 80),
        "caption": _clean_label(raw.get("caption"), 240),
    }


def _project_visual(raw: object) -> dict[str, object] | None:
    """只接受图/树/序列/表格/散列/矩阵白名单；不透传任意 visual 载荷。"""
    if not isinstance(raw, dict):
        return None
    kind = str(raw.get("kind") or "")
    if kind == "graph":
        return _project_graph_visual(raw)
    if kind == "tree":
        return _project_tree_visual(raw)
    if kind == "sequence":
        return _project_sequence_visual(raw)
    if kind == "table":
        return _project_table_visual(raw)
    if kind == "hash":
        return _project_hash_visual(raw)
    if kind == "matrix":
        return _project_matrix_visual(raw)
    return None


def _upstream_error(status_code: int) -> HTTPException:
    """把运行时 HTTP 错误映射为页面可读、且不会触发前端登出的错误。"""
    if status_code in (401, 403):
        return HTTPException(
            502,
            "AgentArts 运行时鉴权失败；这是服务端演示配置问题，请联系管理员。",
        )
    if status_code == 404:
        return HTTPException(502, "AgentArts 运行时调用地址不存在；请检查演示配置。")
    if status_code == 429:
        return HTTPException(503, "AgentArts 运行时当前繁忙，请稍后重试。")
    if status_code >= 500:
        return HTTPException(503, "AgentArts 运行时暂不可用（可能正在休眠或启动），请稍后重试。")
    return HTTPException(502, f"AgentArts 运行时返回异常（HTTP {status_code}）。")


async def _invoke_runtime(message: str, upstream_session_id: str) -> dict[str, object]:
    url = settings.AGENTARTS_INVOKE_URL.strip()
    api_key: SecretStr = settings.AGENTARTS_API_KEY
    secret = api_key.get_secret_value().strip()
    if not url or not secret:
        raise HTTPException(503, "AgentArts 演示尚未配置调用地址或 API Key。")

    body = json.dumps({"message": message}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {secret}",
        "X-Hw-Agentarts-Session-Id": upstream_session_id,
        **request_id_headers(),
        **trace_headers(),
    }
    timeout = httpx.Timeout(
        connect=5.0,
        read=settings.AGENTARTS_TIMEOUT_SECONDS,
        write=10.0,
        pool=5.0,
    )
    try:
        async with httpx.AsyncClient(
            trust_env=False,
            follow_redirects=False,
            timeout=timeout,
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        ) as client:
            response = await client.post(url, content=body, headers=headers)
        if response.status_code != 200:
            raise _upstream_error(response.status_code)
        if len(response.content) > _MAX_RESPONSE_BYTES:
            raise HTTPException(502, "AgentArts 运行时返回内容过长，已拒绝。")
        try:
            payload = response.json()
        except (TypeError, ValueError):
            raise HTTPException(502, "AgentArts 运行时返回了无法解析的结果。") from None
    except HTTPException:
        raise
    except httpx.TimeoutException:
        raise HTTPException(504, "AgentArts 运行时响应超时；实例可能正在冷启动，请稍后重试。") from None
    except httpx.HTTPError:
        raise HTTPException(503, "AgentArts 运行时暂不可达；若实例休眠，请稍后重试。") from None

    if not isinstance(payload, dict):
        raise HTTPException(502, "AgentArts 运行时返回了无法识别的结果。")
    text = payload.get("response")
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(502, "AgentArts 运行时没有返回回答。")
    status = str(payload.get("status") or "").strip().lower()
    if status != "success":
        logger.warning("AgentArts 演示运行时返回非成功状态：%s", status or "unknown")
        raise HTTPException(502, "AgentArts 运行时未完成本次回答，请稍后重试。")

    raw_tools = payload.get("tool_calls")
    raw_frames = payload.get("visual_frames")
    frames = [
        frame for frame in (
            _project_visual(item) for item in (raw_frames if isinstance(raw_frames, list) else [])
        ) if frame
    ][:16]
    visual = _project_visual(payload.get("visual")) or (frames[-1] if frames else None)
    return {
        "response": text.strip(),
        "status": "success",
        "tool_calls": _project_tool_calls(raw_tools),
        "sources": _collect_sources(raw_tools),
        "actions": _project_actions(raw_tools),
        "visual": visual,
        "visual_frames": frames or ([visual] if visual else []),
    }


@router.post("/chat", response_model=AgentArtsChatResponse)
async def chat(data: AgentArtsChatRequest, user: dict = Depends(get_current_user)):
    if not settings.AGENTARTS_DEMO_ENABLED:
        raise HTTPException(404, "AgentArts 竞赛演示入口未开启。")

    message = data.message.strip()
    if not message:
        raise HTTPException(422, "问题不能为空。")
    client_session_id = data.session_id or uuid.uuid4().hex
    result = await _invoke_runtime(message, _upstream_session_id(int(user["id"]), client_session_id))
    logger.info(
        "AgentArts 演示调用完成 status=%s tools=%d actions=%d",
        result["status"],
        len(result["tool_calls"]),
        len(result["actions"]),
    )
    return {
        **result,
        "session_id": client_session_id,
        "runtime": {
            "name": settings.AGENTARTS_RUNTIME_NAME.strip() or "yirenyike-highcode",
            "image": settings.AGENTARTS_RUNTIME_IMAGE.strip() or "未配置",
        },
    }
