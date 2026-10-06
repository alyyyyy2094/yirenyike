"""AI 对话路由 — 快速回答与深度解答"""

import json

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.agent.reader_profile import profile_prompt
from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import deepseek_profile, quick_profile
from app.schemas.chat import DeepChatRequest, QuickChatRequest

router = APIRouter()

QUICK_SYSTEM_PROMPT = "你是智教慧学，一个数据结构学习智能助教，擅长线性表、栈与队列、树、图、查找、排序等数据结构知识。请用简洁准确的中文回答用户的问题。"
DEEP_SYSTEM_PROMPT = "你是智教慧学，一个数据结构学习智能助教，擅长线性表、栈与队列、树、图、查找、排序等数据结构知识。请用深入、详细、结构化的中文回答用户的问题，必要时可以分点说明。"


@router.post("/query/stream")
async def quick_chat_stream(req: QuickChatRequest):
    """快速回答 — 流式输出（纯 LLM，不走 RAG；注入服务端读者画像）"""
    # llm = LLMClient(default_profile=quick_profile())
    llm = LLMClient(default_profile=deepseek_profile())

    # 画像为空时 profile_prompt 返回空串，system prompt 与原行为完全一致（冷启动纪律）
    messages = [
        {"role": "system", "content": QUICK_SYSTEM_PROMPT + profile_prompt(req.reader_profile)},
        *req.history,
        {"role": "user", "content": req.message},
    ]

    async def event_stream():
        async for chunk in llm.stream(messages):
            yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/chat/deep/stream")
async def deep_chat_stream(req: DeepChatRequest):
    """深度解答 — 流式输出（调用 DeepSeek；注入服务端读者画像）"""
    llm = LLMClient(default_profile=deepseek_profile())

    messages = [
        {"role": "system", "content": DEEP_SYSTEM_PROMPT + profile_prompt(req.reader_profile)},
        *req.history,
        {"role": "user", "content": req.question},
    ]

    async def event_stream():
        async for chunk in llm.stream(messages):
            yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
