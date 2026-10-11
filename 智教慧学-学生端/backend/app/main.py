"""智教慧学 — FastAPI 后端应用入口"""

from fastapi import FastAPI
from app.api import mistakes
from app.api import stuck_points
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, knowledge, learning, practice, ai_gateway, ocr_gateway, kg_gateway, kg_migration, materials, exam_gateway, consolidation, plan, daily, insights, video_gateway, operation
from app.core.config import settings

app = FastAPI(title="ChuMa Backend", version="0.1.0")
app.include_router(mistakes.router, prefix="/api/mistakes", tags=["错题统计"])
app.include_router(stuck_points.router, prefix="/api/stuck-points", tags=["卡点记录"])

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/auth", tags=["认证"])
app.include_router(knowledge.router, prefix="/api/knowledge", tags=["知识图谱"])
app.include_router(learning.router, prefix="/api/learning", tags=["学习管理"])
app.include_router(plan.router, prefix="/api/learning", tags=["学习计划"])
app.include_router(practice.router, prefix="/api/practice", tags=["题目练习"])
app.include_router(ai_gateway.router, prefix="/api/ai", tags=["AI 网关"])
app.include_router(ocr_gateway.router, prefix="/api/ocr", tags=["OCR 网关"])
app.include_router(kg_gateway.router, prefix="/api/kg", tags=["知识图谱网关"])
app.include_router(kg_migration.router, prefix="/api/kg", tags=["图谱版本迁移"])
app.include_router(materials.router, prefix="/api/materials", tags=["个人资料"])
app.include_router(exam_gateway.router, prefix="/api/exam", tags=["期末急救"])
app.include_router(video_gateway.router, prefix="/api/video", tags=["视频导入"])
app.include_router(consolidation.router, prefix="/api", tags=["巩固闭环"])
app.include_router(daily.router, prefix="/api", tags=["每日触达"])
app.include_router(insights.router, prefix="/api", tags=["学习洞察"])
app.include_router(operation.router, prefix="/api/operation", tags=["结构操作"])


@app.get("/health")
async def health_check():
    return {"status": "ok"}
