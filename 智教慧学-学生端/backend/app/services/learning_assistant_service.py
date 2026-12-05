"""有界 Agent 工具循环；仅生成已核验入口，不代替任务控制器与学习账本。"""
from app.core.unit_of_work import commit_or_flush, reset_session_after_error
import asyncio
from datetime import datetime, timedelta, timezone
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.models.consolidation import UserPreference
from app.models.learning_receipt import LearningReceipt
from app.models.learning_run import LearningRun
from app.services.course_scope import load_scope
from app.services.learning_catalog import digest
from app.services.learning_receipt_service import LearningReceiptService
from app.services.learning_run_service import LearningRunService
from app.services.subject_adapters import subject_for_course_name
from app.services.learning_target_service import build_index, direct_sections
from app.services.learning_tool_registry import REGISTRY, execute_tool, guard_independent
from app.services.planning_client import PlanningClient

KIND = "assistant"
MODEL_LIMIT = 4
TOOL_LIMIT = 6
TURN_TIMEOUT = 100
CHOICE_TIMEOUT = 35
FINAL_TIME_RESERVE = 25
CLOSE_TIMEOUT = 10


async def bind_scope(db, student, course_id, section_uid):
    course = await LearningRunService()._course(db, student, course_id)
    try:
        _, graph, _ = await load_scope(db, course_id)
    except (ValueError, RuntimeError, TimeoutError):
        raise HTTPException(503, "课程图谱暂不可读，未执行本次模型或工具选择") from None
    index = build_index(graph)
    sections = [s for s in index.sections.values() if s.get("uid") == section_uid]
    if len(sections) != 1 or sum(n.get("uid") == section_uid for n in graph.get("nodes", [])) != 1:
        raise HTTPException(404, "找不到唯一的课程小节")
    section = sections[0]
    nodes = {str(n["uid"]) for n in graph.get("nodes", []) if n.get("uid") and
             any(s.get("uid") == section_uid for s in direct_sections(index, n))}
    nodes.add(section_uid)
    return dict(course_id=course_id, course_name=course.course_name, kg_id=course.kg_id,
                section_uid=section_uid, section_name=section["name"], node_uids=sorted(nodes),
                graph_version=digest(graph), subject_id=subject_for_course_name(course.course_name))


def _result(row):
    result = row.result.copy()
    binding = row.context.get("binding") or {}
    result.update({key: binding.get(key) for key in ("course_id", "section_uid", "section_name")})
    if result.get("status") == "running" and datetime.now(timezone.utc).replace(tzinfo=None) - row.created_at > timedelta(minutes=3):
        result.update(status="interrupted", message="请求已中断，已查记录保留；请使用新请求号重试，不会自动重复模型请求。")
    return result


async def _owned(db, student, request_id):
    row = await db.get(LearningReceipt, (student, request_id), populate_existing=True)
    if row is None or row.kind != KIND:
        raise HTTPException(404, "学习建议不存在或不可访问")
    return row


async def actions_for(db, student, binding, name, arguments, value):
    actions = []
    if name == "list_resumable_runs":
        for item in value.get("runs", []):
            run = await db.scalar(select(LearningRun).where(LearningRun.id == item["id"],
                LearningRun.stu_id == student, LearningRun.course_id == binding["course_id"],
                LearningRun.kg_id == binding["kg_id"], LearningRun.node_uid.in_(binding["node_uids"])))
            if run is not None and run.status in ("active", "paused", "awaiting_confirmation"):
                mode = item.get("next_activity_mode")
                actions.append(dict(kind="resume", label="继续独立验证" if mode == "independent_check" else "继续原任务",
                    run_id=run.id, run_version=run.version, route=dict(path="/student/plan", query=dict(task=run.id))))
    if name == "resolve_learning_target":
        for candidate in value.get("candidates", []):
            ready = candidate["readiness"]
            if candidate["node_uid"] in binding["node_uids"] and ready["can_study"]:
                actions.append(dict(kind="task", label="安排学习与练习" if ready["can_practice"] else "查看可学内容与缺口",
                    route=dict(path="/student/plan", query=dict(course_id=str(binding["course_id"]),
                        section_uid=binding["section_uid"], capability_id=candidate.get("capability_id") or "")),
                    readiness=ready))
    if name == "simulate_example" and arguments.get("mode") == "practice" and "question" in value:
        actions.append(dict(kind="probe", label="做一道不计分检查", question=value, arguments=arguments.copy()))
    for action in actions:
        action["id"] = digest(dict(binding=binding, action=action))
        action["tool"] = name
    return actions


class LearningAssistantService:
    async def read(self, db, student, request_id):
        row = await _owned(db, student, request_id)
        await guard_independent(db, student, row.context["binding"]["course_id"])
        probes = (await db.scalars(select(LearningReceipt).where(
            LearningReceipt.stu_id == student, LearningReceipt.kind == "assistant_probe",
            LearningReceipt.context["assistant_turn_id"].as_string() == request_id,
        ).order_by(LearningReceipt.created_at.desc()).limit(20))).all()
        result = _result(row)
        if probes:
            result["probes"] = [dict(probe.result, id=probe.request_id,
                action_id=probe.context["action_id"]) for probe in reversed(probes)]
        return result

    async def ask(self, db, student, body):
        receipts = LearningReceiptService()
        row, fingerprint = await receipts._begin(db, student, body.request_id, KIND, body.model_dump())
        if row is not None:
            return _result(row)
        binding = await bind_scope(db, student, body.course_id, body.section_uid)
        await guard_independent(db, student, body.course_id)
        preference = await db.get(UserPreference, student)
        if preference is not None and preference.personalization is False:
            raise HTTPException(409, "个性化已关闭，本入口不会向模型发送个人学情；可继续使用原课程与练习功能。")
        observations = []
        if body.previous_probe:
            probe = await db.get(LearningReceipt, (student, body.previous_probe))
            if probe is None or probe.kind != "assistant_probe" or any(
                probe.context.get(k) != binding[k] for k in ("course_id", "kg_id", "section_uid", "graph_version")):
                raise HTTPException(404, "找不到本小节本人已提交的检查结果")
            observations.append(dict(tool="submitted_probe", arguments={}, result=dict(
                question=probe.result["question"], correct=probe.result["feedback"]["correct"], counted=False)))
        row = LearningReceipt(stu_id=student, request_id=body.request_id, kind=KIND, fingerprint=fingerprint,
            context=dict(binding=binding, question=body.question, model_requests=0, actions=[], observations=observations),
            effects=dict(agent="pending"), result=dict(id=body.request_id, status="running", message="正在查证据并选择工具",
                trace=[], actions=[], selected_action_id=None, model_requests=0, tool_calls=0))
        db.add(row)
        await commit_or_flush(db)
        try:
            await asyncio.wait_for(self._loop(db, student, row), timeout=TURN_TIMEOUT)
        except TimeoutError:
            await reset_session_after_error(db)
            row = await _owned(db, student, body.request_id)
            try:
                await asyncio.wait_for(self._close_bounded(db, student, row, "time_budget"), timeout=CLOSE_TIMEOUT)
            except Exception:
                await reset_session_after_error(db)
                row = await _owned(db, student, body.request_id)
                row.result = dict(row.result, status="failed", actions=[], selected_action_id=None, message="本次查询已超时，当前没有可重新核验的学习动作；已查记录保留。",
                                  close_reason="time_budget", gaps=["最终整理及当前可执行入口未完成"])
                row.effects = dict(agent="blocked")
                await commit_or_flush(db)
        except Exception as error:
            await reset_session_after_error(db)
            row = await _owned(db, student, body.request_id)
            message = error.detail if isinstance(error, HTTPException) and isinstance(error.detail, str) else "工具建议暂未完成；已查记录保留，请稍后用新请求号重试。"
            row.result = dict(row.result, status="failed", message=message, actions=[], selected_action_id=None)
            row.effects = dict(agent="blocked")
            await commit_or_flush(db)
        return _result(row)

    async def _loop(self, db, student, row):
        client = PlanningClient()
        deadline = monotonic() + TURN_TIMEOUT
        for step in range(1, MODEL_LIMIT + 1):
            await LearningReceiptService()._lock(db, student)
            row.context = dict(row.context, model_requests=step)
            row.result = dict(row.result, model_requests=step)
            await commit_or_flush(db)  # 先预留次数；失败和发送状态未知不能自动补发。
            ctx = row.context
            preference = await db.get(UserPreference, student, populate_existing=True)
            if preference is not None and preference.personalization is False:
                raise HTTPException(409, "个性化已关闭，已停止后续模型请求")
            if ctx["binding"] != await bind_scope(db, student, ctx["binding"]["course_id"], ctx["binding"]["section_uid"]):
                raise HTTPException(409, "课程图谱已变化，请重新查询")
            finalize_only = (step == MODEL_LIMIT or len(ctx["observations"]) >= TOOL_LIMIT or
                             deadline - monotonic() <= CHOICE_TIMEOUT + FINAL_TIME_RESERVE)
            submitted = next((o["result"] for o in ctx["observations"] if o["tool"] == "submitted_probe"), None)
            tools = [] if finalize_only else [tool.manifest(assistant=True, binding=ctx["binding"]) for tool in REGISTRY.values()
                                              if not (submitted is not None and tool.name == "simulate_example")]
            try:
                decision = await client.choose_learning_tool(dict(context=dict(student_id=str(student), trace_id=uuid4().hex, step=step,
                    finalize_only=finalize_only), question=ctx["question"], binding=ctx["binding"],
                    tools=tools,
                    observations=ctx["observations"], actions=[{k: v for k, v in a.items() if k != "arguments"} for a in ctx["actions"]]))
            except HTTPException as error:
                if not finalize_only or error.status_code != 503:
                    raise
                await self._close_bounded(db, student, row, "summary_unavailable")
                return
            if ctx["binding"] != await bind_scope(db, student, ctx["binding"]["course_id"], ctx["binding"]["section_uid"]):
                raise HTTPException(409, "模型返回时课程图谱已变化，未执行该建议")
            if not decision.get("success"):
                if finalize_only:
                    reason = "model_budget" if (decision.get("error") or {}).get("code") == "FINALIZATION_REQUIRED" else "summary_unavailable"
                    await self._close_bounded(db, student, row, reason)
                    return
                raise HTTPException(503, str((decision.get("error") or {}).get("message") or "工具选择模型暂不可用"))
            choice = decision.get("decision") or {}
            if finalize_only and choice.get("kind") != "finish":
                await self._close_bounded(db, student, row, "model_budget")
                return
            if choice.get("kind") == "finish":
                if not any(o["tool"] == "read_learning_evidence" for o in ctx["observations"]):
                    raise HTTPException(422, "尚未读取本人证据，不能生成个性化建议")
                selected = choice.get("action_id")
                if selected not in (None, *(a["id"] for a in ctx["actions"])):
                    raise HTTPException(422, "建议引用了未经核验的动作")
                summary = choice.get("summary")
                if not isinstance(summary, str) or not summary.strip() or len(summary) > 500:
                    raise HTTPException(422, "建议说明格式不合法")
                if any(a["kind"] == "probe" for a in ctx["actions"]):
                    # 模型可能在自由说明中顺带说出小测结论；未作答检查使用固定邀请，避免提前剧透。
                    summary = "已核对本小节的个人学习证据。先完成下方不计分检查，再根据作答安排下一步；它不能代替正式练习或独立验证。"
                elif submitted is not None:
                    # 检查结论来自本人规则回执；不让自由说明覆盖它或把它说成任务通过。
                    summary = ("本次不计分检查预测正确。" if submitted["correct"] else "本次不计分检查预测仍需调整，建议先补学相关步骤。")
                    summary += ("可使用下方已核验入口继续正式学习；仍需完成原任务的练习和独立验证。" if ctx["actions"] else
                                "当前尚未取得正式学习入口，需要继续核对课程资源；本次检查不代表掌握或通过。")
                row.result = dict(row.result, status="completed", message=summary, actions=ctx["actions"], selected_action_id=selected,
                                  close_reason="model", gaps=[])
                row.effects = dict(agent="success")
                await commit_or_flush(db)
                return
            name, arguments = choice.get("tool"), choice.get("arguments", {})
            if choice.get("kind") != "tool" or name not in REGISTRY or not isinstance(arguments, dict):
                raise HTTPException(422, "模型返回了无效工具选择")
            if name not in {tool["name"] for tool in tools}:
                raise HTTPException(422, "模型选择了本轮未开放的工具；已提交检查不能反复出同类小测")
            if len(ctx["observations"]) >= TOOL_LIMIT:
                raise HTTPException(409, "工具调用预算已用完")
            if not any(o["tool"] == "read_learning_evidence" for o in ctx["observations"]) and name != "read_learning_evidence":
                raise HTTPException(422, "必须先查询本人学习证据")
            if any(o["tool"] == name and o["arguments"] == arguments for o in ctx["observations"]):
                raise HTTPException(409, "相同工具参数不能重复调用")
            if name == "simulate_example" and (arguments.get("prediction") is not None or arguments.get("mode") != "practice"):
                raise HTTPException(422, "Agent 只能提出未作答检查，不能替学生提交答案")
            try:
                value = await execute_tool(name, arguments, db, student, ctx["binding"])
            except ValidationError:
                raise HTTPException(422, "模型工具参数不符合已注册契约") from None
            actions = await actions_for(db, student, ctx["binding"], name, arguments, value)
            observation = dict(tool=name, arguments=arguments, result=value)
            row.context = dict(ctx, observations=[*ctx["observations"], observation], actions=list({a["id"]: a for a in [*ctx["actions"], *actions]}.values())[:15])
            row.result = dict(row.result, trace=[*row.result["trace"], dict(tool=name, arguments=arguments)],
                              tool_calls=len(row.result["trace"]) + 1, actions=row.context["actions"])
            await commit_or_flush(db)
        await self._close_bounded(db, student, row, "model_budget")

    async def _close_bounded(self, db, student, row, reason):
        """预算收尾只保留可重核的旧动作，不调用模型、不补造新题或完成结论。"""
        await LearningReceiptService()._lock(db, student)
        ctx, binding = row.context, row.context["binding"]
        preference = await db.get(UserPreference, student, populate_existing=True)
        if preference is not None and preference.personalization is False:
            raise HTTPException(409, "个性化已关闭，不能继续按旧学情生成建议")
        if binding != await bind_scope(db, student, binding["course_id"], binding["section_uid"]):
            raise HTTPException(409, "课程图谱已变化，不能沿用旧建议")
        await guard_independent(db, student, binding["course_id"])
        if not any(o["tool"] == "read_learning_evidence" for o in ctx["observations"]):
            raise HTTPException(409, "本人学习证据尚未取得，不能形成补练建议")
        fresh = {}
        for observation in ctx["observations"]:
            name = observation["tool"]
            if name not in ("simulate_example", "resolve_learning_target", "list_resumable_runs"):
                continue
            try:
                value = await execute_tool(name, observation["arguments"], db, student, binding)
                candidates = await actions_for(db, student, binding, name, observation["arguments"], value)
                fresh.update({action["id"]: action for action in candidates})
            except HTTPException as error:
                if error.status_code not in (404, 409):
                    raise
        actions = [fresh[action["id"]] for action in ctx["actions"] if action["id"] in fresh]
        if not actions:
            raise HTTPException(409, "查询预算已到限，当前没有可重新核验的检查或任务入口；需要补充证据或核对资源。")
        gaps = ["已达到本次查询的收尾边界，模型最终说明未完整生成。"]
        if not any(o["tool"] == "resolve_learning_target" for o in ctx["observations"]):
            gaps.append("尚未完成正式学习资源核验；检查题不计入掌握度或独立验证。")
        if len(actions) < len(ctx["actions"]):
            gaps.append("部分旧动作的资源或任务状态已有变化，已撤去对应入口。")
        row.context = dict(ctx, actions=actions)
        selected = actions[-1]
        submitted = next((o["result"] for o in ctx["observations"] if o["tool"] == "submitted_probe"), None)
        prefix = "" if submitted is None else ("本次检查预测正确，仍需正式练习核验。" if submitted["correct"] else "本次检查预测仍需调整，请先补学相关步骤。")
        row.result = dict(row.result, status="completed", message=prefix + f"已保留可继续的「{selected['label']}」。" + "".join(gaps),
                          actions=actions, selected_action_id=selected["id"], close_reason=reason, gaps=gaps)
        # 只是程序成功收尾，不能把模型未完成的整理记成模型成功。
        row.effects = dict(agent="not_applicable")
        await commit_or_flush(db)

    async def adopt(self, db, student, request_id, action_id):
        row = await _owned(db, student, request_id)
        if row.result["status"] != "completed":
            raise HTTPException(409, "本次建议尚未完成")
        action = next((a for a in row.context["actions"] if a["id"] == action_id), None)
        if action is None or action["kind"] == "probe":
            raise HTTPException(404, "没有该可执行任务入口")
        binding = row.context["binding"]
        current = await bind_scope(db, student, binding["course_id"], binding["section_uid"])
        if current != binding:
            raise HTTPException(409, "课程图谱已变化，请重新查询学习建议")
        if action["kind"] == "resume":
            run = await LearningRunService()._run(db, student, action["run_id"])
            if run.version != action["run_version"] or run.status not in ("active", "paused", "awaiting_confirmation"):
                raise HTTPException(409, "原任务已变化，请从任务列表续接")
        else:
            value = await execute_tool("resolve_learning_target", dict(course_id=binding["course_id"], node_uid=binding["section_uid"]), db, student, binding)
            if not any(c["readiness"]["can_study"] for c in value.get("candidates", [])):
                raise HTTPException(409, "对应学习资源已不可用")
        return dict(route=action["route"])

    async def probe(self, db, student, request_id, body):
        row = await _owned(db, student, request_id)
        action = next((a for a in row.context["actions"] if a["id"] == body.action_id and a["kind"] == "probe"), None)
        if row.result["status"] != "completed" or action is None:
            raise HTTPException(404, "检查题不存在或尚未就绪")
        binding = row.context["binding"]
        if binding != await bind_scope(db, student, binding["course_id"], binding["section_uid"]):
            raise HTTPException(409, "课程身份已变化，请重新生成检查")
        async def execute(session):
            await guard_independent(session, student, binding["course_id"])
            # 预测由本人的严格请求体提供；不经过 Agent 受限委托通道。
            from app.services.learning_tool_service import ExampleInput, simulate_example
            value = simulate_example(ExampleInput.model_validate(dict(action["arguments"], prediction=body.prediction)))
            # 只保存规则判分的检查回执；不计作正式练习、掌握度或独立验证。
            return dict(feedback=value["feedback"], question=action["question"]["question"], counted=False), dict(grading="success")
        outcome = await LearningReceiptService().atomic(db, student, body.request_id, "assistant_probe",
            dict(parent=request_id, **body.model_dump()), execute,
            context=dict({k: binding[k] for k in ("course_id", "kg_id", "section_uid", "graph_version")},
                         assistant_turn_id=request_id, action_id=body.action_id))
        return dict(outcome["result"], id=body.request_id)
