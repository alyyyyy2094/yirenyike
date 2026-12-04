"""一人一课 AI Engine"""

import asyncio
import json
import logging
from contextlib import asynccontextmanager

import truststore

# TLS 验证改用系统证书库（Windows 证书库）：本机代理软件开 TLS 解密（MITM）时，
# 其根证书装在系统库里而 Python certifi 不含——LLM 出站会整体 SSL 失败。注入后
# 与浏览器同信任模型（单机自用部署），代理开关/换模式不再打断 LLM 调用。
# 必须在任何 SSL 上下文创建前执行（import 期即全局注入）。
truststore.inject_into_ssl()

import redis.asyncio as aioredis
from fastapi import Depends, FastAPI, HTTPException

from app.api import chat, exam, kg, question_analysis, question_gen, operation_gen, qa_score, stuck_extract, stuck_distill, mistake_insight, study_status, video
from app.agent.router import router as agent_router
from app.config import settings, validate_startup_config

validate_startup_config()

from app.dependencies import verify_service_token
from app.observability import RequestContextMiddleware, configure_access_logging, metrics_endpoint
from app.tasks.scheduler import start_scheduler, stop_scheduler
from app.tasks.worker import start_worker
from app.agent.mcp_client import mcp_client
from app.engines.llm.client import close_shared_http_client, init_shared_http_client
from app.engines.rag.pipeline import close_rag_pool, init_rag_pool
from app.ocr.router import router as ocr_router, set_task_manager
from app.ocr.task_manager import AsyncTaskManager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_access_logging()
    # 清理 Redis 残留缓存（如旧版 KG 构建结果）；挂起中的合并预览（pending_confirm）
    # 保留——用户还没确认，重启就清掉会让前端轮询永远落空（结果键本就 24h 自过期）
    try:
        r = aioredis.from_url(settings.REDIS_URL)
        cursor = 0
        while True:
            cursor, keys = await r.scan(cursor=cursor, match="kg:result:*", count=100)
            deletable = []
            for key in keys:
                raw = await r.get(key)
                try:
                    if json.loads(raw).get("status") == "pending_confirm":
                        continue
                except Exception:
                    pass
                deletable.append(key)
            if deletable:
                await r.delete(*deletable)
            if cursor == 0:
                break
        await r.aclose()
    except Exception:
        logger.warning("Failed to clean Redis cache on startup (non-fatal)")

    start_scheduler()
    await init_shared_http_client()
    await init_rag_pool()

    ocr_manager = AsyncTaskManager()
    await ocr_manager.start()
    set_task_manager(ocr_manager)

    worker_task = asyncio.create_task(start_worker()) if settings.EMBED_WORKER else None

    async with mcp_client:
        yield

    if worker_task is not None:
        worker_task.cancel()
        try:
            await worker_task
        except asyncio.CancelledError:
            pass

    await ocr_manager.shutdown()
    await close_rag_pool()
    await close_shared_http_client()
    stop_scheduler()


app = FastAPI(title="一人一课 AI Engine", version="0.1.0", lifespan=lifespan)
# 纯 ASGI 中间件；不缓冲 SSE/NDJSON 响应体。
app.add_middleware(RequestContextMiddleware)

auth_dep = [Depends(verify_service_token)]

app.include_router(chat.router, prefix="/rag", tags=["AI Chat"], dependencies=auth_dep)
app.include_router(kg.router, prefix="/kg", tags=["Knowledge Graph"], dependencies=auth_dep)

app.include_router(study_status.router, prefix="/analysis", tags=["课程学情解释"], dependencies=auth_dep)

# 学习规划路由（按学科分别制定）

# AI 题目分析与解惑路由（双维度：题目答案深度剖析 + 知识图谱局部网络视角）
app.include_router(question_analysis.router, prefix="/analysis", tags=["AI 题目分析"], dependencies=auth_dep)

# AI 简答题（Q_A）评分路由
app.include_router(qa_score.router, prefix="/analysis", tags=["AI 简答题评分"], dependencies=auth_dep)

# 卡点提炼路由（做题问答会话 → 候选卡点，确认制不落库）
app.include_router(stuck_extract.router, prefix="/analysis", tags=["AI 卡点提炼"], dependencies=auth_dep)

# 错题共性误区归纳路由（当前错题 → 按知识点的误区与补救建议，软证据只管说法）
app.include_router(mistake_insight.router, prefix="/analysis", tags=["AI 错题误区归纳"], dependencies=auth_dep)

# 卡点归并路由（同点多条卡点 → 归并建议，确认制不落库）
app.include_router(stuck_distill.router, prefix="/analysis", tags=["AI 卡点归并"], dependencies=auth_dep)

# OCR与其它内部接口一样必须校验服务令牌，不能绕过业务网关下载结果。
app.include_router(ocr_router, prefix="/ocr", tags=["OCR 文档解析"], dependencies=auth_dep)

# Agent 智能体模式路由
app.include_router(agent_router, prefix="/agent", tags=["Agent"], dependencies=auth_dep)

# 期末急救 — 试卷解析任务提交/状态 + 复习建议
app.include_router(exam.router, prefix="/exam", tags=["期末急救"], dependencies=auth_dep)

# 视频导入 — B 站视频转笔记任务提交/状态
app.include_router(video.router, prefix="/video", tags=["视频导入"], dependencies=auth_dep)

# 共用 AI 出题 — 内容 → 题目草稿（视频笔记出题/覆盖缺口补题共用，确认制在 backend/前端）
app.include_router(question_gen.router, prefix="/questions", tags=["AI 出题"], dependencies=auth_dep)

# 结构操作题 AI 出题 — LLM 草稿（硬校验/确认制落库在 backend 校验器，M2/M3）
app.include_router(operation_gen.router, prefix="/operations", tags=["结构操作出题"], dependencies=auth_dep)


@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.get("/metrics", include_in_schema=False, dependencies=auth_dep)
async def metrics():
    """进程内基础指标；与业务端点共用服务令牌，不暴露给浏览器。"""
    return await metrics_endpoint()


@app.get("/ready", dependencies=auth_dep)
async def readiness_check():
    """服务令牌保护的就绪检查：Redis 可用才算就绪。

    后端 `/ready` 会带 `X-Service-Token` 调用这里，从而发现令牌轮换后
    AI 仍在使用旧令牌的情况；`/health` 保持无认证，只用于进程存活探测。
    """
    client = None
    try:
        client = aioredis.from_url(
            settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=1,
        )
        await client.ping()
    except Exception as exc:
        raise HTTPException(
            503,
            detail={
                "status": "not_ready",
                "redis": "error",
                "message": str(exc)[:240],
            },
        ) from exc
    finally:
        if client is not None:
            try:
                await client.aclose()
            except Exception:
                pass
    return {"status": "ready", "redis": "ok"}
