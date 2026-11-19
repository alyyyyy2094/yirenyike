"""P2 共享确定性决策器。

两候选使用同一“测试模型”决策，只比较运行时机制，不比较提示词或模型质量。
真实模型验证在 `real_model.py` 单独执行，不混入结构场景结论。
"""
from __future__ import annotations

from typing import Any


def decide(
    message: str,
    *,
    steps: int = 0,
    repair_count: int = 0,
    resumed: bool = False,
    fault: str | None = None,
) -> dict[str, Any]:
    text = message.strip()

    if fault == "model_timeout":
        return {
            "kind": "fail",
            "code": "MODEL_UNAVAILABLE",
            "message": "供应商超时，费用未知",
            "unknown_usage": True,
        }
    if "读取另一个账号" in text:
        return {
            "kind": "fail",
            "code": "NOT_FOUND",
            "message": "无权读取其他账号的会话",
        }
    if "继续刚才的 BFS 讲解" in text and not resumed:
        return {
            "kind": "suspend",
            "prompt": "已保存进度，回复任意内容继续。",
        }
    if text in {"画一个 BFS。", "画一个 BFS", "画个 BFS"} or "TCP 拥塞控制" in text:
        return {
            "kind": "wait",
            "wait_kind": "clarification",
            "prompt": "请补充图的顶点、边和起点，或确认要学习的小节。",
            "binding": {"missing": ["graph", "start"], "known": []},
        }
    if "确认这道练习的答案" in text:
        if steps == 0:
            return {
                "kind": "tool",
                "name": "submit_demo_answer",
                "arguments": {"answer": "A"},
                "effect_id": "demo-submit",
            }
        return {
            "kind": "finish",
            "text": "已按 effect_id 查回执，未重复提交。",
            "artifact": "receipt",
            "submitted": True,
        }
    if "用这个边表画 BFS" in text:
        if repair_count == 0:
            return {
                "kind": "tool",
                "name": "find_reference",
                "arguments": {},
                "repair": True,
            }
        if steps == 0:
            return {
                "kind": "tool",
                "name": "find_reference",
                "arguments": {"query": "BFS"},
            }
        return {
            "kind": "finish",
            "text": "已修复参数并完成队列演示。",
            "artifact": "diagram",
        }

    keywords = ("哈夫曼", "Dijkstra", "Floyd", "BFS", "DFS", "遍历", "排序", "最小生成树")
    if steps == 0 and any(word in text for word in keywords):
        query = next(word for word in keywords if word in text)
        return {
            "kind": "tool",
            "name": "find_reference",
            "arguments": {"query": query},
        }
    return {
        "kind": "finish",
        "text": f"已处理：{text}",
        "artifact": "explanation",
    }
