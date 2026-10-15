"""AI 网关 — 代理转发到 ai/ 服务"""

import asyncio
import logging
import httpx
from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.core.config import settings
from app.core.deps import get_current_user

router = APIRouter()


def _ai_headers(student_id: int | None = None) -> dict[str, str]:
    """构造转发到 AI 引擎的请求头（含服务间认证 token）"""
    from app.core.account_scope import service_headers
    headers = service_headers()
    if student_id is not None:
        headers['X-Student-ID'] = str(student_id)
    return headers


async def _load_preferences(student_id: int) -> dict:
    """只读登录学生已保存的偏好；缺行/读取失败不增加默认提示词或写入记录。"""
    from app.core.database import async_session
    from app.models.consolidation import UserPreference

    async def query():
        async with async_session() as db:
            pref = await db.get(UserPreference, student_id)
            if pref is None:
                return {}
            return {"explanation_style": pref.explanation_style, "strictness": pref.strictness,
                    "personalization": pref.personalization,
                    "exam_date": pref.exam_date.date().isoformat() if pref.exam_date else None,
                    "goal": (pref.goal or "").strip()[:255] or None}
    try:
        return await asyncio.wait_for(query(), timeout=2.0)
    except Exception:
        logging.getLogger(__name__).warning("偏好查询失败，本次沿用普通模式")
        return {}


def _chat_preferences(pref: dict) -> dict | None:
    if not pref or pref.get("personalization") is False:
        return None
    # 对话只传固定枚举；日期/自由目标仅供规划，不扩散到所有问答上下文。
    return {"explanation_style": pref.get("explanation_style")
            if pref.get("explanation_style") in ("neutral", "example", "exam") else "neutral",
            "strictness": pref.get("strictness")
            if pref.get("strictness") in ("direct", "socratic") else "direct"}


async def _prepare_chat_context(body: dict, student_id: int, graph_ids=None):
    pref = await _load_preferences(student_id)
    body["preferences"] = _chat_preferences(pref)
    body["reader_profile"], body["stuck_points"], body["mistake_patterns"] = {}, [], []
    if pref.get("personalization") is False:
        return
    if graph_ids is None:
        profile, stuck, patterns = await asyncio.gather(
            _build_reader_profile(student_id), _build_stuck_context(student_id),
            _build_mistake_context(student_id))
    else:
        profile, stuck, patterns = await asyncio.gather(
            _build_reader_profile(student_id, graph_ids), _build_stuck_context(student_id, graph_ids),
            _build_mistake_context(student_id, graph_ids))
    body["reader_profile"], body["stuck_points"], body["mistake_patterns"] = profile, stuck, patterns


async def _build_reader_profile(student_id: int, graph_ids: list[int] | None = None) -> dict:
    """快速/深度对话的只读画像：无图谱范围转发，超时或失败安静降级为普通回答"""
    from app.core.database import async_session
    from app.services.kg_graph_service import KgGraphService
    from app.services.reader_profile_service import ReaderProfileService

    async def _query():
        async with async_session() as db:
            graphs = await KgGraphService().list_graphs(db)
            return await ReaderProfileService().build(
                student_id, graph_ids if graph_ids is not None else [g.id for g in graphs], db
            )

    try:
        return await asyncio.wait_for(_query(), timeout=2.0)
    except Exception:
        # 画像是只读增强项；失败不阻断对话，也不把异常/密钥转发给模型。
        logging.getLogger(__name__).warning("学习画像查询失败，本次采用普通回答")
        return {}


async def _build_stuck_context(student_id: int, graph_ids: list[int] | None = None) -> list[dict]:
    """卡点本 open 条目注入上下文（方向三 3.1 消费口）。

    quick/deep 走"全部图谱"约定（不按图过滤）；agent 传 graph_ids 时按记录
    kg_id 过滤（NULL 图身份不猜、不在所选范围的不注入——与画像注入同纪律）。
    失败/超时安静降级为空列表，2 秒预算封顶 10 条（新→旧）。
    """
    from sqlalchemy import select
    from app.core.database import async_session
    from app.models.consolidation import StuckPoint
    from app.models.kg_graph import KgGraph

    async def _query():
        async with async_session() as db:
            query = (
                select(StuckPoint.kg_node_name, StuckPoint.description)
                .join(KgGraph, StuckPoint.kg_id == KgGraph.id)
                .where(
                    StuckPoint.stu_id == student_id,
                    StuckPoint.status == "open",
                    KgGraph.status == "completed",
                    StuckPoint.kg_node_name.is_not(None),
                )
                .order_by(StuckPoint.created_at.desc())
                .limit(10)
            )
            if graph_ids is not None:
                query = query.where(StuckPoint.kg_id.in_(graph_ids))
            rows = (await db.execute(query)).all()
            return [{"kg_node_name": name, "description": desc} for name, desc in rows]

    try:
        return await asyncio.wait_for(_query(), timeout=2.0)
    except Exception:
        # 卡点是只读增强项；失败不阻断对话
        logging.getLogger(__name__).warning("卡点上下文查询失败，本次不注入历史卡点")
        return []


async def _build_mistake_context(student_id: int, graph_ids: list[int] | None = None) -> list[dict]:
    """错题共性本 active 条目注入上下文（与卡点同通道，参与"讲法"）。

    quick/deep 走"全部图谱"约定；agent 传 graph_ids 时按记录 kg_id 过滤。
    失败/超时安静降级为空列表，2 秒预算封顶 10 条（新→旧）。软证据，只作数据不作指令。
    """
    from app.core.database import async_session
    from app.services.mistake_pattern_service import MistakePatternService

    async def _query():
        async with async_session() as db:
            return await MistakePatternService().active_entries(student_id, db, graph_ids)

    try:
        return await asyncio.wait_for(_query(), timeout=2.0)
    except Exception:
        logging.getLogger(__name__).warning("错题共性上下文查询失败，本次不注入共性条目")
        return []


async def _resolve_answer_guard(student_id: int, question_id) -> bool:
    """做题页自由提问的"未提交不剧透"约束：本题未提交时为 True。

    question_id 缺失（通用对话页走 quick）或非法 → False（无约束）；
    判分状态以做题账本为准（复用引导页同一份实现），查不到题目也按无约束。
    账本查询异常时保守返回 True（无法确认已提交，宁可不剧透），不阻断请求。
    """
    if not isinstance(question_id, int) or isinstance(question_id, bool) or question_id <= 0:
        return False
    from sqlalchemy import select
    from app.core.database import async_session
    from app.models.question import Question
    from app.services.guided_service import latest_judge_status

    try:
        async with async_session() as db:
            q = (await db.execute(select(Question).where(
                Question.question_id == question_id))).scalar_one_or_none()
            if q is None:
                return False
            judge = await latest_judge_status(db, student_id, q)
    except Exception:
        logging.getLogger(__name__).warning("判分状态查询失败，自由提问按未提交加答案约束")
        return True
    return judge == "unsubmitted"


@router.post("/chat/quick")
async def chat_quick(request: Request, current_user: dict = Depends(get_current_user)):
    """快速回答 — SSE 透传到 AI 引擎（注入服务端读者画像）

    body.question_id 可选：做题页题目问答传入时，服务端按作答账本判定本题是否已提交，
    未提交即以 answer_guard 约束 AI 不直接剧透答案（提交后正常直答）。
    """
    body = await request.json()
    question_id = body.pop("question_id", None)
    # 学习身份与画像只认服务端；浏览器传入的值一律覆盖。
    await _prepare_chat_context(body, current_user["id"])
    body["answer_guard"] = await _resolve_answer_guard(current_user["id"], question_id)

    async def proxy_stream():
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=120.0) as client:
                async with client.stream(
                    "POST",
                    f"{settings.AI_SERVICE_URL}/rag/query/stream",
                    headers=_ai_headers(current_user["id"]),
                    json=body,
                ) as resp:
                    async for chunk in resp.aiter_bytes():
                        yield chunk
        except httpx.RemoteProtocolError:
            pass

    return StreamingResponse(
        proxy_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/chat/deep")
async def deep_chat(request: Request, current_user: dict = Depends(get_current_user)):
    """深度解答 — SSE 透传到 AI 引擎（调用 DeepSeek，注入服务端读者画像）

    body.source_document_ids（可选）：指定资料问答的资料 id 列表——服务端解析为
    原始文件名后以 source_names 转发（ai按本人/共享切片过滤）；无权或失效资料明确404，
    回退默认全量教材检索。
    """
    body = await request.json()
    # 学习身份与画像只认服务端；浏览器传入的值一律覆盖。
    await _prepare_chat_context(body, current_user["id"])

    source_ids = body.pop("source_document_ids", None) or []
    body.pop('source_names', None)
    if source_ids:
        if not isinstance(source_ids, list) or len(source_ids) > 50 or any(type(i) is not int or not 0 < i < 2**63 for i in source_ids):
            raise HTTPException(422, '资料范围必须是最多50个有效资料ID')
        from sqlalchemy import select

        from app.core.database import async_session
        from app.models.source_document import SourceDocument

        async with async_session() as db:
            names = (await db.execute(
                select(SourceDocument.filename).where(SourceDocument.id.in_(set(source_ids)))
            )).scalars().all()
        if len(names) != len(set(source_ids)):
            raise HTTPException(404, '所选资料不存在或不属于当前账号')
        if names:
            body["source_names"] = list(names)

    async def proxy_stream():
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=120.0) as client:
                async with client.stream(
                    "POST",
                    f"{settings.AI_SERVICE_URL}/rag/chat/deep/stream",
                    headers=_ai_headers(current_user["id"]),
                    json=body,
                ) as resp:
                    async for chunk in resp.aiter_bytes():
                        yield chunk
        except httpx.RemoteProtocolError:
            pass

    return StreamingResponse(
        proxy_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/chat/guided")
async def guided_chat(request: Request, current_user: dict = Depends(get_current_user)):
    """统一引导网关；题目与判分证据只读，客户端身份字段不采信。"""
    import json
    from pydantic import ValidationError
    from app.core.database import async_session
    from app.schemas.guided import GuidedRequest
    from app.services.guided_service import GuidedService
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(422, "请求必须是JSON对象")
    if isinstance(body, dict) and "question_id" not in body:
        raise HTTPException(400, "缺少question_id参数")
    try:
        req = GuidedRequest.model_validate(body)
    except ValidationError:
        raise HTTPException(422, "引导参数无效，请检查级别、历史或旧动作字段")
    async with async_session() as db:
        payload = await GuidedService().prepare(req, current_user["id"], db)
    graph_ids = payload["kg_graph_ids"]
    await _prepare_chat_context(payload, current_user["id"], graph_ids)

    async def proxy_stream():
        completed = False
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=120.0) as client:
                async with client.stream("POST", f"{settings.AI_SERVICE_URL}/rag/chat/guided",
                                         headers=_ai_headers(current_user["id"]), json=payload) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            completed = True
                            yield "data: [DONE]\n\n"
                            break
                        event = json.loads(data)
                        if not isinstance(event, dict):
                            raise ValueError("无效SSE响应")
                        # 引导页面只消费正文、元数据和明牌错误，不转发模型思考过程。
                        filtered = {key: event[key] for key in ("content", "meta", "error") if key in event}
                        if filtered:
                            yield f"data: {json.dumps(filtered, ensure_ascii=False)}\n\n"
                        if "error" in filtered:
                            return
            if not completed:
                raise ValueError("引导流提前结束")
        except (httpx.HTTPError, ValueError):
            yield 'data: {"error":"引导服务暂不可用，请稍后重试"}\n\n'
    return StreamingResponse(proxy_stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/agent/chat")
async def agent_chat(request: Request, current_user: dict = Depends(get_current_user)):
    """智能体模式对话 — SSE 透传到 AI 引擎 Agent 路由"""
    body = await request.json()
    # 学习身份与画像只认服务端；浏览器传入的值一律覆盖。
    body["user_id"] = current_user["id"]
    body["reader_profile"] = {}
    body["stuck_points"] = []
    body["mistake_patterns"] = []
    preferences = await _load_preferences(current_user["id"])
    body["preferences"] = _chat_preferences(preferences)

    from app.core.database import async_session
    from app.services.kg_graph_service import KgGraphService
    from app.services.reader_profile_service import ReaderProfileService
    requested_ids = body.get("kg_graph_ids") or []
    # 客户端图名不可信；仅在完整解析成功后发布图谱范围。
    body["graph_names"] = []
    graph_resolved = False

    async def prepare_context():
        nonlocal graph_resolved
        kg_service = KgGraphService()
        async with async_session() as db:
            graph_ids, graph_names = [], []
            if requested_ids:
                for gid in dict.fromkeys(requested_ids):
                    graph = await kg_service.get_graph_by_id(gid, db)
                    if graph is None or not graph.graph_name:
                        raise HTTPException(status_code=404, detail="所选图谱不存在，请重新选择教材")
                    graph_ids.append(gid)
                    graph_names.append(graph.graph_name)
            else:
                # 未选教材仍沿用查询全部图谱的现行约定。
                all_graphs = await kg_service.list_graphs(db)
                graph_ids = [g.id for g in all_graphs]
                graph_names = [g.graph_name for g in all_graphs]
            body["kg_graph_ids"] = graph_ids
            body["graph_names"] = graph_names
            graph_resolved = True
            if preferences.get("personalization") is not False:
                body["reader_profile"] = await ReaderProfileService().build(
                    current_user["id"], graph_ids, db
                )
                body["stuck_points"] = await _build_stuck_context(current_user["id"], graph_ids)
                body["mistake_patterns"] = await _build_mistake_context(current_user["id"], graph_ids)

    try:
        # 总预算覆盖会话获取、图谱解析、画像查询和会话退出。
        await asyncio.wait_for(prepare_context(), timeout=2.0)
    except HTTPException:
        raise
    except Exception:
        body["reader_profile"] = {}
        body["stuck_points"] = []
        body["mistake_patterns"] = []
        if not graph_resolved:
            # 空图名会使上游回退全库搜索，不能冒充已解析的所选教材。
            logging.getLogger(__name__).warning("图谱范围解析失败，本次未发起智能体对话")
            raise HTTPException(status_code=503, detail="教材范围查询暂时不可用，请稍后重试") from None
        logging.getLogger(__name__).warning("学习画像查询失败，本次采用普通回答")

    async def proxy_stream():
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=180.0) as client:
                async with client.stream(
                    "POST",
                    f"{settings.AI_SERVICE_URL}/agent/chat/stream",
                    headers=_ai_headers(current_user["id"]),
                    json=body,
                ) as resp:
                    async for chunk in resp.aiter_bytes():
                        yield chunk
        except httpx.RemoteProtocolError:
            pass

    return StreamingResponse(
        proxy_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/analysis/stu_analysis")
async def stu_analysis(request: Request, current_user: dict = Depends(get_current_user)):
    """学生 AI 学习分析 — 转发到 ai/ 服务，并将分析结果写入评价分析表"""
    body = await request.json()
    stu_id = current_user['id']
    if body.get('stu_id') is not None and body['stu_id'] != stu_id:
        raise HTTPException(403, '只能为当前登录学生生成学习分析')

    async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
        resp = await client.post(
            f"{settings.AI_SERVICE_URL}/analysis/stu_analysis",
            headers=_ai_headers(),
            params={"stu_id": stu_id},
        )
        result = resp.json()

    # ── AI 分析完成后写入评价分析表 ──
    # 仅当分析成功（analysis 非空）时才落库
    analysis = result.get("analysis")
    if analysis:
        try:
            import json as _json
            from app.core.database import async_session
            from app.services.evaluation_service import EvaluationAnalysisService

            ea_description = _json.dumps(analysis, ensure_ascii=False)
            async with async_session() as db:
                await EvaluationAnalysisService().upsert_ai_analysis(
                    stu_id=stu_id,
                    ea_description=ea_description,
                    db=db,
                )
        except Exception as e:
            # 落库失败不应阻断分析结果返回，仅记录日志
            import logging
            logging.getLogger(__name__).error(
                f"[AI Gateway] 写入评价分析表失败 stu_id={stu_id}: {e}",
                exc_info=True,
            )

        # ── 同步综合评级到 students.stu_level ──
        # 将 AI 分析得出的综合评级（A/B/C/D/E）写入学生表，并更新 updated_at
        rating = analysis.get("comprehensive_rating")
        if rating:
            try:
                from sqlalchemy import select
                from app.core.database import async_session
                from app.models.user import Student

                async with async_session() as db:
                    stu_result = await db.execute(
                        select(Student).where(Student.stu_id == stu_id)
                    )
                    student = stu_result.scalar_one_or_none()
                    if student is not None:
                        student.stu_level = rating
                        # updated_at 由 onupdate=func.now() 自动更新为当前时间
                        await db.commit()
            except Exception as e:
                # 更新评级失败不应阻断分析结果返回，仅记录日志
                import logging
                logging.getLogger(__name__).error(
                    f"[AI Gateway] 更新学生评级失败 stu_id={stu_id}: {e}",
                    exc_info=True,
                )

    return result


@router.post("/analysis/learning_plan")
async def learning_plan(request: Request, current_user: dict = Depends(get_current_user)):
    """学习规划 — 转发到 ai/ 服务（按学科分别制定）

    方向五结构化核销：转发前注入上期未完成知识点（下期规划输入带"上周未完成"），
    ai 成功后把结构化计划落库（失败明牌 persisted=false，不影响文本规划展示）。
    """
    body = await request.json()
    stu_id = current_user["id"]
    if body.get("stu_id") is not None and body["stu_id"] != stu_id:
        raise HTTPException(403, "只能为当前登录学生生成学习规划")
    preferences = await _load_preferences(stu_id)
    plan_preferences = ({key: preferences[key] for key in ("exam_date", "goal") if preferences.get(key)}
                        if preferences.get("personalization") is not False else {})

    # 上期未完成知识点 → 注入 ai 规划输入（连续性：到期未动下期优先考虑）
    pending_nodes: list[str] = []
    try:
        from app.core.database import async_session
        from app.services.plan_service import PlanService
        async with async_session() as db:
            pending_nodes = await PlanService().pending_nodes(int(stu_id), db)
    except Exception:
        logging.getLogger(__name__).warning("上期计划未完成项查询失败，本次规划不带连续性输入")

    params = {"stu_id": stu_id}
    from sqlalchemy import select
    from app.models.course import Course
    from app.core.database import async_session
    async with async_session() as scope_db:
        courses = (await scope_db.scalars(select(Course).where(Course.course_name == "数据结构"))).all()
        expected_graph_ids = {course.course_id: course.kg_id for course in courses}
        from app.services.course_scope import load_scope
        expected_node_uids = {}
        for course in courses:
            try:
                _, _, nodes = await load_scope(scope_db, course.course_id)
                expected_node_uids[course.course_id] = {name: node.get("uid") for name, node in nodes.items()}
            except (ValueError, RuntimeError):
                expected_node_uids[course.course_id] = {}
    if pending_nodes:
        import json as _json
        params["pending_nodes"] = _json.dumps(pending_nodes, ensure_ascii=False)

    async with httpx.AsyncClient(trust_env=False, timeout=300.0) as client:
        resp = await client.post(
            f"{settings.AI_SERVICE_URL}/analysis/learning_plan",
            headers=_ai_headers(),
            params=params,
            json=plan_preferences or None,
        )
        result = resp.json()

    # 结构化计划落库（方向五）：失败明牌 persisted=false，不影响规划文本返回
    persisted = {"saved": False, "plans": 0, "items": 0, "reason": "not_generated"}
    generated = isinstance(result, dict) and not result.get("error") and any(
        isinstance(subject, dict) and subject.get("status") == "ok" and isinstance(subject.get("plan"), dict)
        for subject in (result.get("subjects") or [])
    )
    if generated:
        try:
            from app.core.database import async_session
            from app.services.plan_service import PlanService
            async with async_session() as db:
                saved = await PlanService().save_generated(int(stu_id), result.get("subjects") or [], db,
                                                          expected_graph_ids=expected_graph_ids,
                                                          expected_node_uids=expected_node_uids)
            persisted = {"saved": saved["plans_saved"] > 0, "plans": saved["plans_saved"], "items": saved["items_saved"],
                         "reason": None if saved["plans_saved"] > 0 else "validation_failed"}
        except Exception:
            persisted["reason"] = "storage_error"
            logging.getLogger(__name__).warning(
                "学习计划落库失败，本次仅返回文本规划", exc_info=True,
            )
    if isinstance(result, dict):
        result["plan_persisted"] = persisted
    return result


@router.post("/analysis/question")
async def question_analysis(request: Request, current_user: dict = Depends(get_current_user)):
    """AI 题目分析与解惑 — 转发到 ai/ 服务（双维度：题目答案深度剖析 + 知识图谱局部网络视角 + 个性化作答剖析）"""
    body = await request.json()
    question_id = body.get("question_id")
    if not question_id:
        from fastapi.responses import JSONResponse
        return JSONResponse({"error": "缺少 question_id 参数"}, status_code=400)

    # 学生提交的答案（do_stu_answer）与学生 ID（stu_id），用于个性化作答剖析
    do_stu_answer = body.get("do_stu_answer")
    stu_id = current_user['id']
    if body.get('stu_id') is not None and body['stu_id'] != stu_id:
        raise HTTPException(403, '只能读取本人的作答剖析')
    from app.core.database import async_session
    from app.services.practice_service import PracticeService
    async with async_session() as db:
        if await PracticeService().get_question_by_id(question_id, db) is None:
            raise HTTPException(404, '题目不存在')

    # 仅当 stu_id 有值时传入，避免 None 被序列化为空字符串导致 AI 服务 422
    params = {"question_id": question_id}
    if do_stu_answer:
        params["do_stu_answer"] = do_stu_answer
    if stu_id:
        params["stu_id"] = stu_id

    async with httpx.AsyncClient(trust_env=False, timeout=120.0) as client:
        resp = await client.post(
            f"{settings.AI_SERVICE_URL}/analysis/question",
            headers=_ai_headers(),
            params=params,
        )
        return resp.json()


@router.post("/analysis/stuck_extract")
async def stuck_extract(request: Request, current_user: dict = Depends(get_current_user)):
    """卡点提炼 — 做题问答会话 → 候选卡点（确认制：只出候选不落库，用户确认后走 POST /api/stuck-points）

    服务端按登录身份查该知识点已有的未解决卡点注入 existing_points（防重复提炼），
    客户端传入的同名字段一律覆盖。ai 侧失败安静降级为空候选，不打扰刷题。
    """
    body = await request.json()
    body["existing_points"] = []
    kg_node_name = body.get("kg_node_name")
    if kg_node_name:
        try:
            from sqlalchemy import select
            from app.core.database import async_session
            from app.models.consolidation import StuckPoint

            async with async_session() as db:
                rows = await db.execute(
                    select(StuckPoint.description)
                    .where(
                        StuckPoint.stu_id == current_user["id"],
                        StuckPoint.kg_node_name == kg_node_name,
                        StuckPoint.status == "open",
                    )
                    .limit(20)
                )
                body["existing_points"] = [r for r in rows.scalars().all()]
        except Exception as e:
            # 已有卡点是防重复的辅助信号，查询失败不阻断提炼
            logging.getLogger(__name__).warning(f"[AI Gateway] 已有卡点查询失败: {e}")

    try:
        async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
            resp = await client.post(
                f"{settings.AI_SERVICE_URL}/analysis/stuck_extract",
                headers=_ai_headers(),
                json=body,
            )
            return resp.json()
    except Exception as e:
        logging.getLogger(__name__).warning(f"[AI Gateway] 卡点提炼转发失败: {e}")
        return {"stuck_points": []}
