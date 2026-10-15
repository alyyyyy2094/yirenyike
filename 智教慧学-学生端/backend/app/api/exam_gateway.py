"""期末急救网关 — 试卷上传/状态回写/确认流 + 复习路径

照 kg_gateway 的上传-轮询-回写骨架，全部接口严格学生认证（get_current_user，
不重蹈"可选认证回退 uid=1"技术债）。流程：
  1. POST /papers            — mkstemp 存文件 → 建 exam_papers(pending) → 转发 ai 入队
  2. GET  /papers/status     — 代理轮询；terminal 时把拆题+挂接结果幂等回写 exam_questions
  3. PUT  /questions/{id}    — 低置信度题目人工改挂（manual 满置信）
  4. POST /papers/{id}/confirm — 确认落定（completed + 统计回写）
  5. GET  /overview          — 多卷聚合 + ROI 复习路径（纯规则，见 exam_service）
  6. POST /advice            — 转发 ai 复习建议（LLM 文案，调用方可降级）
"""

from app.core.account_scope import service_headers

import logging
import os
import tempfile
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import httpx
import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import async_session, get_db
from app.core.deps import get_current_user
from app.models.source_document import SourceDocument
from app.schemas.exam import (
    AnswerPreviewItem,
    AnswerPreviewResponse,
    PaperDetail,
    PaperListItem,
    PaperSubmitResponse,
    QuestionAnswerRequest,
    QuestionRelinkRequest,
    QuestionSourceReviewRequest,
    RescueOverviewResponse,
    VerifyIssueOut,
)
from app.services.answer_verify import verify_question
from app.services.exam_service import ExamService
from app.services.kg_graph_service import KgGraphService
from app.services.question_lint import lint_question
from app.services.exam_source_review import question_requires_review, source_fingerprint, source_reviewed

logger = logging.getLogger(__name__)

router = APIRouter()

# 答案校验闸题型码对齐（exam 拆题码 → answer_verify 判分白名单口径）
_VERIFY_TYPE = {"fill_blank": "Fill_blanks", "unknown": "Q_A"}


@router.put('/questions/{question_id}/source-review')
async def review_question_source(
    question_id: int,
    data: QuestionSourceReviewRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """人工校对原卷；已入库卷拒绝改题，避免与已有练习记录分叉。"""
    service = ExamService()
    question = await service.get_question(question_id, db)
    if question is None:
        raise HTTPException(404, detail='题目不存在')
    paper = await service.get_paper(question.paper_id, db, lock=True)
    if paper is None:
        raise HTTPException(404, detail='试卷不存在')
    if paper.status not in ('pending_confirm', 'completed'):
        raise HTTPException(409, detail='试卷尚未解析完成')
    question = await service.get_question(question_id, db, lock=True)
    if question is None:
        raise HTTPException(404, detail='题目不存在')
    if await service.count_ingested(paper.id, db):
        raise HTTPException(409, detail='该卷已有题目入库，请重新上传后校对，避免影响已有练习记录')
    if source_fingerprint(question) != data.expected_fingerprint:
        raise HTTPException(409, detail='题面已更新，请刷新后重新核对')
    if not data.content.strip() or any(not item.strip() for item in data.options):
        raise HTTPException(422, detail='题干和选项不能留空')
    if data.question_type in ('single_choice', 'multiple_choice') and len(data.options) < 2:
        raise HTTPException(422, detail='选择题至少需要两个完整选项')
    if data.reviewed:
        await get_paper_source(paper.id, current_user, db)
        import re
        if re.search(r'待核对|需原图核验|自动图关系未确认', data.content + '\n' + '\n'.join(data.options)):
            raise HTTPException(422, detail='请先补齐或纠正待核验内容并移除占位说明；图题需写清全部解题条件')
    options = json.dumps(data.options, ensure_ascii=False) if data.options else None
    changed = (question.content, question.options, question.question_type) != (data.content, options, data.question_type)
    question.content, question.options, question.question_type = data.content, options, data.question_type
    if changed:
        # 旧答案与挂接可能基于错误条件，由既有改挂及答案校验流程重建。
        question.answer = None
        question.kg_node_name = question.kg_node_uid = question.match_type = question.confidence = None
        question.confirmed = False
    question.source_review_hash = source_fingerprint(question) if data.reviewed else ''
    question.source_reviewed_by = current_user['id'] if data.reviewed else None
    question.source_reviewed_at = datetime.now(timezone.utc).replace(tzinfo=None) if data.reviewed else None
    await db.commit()
    return {'id': question.id, 'source_reviewed': source_reviewed(question), 'changed': changed}


def _decode_paper_text(raw: bytes | str) -> str:
    """Redis正文按UTF-8解码；无效字节显式失败，不保存字节repr或替换字符。"""
    return raw.decode("utf-8") if isinstance(raw, bytes) else raw

EXAM_UPLOAD_DIR = settings.EXAM_UPLOAD_DIR or os.path.join(tempfile.gettempdir(), "exam_uploads")
# 临时目录可能被系统清理，使用前确保存在
os.makedirs(EXAM_UPLOAD_DIR, exist_ok=True)

# 试卷输入类型：PDF（走 OCR）与文字卷直读（与 ai exam_pipeline 白名单一致）
EXAM_UPLOAD_ALLOWED_SUFFIXES = {".pdf", ".md", ".txt"}


def _ai_headers() -> dict[str, str]:
    return service_headers()


async def _ai_post(path: str, payload: dict) -> dict:
    async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
        response = await client.post(
            f"{settings.AI_SERVICE_URL}{path}", headers=_ai_headers(), json=payload
        )
        if response.status_code >= 400:
            detail = response.text
            try:
                detail = response.json().get("detail", detail)
            except Exception:
                pass
            raise HTTPException(status_code=response.status_code, detail=detail)
        return response.json()


async def _ai_get(path: str) -> dict:
    async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
        response = await client.get(f"{settings.AI_SERVICE_URL}{path}", headers=_ai_headers())
        if response.status_code >= 400:
            detail = response.text
            try:
                detail = response.json().get("detail", detail)
            except Exception:
                pass
            raise HTTPException(status_code=response.status_code, detail=detail)
        return response.json()


async def _ai_delete(path: str, payload: dict) -> dict:
    async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
        response = await client.request(
            "DELETE", f"{settings.AI_SERVICE_URL}{path}", headers=_ai_headers(), json=payload
        )
        if response.status_code >= 400:
            detail = response.text
            try:
                detail = response.json().get("detail", detail)
            except Exception:
                pass
            raise HTTPException(status_code=response.status_code, detail=detail)
        return response.json()


def _question_options(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        import json

        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _answer_items(questions) -> list[dict]:
    """构造 ai /exam/answers 的请求项（盲测——不含库内答案）。"""
    return [{
        "no": q.question_no,
        "type": q.question_type if q.question_type != "unknown" else "Q_A",
        "content": q.content,
        "options": _question_options(q.options),
    } for q in questions]


async def _generate_answers(questions) -> dict[str, str]:
    """批量独立作答（ai /exam/answers）。失败抛异常，由调用方降级为仅 L0/L1。"""
    items = _answer_items(questions)
    if not items:
        return {}
    async with httpx.AsyncClient(trust_env=False, timeout=180.0) as client:
        response = await client.post(
            f"{settings.AI_SERVICE_URL}/exam/answers", headers=_ai_headers(), json={"items": items}
        )
        response.raise_for_status()
        return response.json().get("answers", {})


def _verify_exam_question(q, llm_answer: str | None = None, answer_override: str | None = None):
    """对卷题跑答案校验闸（题型码对齐后）。answer_override 用于校验"尚未落库的生成答案"。"""
    from types import SimpleNamespace

    qobj = SimpleNamespace(
        question_id=q.id,
        question_type=_VERIFY_TYPE.get(q.question_type, q.question_type),
        question_description=q.content,
        question_options=_question_options(q.options),
        question_answer=answer_override if answer_override is not None else q.answer,
    )
    return verify_question(qobj, llm_answer=llm_answer)


@router.post("/papers", response_model=PaperSubmitResponse)
async def upload_paper(
    file: UploadFile = File(...),
    kg_graph_id: int | None = Form(None, description="挂接目标基准图；缺省取最近一张 completed 图"),
    current_user: dict = Depends(get_current_user),
):
    """上传试卷并提交解析任务（拆题 → 挂接 → 待人工确认）"""
    original_name = file.filename or "upload"
    safe_suffix = os.path.splitext(original_name)[1].lower()
    if safe_suffix not in EXAM_UPLOAD_ALLOWED_SUFFIXES:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: {safe_suffix or '(无扩展名)'}，仅支持 PDF/MD/TXT")

    content = await file.read(settings.DOCUMENT_UPLOAD_MAX_MB * 1024 * 1024 + 1)
    if len(content) > settings.DOCUMENT_UPLOAD_MAX_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"单文件超过 {settings.DOCUMENT_UPLOAD_MAX_MB}MB 上限")
    fd, file_path = tempfile.mkstemp(dir=EXAM_UPLOAD_DIR, prefix="exam_", suffix=safe_suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
    except Exception:
        try:
            os.unlink(file_path)
        except OSError:
            pass
        raise

    # 解析目标基准图：显式指定优先，否则取最近完成的图（仿笔记合并入口）
    async with async_session() as db:
        kg_service = KgGraphService()
        target_name = None
        if kg_graph_id is not None:
            target = await kg_service.get_graph_by_id(kg_graph_id, db)
            if target is None:
                raise HTTPException(status_code=404, detail=f"目标图谱 {kg_graph_id} 不存在")
            target_name = target.graph_name
        else:
            graphs = await kg_service.list_graphs(db)
            completed = [g for g in graphs if g.status == "completed"]
            if not completed:
                raise HTTPException(status_code=404, detail="没有可用的基准图，请先构建基准图谱")
            kg_graph_id = completed[0].id
            target_name = completed[0].graph_name

        paper = await ExamService().create_paper(
            original_filename=original_name,
            file_path=file_path,
            kg_graph_id=kg_graph_id,
            db=db,
        )

        # 资料原文存档（试卷纳入资料域）：试卷成为 deep"资料范围"可选资料。
        # 文本类存全文，PDF 存档行但不可预览；同图同文件名刷新（重传幂等对齐）。
        # 存档失败安静降级——不阻断解析主流程。
        text_content: str | None = None
        if safe_suffix in (".md", ".txt"):
            text_content = content.decode("utf-8", errors="replace")
        try:
            existing = (await db.execute(
                select(SourceDocument).where(
                    SourceDocument.kg_graph_id == kg_graph_id,
                    SourceDocument.filename == original_name,
                )
            )).scalar_one_or_none()
            if existing is not None:
                existing.content = text_content
            else:
                db.add(SourceDocument(
                    kg_graph_id=kg_graph_id, filename=original_name, content=text_content,
                ))
            await db.commit()
        except Exception as exc:
            logger.warning(f"试卷原文存档失败（解析不受影响）: {exc}")

    # 转发 ai 入队（ai 侧 worker 消费 paper_parse）
    result = await _ai_post("/exam/parse", {
        "file_path": file_path,
        "graph_name": target_name,
        "kg_graph_id": kg_graph_id,
    })
    task_id = result.get("task_id", "")
    from app.services.account_access import remember_task
    await remember_task('exam', task_id)

    # task_id → paper_id 映射（状态轮询时回写用，24h 过期对齐结果 TTL）
    if task_id:
        r = aioredis.from_url(settings.REDIS_URL)
        try:
            await r.set(f"exam:task_map:{task_id}", str(paper.id), ex=86400)
        finally:
            await r.aclose()

    return PaperSubmitResponse(
        paper_id=paper.id,
        task_id=task_id,
        status="pending",
        status_url=f"/api/exam/papers/status/{task_id}",
    )


@router.get("/papers/status/{task_id}")
async def get_paper_status(
    task_id: str,
    current_user: dict = Depends(get_current_user),
):
    """轮询解析状态；terminal（pending_confirm/failed）时幂等回写 PostgreSQL"""
    from app.services.account_access import require_task
    await require_task('exam', task_id)
    result = await _ai_get(f"/exam/parse/status/{task_id}")
    status = result.get("status")

    if status not in ("pending_confirm", "failed", "completed"):
        return {"task_id": task_id, "status": "processing"}

    r = aioredis.from_url(settings.REDIS_URL)
    paper_text_raw = None
    try:
        paper_id_raw = await r.get(f"exam:task_map:{task_id}")
        paper_text_raw = await r.get(f"exam:text:{task_id}")
    finally:
        await r.aclose()
    if not paper_id_raw:
        return result
    paper_id = int(paper_id_raw)

    service = ExamService()
    async with async_session() as db:
        paper = await service.get_paper(paper_id, db)
        if paper is None:
            return result
        # 幂等：状态已是终态（题目已落表）则不重复回写
        if paper.status in ("pending_confirm", "completed"):
            return result
        if status == "failed":
            await service.update_paper_status(paper_id, "failed", db, error=result.get("error"))
            return result
        # pending_confirm：题目落表 + 全文落列 + 更新卷状态
        questions = result.get("questions") or []
        await service.replace_paper_questions(paper_id, questions, db)
        if paper_text_raw:
            paper_text = _decode_paper_text(paper_text_raw)
            await service.save_paper_text(paper_id, paper_text, db)
        await service.update_paper_status(paper_id, "pending_confirm", db)
    # 全文已落列，清理中转键
    if paper_text_raw:
        r = aioredis.from_url(settings.REDIS_URL)
        try:
            await r.delete(f"exam:text:{task_id}")
        finally:
            await r.aclose()
    return result


@router.get("/papers", response_model=list[PaperListItem])
async def list_papers(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """试卷清单（新卷在前；含各卷已入库题数）"""
    service = ExamService()
    papers = await service.list_papers(db)
    ingested_map = await service.count_ingested_batch(db)
    return [
        PaperListItem(
            id=p.id,
            original_filename=p.original_filename,
            kg_graph_id=p.kg_graph_id,
            status=p.status,
            error=p.error,
            question_count=p.question_count or 0,
            total_score=p.total_score,
            ingested_count=ingested_map.get(p.id, 0),
            created_at=p.created_at.isoformat() if p.created_at else None,
        )
        for p in papers
    ]


@router.get("/papers/{paper_id}/source")
async def get_paper_source(paper_id: int, current_user: dict = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)):
    """认证读取原卷，仅允许服务端上传目录内的现存文件。"""
    paper=await ExamService().get_paper(paper_id,db)
    if paper is None:raise HTTPException(404,detail="试卷不存在")
    try:
        path=Path(paper.file_path).resolve()
    except (OSError, ValueError, TypeError):
        raise HTTPException(404, detail="原卷文件不可用")
    if (not path.is_relative_to(Path(EXAM_UPLOAD_DIR).resolve()) or not path.is_file()
            or path.suffix.lower() not in {'.pdf', '.md', '.txt'}):
        raise HTTPException(404,detail="原卷文件已不存在，请重新上传")
    return FileResponse(path,filename=paper.original_filename,
                        media_type='application/pdf' if path.suffix.lower()=='.pdf' else 'text/plain',
                        content_disposition_type='inline',
                        headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


@router.get("/papers/{paper_id}", response_model=PaperDetail)
async def get_paper_detail(
    paper_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """试卷详情：题目清单 + 挂接结果（确认页数据源）"""
    service = ExamService()
    paper = await service.get_paper(paper_id, db)
    if paper is None:
        raise HTTPException(status_code=404, detail="试卷不存在")
    questions = await service.list_questions(paper_id, db)
    return PaperDetail(
        id=paper.id,
        original_filename=paper.original_filename,
        kg_graph_id=paper.kg_graph_id,
        status=paper.status,
        error=paper.error,
        question_count=paper.question_count or 0,
        total_score=paper.total_score,
        created_at=paper.created_at.isoformat() if paper.created_at else None,
        ingested_count=await service.count_ingested(paper_id, db),
        questions=[
            {
                "id": q.id,
                "question_no": q.question_no,
                "question_type": q.question_type,
                "content": q.content,
                "options": _question_options(q.options),
                "score": q.score,
                "answer": q.answer,
                "kg_node_name": q.kg_node_name,
                "kg_node_uid": q.kg_node_uid,
                "match_type": q.match_type,
                "confidence": q.confidence,
                "confirmed": bool(q.confirmed),
                "source_reviewed": source_reviewed(q),
                "requires_source_review": question_requires_review(q),
                "source_fingerprint": source_fingerprint(q),
                # 选项质量 lint（卷题入库规范清理立项 M2）：只标黄不拦截，确认面板明牌
                "lint_warnings": lint_question(
                    q.question_type, q.content, _question_options(q.options), q.answer,
                ) + (["原卷内容待核验，禁止自动生成答案及入库"]
                     if question_requires_review(q) else []),
            }
            for q in questions
        ],
    )


@router.delete("/papers/{paper_id}")
async def delete_paper(
    paper_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """删除试卷及其题目（已入库题库的卷题保留；资料存档与检索切片联动清理）"""
    service = ExamService()
    paper = await service.get_paper(paper_id, db)
    if paper is None:
        raise HTTPException(status_code=404, detail="试卷不存在")
    deleted = await service.delete_paper(paper_id, db)

    # 联动清理：资料原文存档 + 试卷检索切片（尽力而为，不阻断删除）
    cleaned_chunks = 0
    try:
        async with async_session() as sdb:
            existing = (await sdb.execute(
                select(SourceDocument).where(
                    SourceDocument.kg_graph_id == paper.kg_graph_id,
                    SourceDocument.filename == paper.original_filename,
                )
            )).scalar_one_or_none()
            if existing is not None:
                await sdb.delete(existing)
                await sdb.commit()
    except Exception as exc:
        logger.warning(f"删除试卷资料存档失败（尽力而为）: {exc}")
    try:
        resp = await _ai_delete("/exam/chunks", {
            "kg_graph_id": paper.kg_graph_id,
            "source": paper.original_filename,
        })
        cleaned_chunks = int(resp.get("chunks_deleted") or 0)
    except Exception as exc:
        logger.warning(f"删除试卷检索切片失败（尽力而为）: {exc}")

    return {"status": "deleted", "paper_id": paper_id, "chunks_deleted": cleaned_chunks}


@router.put("/questions/{question_id}")
async def relink_question(
    question_id: int,
    data: QuestionRelinkRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """人工改挂：知识点名必须来自图谱接口出口（前端节点搜索），不做第二套归一化"""
    service = ExamService()
    question = await service.get_question(question_id, db)
    if question is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    paper = await service.get_paper(question.paper_id, db)
    if paper is None:
        raise HTTPException(status_code=404, detail="试卷不存在")
    if paper.status not in ("pending_confirm", "completed"):
        raise HTTPException(status_code=409, detail="试卷尚未解析完成，无法改挂")

    # 服务端验证目标确在此卷绑定图中，不能仅信任客户端传来的名字。
    kg_node_uid = None
    target_name = None
    try:
        graph_name = (await KgGraphService().get_graph_by_id(paper.kg_graph_id, db)).graph_name
        search = await _ai_get(
            f"/kg/graph/search?q={quote(data.kg_node_name)}&graph_name={quote(graph_name)}"
        )
        for node in search.get("results", []):
            if str(node.get("name", "")).casefold() == data.kg_node_name.casefold():
                kg_node_uid = node.get("uid")
                target_name = node['name']
                break
    except Exception as exc:
        logger.warning(f"改挂目标核验失败: {type(exc).__name__}")
        raise HTTPException(503, detail="暂时无法核验图谱节点，请稍后重试") from exc
    if target_name is None:
        raise HTTPException(422, detail="目标知识点不在该卷绑定图中，请重新搜索选择")

    updated = await service.relink_question(question_id, target_name, kg_node_uid, db)
    return {
        "id": updated.id,
        "kg_node_name": updated.kg_node_name,
        "kg_node_uid": updated.kg_node_uid,
        "match_type": updated.match_type,
        "confidence": updated.confidence,
        "confirmed": bool(updated.confirmed),
    }


@router.post("/papers/{paper_id}/confirm")
async def confirm_paper(
    paper_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """确认落定：挂接裁决生效，回写题数与总分（completed 后进入聚合）

    落定后试卷全文切片进检索域（source_type='exam'）——试卷成为 deep
    "资料范围"可选资料；默认教材检索不引用，仅指定该卷时检索。
    """
    service = ExamService()
    paper = await service.confirm_paper(paper_id, db)
    if paper is None:
        raise HTTPException(status_code=404, detail="试卷不存在")
    if paper.status != "completed":
        raise HTTPException(status_code=409, detail=f"试卷状态为 {paper.status}，不能确认")

    # 全文就绪时切片进检索域（失败安静降级：不影响确认主流程）
    chunks_ingested = 0
    chunk_note = ""
    if paper.paper_text:
        try:
            resp = await _ai_post("/exam/ingest-chunks", {
                "kg_graph_id": paper.kg_graph_id,
                "source": paper.original_filename,
                "text": paper.paper_text,
            })
            chunks_ingested = int(resp.get("chunks_ingested") or 0)
            if resp.get("reason") == "already_ingested":
                chunk_note = "切片已存在（重复合并幂等跳过）"
        except Exception as exc:
            logger.warning(f"试卷切片入库失败（确认不受影响，可重传触发）: {exc}")
            chunk_note = "切片暂未入库，可稍后重传触发"
    elif (paper.file_path or "").lower().endswith((".md", ".txt")) and os.path.exists(paper.file_path):
        # 全文中转缺失（旧卷/Redis 过期）的文本类补救：直接读上传文件
        try:
            with open(paper.file_path, "r", encoding="utf-8") as f:
                text = f.read()
            resp = await _ai_post("/exam/ingest-chunks", {
                "kg_graph_id": paper.kg_graph_id,
                "source": paper.original_filename,
                "text": text,
            })
            chunks_ingested = int(resp.get("chunks_ingested") or 0)
        except Exception as exc:
            logger.warning(f"试卷切片入库失败（文本类文件补救路径）: {exc}")
            chunk_note = "切片暂未入库，可稍后重传触发"

    return {
        "paper_id": paper.id,
        "status": paper.status,
        "question_count": paper.question_count,
        "total_score": paper.total_score,
        "chunks_ingested": chunks_ingested,
        **({"chunk_note": chunk_note} if chunk_note else {}),
    }


@router.post("/papers/{paper_id}/ingest")
async def ingest_paper(
    paper_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """卷题入库可练（M3）：已挂接题目写入题库 questions（来源标记 source_paper_id）

    卷面无答案的题先经 ai /exam/answers 批量生成参考答案（格式对齐判分口径：
    判断题 true/false、填空英文逗号分空、简答要点式）。入库后客观题自动判分、
    填空按空给分、简答复用 qa_score——完全复用现有做题闭环。
    """
    service = ExamService()
    paper = await service.get_paper(paper_id, db, lock=True)
    if paper is None:
        raise HTTPException(status_code=404, detail="试卷不存在")
    if paper.status != "completed":
        raise HTTPException(status_code=409, detail=f"试卷状态为 {paper.status}，请先确认落定")

    course = await service.get_course_by_graph(paper.kg_graph_id, db)
    if course is None:
        raise HTTPException(status_code=400, detail="该试卷挂接的图谱未绑定课程，无法入库练习")

    # 卷面无答案的题：批量生成参考答案（失败降级只入库卷面有答案的题）；
    # 若已跑过 answer-preview，答案已存 exam_questions.answer，这里无需再生成。
    questions = await service.list_questions(paper_id, db)
    missing = [q for q in questions if q.kg_node_name and not q.answer and not question_requires_review(q)]
    answers: dict[str, str] = {}
    if missing:
        try:
            answers = await _generate_answers(missing)
        except Exception as exc:
            logger.warning(f"参考答案生成异常（仅入库卷面有答案的题）: {exc}")

    result = await service.ingest_paper_questions(paper, course, answers, db)
    result["paper_id"] = paper.id
    result["ingested_total"] = await service.count_ingested(paper_id, db)

    # 入库前答案自检（L0 结构 + L1 可复算，确定性、零 LLM）：只报告不拦截，供前端明牌
    verify_flagged = 0
    for q in questions:
        answer = q.answer or answers.get(q.question_no)
        if not (q.kg_node_name and answer):
            continue
        if _verify_exam_question(q, answer_override=answer).verdict in ("error", "suspect"):
            verify_flagged += 1
    result["verify_flagged"] = verify_flagged
    return result


@router.post("/papers/{paper_id}/answer-preview", response_model=AnswerPreviewResponse)
async def preview_paper_answers(
    paper_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """卷题答案预览与校验（入库前人工复核，2026-10-13 答案校验闸接入）：

    - 卷面无答案的题：大模型生成参考答案并写回 exam_questions.answer（供人工复核/修改）；
    - 全部已挂接题跑答案校验闸：L0 结构自洽 + L1 可复算 + L2 大模型盲测（独立作答、不含库内答案）；
    - **只报告不拦截**：返回每题参考答案/盲测作答/问题清单，人工改答案后走 /ingest 入库。
    """
    service = ExamService()
    paper = await service.get_paper(paper_id, db, lock=True)
    if paper is None:
        raise HTTPException(status_code=404, detail="试卷不存在")
    if paper.status not in ("pending_confirm", "completed"):
        raise HTTPException(status_code=409, detail=f"试卷状态为 {paper.status}，请先解析/确认")

    questions = await service.list_questions(paper_id, db)
    linked = [q for q in questions if q.kg_node_name and not question_requires_review(q)]
    llm_ok = True
    generated = 0

    # 1) 补齐缺失答案（LLM 生成，写回 exam_questions）
    missing = [q for q in linked if not q.answer]
    if missing:
        try:
            answers = await _generate_answers(missing)
            generated = await service.store_answers(paper_id, answers, db)
            linked = [q for q in await service.list_questions(paper_id, db)
                      if q.kg_node_name and not question_requires_review(q)]
        except Exception as exc:
            llm_ok = False
            logger.warning(f"参考答案生成失败（仅输出 L0/L1）: {exc}")

    # 2) L2 盲测：对已有答案的题独立作答（不含库内答案，防锚定）
    blind: dict[str, str] = {}
    if llm_ok:
        with_answer = [q for q in linked if q.answer]
        if with_answer:
            try:
                blind = await _generate_answers(with_answer)
            except Exception as exc:
                llm_ok = False
                logger.warning(f"L2 盲测失败（仅输出 L0/L1）: {exc}")

    # 3) 校验并汇总
    items: list[AnswerPreviewItem] = []
    flagged = 0
    for q in linked:
        llm_answer = blind.get(q.question_no) if llm_ok else None
        result = _verify_exam_question(q, llm_answer=llm_answer)
        if result.verdict in ("error", "suspect"):
            flagged += 1
        items.append(AnswerPreviewItem(
            id=q.id,
            question_no=q.question_no,
            question_type=q.question_type,
            answer=q.answer,
            blind_answer=llm_answer,
            issues=[VerifyIssueOut(level=i.level, severity=i.severity, message=i.message)
                    for i in result.issues],
        ))
    return AnswerPreviewResponse(
        paper_id=paper_id, generated=generated, verified=len(linked),
        llm_ok=llm_ok, flagged=flagged, items=items,
    )


@router.put("/questions/{question_id}/answer")
async def update_question_answer(
    question_id: int,
    data: QuestionAnswerRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """人工改参考答案（卷题入库确认面板）：只动 answer 列，不影响挂接"""
    service = ExamService()
    question = await service.get_question(question_id, db)
    if question is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    updated = await service.set_question_answer(question_id, data.answer, db)
    return {"id": updated.id, "answer": updated.answer}


@router.get("/overview", response_model=RescueOverviewResponse)
async def get_rescue_overview(
    kg_graph_id: int | None = Query(None, gt=0),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """多卷聚合 + 复习路径 TopN（ROI=考频×分值×(1−掌握度)，纯规则可复算）"""
    overview = await ExamService().get_rescue_overview(current_user["id"], db, kg_graph_id)
    return overview


@router.post("/advice")
async def generate_advice(
    payload: dict,
    current_user: dict = Depends(get_current_user),
):
    """转发 ai 复习建议（LLM 文案增强；失败时前端回退规则文案，不阻断路径展示）"""
    return await _ai_post("/exam/advice", payload)
