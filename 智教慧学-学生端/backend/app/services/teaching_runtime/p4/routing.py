"""P4 能力路由与分发：只决定本轮由哪个能力接管。"""
from __future__ import annotations

import re
import time
from typing import Any

from app.core.config import settings
from app.services.learning_tool_topics import topic_from_message as _topic_from_message
from app.services.teaching_runtime.capabilities import FREE_TEXT_OPTION, get_capability, route_capability
from app.services.teaching_runtime.p3.runtime import RuntimeGraphState
from app.services.teaching_runtime.p4.common import (
    _AFTER_ANSWER, _HINT_ONLY, _HINT_REQUEST, _NEXT_PRACTICE, _PLAN_WIDE_HINT, _REUSE_GRAPH,
    drawing_from_wait_prompt as _drawing_from_wait_prompt,
    legacy_wait_capability as _legacy_wait_capability,
)
from app.services.teaching_runtime.p4.decisions import TeachingDecision, WaitDirective
from app.services.teaching_runtime.p4.intent import (
    action_clauses, explicit_action_capability, presentation_request, resumed_request,
)
from app.services.teaching_runtime.p4.preflight import replace_array_in_problem, unweighted_critical_activities
from app.services.teaching_runtime.p4.state import TeachingState, dump_state, set_capability
from app.services.teaching_runtime.p4.turn_context import bound_turn_context, build_turn_context, public_reference


class RoutingMixin:
    @staticmethod
    def _has_started_task(state: RuntimeGraphState) -> bool:
        task_context = state.get("task_context") or {}
        return bool(task_context.get("run_id") and task_context.get("status") in {"active", "paused"})


    async def _resolve_capability(self, turn, state: RuntimeGraphState) -> RuntimeGraphState:
        """在回合边界确定能力；只在切换时清空 capability_state。"""
        if not settings.TEACHING_RUNTIME_CAPABILITIES_ENABLED:
            teaching = TeachingState.model_validate(state["teaching"])
            if teaching.capability != "tutor" or teaching.capability_state:
                set_capability(teaching, "tutor")
                state["teaching"] = dump_state(teaching)
            state.update(capability="tutor", capability_source="disabled",
                         capability_needs_clarification=False)
            return state
        teaching = TeachingState.model_validate(state["teaching"])
        requested = str(state.get("capability") or teaching.capability or "tutor").strip().lower()
        source = str(state.get("capability_source") or "default")
        needs_clarification = False
        route_ms = None
        has_task = self._has_started_task(state)
        message = str(state.get("message") or "")
        if requested == "auto":
            current = teaching.capability if (
                state.get("resume") and teaching.capability not in ("", "auto")) else None
            if current is None:
                await self._event(turn, "route_started")
            route_started = time.monotonic()
            history_rows = await self._recent_chat_turns(turn) if current is None else []
            route_context = None
            protected = False
            knowledge_pack = None
            if current is None:
                builder = getattr(self, "_knowledge_pack_bundle", None)
                if builder is not None:
                    try:
                        knowledge_pack, _ = await builder(
                            turn, state, message, capability=None,
                        )
                    except Exception:  # noqa: BLE001 — 小包异常不阻断路由
                        knowledge_pack = None
            if settings.TEACHING_RUNTIME_CONTEXT_ENRICHMENT_ENABLED and current is None:
                protected = bool(state.get("hints_only")) or await self._independent_check(
                    turn.stu_id, state["course_id"], state=state,
                )
                reference = public_reference(history_rows, teaching, message) if not protected else {}
                route_context = build_turn_context(
                    state=state, teaching=teaching, turn_input=turn.input or {}, message=message,
                    reference=reference, phase="route", observation={}, remaining=self._remaining(state),
                    protected=protected,
                )
                if reference.get("parameters") == teaching.example_arguments and reference.get("parameters"):
                    route_context["reference"].pop("parameters")
                    route_context["reference"]["parameters_via"] = "current_example"
                route_context = bound_turn_context(route_context)
            route = await route_capability(
                student_id=int(state["student_id"]), course_id=int(state["course_id"]),
                message=message, current=current,
                has_task=has_task,
                port=self.capability_router,
                history=self._format_route_history(history_rows) if not protected else None,
                current_example=(teaching.example_arguments or None) if not protected else None,
                turn_context=route_context,
                knowledge_pack=knowledge_pack,
            )
            if current is None:
                route_ms = max(0, int((time.monotonic() - route_started) * 1000))
                await self._event(turn, "route_finished", {"duration_ms": route_ms, **(
                    {"context_sections": sorted(route_context)} if route_context else {}
                )})
                budget = dict(state.get("budget") or {})
                budget["route_calls"] = 1
                state["budget"] = budget
                self._record_tokens(state, {"prompt_tokens": route.prompt_tokens,
                                            "completion_tokens": route.completion_tokens})
                teaching = TeachingState.model_validate(state["teaching"])
            task_blocked = route.capability == "task" and not has_task
            capability = route.capability if route.safe else "tutor"
            # tutor 是安全默认：低置信度/需澄清时不要再弹“选模式”，
            # 让协调者基于上一轮上下文给出具体回答或一个具体追问。
            needs_clarification = (not route.safe) and route.capability != "tutor"
            if route.needs_clarification and route.clarification and not task_blocked:
                needs_clarification = True
                state["clarification"] = route.clarification
            source = route.source
            reason = route.reason
            if not state.get("resume") and not task_blocked:
                actions = self._ordered_actions(message, route.actions if route.safe else (), capability)
                if actions:
                    action, *pending = actions
                    capability = action["capability"]
                    if any(item.get("intent_explicit") for item in actions):
                        needs_clarification = False
                        state.pop("clarification", None)
                    if pending:
                        await self._event(turn, "action_plan", {"actions": [
                            {"step_id": item["step_id"], "capability": item["capability"]}
                            for item in actions
                        ]})
                    wide = bool(_PLAN_WIDE_HINT.search(message) or (len(actions) == 1 and route.hints_only))
                    state.update(current_action=action, pending_actions=pending, message=action["instruction"],
                                 plan_hints_only=wide, hints_only=wide or bool(action.get("hints_only")))
                elif route.hints_only:
                    state["hints_only"] = True
        else:
            try:
                capability = get_capability(requested).id
            except Exception:
                capability = "tutor"
                source = "fallback"
            reason = "显式能力" if source == "explicit" else "默认能力"
            task_blocked = capability == "task" and not has_task
        if task_blocked:
            practice = turn.conversation_id.startswith("chat-") and _NEXT_PRACTICE.fullmatch(message.strip())
            capability = "practice" if practice else "tutor"
            source, reason = "context", "当前会话没有已开始的正式任务"
            needs_clarification = False
        changed = teaching.capability != capability
        if changed:
            set_capability(teaching, capability)
            state["teaching"] = dump_state(teaching)
            await self._save_teaching(turn, state, event={
                "kind": "capability_selected", "capability": capability,
                "source": source, "reason": reason[:300],
            })
            await self._event(turn, "capability_selected", {
                "capability": capability, "source": source,
                "reason": reason[:300], "needs_clarification": needs_clarification, "duration_ms": route_ms,
            })
        state.update(capability=capability, capability_source=source,
                     capability_needs_clarification=needs_clarification)
        return state


    def _ordered_actions(self, message: str, routed: tuple[dict[str, Any], ...], capability: str) -> list[dict]:
        actions = [dict(item) for item in routed]
        deferred = _AFTER_ANSWER.search(message)
        # 明确的末尾“答完再讲”由程序绑定到前面的带练，兼容旧模型只返回练习的结果。
        if deferred and not message[deferred.end():].strip(" 。！？!?."):
            message = message[:deferred.start()].rstrip("，,；;。 ")
        else:
            deferred = None
        clauses = action_clauses(message)
        if (deferred and actions and actions[-1]["capability"] == "tutor"
                and any(action["capability"] == "practice" for action in actions[:-1])):
            actions.pop()
        declared = [explicit_action_capability(clause) for clause in clauses]
        explicit_plan = 1 < len(clauses) <= 6 and all(declared)
        if explicit_plan and [action["capability"] for action in actions] != declared:
            # 仅在原话能明确区分所有交付物时重建动作。歧义子句沿用模型判断。
            actions = [
                {"capability": kind, "instruction": clause, "method": _topic_from_message(clause).get("method")}
                for clause, kind in zip(clauses, declared)
            ]
        if deferred and not actions and capability == "practice":
            actions = [{"capability": "practice", "instruction": message}]
        if actions and len(actions) == len(clauses):
            for action, clause in zip(actions, clauses):
                if explicit_plan:
                    action["intent_explicit"] = True
                action["source_message"] = clause
                reuse = bool(_REUSE_GRAPH.search(clause))
                if (not action.get("instruction") or reuse or _HINT_ONLY.search(clause)
                        or self._problem_data_supplied(clause, topic_algorithm=_topic_from_message(clause)["algorithm"])
                        or self._explicit_arguments(clause) or _drawing_from_wait_prompt(clause)
                        or (_topic_from_message(clause)["algorithm"] == "critical_path"
                            and unweighted_critical_activities(clause)[0])):
                    action["instruction"] = clause
                    action["reuse_example"] = reuse
                if _HINT_ONLY.search(clause):
                    action["hints_only"] = True
        if deferred and actions and actions[-1]["capability"] == "practice":
            actions.append({"capability": "tutor", "instruction": deferred[1], "after_answer": True})
        for index, action in enumerate(actions, 1):
            action["step_id"] = index
        return actions


    def _capability_choice(self, state: RuntimeGraphState, capability: str,
                           prompt: str | None = None) -> TeachingDecision:
        topic = self._active_topic(state, str(state.get("message") or ""))
        options = self._CAPABILITY_CHOICES.get(capability, self._CAPABILITY_CHOICES["tutor"])
        text = prompt or (
            "你希望我怎么继续？" if capability == "tutor"
            else "你希望我用哪种方式带你学这部分？"
        )
        return TeachingDecision(
            kind="wait", strategy="clarify", rationale="能力已确定，但缺少题目输入方式。",
            expected_observation="学生选择一个明确的输入/教学方式。",
            wait=WaitDirective(
                kind="clarification", prompt=text, expected_fields=["choice"],
                options=[dict(item) for item in options],
                allow_free_text=True, free_text_label="以上都不合适，自己说",
                binding={"capability": capability, "topic": topic,
                         "source_message": str(state.get("message") or "")[:400]},
            ),
        )


    async def _resume_capability(self, turn, state: RuntimeGraphState,
                                 resume: dict[str, Any]) -> RuntimeGraphState:
        answer = str(resume.get("answer") or "").strip()
        selected = str(resume.get("selected_option") or "").strip()
        wait_payload = dict(resume.get("wait_payload") or {})
        teaching = TeachingState.model_validate(state["teaching"])
        if _HINT_REQUEST.search(answer) or _HINT_ONLY.search(answer):
            # 求助不算新的真实尝试：不升级，只记录学生没有独立作答。
            await self._record_scaffold(
                turn, state, outcome="hint_requested",
                evidence_ref=f"turn:{turn.id}",
            )
            teaching = TeachingState.model_validate(state["teaching"])
        source_message = str(wait_payload.get("source_message") or teaching.goal.text
                             or wait_payload.get("prompt") or "")
        input_mode = wait_payload.get("input_mode")
        if answer and input_mode in {"problem_data", "example_reference"}:
            capability = _legacy_wait_capability(wait_payload)
            action = dict(state.get("current_action") or {})
            reuse_wait = input_mode == "example_reference" or action.get("reuse_example")
            topic = self._active_topic(state, source_message)
            choose_example = bool(re.fullmatch(r"(?:请)?(?:用|换)(?:一?个)?(?:示例|例子)|随机|你定", answer))
            if (capability == "demo" and not selected and not choose_example and not state.get("pending_actions")
                    and turn.conversation_id.startswith("chat-") and not state.get("hints_only")):
                has_data = self._problem_data_supplied(answer, topic_algorithm=topic.get("algorithm", ""))
                request = resumed_request(answer) or (answer if presentation_request(answer) else "")
                if request and not has_data:
                    return await self._route_new_chat_request(turn, state, request)
                if reuse_wait and not has_data:
                    method = _topic_from_message(answer).get("method")
                    if input_mode == "problem_data" and method:
                        original = str(action.get("source_message") or source_message)
                        if method == topic.get("method"):
                            return await self._route_new_chat_request(turn, state, f"{original}\n补充：{answer}")
                        return await self._route_new_chat_request(turn, state, answer)
                    return self._finish_with_artifact(
                        state, "继续用原例需要原始数据。你可以直接贴出数据，或回复「用示例」让我选一个新例子。",
                        "teaching_response", {},
                    )
            state = await self._switch_capability(turn, state, capability)
            if choose_example:
                label = self._topic_label(topic, "")
                message = f"随机出一道{label}练习" if capability == "practice" else f"用示例演示{label}"
            else:
                message = replace_array_in_problem(source_message, answer)
            if capability == "demo" and reuse_wait:
                state["current_action"] = {**action, "reuse_example": False, "source_message": message}
            return await self._dispatch_capability(turn, {**state, "message": message, "resume": None}, message)
        # 新等待卡的选项优先；自由输入入口用保留 ID。
        if selected == FREE_TEXT_OPTION or (selected and selected not in {
            "random_example", "change_example", "canvas", "paste", "demo", "practice",
            "tutor", "diagnose", "plan", "review", "task",
        }):
            state = {**state, "message": answer or source_message, "resume": None}
            return await self._dispatch_capability(turn, state, answer or source_message)
        if topic := wait_payload.get("topic"):
            # 按钮只决定动作，其主题仍属于创建等待卡时的回合。
            teaching.topic = dict(topic)
            state["teaching"] = dump_state(teaching)
        if selected in {"random_example", "change_example", "practice"}:
            state = await self._switch_capability(turn, state, "practice")
            return await self._practice_turn(turn, state, source_message, force_random=True)
        if selected in {"demo"}:
            state = await self._switch_capability(turn, state, "demo")
            return await self._demo_turn(turn, state, source_message)
        if selected in {"canvas", "paste"}:
            state = {**state, "resume": None}
            prompt = (
                "请打开输入框下方的「添加图或表」，在画布上编辑题目数据，提交后我会先校验再继续。"
                if selected == "canvas" else
                "请粘贴原题或边表；我会先显示解析结果让你确认，不直接执行。"
            )
            return await self._apply_decision(turn, state, TeachingDecision(
                kind="wait", strategy="clarify", rationale="等待学生用结构化方式提供题目数据。",
                expected_observation="学生提交画布数据或粘贴题目。",
                wait=WaitDirective(
                    kind="clarification", prompt=prompt, expected_fields=["visual_spec", "text"],
                    binding={"capability": "practice", "input_mode": selected,
                             "source_message": source_message[:400]},
                ),
            ))
        if selected in {"tutor", "diagnose", "plan", "review", "task"}:
            state = await self._switch_capability(turn, state, selected)
            return await self._dispatch_capability(turn, state, source_message or answer)
        if answer and wait_payload.get("process_demo"):
            state = await self._switch_capability(turn, state, "demo")
            message = f"{source_message}\n补充的演示条件：{answer}"
            return await self._demo_turn(turn, {**state, "message": message, "resume": None}, message)
        if (not selected and not state.get("pending_actions") and wait_payload.get("expected_fields") == ["target"]
                and not self._has_started_task(state) and (request := resumed_request(answer))):
            return await self._route_new_chat_request(turn, state, request)
        if answer and not selected and wait_payload.get("expected_fields") == ["topic"]:
            if self._reviewed_section(answer) or _topic_from_message(answer).get("algorithm"):
                capability = _legacy_wait_capability(wait_payload)
                state = await self._switch_capability(turn, state, capability)
                return await self._dispatch_capability(turn, state, answer)
        # 旧等待兼容：没有选项时按等待问题里已给出的主题/数据继续；
        # 这不是新的意图正则，而是历史回合的迁移路径。
        if answer and self._ACCEPT_DEFAULT.search(answer):
            legacy = _legacy_wait_capability(wait_payload)
            drawing = _drawing_from_wait_prompt(
                f"{wait_payload.get('prompt') or ''} {source_message}")
            if legacy == "practice":
                if drawing:
                    prompt = str(wait_payload.get("prompt") or "")
                    if drawing.get("algorithm") == "bfs" and re.search(r"出队|队列变化|下一个", prompt):
                        drawing = {**drawing, "challenge": "next_vertex"}
                    return await self._practice_from_arguments(turn, state, drawing)
                state = await self._switch_capability(turn, state, "practice")
                return await self._practice_turn(turn, state, source_message, force_random=True)
            if legacy == "demo":
                if drawing:
                    return await self._demo_from_arguments(turn, state, drawing)
                state = await self._switch_capability(turn, state, "demo")
                return await self._demo_turn(turn, state, source_message)
        observation = {
            "kind": "learner_answer", "text": answer[:4000],
            "answer_kind": resume.get("answer_kind", "text"),
            "structured_answer": resume.get("structured_answer"),
            "selected_option": selected or None, "wait": wait_payload,
        }
        return await self._coordinator_decision(turn, {
            **state, "resume": None, "last_observation": observation,
            "steps": int(state.get("steps", 0)) + 1,
        })


    async def _route_new_chat_request(self, turn, state: RuntimeGraphState, message: str) -> RuntimeGraphState:
        state = await self._sync_task_context(turn, {
            **state, "message": message, "resume": None, "capability": "auto", "capability_source": "auto",
            "current_action": None, "pending_actions": [], "last_observation": None,
        })
        state = await self._ensure_goal_scope(turn, state)
        state = await self._resolve_capability(turn, state)
        routed = str(state.get("message") or message)
        await self._remember_topic(turn, state, routed)
        return await self._dispatch_capability(turn, state, routed)


    async def _switch_capability(self, turn, state: RuntimeGraphState,
                                 capability: str) -> RuntimeGraphState:
        if capability == "task" and not self._has_started_task(state):
            capability = "tutor"
        teaching = TeachingState.model_validate(state["teaching"])
        set_capability(teaching, capability)
        state["teaching"] = dump_state(teaching)
        await self._save_teaching(turn, state, event={
            "kind": "capability_switched", "capability": capability,
        })
        return {**state, "capability": capability, "resume": None,
                "capability_needs_clarification": False}


    async def _dispatch_capability(self, turn, state: RuntimeGraphState,
                                   message: str) -> RuntimeGraphState:
        capability = str(state.get("capability") or "tutor")
        if state.get("hints_only") and capability == "demo":
            state = await self._switch_capability(turn, state, "tutor")
            capability = "tutor"
        if capability == "practice":
            return await self._practice_turn(turn, state, message, force_random=True)
        if capability == "demo":
            return await self._demo_turn(turn, state, message)
        if capability == "diagnose":
            return await self._diagnose_turn(turn, state, message)
        if capability == "plan":
            return await self._plan_turn(turn, state, message)
        if capability == "review":
            return await self._review_turn(turn, state, message)
        if capability == "task":
            return self._task_chat(turn, state)
        explicit = None if state.get("hints_only") else await self._explicit_drawing_decision(turn, state, message)
        if explicit is not None:
            return explicit
        return await self._coordinator_decision(turn, {
            **state, "message": message, "steps": int(state.get("steps", 0)) + 1,
        })


