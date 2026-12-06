"""本人 Agent 工具建议与短时 MCP 云委托；不接受客户端身份或观测。"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from jose import JWTError, jwt

from app.core.account_scope import actor_id
from app.core.config import is_strong_secret, settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import Student
from app.schemas.learning_assistant import AskLearningAssistant, AdoptAssistantAction, AnswerAssistantProbe
from app.schemas.learning_gateway_out import DynamicJSON
from app.schemas.learning_run import RunBody
from app.schemas.learning_section import DiagnoseSectionRequest
from app.services.learning_assistant_service import LearningAssistantService, bind_scope
from app.services.learning_tool_registry import REGISTRY

router = APIRouter()
cloud_router = APIRouter()


@router.post("/assistant/turns")
async def ask(data: AskLearningAssistant, user=Depends(get_current_user), db=Depends(get_db)):
    return await LearningAssistantService().ask(db, user["id"], data)


@router.get("/assistant/turns/{request_id}", response_model=DynamicJSON)
async def read(request_id: str, user=Depends(get_current_user), db=Depends(get_db)):
    return await LearningAssistantService().read(db, user["id"], request_id)


@router.post("/assistant/turns/{request_id}/adopt")
async def adopt(request_id: str, data: AdoptAssistantAction, user=Depends(get_current_user), db=Depends(get_db)):
    return await LearningAssistantService().adopt(db, user["id"], request_id, data.action_id)


@router.post("/assistant/turns/{request_id}/probe")
async def probe(request_id: str, data: AnswerAssistantProbe, user=Depends(get_current_user), db=Depends(get_db)):
    return await LearningAssistantService().probe(db, user["id"], request_id, data)


@router.post("/assistant/delegation")
async def delegate(data: DiagnoseSectionRequest, user=Depends(get_current_user), db=Depends(get_db)):
    if not is_strong_secret(settings.JWT_SECRET_KEY):
        raise HTTPException(503, "云委托需要配置至少 32 位的非公开 JWT_SECRET_KEY")
    binding = await bind_scope(db, user["id"], data.course_id, data.section_uid)
    payload = dict(sub=str(user["id"]), aud="learning-mcp", purpose="read_learning_tools", binding=binding,
                   tools=list(REGISTRY), exp=datetime.now(timezone.utc) + timedelta(minutes=5))
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return dict(token=token, token_type="Bearer", expires_in=300, mcp_path="/api/learning/assistant/mcp")


async def delegated_scope(request: Request, db=Depends(get_db)):
    if not is_strong_secret(settings.JWT_SECRET_KEY):
        raise HTTPException(503, "云委托需要配置至少 32 位的非公开 JWT_SECRET_KEY")
    header = request.headers.get("authorization", "")
    try:
        if not header.startswith("Bearer "):
            raise ValueError()
        payload = jwt.decode(header[7:], settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM], audience="learning-mcp")
        student = int(payload["sub"])
        binding = payload["binding"]
        if payload.get("purpose") != "read_learning_tools" or payload.get("tools") != list(REGISTRY):
            raise ValueError()
        if await db.get(Student, student) is None:
            raise ValueError()
    except (JWTError, KeyError, ValueError, TypeError):
        raise HTTPException(401, "委托无效或已过期，请通过本人登录会话重新获取") from None
    token = actor_id.set(student)
    try:
        if binding != await bind_scope(db, student, binding["course_id"], binding["section_uid"]):
            raise HTTPException(409, "委托对应的课程图谱已变化")
        yield dict(student=student, binding=binding)
    finally:
        actor_id.reset(token)


@cloud_router.post("/assistant/mcp")
async def cloud_mcp(request: Request, scope=Depends(delegated_scope), db=Depends(get_db)):
    from app.api.learning_mcp import serve_mcp
    return await serve_mcp(request, db, scope["student"], scope["binding"])


@cloud_router.get("/assistant/mcp")
async def no_cloud_stream(_scope=Depends(delegated_scope)):
    from fastapi import Response
    return Response(status_code=405, headers={"Allow": "POST"})
