"""Agent API 路由 — 智能体模式对话 SSE 端点"""
import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from app.account_scope import current_student
from fastapi.responses import StreamingResponse

from app.agent.orchestrator import AgentOrchestrator
from app.agent.schemas import AgentChatRequest
from app.agent.context import current_reader_profile, current_stuck_points, current_preferences, current_mistake_patterns
from app.dependencies import verify_service_token
from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import deepseek_profile

logger = logging.getLogger(__name__)

router = APIRouter()
auth_dep = [Depends(verify_service_token)]


@router.post("/chat/stream")
async def agent_chat_stream(req: AgentChatRequest):
    """智能体模式 Agent 对话（SSE 流式）

    支持多步推理和工具调用。Agent 会在必要时自动查询知识图谱、
    检索文档或联网搜索，然后整合信息给出回答。
    """
    if current_student.get() is not None and current_student.get() != req.user_id:
        raise HTTPException(403, '学生身份与服务上下文不一致')
    llm = LLMClient(default_profile=deepseek_profile())
    agent = AgentOrchestrator(user_id=req.user_id, llm_client=llm)

    async def event_stream():
        student_token = current_student.set(req.user_id)
        profile_token = current_reader_profile.set(req.reader_profile)
        stuck_token = current_stuck_points.set(req.stuck_points)
        mistake_token = current_mistake_patterns.set(req.mistake_patterns)
        preference_token = current_preferences.set(req.preferences)
        try:
            async for event in agent.run(
                req.message,
                req.history,
                req.kg_graph_ids,
                req.graph_names,
                req.message_id,
            ):
                event_id = event.get("event_id", "")
                event_name = event.get("event", "message")
                yield (
                    f"id: {event_id}\n"
                    f"event: {event_name}\n"
                    f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                )
        except Exception as e:
            logger.error(f"Agent stream error: {e}")
            yield f"data: {json.dumps({'type': 'error', 'content': '智能体服务暂时不可用'}, ensure_ascii=False)}\n\n"
        finally:
            current_reader_profile.reset(profile_token)
            current_stuck_points.reset(stuck_token)
            current_mistake_patterns.reset(mistake_token)
            current_preferences.reset(preference_token)
            current_student.reset(student_token)
            yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
