# -*- coding: utf-8 -*-
"""AgentArts MCP 连通性网关（合成数据，不连接业务库）。

用途：在真实后端尚未公网部署前，先验证 AgentArts 自定义 MCP 的
initialize / tools/list / tools/call 全链路。所有数据均为合成演示数据，
不能用于正式学习结论。

运行：
    set MCP_DEMO_TOKEN=...   # 或 --token-file
    python tools/agentarts/mcp_demo_gateway.py --port 8090

AgentArts 配置：
    URL: https://<tunnel-host>/mcp
    Auth: API Key / Header Authorization = Bearer <MCP_DEMO_TOKEN>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response

app = FastAPI(title="AgentArts MCP Demo Gateway")
TOKEN = ""


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "name": name,
        "description": description,
        "inputSchema": {"type": "object", "properties": properties, "required": required},
    }


TOOLS = [
    _tool(
        "read_learning_evidence",
        "读取当前学生在指定课程小节的已提交作答证据、错答、卡点和核验进度。只读。",
        {"course_id": {"type": "integer"}, "section_uid": {"type": "string"}, "limit": {"type": "integer"}},
        ["course_id", "section_uid"],
    ),
    _tool(
        "read_learning_memory",
        "读取当前学生在指定课程的学习记忆摘要（已验证/待验证/策略尝试）。只读。",
        {"course_id": {"type": "integer"}, "limit": {"type": "integer"}},
        ["course_id"],
    ),
    _tool(
        "list_resumable_runs",
        "列出当前学生可继续或待确认的正式学习任务。只读。",
        {"course_id": {"type": "integer"}, "node_uid": {"type": "string"}, "limit": {"type": "integer"}},
        ["course_id"],
    ),
    _tool(
        "find_reference",
        "检索课程教材/公开导读，返回可引用的章节来源。只读。",
        {"query": {"type": "string"}},
        ["query"],
    ),
    _tool(
        "find_exercise",
        "按小节和方法查找可用练习或外部题源。只读。",
        {"section_code": {"type": "string"}, "method": {"type": "string"}},
        ["section_code"],
    ),
    _tool(
        "simulate_example",
        "对 BFS、二叉树遍历、最短路径、选择排序等做确定性分步演示。只读，不计分。",
        {
            "algorithm": {"type": "string"},
            "mode": {"type": "string"},
            "edges": {"type": "array"},
            "start": {"type": "string"},
            "values": {"type": "array"},
            "root": {"type": "string"},
            "children": {"type": "object"},
            "path_method": {"type": "string"},
        },
        ["algorithm"],
    ),
]


def _evidence() -> dict:
    return {
        "course_id": 1,
        "section_uid": "6.3",
        "section_name": "图的遍历",
        "status": "ok",
        "source": "合成演示数据，不是真实学生学习结论",
        "learner_evidence": {
            "evidence_count": 8,
            "verified": False,
            "attempts": 3,
            "recent_errors": [
                {
                    "attempt_id": "demo-bfs-1",
                    "question": "BFS 中顶点应在何时标记为已访问？",
                    "student_answer": "出队时标记",
                    "correct": False,
                    "focus": "入队标记时机",
                }
            ],
            "stuck_points": ["入队时标记 vs 出队时标记"],
            "progress": {"reading_done": True, "practice_done": True, "independent_passed": 0},
        },
        "recent_errors": [
            {
                "attempt_id": "demo-bfs-1",
                "question": "BFS 中顶点应在何时标记为已访问？",
                "student_answer": "出队时标记",
                "correct": False,
                "focus": "入队标记时机",
            }
        ],
        "stuck_points": ["入队时标记 vs 出队时标记"],
    }


def _memory() -> dict:
    return {
        "course_id": 1,
        "found": True,
        "summary": "学生在 BFS 6.3 已阅读并完成一次带练；最近一次错答集中在‘入队标记’。",
        "verified": ["BFS 使用队列", "BFS 按层扩展"],
        "pending": ["入队时标记", "无权图首次到达即最短路径"],
        "source": "合成演示数据",
    }


def _runs() -> dict:
    return {
        "course_id": 1,
        "runs": [
            {
                "id": "demo-run-bfs",
                "goal": "独立完成 BFS 手推并解释入队标记",
                "status": "active",
                "next_activity_mode": "practice",
                "section_uid": "6.3",
                "section_name": "图的遍历",
            }
        ],
    }


def _reference(query: str) -> dict:
    return {
        "sources": [
            {
                "title": "6.3 图的遍历",
                "section_code": "6.3",
                "excerpt": "BFS 访问起点后依次访问其全部未访问邻接点并将它们入队，再按入队次序扩展；实现依赖队列。",
                "url": "https://opendsa.cs.vt.edu/OpenDSA/Books/Catalog/html/",
                "query": query,
            }
        ]
    }


def _exercise(section_code: str, method: str = "") -> dict:
    return {
        "exercises": [
            {
                "id": "demo-bfs-exercise",
                "title": "BFS 队列与入队标记",
                "section_code": section_code or "6.3",
                "method": method or "bfs",
                "question": "对图 1—2、1—3、2—4、3—4，从 1 出发做 BFS。处理完 2 后，队列是什么？4 会在何时被标记？",
                "source": "合成演示题，不是正式题库",
            }
        ]
    }


def _simulate(arguments: dict) -> dict:
    algorithm = str(arguments.get("algorithm", "bfs"))
    if algorithm == "bfs":
        return {
            "algorithm": "bfs",
            "description": "对 1—2、1—3、2—4、3—4 从 1 出发做 BFS；入队即标记。",
            "steps": [
                {"step": 1, "action": "标记 1 并入队", "queue": ["1"], "visited": ["1"]},
                {"step": 2, "action": "出队 1，2、3 未访问：标记并入队", "queue": ["2", "3"], "visited": ["1", "2", "3"]},
                {"step": 3, "action": "出队 2，4 未访问：标记并入队", "queue": ["3", "4"], "visited": ["1", "2", "3", "4"]},
                {"step": 4, "action": "出队 3，4 已访问，跳过", "queue": ["4"], "visited": ["1", "2", "3", "4"]},
                {"step": 5, "action": "出队 4，队列空", "queue": [], "visited": ["1", "2", "3", "4"]},
            ],
            "visited": ["1", "2", "3", "4"],
            "note": "4 只在第 3 步入队一次；若出队才标记，4 会被 2 和 3 重复入队。",
        }
    if algorithm == "tree_inorder":
        return {
            "algorithm": "tree_inorder",
            "description": "示例二叉树：根 A，左 B，右 C；B 的左 D、右 E。",
            "visited": ["D", "B", "E", "A", "C"],
            "steps": ["进入 A", "进入 B", "进入 D", "访问 D", "返回 B", "访问 B", "进入 E", "访问 E", "返回 A", "访问 A", "进入 C", "访问 C"],
        }
    if algorithm == "shortest_path":
        return {
            "algorithm": "shortest_path",
            "path_method": arguments.get("path_method", "dijkstra"),
            "description": "示例图：A→B 2，A→C 5，B→C 1，B→D 4，C→D 1。",
            "distances": {"A": 0, "B": 2, "C": 3, "D": 4},
            "steps": ["确定 A=0", "松弛 B=2、C=5", "确定 B=2", "松弛 C=3、D=6", "确定 C=3", "松弛 D=4", "确定 D=4"],
        }
    if algorithm == "selection_sort":
        return {
            "algorithm": "selection_sort",
            "values": [5, 2, 4, 1, 3],
            "steps": ["第1趟：选 1，交换 5/1 → [1,2,4,5,3]", "第2趟：选 2，位置不变 → [1,2,4,5,3]", "第3趟：选 3，交换 4/3 → [1,2,3,5,4]", "第4趟：选 4，交换 5/4 → [1,2,3,4,5]"],
        }
    return {"algorithm": algorithm, "description": "演示网关暂未实现该算法；请使用 bfs / tree_inorder / shortest_path / selection_sort。"}


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "tools": len(TOOLS), "mode": "synthetic-demo"}


@app.get("/mcp")
async def no_stream() -> Response:
    return Response(status_code=405, headers={"Allow": "POST"})


@app.post("/mcp")
async def mcp(request: Request):
    if not TOKEN:
        raise HTTPException(503, "MCP_DEMO_TOKEN 未配置")
    if request.headers.get("authorization", "") != f"Bearer {TOKEN}":
        raise HTTPException(401, "无效的 MCP 演示令牌")
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(400, "无效 JSON") from None
    if not isinstance(data, dict) or data.get("jsonrpc") != "2.0":
        raise HTTPException(400, "无效 JSON-RPC")
    request_id = data.get("id")
    method = data.get("method")
    params = data.get("params") or {}

    if method == "initialize":
        result = {
            "protocolVersion": params.get("protocolVersion", "2025-11-25"),
            "serverInfo": {"name": "yirenyike-mcp-demo", "version": "0.1.0"},
            "capabilities": {"tools": {}},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name == "read_learning_evidence":
            value = _evidence()
        elif name == "read_learning_memory":
            value = _memory()
        elif name == "list_resumable_runs":
            value = _runs()
        elif name == "find_reference":
            value = _reference(str(arguments.get("query", "")))
        elif name == "find_exercise":
            value = _exercise(str(arguments.get("section_code", "")), str(arguments.get("method", "")))
        elif name == "simulate_example":
            value = _simulate(arguments)
        else:
            return {"jsonrpc": "2.0", "id": request_id,
                    "error": {"code": -32602, "message": "找不到此演示工具"}}
        result = {
            "structuredContent": value,
            "content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}],
        }
    else:
        return {"jsonrpc": "2.0", "id": request_id,
                "error": {"code": -32601, "message": "不支持此方法"}}

    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def main() -> int:
    global TOKEN
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--token-file", type=Path, default=None)
    args = parser.parse_args()
    if args.token_file:
        TOKEN = args.token_file.read_text(encoding="utf-8").strip()
    elif Path("mcp_demo_token.txt").exists():
        TOKEN = Path("mcp_demo_token.txt").read_text(encoding="utf-8").strip()
    if not TOKEN:
        print("缺少 MCP_DEMO_TOKEN 或 --token-file")
        return 2
    import uvicorn
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
