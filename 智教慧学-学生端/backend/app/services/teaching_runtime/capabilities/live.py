"""生产能力路由端口：委托 agents `/route-capability`，不持有模型 Key。"""
from __future__ import annotations

from typing import Any

from app.services.planning_client import PlanningClient


class LiveCapabilityRouter:
    def __init__(self, client: PlanningClient | None = None):
        self.client = client or PlanningClient()

    async def route(self, *, student_id: int, course_id: int, message: str,
                    current: str | None = None, has_task: bool = False,
                    history: list[str] | None = None, current_example: dict | None = None,
                    turn_context: dict | None = None,
                    knowledge_pack: dict | None = None) -> dict[str, Any]:
        return await self.client.route_capability(student_id, {
            "schema_version": "capability-route/1.0.0",
            "course_id": course_id,
            "message": message,
            "current": current,
            "has_task": has_task,
            **({"history": history} if history else {}),
            **({"current_example": current_example} if current_example else {}),
            **({"turn_context": turn_context} if turn_context else {}),
            **({"knowledge_pack": knowledge_pack} if knowledge_pack is not None else {}),
        })
