"""期末急救路由 — 试卷解析任务提交/状态 + 复习建议文案

试卷解析照 kg_build 模式：backend 存文件后转发到这里入队（chuma:tasks），
worker 执行 paper_parse，结果写 exam:result:{task_id}（TTL 24h），
backend 轮询状态并回写 exam_questions。
"""

import json
import logging
import uuid

import redis.asyncio as aioredis
from fastapi import APIRouter, Body, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import remote_profile
from app.ocr.schemas import TaskSubmitResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/parse", response_model=TaskSubmitResponse)
async def start_paper_parse(
    file_path: str = Body(..., embed=True),
    graph_name: str | None = Body(default=None, embed=True),
    kg_graph_id: int | None = Body(default=None, embed=True),
):
    """提交试卷解析任务（异步）：拆题 → 挂接 → 挂起等人工确认"""
    task_id = str(uuid.uuid4())
    r = aioredis.from_url(settings.REDIS_URL)
    await r.lpush("chuma:tasks", json.dumps({
        "type": "paper_parse",
        "task_id": task_id,
        "file_path": file_path,
        "output_key": f"exam:result:{task_id}",
        "graph_name": graph_name,
        "kg_graph_id": kg_graph_id,
    }))
    return TaskSubmitResponse(
        task_id=task_id,
        status="pending",
        status_url=f"/exam/parse/status/{task_id}",
        result_url=f"/exam/parse/status/{task_id}",
    )


@router.get("/parse/status/{task_id}")
async def get_paper_parse_status(task_id: str):
    """查询解析任务状态；完成后返回整卷拆题+挂接结果"""
    r = aioredis.from_url(settings.REDIS_URL)
    result = await r.get(f"exam:result:{task_id}")
    if result is None:
        return {"task_id": task_id, "status": "processing"}
    return json.loads(result)


class AdviceItem(BaseModel):
    """复习建议请求项——聚合接口算出的硬信号，LLM 只负责把说法讲好"""
    node_name: str
    mastery: float = 0.0  # 当前学生掌握度 0~1；无记录按 0
    paper_count: int = 0  # 考过卷数
    question_count: int = 0  # 累计题目数
    total_score: float = 0.0  # 累计分值


class AdviceRequest(BaseModel):
    items: list[AdviceItem]


@router.post("/advice")
async def generate_advice(req: AdviceRequest):
    """批量生成复习建议文案（一次 LLM 调用；失败直接报错由调用方降级）

    规则引擎算优先级（ROI），本端点只产出每个知识点的"怎么补"文案。
    """
    if not req.items:
        return {"advices": {}}
    if not settings.REMOTE_MODEL_BASE_URL or not settings.REMOTE_MODEL_API_KEY:
        raise HTTPException(status_code=503, detail="模型未配置，无法生成复习建议")

    lines = [
        f"- {it.node_name}：考过 {it.paper_count} 份卷 / {it.question_count} 题 / 共 {it.total_score:g} 分，"
        f"当前掌握度 {it.mastery:.2f}"
        for it in req.items
    ]
    messages = [
        {"role": "system", "content": (
            "你是数据结构期末冲刺辅导老师。针对每个考点，结合给出的考频、分值与掌握度，"
            "用不超过 60 字给出一条具体的复习建议（先补什么、怎么练、注意什么坑）。"
            "中文输出，直接可执行，不要客套话。"
        )},
        {"role": "user", "content": "考点清单：\n" + "\n".join(lines)},
    ]
    try:
        resp = await LLMClient().chat(messages, temperature=0.3, profile=remote_profile())
    except Exception as e:
        logger.error(f"[Exam] Advice generation failed: {e}")
        raise HTTPException(status_code=502, detail=f"建议生成失败: {e}")

    raw = resp.content or ""
    # 不强求 JSON：按行解析 "- 考点名：建议" 的容错空间更大
    advices: dict[str, str] = {}
    for line in raw.splitlines():
        line = line.strip().lstrip("-•*0123456789. 、")
        if not line or "：" not in line and ":" not in line:
            continue
        sep = "：" if "：" in line else ":"
        node, _, text = line.partition(sep)
        node = node.strip()
        if node and text.strip():
            advices[node] = text.strip()[:200]
    # 对齐不到的名字丢弃——宁可少一条建议，不张冠李戴
    valid_names = {it.node_name for it in req.items}
    advices = {k: v for k, v in advices.items() if k in valid_names}
    return {"advices": advices}
