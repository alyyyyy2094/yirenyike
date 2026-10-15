"""期末急救路由 — 试卷解析任务提交/状态 + 复习建议文案

试卷解析照 kg_build 模式：backend 存文件后转发到这里入队（chuma:tasks），
worker 执行 paper_parse，结果写 exam:result:{task_id}（TTL 24h），
backend 轮询状态并回写 exam_questions。
"""

import asyncio
import json
import logging
import uuid

import redis.asyncio as aioredis
from fastapi import APIRouter, Body, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.account_scope import current_student
from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import remote_profile
from app.kg_pipeline.extraction import _kg_extraction_profile as _kg_profile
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
        "student_id": current_student.get(),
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


# ---------------------------------------------------------------------------
# M3：卷题参考答案生成（入库可练的判分地基）
# ---------------------------------------------------------------------------

class AnswerRequestItem(BaseModel):
    """需要生成参考答案的卷题"""
    no: str  # 卷内题号（响应按键对齐）
    type: str  # 题库题型码：single_choice/multiple_choice/true_false/fill_blank/Q_A
    content: str
    options: list[str] = []


class AnswerRequest(BaseModel):
    items: list[AnswerRequestItem]


class ChunkIngestRequest(BaseModel):
    """试卷切片进检索域（backend confirm 落定后调用，服务间）"""
    kg_graph_id: int
    source: str  # 试卷原始文件名（资料下拉/指定问答的过滤键）
    text: str  # 试卷 markdown 全文
    source_type: str = "exam"  # 来源类型：exam=默认教材检索排除；video_note=与合并笔记同入默认域


async def ingest_text_chunks(kg_graph_id: int, source: str, text: str, source_type: str = "exam") -> dict:
    """文本切片写入 pgvector 的共用实现（试卷 / 视频笔记等"存档不建图"资料）。

    幂等：has_source 同图同来源已有切片时跳过；空文本/空切片返回 reason 明牌。
    """
    import logging

    from app.kg_pipeline.chunking import MarkdownChunker
    from app.engines.rag.ingestion import DocIngestion

    logger = logging.getLogger(__name__)
    text = (text or "").strip()
    if not text:
        return {"chunks_ingested": 0, "reason": "全文为空"}
    if len(text) > 60000:
        text = text[:60000]  # 切片入库的防御性截断（拆题上限 15000 的超集）

    try:
        chunker = MarkdownChunker()
        chunks = chunker.chunk(text)
        if not chunks:
            return {"chunks_ingested": 0, "reason": "切片结果为空"}
        ingestor = DocIngestion()
        # 幂等闸门：同图同来源已有切片直接跳过
        if await ingestor.has_source(kg_graph_id, source):
            return {"chunks_ingested": 0, "reason": "already_ingested"}
        inserted = await ingestor.ingest(
            chunks=chunks,
            entities_per_chunk={},  # 存档不建图，不做实体标注
            kg_graph_id=kg_graph_id,
            course_id=None,
            source=source,
            source_type=source_type,
        )
        logger.info(f"[Chunks] ingested: {inserted} sub-chunks (source={source}, type={source_type})")
        return {"chunks_ingested": inserted}
    except Exception as e:
        logger.error(f"[Chunks] ingestion failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail=f"切片入库失败: {e}")


@router.post("/ingest-chunks")
async def ingest_paper_chunks(req: ChunkIngestRequest):
    """把试卷全文切片写入 pgvector（source_type='exam'）

    与教材/笔记切片同表但带来源类型标记：默认"教材参考"检索排除该类切片，
    仅 deep 指定该卷时检索（_vector_search 的 exclude_exam 通道）。
    """
    return await ingest_text_chunks(req.kg_graph_id, req.source, req.text, req.source_type)


@router.delete("/chunks")
async def delete_paper_chunks(
    kg_graph_id: int = Body(..., embed=True),
    source: str = Body(..., embed=True),
):
    """删除指定来源（试卷）的检索切片——删试卷时的存档/切片清理配套"""
    import asyncpg

    from app.config import get_pgvector_dsn

    dsn = get_pgvector_dsn()
    conn = await asyncpg.connect(dsn)
    try:
        deleted = await conn.fetchval(
            "WITH del AS ("
            "  DELETE FROM document_chunks "
            "  WHERE kg_graph_id = $1 AND metadata->>'source' = $2 "
            "    AND owner_id = $3 AND is_public=false "
            "  RETURNING 1"
            ") SELECT count(*) FROM del",
            kg_graph_id, source, current_student.get(),
        )
        return {"chunks_deleted": int(deleted or 0)}
    finally:
        await conn.close()


_ANSWER_TYPE_HINT = {
    "single_choice": "单项选择题：只输出正确选项的字母（如 B），不要输出选项内容。",
    "multiple_choice": "多项选择题：只输出所有正确选项的字母，用单个空格分隔（如 A C），不要输出选项内容。",
    "true_false": "判断题：只输出小写 true 或 false（正确为 true，错误为 false）。",
    "fill_blank": "填空题：按空给答案，多个空之间用英文逗号分隔（如 \"栈顶,先进后出\"），不要输出题干。",
    "Q_A": "简答/综合题：给出要点式参考答案（150 字以内），供评分对照使用——覆盖题目要求的全部要点，条理清晰。",
}


@router.post("/answers")
async def generate_answers(req: AnswerRequest):
    """批量生成卷题参考答案（每题一次 LLM 调用，并发受限；单题失败该题为 null）

    答案格式对齐题库判分口径：判断题英文 true/false、填空英文逗号分空、
    选择题带选项字母。M3 入库后客观题自动判分、简答复用 qa_score 对照评分。
    """
    if not req.items:
        return {"answers": {}}
    if not settings.KG_MODEL_BASE_URL or not settings.KG_MODEL_API_KEY:
        raise HTTPException(status_code=503, detail="模型未配置，无法生成参考答案")

    profile = _kg_profile()
    client = LLMClient()
    semaphore = asyncio.Semaphore(4)

    async def _one(item: AnswerRequestItem) -> tuple[str, str | None]:
        options_text = "\n".join(item.options) if item.options else "（无选项）"
        messages = [
            {"role": "system", "content": (
                "你是数据结构课程的资深阅卷老师，为试卷题目给出标准答案。"
                "严格按题目要求的输出格式作答，不要解释，不要输出任何多余文字。"
            )},
            {"role": "user", "content": (
                f"题型与格式要求：{_ANSWER_TYPE_HINT.get(item.type, '给出简明参考答案。')}\n\n"
                f"题目（{item.no}）：\n{item.content}\n\n选项：\n{options_text}"
            )},
        ]
        try:
            async with semaphore:
                resp = await client.chat(messages, temperature=0.1, profile=profile)
            text = (resp.content or "").strip()
            return (item.no, text[:500] or None)
        except Exception as e:
            logger.warning(f"[Exam] Answer generation failed for Q{item.no}: {e}")
            return (item.no, None)

    results = await asyncio.gather(*[_one(i) for i in req.items])
    answers = {no: ans for no, ans in results if ans}
    return {"answers": answers}
