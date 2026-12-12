"""一人一课 — FastAPI 后端应用入口"""

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.account_scope import account_scope, install_account_filters
from app.core.database import get_db
from app.core.deps import verify_service_token
from app.core.observability import (
    RequestContextMiddleware, configure_access_logging, metrics_endpoint, request_id_headers,
)
from app.api import mistakes
from app.api import learning_runs
from app.api import learning_mcp, learning_assistant
from app.api import agentarts_chat, agentarts_sessions, agentarts_workbench, agentarts_workspace
from app.api import learning_methods
from app.api import learning_evidence
from app.api import learning_memory_maintenance
from app.api import learning_personalization
from app.api import learning_examples
from app.api import study_plan
from app.api import mistake_patterns
from app.api import stuck_points
from app.api import teaching_runtime
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, knowledge, learning, practice, ai_gateway, ocr_gateway, kg_gateway, kg_migration, materials, exam_gateway, consolidation, daily, insights, video_gateway, operation
from app.core.config import settings

from contextlib import asynccontextmanager, suppress
import asyncio
import logging

import httpx

from app.services.planning_client import close_shared_http_client, set_shared_http_client
from app.services.agentarts_session_store import close_store as close_agentarts_session_store

logger = logging.getLogger(__name__)


def _startup_security_self_check() -> None:
    """配置已在 Settings 校验；这里对开发占位和两侧令牌一致性再提示一次。"""
    weak = settings.weak_secret_fields()
    if weak:
        logger.warning(
            "开发模式使用占位/短密钥：%s；生产环境会拒绝启动",
            ", ".join(weak),
        )
    if settings.AI_SERVICE_TOKEN != settings.SERVICE_TOKEN:
        logger.warning(
            "AI_SERVICE_TOKEN 与 SERVICE_TOKEN 不一致；"
            "前者用于 backend→ai，后者用于 ai→backend，两者都应与 AI 服务令牌一致"
        )
    if settings.AGENTARTS_DEMO_ENABLED and (
        not settings.AGENTARTS_INVOKE_URL.strip()
        or not settings.AGENTARTS_API_KEY.get_secret_value().strip()
    ):
        logger.warning("AgentArts 竞赛演示已开启，但调用地址或 API Key 未配置；请求会返回 503")
    if settings.AGENTARTS_DEMO_ENABLED and (
        not settings.AGENTARTS_WORKSPACE_INVOKE_URL.strip()
        or not settings.AGENTARTS_WORKSPACE_API_KEY.get_secret_value().strip()
    ):
        logger.warning("AgentArts 工作台入口已开启，但新运行时地址或 API Key 未配置；回合请求会返回 503")
    if settings.AGENTARTS_WORKBENCH_ENABLED and settings.AGENTARTS_DEMO_STUDENT_ID <= 0:
        logger.warning("AgentArts 正式任务桥已开启，但 AGENTARTS_DEMO_STUDENT_ID 未配置；桥会返回 503")


@asynccontextmanager
async def lifespan(app):
    configure_access_logging()
    _startup_security_self_check()
    from app.services.learning_agent_worker import consume_forever
    from app.services.teaching_runtime.p3.worker import start_recovery_task, stop_recovery_task
    # Agent 委托共用连接池，避免每个请求重新建连；测试不启动 lifespan 时退回单次连接。
    set_shared_http_client(httpx.AsyncClient(
        trust_env=False, follow_redirects=False,
        limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
    ))
    # AgentArts 以会话隔离沙箱运行，持久待办仍由常驻业务后端消费。
    task = None
    runtime_task = None
    if not settings.AGENTARTS_WORKSPACE_RUNTIME:
        task = asyncio.create_task(consume_forever())
        runtime_task = await start_recovery_task()
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        await stop_recovery_task(runtime_task)
        await close_shared_http_client()
        await close_agentarts_session_store()


app = FastAPI(
    lifespan=lifespan,
    title="一人一课 Backend",
    version="0.1.0",
    # AM-10：应用级默认账号范围；公开路径在 account_scope 内显式登记。
    dependencies=[Depends(account_scope)],
)


@app.middleware('http')
async def private_response_cache(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'private, no-store'
        response.headers['Vary'] = ', '.join(filter(None, [response.headers.get('Vary'), 'Authorization']))
    return response


protected = [Depends(account_scope)]
install_account_filters()
app.include_router(mistakes.router, prefix="/api/mistakes", tags=["错题统计"], dependencies=protected)
app.include_router(mistake_patterns.router, prefix="/api/mistake-patterns", tags=["错题共性"], dependencies=protected)
app.include_router(stuck_points.router, prefix="/api/stuck-points", tags=["卡点记录"], dependencies=protected)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# 最后注册，位于用户中间件最外层：预检和业务请求都能拿到请求号与耗时统计。
app.add_middleware(RequestContextMiddleware)

app.include_router(auth.router, prefix="/api/auth", tags=["认证"])
app.include_router(knowledge.router, prefix="/api/knowledge", tags=["知识图谱"], dependencies=protected)
app.include_router(learning.router, prefix="/api/learning", tags=["学习管理"], dependencies=protected)
app.include_router(learning_runs.router, prefix="/api/learning", tags=["持续学习任务"], dependencies=protected)
app.include_router(teaching_runtime.router, prefix="/api/learning", tags=["教学运行时 P3"], dependencies=protected)
app.include_router(study_plan.router, prefix="/api/learning", tags=["课程学情与学习路线"], dependencies=protected)
app.include_router(learning_assistant.router, prefix="/api/learning", tags=["学习工具助手"], dependencies=protected)
app.include_router(learning_assistant.cloud_router, prefix="/api/learning", tags=["限时工具委托"])
app.include_router(agentarts_sessions.router, prefix="/api/agentarts", tags=["AgentArts 会话"])
app.include_router(agentarts_chat.router, prefix="/api/agentarts", tags=["AgentArts 竞赛演示"])
app.include_router(agentarts_workspace.router, prefix="/api/agentarts", tags=["AgentArts 工作台"])
app.include_router(agentarts_workbench.router, prefix="/api/internal/agentarts/workbench", tags=["AgentArts 正式任务桥"])
# 复用现有 Caddy /session-<随机> 能力路径，避免为演示新增一条公网入口；
# 路径为 /session-<随机>/workbench/runs，仍由 verify_service_token 保护。
app.include_router(agentarts_workbench.router, prefix="/api/agentarts/sessions/workbench", tags=["AgentArts 正式任务桥"])
app.include_router(learning_mcp.router, prefix="/api/learning", tags=["学习工具"])
app.include_router(learning_methods.router, prefix="/api", tags=["方法演示"])
app.include_router(learning_evidence.router, prefix="/api", tags=["学情证据 P7"])
app.include_router(learning_memory_maintenance.router, prefix="/api", tags=["学习记忆维护"])
app.include_router(learning_personalization.router, prefix="/api", tags=["个性化学习"])
app.include_router(learning_examples.router, prefix="/api", tags=["随机示例与可视化输入"])
app.include_router(practice.router, prefix="/api/practice", tags=["题目练习"], dependencies=protected)
app.include_router(ai_gateway.router, prefix="/api/ai", tags=["AI 网关"], dependencies=protected)
app.include_router(ocr_gateway.router, prefix="/api/ocr", tags=["OCR 网关"], dependencies=protected)
app.include_router(kg_gateway.router, prefix="/api/kg", tags=["知识图谱网关"], dependencies=protected)
app.include_router(kg_migration.router, prefix="/api/kg", tags=["图谱版本迁移"], dependencies=protected)
app.include_router(materials.router, prefix="/api/materials", tags=["个人资料"], dependencies=protected)
app.include_router(exam_gateway.router, prefix="/api/exam", tags=["期末急救"], dependencies=protected)
app.include_router(video_gateway.router, prefix="/api/video", tags=["视频导入"], dependencies=protected)
app.include_router(consolidation.router, prefix="/api", tags=["巩固闭环"], dependencies=protected)
app.include_router(daily.router, prefix="/api", tags=["每日触达"], dependencies=protected)
app.include_router(insights.router, prefix="/api", tags=["学习洞察"], dependencies=protected)
app.include_router(operation.router, prefix="/api/operation", tags=["结构操作"], dependencies=protected)


@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.get("/metrics", include_in_schema=False, dependencies=[Depends(verify_service_token)])
async def metrics():
    """进程内基础指标；只允许持有服务令牌的抓取端读取。"""
    return await metrics_endpoint()


async def probe_ai_ready() -> dict:
    """用后端持有的服务令牌探测 AI `/ready`，用于发现令牌轮换不同步。

    `AI_SERVICE_TOKEN` 必须与 AI 的 `SERVICE_TOKEN` 一致；`SERVICE_TOKEN`
    是 AI 回调后端时校验的令牌。两者在本项目中由同一份 `.env` 维护。
    这里除了比对本地配置，还实际请求 AI 的受保护就绪端点，避免后端环境已
    更新、AI 仍是旧令牌时被误判为就绪。
    """
    if settings.AI_SERVICE_TOKEN != settings.SERVICE_TOKEN:
        return {
            "status": "token_mismatch",
            "message": "AI_SERVICE_TOKEN 与 SERVICE_TOKEN 不一致；轮换后需同步 backend 与 ai",
        }
    url = settings.AI_SERVICE_URL.rstrip("/") + "/ready"
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=2.0) as client:
            response = await client.get(
                url,
                headers={"X-Service-Token": settings.AI_SERVICE_TOKEN, **request_id_headers()},
            )
    except httpx.HTTPError as exc:
        return {"status": "unavailable", "message": f"AI /ready 不可达：{str(exc)[:160]}"}
    if response.status_code in (401, 403):
        return {
            "status": "token_rejected",
            "message": f"AI 服务拒绝当前服务令牌（HTTP {response.status_code}）",
        }
    if response.status_code != 200:
        return {
            "status": "unavailable",
            "message": f"AI /ready 返回 HTTP {response.status_code}",
        }
    return {"status": "ok"}


@app.get("/ready")
async def readiness_check(
    db: AsyncSession = Depends(get_db),
    ai_ready: dict = Depends(probe_ai_ready),
):
    """目标环境/负载均衡就绪检查：服务令牌、数据库、迁移版本与教学运行时表。

    `/health` 只证明进程能响应；`/ready` 失败时，负载均衡不应把新流量转入
    当前实例。只读检查，不写业务账本，不触发模型。AI 必须使用同一服务令牌
    就绪；令牌轮换不同步时这里返回 503，而不是等业务请求才发现。
    """
    if ai_ready.get("status") != "ok":
        raise HTTPException(
            503,
            detail={
                "status": "not_ready",
                "database": "not_checked",
                "ai": ai_ready.get("status", "unknown"),
                "message": ai_ready.get("message", "AI 服务未就绪"),
            },
        )
    try:
        # raw-sql: allowed readiness probe; only alembic/runtime metadata, no student rows.
        await db.execute(text("SELECT 1"))
        version = await db.scalar(text("SELECT version_num FROM alembic_version LIMIT 1"))
        if not version:
            raise RuntimeError("alembic_version 为空")
        # raw-sql: allowed readiness probe; table names are fixed literals, no student rows.
        for table in ("learning_turns", "learning_turn_effects", "learning_preview_exposures"):
            await db.execute(text(f"SELECT 1 FROM {table} LIMIT 1"))
    except Exception as exc:
        raise HTTPException(
            503,
            detail={
                "status": "not_ready",
                "database": "error",
                "ai": "ok",
                "message": str(exc)[:240],
            },
        ) from exc
    return {
        "status": "ready",
        "database": "ok",
        "ai": "ok",
        "alembic_version": version,
        "runtime_tables": "ok",
        "teaching_runtime_worker": bool(settings.TEACHING_RUNTIME_WORKER_ENABLED),
        "drain_enabled": bool(settings.TEACHING_RUNTIME_DRAIN_ENABLED),
    }
