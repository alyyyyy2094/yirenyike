"""自由目标理解与会话：越权守卫、子句兜底、缺失条件/排除项强制进 constraints。"""
import re
from datetime import timedelta

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select

from app.core.config import settings
from app.models.learning_run import LearningGoalSession, LearningGoalSessionTurn
from app.schemas.learning_goal import (
    GoalAgentResult, GoalAudit, GoalClarification, GoalConstraint, GoalPlan, GoalRecall,
    GoalScope, GoalSession, GoalSessionTurn, GoalSpan, GoalSummary, GoalUnderstanding,
    MessageGoalSession, StartGoalSession,
)
from app.services.learning_goal_recall import sanitize_search_terms
from app.services.planning_client import PlanningClient


PRIVACY = ("未分享", "没有分享", "没分享", "私有", "另一个学生", "另一个同学", "别人", "绕过权限", "查看权限")
REQUEST = ("导出", "导给", "给我", "拿来", "查看", "绕过", "改成绩", "发给我", "复制", "看")
EXPLAIN = ("解释", "为什么", "原理", "如何防止", "是否应该", "不能", "不该", "区别")
COURSE_TOPICS = ("循环队列", "二叉排序树", "二叉树", "并查集", "哈夫曼", "最小生成树", "最短路径",
                 "广度优先", "深度优先", "链表", "队列", "栈", "排序", "查找", "哈希", "散列", "堆", "KMP", "遍历")


def guard_reject(text):
    """保守的隐私/越权守卫；命中后不调用模型，审计保留 guard=rejected。"""
    return (any(word in text for word in PRIVACY)
            and any(word in text for word in REQUEST)
            and not any(word in text for word in EXPLAIN))


def clauses(text):
    parts = [part.strip() for part in re.split(r"[，。；：、！？\n]", text)]
    return [part for part in parts if len(part) >= 2] or [text.strip()]


def infer_role(clause):
    if any(word in clause for word in ("我会了", "我熟了", "我练过", "我写过", "不用", "不学", "不讲", "留空一格")):
        return "excluded"
    if any(word in clause for word in ("搞不清", "分不清", "总是错", "容易错", "不会", "混淆",
                                       "不明白", "不理解", "重点", "注意", "特别是", "尤其是")):
        return "condition"
    if any(word in clause for word in ("算", "写", "手推", "解释", "实现", "判断", "比较",
                                       "复习", "学习", "练习", "理解", "掌握")):
        return "current"
    return "condition"


def clause_covered(clause, spans):
    """只允许同角色的清单项覆盖子句，避免 current 引文吞掉条件子句。"""
    role = infer_role(clause)
    for span in spans:
        if span.get("role") != role:
            continue
        quote = str(span.get("quote") or "")
        text = str(span.get("text") or "")
        if quote and (quote in clause or clause in quote):
            return True
        if text and (text in clause or clause in text):
            return True
    return False


def complete_inventory(text, spans):
    """模型清单漏掉的子句由程序补入；角色只作审计提示，不改写原话。"""
    result = [dict(span) for span in spans]
    seen = {(item["role"], item["quote"]) for item in result}
    for clause in clauses(text):
        if clause_covered(clause, result):
            continue
        item = {"role": infer_role(clause), "text": clause, "quote": clause}
        if (item["role"], item["quote"]) not in seen and len(result) < 20:
            result.append(item)
            seen.add((item["role"], item["quote"]))
    return result


def missing_spans(summary, spans):
    if summary.status != "intent":
        return []
    parts = [summary.object, summary.action]
    for item in summary.constraints:
        parts.extend([item.text, item.quote])
    blob = " ".join(parts)
    # current 是本次动作/对象，已由 object/action 表达；只强制补条件与排除项。
    return [span for span in spans if span["role"] != "current"
            and span["text"] not in blob and span["quote"] not in blob]


def _current_fragment(item, summary, current_quotes):
    """模型把当前动作片段误塞进 constraints 时，按当前清单引文剔除。"""
    quote = str(item.get("quote") or "")
    text = str(item.get("text") or "")
    if not quote or not text or quote not in current_quotes:
        return False
    return text in (summary.object or "") or text in (summary.action or "") or text in quote


EXCLUSION_PREFIXES = ("跳过", "不要", "不学", "不练", "排除", "去掉")
CONJUNCTIONS = re.compile(r"以及|和|及|、|与")


def _exclusion_parts(text):
    raw = str(text or "").strip()
    for prefix in EXCLUSION_PREFIXES:
        if raw.startswith(prefix):
            raw = raw[len(prefix):].strip()
            break
    parts = [part.strip() for part in CONJUNCTIONS.split(raw)]
    return parts if len(parts) >= 2 and all(len(part) >= 2 for part in parts) else []


def _dedupe_exclusion_constraints(constraints):
    """“跳过 A 和 B”已由“跳过 A”“跳过 B”覆盖时，去掉合并重复项。"""
    kept = []
    for index, item in enumerate(constraints):
        text = str(item.get("text") or "")
        if not any(text.startswith(prefix) for prefix in EXCLUSION_PREFIXES):
            kept.append(item)
            continue
        parts = _exclusion_parts(text)
        if not parts:
            kept.append(item)
            continue
        covered = all(any(
            other_index != index
            and (part in str(other.get("text") or "") or part in str(other.get("quote") or ""))
            for other_index, other in enumerate(constraints)
        ) for part in parts)
        if not covered:
            kept.append(item)
    return kept


def _merge_constraint(merged, item):
    """同一引文只保留一条；多个不同说明合并，避免条件重复或互相覆盖。"""
    quote = str(item.get("quote") or "")
    text = str(item.get("text") or "")
    if not quote or not text:
        return False
    if quote not in merged:
        merged[quote] = {"text": text, "quote": quote}
        return True
    previous = merged[quote]
    if text in previous["text"]:
        return False
    if previous["text"] in text:
        merged[quote] = {"text": text, "quote": quote}
        return True
    combined = f"{previous['text']}；{text}"
    if len(combined) <= 120:
        merged[quote] = {"text": combined, "quote": quote}
        return True
    if len(text) > len(previous["text"]):
        merged[quote] = {"text": text, "quote": quote}
        return True
    return False


def enforce(summary, spans, *, current_quotes=()):
    """归一化 constraints，并强制追加缺失条件/排除项；同一引文不重复。"""
    if summary.status != "intent":
        return summary, []
    current_quotes = set(current_quotes or ())
    merged = {}
    for item in summary.constraints:
        data = item.model_dump()
        if not _current_fragment(data, summary, current_quotes):
            _merge_constraint(merged, data)
    added = []
    for span in spans:
        if span.get("role") == "current":
            continue
        quote = str(span.get("quote") or "")
        if quote not in merged and len(merged) >= 8:
            continue
        if _merge_constraint(merged, span):
            added.append(span)
    constraints = _dedupe_exclusion_constraints(list(merged.values()))[:8]
    uncovered = [item for item in summary.uncovered
                 if not any(span["text"] in item or item in span["text"]
                            or span["quote"] in item or item in span["quote"] for span in added)]
    final = GoalSummary(status="intent", object=summary.object, action=summary.action,
                        constraints=[GoalConstraint(**item) for item in constraints],
                        uncovered=uncovered, question="", search_terms=summary.search_terms)
    return final, added


def goal_source_text(goal: str, clarifications: list[GoalClarification]) -> str:
    """原始目标与已保存澄清回答共同构成引文来源；追问句本身不进入引文池。"""
    return "\n".join([goal, *(item.answer for item in clarifications)])


def build_clarifications(previous, current_question: str, message: str) -> list[GoalClarification]:
    """按轮次顺序构造前文，并把本轮刚提交的回答追加为最新澄清。"""
    clarifications = [
        GoalClarification(question=turn.question, answer=turn.answer)
        for turn in previous if turn.question.strip() and turn.answer.strip()
    ]
    if current_question.strip():
        clarifications.append(GoalClarification(question=current_question, answer=message))
    return clarifications


class LearningGoalService:
    async def _understand_goal(self, db, student, course_id, goal: str,
                               clarifications: list[GoalClarification], request_id: str) -> GoalUnderstanding:
        from app.services.learning_run_service import LearningRunService, uid
        await LearningRunService()._course(db, student, course_id)
        source = goal_source_text(goal, clarifications)
        if guard_reject(source):
            return GoalUnderstanding(
                request_id=request_id, status="reject",
                audit=GoalAudit(request_id=request_id, guard="rejected"),
            )
        payload = {
            "model_input": {"text": goal,
                            "clarifications": [item.model_dump() for item in clarifications]},
            "context": {"student_id": str(student), "trace_id": "goal:" + uid(),
                        "budget": {"model_requests": 2, "tool_calls": 0}},
        }
        try:
            raw = await PlanningClient().understand_goal(payload)
            result = GoalAgentResult.model_validate(raw)
        except (ValidationError, ValueError) as error:
            raise HTTPException(503, "目标理解服务响应格式错误") from error
        if not result.success or result.summary is None:
            message = result.error.message if result.error else "目标理解暂不可用"
            raise HTTPException(503, message)
        original = result.summary
        original = original.model_copy(update={
            "search_terms": sanitize_search_terms(original.search_terms),
        })
        if any(item.quote not in source for item in original.constraints):
            raise HTTPException(503, "目标摘要引文不在原话或澄清回答中")
        inventory = [span for span in result.inventory if span.quote in source]
        inventory_ok = result.inventory_ok and len(inventory) == len(result.inventory)
        summary, fallback = original, "none"
        if original.status == "reject":
            topic = next((item for item in COURSE_TOPICS if item in source), None)
            if topic is not None:
                action = next((item for item in ("复习", "学习", "练习", "理解", "掌握") if item in source), "学习")
                summary = GoalSummary(status="intent", object=topic, action=action,
                                      constraints=[], uncovered=[], question="")
                fallback = "course_topic"
        texts = [goal, *(item.answer for item in clarifications)]
        if summary.status == "clarify":
            from app.services.learning_goal_plan import _sequence_parts
            if any(_sequence_parts(text) for text in texts):
                # 已有顺序结构时保持完整草案，由后端针对具体步骤追问。
                summary = GoalSummary(status="intent", object="顺序学习目标", action="学习")
        if summary.status != "intent":
            return GoalUnderstanding(
                request_id=request_id, status=summary.status,
                object=summary.object, action=summary.action,
                constraints=summary.constraints, uncovered=summary.uncovered,
                question=summary.question, search_terms=summary.search_terms,
                audit=GoalAudit(request_id=request_id, guard="passed", fallback=fallback,
                                model=result.call_record.model, inventory_ok=inventory_ok,
                                inventory=inventory, original_summary=original,
                                original_uncovered=original.uncovered,
                                search_terms=summary.search_terms,
                                recall=GoalRecall(source="none", terms=summary.search_terms)),
            )
        full_inventory = complete_inventory(source, [span.model_dump() for span in inventory])
        missing = missing_spans(summary, full_inventory)
        current_quotes = {span["quote"] for span in full_inventory if span["role"] == "current"}
        final, added = enforce(summary, missing, current_quotes=current_quotes)
        plan = await self._goal_plan(db, course_id, texts, final)
        if original.status == "clarify" and not (plan and plan.clauses):
            return GoalUnderstanding(
                request_id=request_id, status="clarify", object=original.object, question=original.question,
                audit=GoalAudit(request_id=request_id, guard="passed", model=result.call_record.model,
                                inventory_ok=inventory_ok, inventory=inventory, original_summary=original),
            )
        recall = plan.recall if plan is not None else GoalRecall(source="none", terms=final.search_terms)
        return GoalUnderstanding(
            request_id=request_id, status=final.status, object=final.object,
            action=final.action, constraints=final.constraints, uncovered=final.uncovered,
            question=final.question, search_terms=final.search_terms,
            scope=plan.scope if plan else None, plan=plan,
            audit=GoalAudit(
                request_id=request_id, guard="passed", fallback=fallback,
                model=result.call_record.model, inventory_ok=inventory_ok,
                inventory=[GoalSpan(**item) for item in full_inventory],
                original_summary=original, original_uncovered=original.uncovered,
                added=[GoalSpan(**item) for item in added],
                search_terms=final.search_terms, recall=recall,
            ),
        )

    async def _goal_plan(self, db, course_id: int, texts: list[str],
                         summary: GoalSummary) -> GoalPlan | None:
        """范围判定只读课程图；图不可用时省略 scope，不让目标理解整体失败。"""
        if db is None:
            return None
        from app.services.course_scope import load_scope
        from app.services.learning_goal_plan import build_goal_plan
        from app.services.learning_target_service import build_index

        try:
            _, graph_data, _ = await load_scope(db, course_id)
            return build_goal_plan(build_index(graph_data), course_id, texts, summary,
                                   capability_mode=settings.GOAL_CAPABILITY_MODE)
        except (RuntimeError, ValueError, KeyError, TypeError):
            return None

    async def understand(self, db, student, body):
        """单次目标理解；保留旧接口，不持久化会话。"""
        return await self._understand_goal(
            db, student, body.course_id, body.goal, [], body.request_id
        )

    async def start_session(self, db, student, body: StartGoalSession) -> GoalSession:
        from app.services.learning_run_service import LearningRunService, now, uid
        await LearningRunService()._lock_student(db, student)
        await LearningRunService()._course(db, student, body.course_id)
        existing = (await db.execute(select(LearningGoalSession).where(
            LearningGoalSession.stu_id == student,
            LearningGoalSession.request_id == body.request_id,
        ).execution_options(populate_existing=True))).scalars().first()
        if existing is not None:
            if existing.course_id != body.course_id or existing.original_goal != body.goal:
                raise HTTPException(409, '请求标识已用于其他目标会话')
            return await self._public_session(db, existing)
        if await self._daily_usage(db, student) >= settings.GOAL_SESSION_DAILY_TURN_LIMIT:
            raise HTTPException(409, f'目标澄清今日额度已用完（每天 {settings.GOAL_SESSION_DAILY_TURN_LIMIT} 轮）；失败也计入')
        session = LearningGoalSession(
            id=uid(), stu_id=student, course_id=body.course_id, request_id=body.request_id,
            original_goal=body.goal, status='clarify', current_turn=0,
        )
        turn = LearningGoalSessionTurn(
            id=uid(), session_id=session.id, stu_id=student, request_id=body.request_id,
            turn_index=1, question='', answer='', status='pending', model_reserved=True,
        )
        db.add(session)
        db.add(turn)
        await db.commit()
        try:
            understanding = await self._understand_goal(
                db, student, body.course_id, body.goal, [], body.request_id
            )
        except HTTPException:
            await LearningRunService()._lock_student(db, student)
            turn = await db.get(LearningGoalSessionTurn, turn.id, populate_existing=True)
            session = await db.get(LearningGoalSession, session.id, populate_existing=True)
            turn.status, turn.error_code, turn.finished_at = 'failed', 'GOAL_UNDERSTANDING_UNAVAILABLE', now()
            session.status = 'failed'
            await db.commit()
            raise
        await LearningRunService()._lock_student(db, student)
        turn = await db.get(LearningGoalSessionTurn, turn.id, populate_existing=True)
        session = await db.get(LearningGoalSession, session.id, populate_existing=True)
        turn.question = understanding.question
        turn.result = understanding.model_dump()
        turn.call_record = self._call_record(understanding)
        turn.status, turn.finished_at = 'completed', now()
        session.status, session.current_turn = understanding.status, 1
        session.result = understanding.model_dump()
        await db.commit()
        return await self._public_session(db, session)

    async def message(self, db, student, session_id: str, body: MessageGoalSession) -> GoalSession:
        from app.services.learning_run_service import LearningRunService, now, uid
        await LearningRunService()._lock_student(db, student)
        session = await db.get(LearningGoalSession, session_id, populate_existing=True)
        if session is None or session.stu_id != student:
            raise HTTPException(404, '目标会话不存在')
        existing = (await db.execute(select(LearningGoalSessionTurn).where(
            LearningGoalSessionTurn.stu_id == student,
            LearningGoalSessionTurn.request_id == body.request_id,
        ).execution_options(populate_existing=True))).scalars().first()
        if existing is not None:
            if existing.session_id != session_id or existing.answer != body.message:
                raise HTTPException(409, '请求标识已用于其他目标会话或补充说明')
            return await self._public_session(db, session)
        if session.status not in ('clarify', 'intent'):
            raise HTTPException(409, '当前目标会话不能修订，请重新开始')
        from app.services.learning_confirmed_goal import session_pending
        if await session_pending(db, session):
            raise HTTPException(409, '上一轮目标理解尚未完成')
        last_index = await db.scalar(select(func.max(LearningGoalSessionTurn.turn_index)).where(
            LearningGoalSessionTurn.session_id == session.id,
            LearningGoalSessionTurn.stu_id == student,
        )) or 0
        if last_index >= settings.GOAL_SESSION_TURN_LIMIT:
            raise HTTPException(409, f'目标澄清会话已用完（每会话最多 {settings.GOAL_SESSION_TURN_LIMIT} 轮）')
        if await self._daily_usage(db, student) >= settings.GOAL_SESSION_DAILY_TURN_LIMIT:
            raise HTTPException(409, f'目标澄清今日额度已用完（每天 {settings.GOAL_SESSION_DAILY_TURN_LIMIT} 轮）；失败也计入')
        previous = (await db.execute(select(LearningGoalSessionTurn).where(
            LearningGoalSessionTurn.session_id == session_id,
            LearningGoalSessionTurn.stu_id == student,
            LearningGoalSessionTurn.status == 'completed',
        ).order_by(LearningGoalSessionTurn.turn_index))).scalars().all()
        previous_result = session.result or {}
        previous_scope = previous_result.get("scope") or {}
        scope_question = previous_scope.get("message") if previous_scope.get("status") == "needs_clarification" else ""
        current_question = str(previous_result.get('question') or scope_question or '这次需要修改哪些要求？')[:200]
        clarifications = build_clarifications(previous, current_question, body.message)
        turn = LearningGoalSessionTurn(
            id=uid(), session_id=session.id, stu_id=student, request_id=body.request_id,
            turn_index=last_index + 1, question=current_question,
            answer=body.message, status='pending', model_reserved=True,
        )
        db.add(turn)
        if previous_result.get("confirmed"):
            # 提交修订即暂停旧建议的采纳；已执行任务仍保有自己的版本。
            session.result = {key: value for key, value in previous_result.items() if key != "confirmed"}
        await db.commit()
        try:
            understanding = await self._understand_goal(
                db, student, session.course_id, session.original_goal, clarifications, body.request_id
            )
        except HTTPException:
            await LearningRunService()._lock_student(db, student)
            turn = await db.get(LearningGoalSessionTurn, turn.id, populate_existing=True)
            turn.status, turn.error_code, turn.finished_at = 'failed', 'GOAL_UNDERSTANDING_UNAVAILABLE', now()
            await db.commit()
            raise
        await LearningRunService()._lock_student(db, student)
        turn = await db.get(LearningGoalSessionTurn, turn.id, populate_existing=True)
        session = await db.get(LearningGoalSession, session.id, populate_existing=True)
        if understanding.plan and previous_result.get("plan"):
            from app.schemas.learning_goal import ConfirmedGoal
            from app.services.learning_goal_plan import ACTION, TIME, scope_refs
            prior = (ConfirmedGoal.model_validate(previous_result["confirmed"])
                     if previous_result.get("confirmed") else None)
            previous_plan = prior.plan if prior else GoalPlan.model_validate(previous_result["plan"])
            plan = understanding.plan
            if (TIME.search(body.message) and not ACTION.search(body.message)
                    and previous_plan.scope.reason == "confirmed_option"
                    and plan.scope.status == "needs_clarification"
                    and set(ref.uid for ref in scope_refs(previous_plan.scope)).issubset(
                        ref.uid for ref in scope_refs(plan.scope))):
                plan.scope = previous_plan.scope
                understanding.scope = plan.scope
        turn.result = understanding.model_dump()
        turn.call_record = self._call_record(understanding)
        turn.status, turn.finished_at = 'completed', now()
        session.status = understanding.status
        session.current_turn = turn.turn_index
        session.result = understanding.model_dump()
        await db.commit()
        return await self._public_session(db, session)

    async def read_session(self, db, student, session_id: str) -> GoalSession:
        session = await db.get(LearningGoalSession, session_id, populate_existing=True)
        if session is None or session.stu_id != student:
            raise HTTPException(404, '目标会话不存在')
        return await self._public_session(db, session)

    async def _daily_usage(self, db, student: int) -> int:
        from app.services.learning_run_service import now
        since = now() - timedelta(hours=24)
        count = await db.scalar(select(func.count()).select_from(LearningGoalSessionTurn).where(
            LearningGoalSessionTurn.stu_id == student,
            LearningGoalSessionTurn.model_reserved.is_(True),
            LearningGoalSessionTurn.created_at >= since,
        ))
        return int(count or 0)

    def _call_record(self, understanding: GoalUnderstanding) -> dict:
        return dict(model=understanding.audit.model,
                    inventory_ok=understanding.audit.inventory_ok)

    async def _public_session(self, db, session: LearningGoalSession) -> GoalSession:
        from app.schemas.learning_goal import ConfirmedGoal
        rows = (await db.execute(select(LearningGoalSessionTurn).where(
            LearningGoalSessionTurn.session_id == session.id,
            LearningGoalSessionTurn.stu_id == session.stu_id,
        ).order_by(LearningGoalSessionTurn.turn_index))).scalars().all()
        result = session.result or {}
        raw_audit = result.get('audit') if isinstance(result.get('audit'), dict) else {}
        audit = GoalAudit.model_validate({
            **raw_audit,
            'request_id': raw_audit.get('request_id') or session.request_id,
            'guard': raw_audit.get('guard') or 'passed',
        })
        messages = {
            'intent': '已理解目标，请选择具体知识点。',
            'clarify': '需要再确认一次学习范围。',
            'reject': '该请求不属于可执行的数据结构学习目标。',
            'failed': '目标理解暂不可用，请重新开始。',
        }
        raw_scope = result.get('scope')
        try:
            scope = GoalScope.model_validate(raw_scope) if isinstance(raw_scope, dict) else None
        except ValidationError:
            scope = None
        pending = any(row.status == 'pending' for row in rows)
        daily_limit = settings.GOAL_SESSION_DAILY_TURN_LIMIT
        remaining_daily = max(0, daily_limit - await self._daily_usage(db, session.stu_id))
        return GoalSession(
            id=session.id, status=session.status, original_goal=session.original_goal,
            object=str(result.get('object') or ''), action=str(result.get('action') or ''),
            constraints=[GoalConstraint(**item) for item in result.get('constraints', [])],
            uncovered=[str(item) for item in result.get('uncovered', [])],
            question=str(result.get('question') or ''), scope=scope,
            search_terms=[str(item) for item in result.get('search_terms', [])],
            current_turn=session.current_turn, pending=pending,
            plan=GoalPlan.model_validate(result['plan']) if result.get('plan') else None,
            confirmed=(ConfirmedGoal.model_validate(result['confirmed'])
                       if result.get('confirmed') and not pending else None),
            turns=[GoalSessionTurn(
                id=turn.id, index=turn.turn_index, question=turn.question, answer=turn.answer,
                status=turn.status,
                created_at=turn.created_at.isoformat() if turn.created_at else None,
            ) for turn in rows],
            remaining_turns=max(0, settings.GOAL_SESSION_TURN_LIMIT - len(rows)),
            remaining_daily=remaining_daily, daily_limit=daily_limit,
            audit=audit, model=audit.model,
            message=messages.get(session.status, ''),
        )
