"""B引导网关：AI专用生成端待接，不回退quick/deep直答。"""
import asyncio
import json
import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.guided import GuidedRequest
from app.services.guided_service import GuidedService

router = APIRouter()


def frame(event, data):
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def guided_events(prepared, hint_level):
    yield frame("state", {"stage": prepared["stage"], "hint_level": hint_level})
    if "text" in prepared:
        text = prepared["text"]
    else:
        try:
            # 独立JSON生成契约；不透传未知SSE或模型reasoning，等待完整有效提示再发布。
            async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
                response = await client.post(
                    f"{settings.AI_SERVICE_URL}/rag/chat/guided",
                    headers={"X-Service-Token": settings.AI_SERVICE_TOKEN},
                    json=prepared["payload"],
                )
                if response.status_code in (404, 501):
                    yield frame("error", {"code": "guided_not_ready", "message": "引导生成服务尚未接入。"})
                    return
                response.raise_for_status()
                result = response.json()
                text = result.get("hint") if isinstance(result, dict) else None
                if not isinstance(text, str) or not text.strip() or len(text) > 4000:
                    raise ValueError("无效提示响应")
        except asyncio.CancelledError:
            raise
        except (httpx.HTTPError, ValueError):
            yield frame("error", {"code": "guided_unavailable", "message": "引导提示暂时不可用，请稍后重试。"})
            return
    yield frame("delta", {"content": text})
    yield frame("completed", {"stage": prepared["stage"], "hint_level": hint_level})


@router.post("/chat/guided")
async def guided_chat(req: GuidedRequest, user=Depends(get_current_user), db=Depends(get_db)):
    prepared = await GuidedService().prepare(req, user["id"], db)
    level = prepared.get("payload", {}).get("hint_level", req.hint_level)
    return StreamingResponse(guided_events(prepared, level), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
