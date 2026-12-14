"""P4 练习、复习与聊天作答方法组；由 P4TeachingRuntime 组合。"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from typing import Any

from sqlalchemy import select

from app.core.config import settings
from app.models.teaching_runtime import LearningTurn
from app.services import learning_interactive_examples as interactive, learning_skill_diagnostics as skills
from app.services.learning_capabilities import CAPABILITY_BY_SECTION
from app.services.learning_examples.catalog import ExampleSpec, get_example, practice_arguments, select_example
from app.services.learning_exercise_features import partition_case
from app.services.learning_goal_focus import METHOD_NAMES
from app.services.learning_goal_plan import METHOD_SECTION
from app.services.learning_online_search import public_query
from app.services.learning_preview_exposure import record_preview_exposure
from app.services.learning_questions.multistage import grade_question
from app.services.learning_reviewed_questions import by_section, practice_variants
from app.services.learning_tool_service import ExampleInput, simulate_example
from app.services.learning_tool_topics import algorithm_id, method_id, topic_from_message as _topic_from_message
from app.services.learning_two_evidence import evidence_family, form_key
from app.services.teaching_runtime.capabilities import FREE_TEXT_OPTION
from app.services.teaching_runtime.contracts import WaitKind
from app.services.teaching_runtime.p3.runtime import RuntimeGraphState
from app.services.teaching_runtime.p4 import course_checkpoints, pilot, practice_selection
from app.services.teaching_runtime.p4.bfs_coaching import bfs_shape
from app.services.teaching_runtime.p4.common import (
    _GENERIC_PRACTICE, _HINT_ONLY, _HINT_REQUEST, _NEXT_PRACTICE,
    drawing_from_wait_prompt as _drawing_from_wait_prompt,
)
from app.services.teaching_runtime.p4.decisions import TeachingDecision, WaitDirective
from app.services.teaching_runtime.p4.practice_intent import PracticeIntent, practice_intent, question_type_label
from app.services.teaching_runtime.p4.preflight import binary_search_arguments
from app.services.teaching_runtime.p4.state import (
    TeachingState, add_artifact, add_evidence, dump_state, set_capability,
)

_GUESS_CHECKPOINT = re.compile(r"让我猜|猜一次|先猜|先别告诉|别告诉|不要告诉|我想自己")


class PracticeMixin:
    @staticmethod
    def _chat_practice_grade(turn) -> dict[str, Any]:
        if turn.kind != "resume" or turn.status != "finished":
            return {}
        for artifact in (turn.result or {}).get("artifacts", []):
            data = artifact.get("data") or {}
            if artifact.get("type") == "practice_feedback" and type(data.get("correct")) is bool:
                return data
            if artifact.get("type") == "simulate_example" and type((data.get("feedback") or {}).get("correct")) is bool:
                payload = (turn.input or {}).get("wait_payload") or {}
                return {**data["feedback"], "assisted": bool(payload.get("practice_hint_rung"))}
        return {}


    async def _last_graded_chat_practice(self, turn):
        """只从紧邻的带练判分续题，近期同会话独立作答用于排列后续考查项。"""
        rows = (await self.db.scalars(select(LearningTurn).where(
            LearningTurn.stu_id == turn.stu_id, LearningTurn.conversation_id == turn.conversation_id,
            LearningTurn.revision < turn.revision, LearningTurn.deleted_at.is_(None),
        ).order_by(LearningTurn.revision.desc()).limit(12))).all()
        if not rows or not (grade := self._chat_practice_grade(rows[0])):
            return None
        payload = (rows[0].input or {}).get("wait_payload") or {}
        return payload, grade, [self._chat_practice_grade(prior) for prior in rows[1:]]


    async def _practice_turn(self, turn, state: RuntimeGraphState, message: str, *,
                             force_random: bool = False) -> RuntimeGraphState:
        teaching = TeachingState.model_validate(state["teaching"])
        if re.search(r"随机(?:来|出|给|选)?一|随便(?:来|出|给)?一|题目你定", message):
            force_random = True
        if await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(
                state, "当前有一题正在独立验证。可以先完成那一题，再回来带练。",
                "teaching_response", {},
            )
        topic = (await self._remember_topic(turn, state, message) if turn.conversation_id.startswith("chat-")
                 else self._active_topic(state, message))
        algorithm = topic.get("algorithm", "")
        original = str((state.get("current_action") or {}).get("source_message") or message)
        if request := practice_intent(original):
            previous = await self._latest_practice_format(turn)
            return await self._practice_with_intent(turn, state, original, request.resolve_format(previous))
        supplied = self._problem_data_supplied(message, topic_algorithm=algorithm)
        reuse = not supplied or self._explicit_reuse(state, message)
        try:
            visual = self._visual_spec_arguments(state) or (self._reused_example(state) if reuse else None)
            if visual is None and supplied and algorithm == "binary_search":
                visual = binary_search_arguments(message)
        except ValueError as exc:
            if supplied:
                return await self._problem_data_wait(turn, state, message, str(exc))
            return await self._apply_decision(turn, state, self._visual_error_wait(str(exc)))
        if visual is not None:
            if visual.get("algorithm") == "bfs" and re.search(r"下一步|单步|考我一步", message):
                visual = {**visual, "challenge": "next_vertex"}
            return await self._practice_from_arguments(turn, state, visual)
        selected_id = str(state.get("example_id") or "").strip()
        if selected_id and not supplied:
            spec = get_example(selected_id)
            if spec is not None and spec.supports_practice:
                return await self._practice_from_example(turn, state, spec)
        drawing = self._explicit_arguments(message, algorithm=algorithm)
        if not supplied and not drawing:
            drawing = _drawing_from_wait_prompt(message)
        if drawing:
            return await self._practice_from_arguments(turn, state, drawing)
        if supplied:
            return await self._problem_data_wait(turn, state, message)
        if topic.get("algorithm") == "quick_partition" and await self._checkpoint_pilot_allowed(turn, state):
            return await self._checkpoint_pilot_entry(turn, state, f"快排带练 {message}")
        if turn.conversation_id.startswith("chat-"):
            section_code, method = topic.get("section_code"), topic.get("method")
            if section_code and not method:
                return await self._reviewed_practice(turn, state, section_code)
            if method:
                spec = select_example(
                    section_code=section_code or None, method=method or None,
                    capability="practice",
                    exclude=[str(teaching.capability_state.get("last_example_id") or "")],
                )
                if spec is not None:
                    return await self._practice_from_example(turn, state, spec)
                if section_code:
                    return await self._reviewed_practice(turn, state, section_code, method=method or "")
                return await self._practice_source_fallback(turn, state, topic)
            return await self._apply_decision(turn, state, TeachingDecision(
                kind="wait", strategy="clarify",
                wait=WaitDirective(
                    kind="clarification", prompt="想练哪个知识点？如果手头有题，可以直接把题面发给我。",
                    expected_fields=["topic"], allow_free_text=True,
                    binding={"capability": "practice"},
                ),
            ))
        if (not force_random and state.get("capability_source") in {"llm", "auto", "fallback"}
                and _GENERIC_PRACTICE.search(message)):
            # LLM 路由判为练习，但学生没给题目 → 先让他选输入方式，不直接倒题/给答案。
            return await self._apply_decision(
                turn, state, self._capability_choice(state, "practice"))
        if not force_random:
            spec = select_example(
                section_code=topic.get("section_code") or None,
                method=topic.get("method") or None,
                algorithm=topic.get("algorithm") or None,
                capability="practice",
                exclude=[str(teaching.capability_state.get("last_example_id") or "")],
            )
            if spec is not None:
                return await self._practice_from_example(turn, state, spec)
            if not topic.get("section_code") and not topic.get("method"):
                return await self._apply_decision(
                    turn, state, self._capability_choice(state, "practice"))
        spec = select_example(
            algorithm=topic.get("algorithm") or None,
            capability="practice",
            exclude=[str(teaching.capability_state.get("last_example_id") or "")],
        )
        if spec is not None:
            return await self._practice_from_example(turn, state, spec)
        return await self._apply_decision(turn, state, TeachingDecision(
            kind="wait", strategy="clarify", rationale="当前知识点没有可用练习示例。",
            expected_observation="学生选择换个知识点或先看演示。",
            wait=WaitDirective(
                kind="clarification", prompt="这个知识点暂时没有可判分的预置练习题。要换成演示，还是换一个知识点？",
                expected_fields=["choice"],
                options=[
                    {"id": "demo", "label": "先完整演示（推荐）", "recommended": True,
                     "description": "展示确定性步骤，不判分"},
                    {"id": "paste", "label": "粘贴一道题", "description": "用你手上的题目继续"},
                ],
                allow_free_text=True,
                binding={"capability": "practice", "topic": topic},
            ),
        ))


    async def _practice_from_example(self, turn, state: RuntimeGraphState,
                                     spec: ExampleSpec) -> RuntimeGraphState:
        arguments = practice_arguments(spec)
        return await self._practice_from_arguments(
            turn, state, arguments, example_id=spec.id, title=spec.title)


    async def _remember_topic(self, turn, state: RuntimeGraphState, message: str) -> dict[str, str]:
        topic = self._active_topic(state, message)
        teaching = TeachingState.model_validate(state["teaching"])
        if any(topic.values()) and topic != teaching.topic:
            teaching.topic = topic
            state["teaching"] = dump_state(teaching)
            await self._save_teaching(turn, state)
        return topic


    def _active_topic(self, state: RuntimeGraphState, message: str) -> dict[str, str]:
        teaching = TeachingState.model_validate(state["teaching"])
        topic = _topic_from_message(message)
        if topic["section_code"] and topic["section_code"] not in by_section():
            topic["section_code"] = ""
        if not topic["method"]:
            topic["section_code"] = topic["section_code"] or self._reviewed_section(message) or ""
            method = method_id((state.get("current_action") or {}).get("method"))
            if method and (not topic["section_code"] or METHOD_SECTION.get(method) == topic["section_code"]):
                topic.update(method=method, algorithm=algorithm_id(method))
        if not any(topic.values()):
            topic = dict(teaching.topic) or _topic_from_message(teaching.goal.text)
        if not topic.get("method") and (task_method := (state.get("task_context") or {}).get("method")):
            if task_method in METHOD_SECTION and topic.get("section_code") in {"", METHOD_SECTION[task_method]}:
                topic.update(method=task_method, algorithm=task_method)
        if not topic.get("section_code"):
            topic["section_code"] = METHOD_SECTION.get(topic.get("method", ""), "")
        return topic


    @staticmethod
    def _topic_label(topic: dict[str, str], default: str = "当前知识点") -> str:
        method = topic.get("method", "")
        section = topic.get("section_code", "")
        name = next((value for value in CAPABILITY_BY_SECTION if value.startswith(f"{section} ")), "")
        return (METHOD_NAMES.get(method) or {"binary_search": "折半查找", "shortest_path": "最短路径",
                                             "kmp": "KMP", "kruskal": "Kruskal", "trie": "字典树",
                                             "bipartite": "二分图"}.get(method)
                or name or method or default)


    @staticmethod
    def _reviewed_section(message: str) -> str | None:
        number = re.search(r"(?<![\d.])([1-8]\.\d{1,2})(?![\d.])", message)
        sections = by_section()
        if number and number[1] in sections:
            return number[1]
        if re.search(r"b\s*[+＋]\s*树", message, re.I):
            return "7.3"
        names = [
            (name, code) for section in CAPABILITY_BY_SECTION
            if " " in section
            for code, name in [section.split(" ", 1)]
            if code in sections and len(name) >= 2 and name in message
        ]
        return max(names, key=lambda entry: len(entry[0]))[1] if names else None


    def _waiting_practice_format(self, payload: dict) -> str:
        if payload.get("question_type"):
            return str(payload["question_type"])
        if payload.get("reviewed_id") and (question := self._reviewed_question(payload)):
            return question.question_type
        if question := (payload.get("checkpoint_pilot") or {}).get("question"):
            return "single_choice" if question.get("choices") else "Fill_blanks"
        return ""

    async def _latest_practice_format(self, turn) -> str:
        previous = await self.db.scalar(select(LearningTurn).where(
            LearningTurn.stu_id == turn.stu_id, LearningTurn.conversation_id == turn.conversation_id,
            LearningTurn.revision < turn.revision, LearningTurn.deleted_at.is_(None),
            LearningTurn.input["course_id"].as_integer() == (turn.input or {}).get("course_id"),
            LearningTurn.wait_kind == WaitKind.LEARNER_ANSWER.value,
        ).order_by(LearningTurn.revision.desc()).limit(1))
        if previous is None:
            return ""
        latest_scope = ((turn.input or {}).get("task_context") or {})
        previous_scope = ((previous.input or {}).get("task_context") or {})
        if any(latest_scope.get(key) != previous_scope.get(key) for key in ("run_id", "section_uid")):
            return ""
        return self._waiting_practice_format(previous.wait_payload or {})

    async def _resume_practice_intent(self, turn, state, message: str) -> RuntimeGraphState | None:
        resume = state.get("resume") or {}
        if (not resume or resume.get("selected_option") not in (None, "", FREE_TEXT_OPTION)
                or not turn.conversation_id.startswith("chat-")
                or (turn.input or {}).get("wait_kind") != "learner_answer" or state.get("pending_actions")):
            return None
        payload = resume.get("wait_payload") or {}
        if not (payload.get("reviewed_id") or (payload.get("checkpoint_pilot") or {}).get("standalone")
                or payload.get("scenario_practice") or payload.get("missing") == ["prediction"]):
            return None
        request = practice_intent(message, waiting=True)
        if not request:
            return None
        previous = self._waiting_practice_format(payload)
        if request.online and not (request.question_type or request.change_format):
            prior = (state.get("current_action") or {}).get("source_message") or ""
            earlier = practice_intent(prior)
            request = replace(earlier, online=True) if earlier else replace(request, question_type=previous)
        state = {**state, "current_action": None, "resume": None, "message": message}
        return await self._practice_with_intent(turn, state, message, request.resolve_format(previous))

    async def _practice_with_intent(self, turn, state, message: str, request: PracticeIntent):
        if await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(
                state, "先完成当前的独立验证题，再切换练习。", "teaching_response", {},
            )
        if request.change_format and not request.question_type:
            return self._finish_with_artifact(
                state, "你希望改成填空题还是单选题？", "teaching_response", {},
            )
        topic = await self._remember_topic(turn, state, message)
        state = await self._switch_capability(turn, state, "practice")
        if request.online:
            label = self._topic_label(topic, "")
            query = public_query(message, None) or public_query(label, None) or label
            if not query:
                return self._finish_with_artifact(
                    state, "请告诉我想联网查找哪个知识点的练习。", "teaching_response", {},
                )
            arguments = {"query": query, "kind": "exercise", "online": "expand"}
            result = await self._decision_state(turn, state, self._tool_decision("find_reference", arguments, state))
            result["decision"]["practice_request"] = {
                "section_code": topic.get("section_code", ""), "method": topic.get("method", ""),
                "question_type": request.question_type,
            }
            return result
        return await self._reviewed_practice(
            turn, state, topic.get("section_code", ""), method=topic.get("method", ""),
            question_type=request.question_type,
        )

    async def _reviewed_practice(self, turn, state: RuntimeGraphState, section_code: str,
                                 *, method: str = "", question_type: str = "") -> RuntimeGraphState:
        from app.services.learning_general_resources import exposed_rule_variants

        rows = by_section().get(section_code, ())
        seen = await exposed_rule_variants(self.db, turn.stu_id, state["course_id"])
        question = next((row for row in rows if (not method or row.method == method)
                         and (not question_type or row.question_type == question_type)
                         and f"rule:{row.structure_signature}" not in seen), None)
        if question is None and method:
            candidates = practice_variants(section_code, method, question_type) if question_type else practice_variants(section_code, method)
            question = next((row for row in candidates if f"rule:{row.structure_signature}" not in seen), None)
        if question is None:
            if question_type:
                label = question_type_label(question_type)
                text = f"当前没有符合要求且可核验的{label}。可以改选另一种题型，或贴出题面。"
                observation = {"kind": "practice_constraint_unmet", "prompt": text,
                               "question_type": question_type, "reason": "no_verified_candidate"}
                if self._remaining(state)["model_calls"] <= 0:
                    return self._finish_with_artifact(state, text, "practice_constraint_unmet", observation)
                return await self._coordinator_decision(turn, {
                    **state, "steps": int(state.get("steps", 0)) + 1, "last_observation": observation,
                }, model_attempts=1)
            return await self._practice_source_fallback(
                turn, state, {"section_code": section_code, "method": method},
            )
        exposure = await record_preview_exposure(
            self.db, student=turn.stu_id, course_id=state["course_id"],
            source_kind="runtime_preview", source_id=question.question_id,
            variant_signature=f"rule:{question.structure_signature}",
        )
        if exposure is None:
            return self._finish_with_artifact(
                state, "这道题暂时无法记录曝光。可以稍后重试，或继续看讲解。",
                "teaching_response", {},
            )
        return await self._reviewed_wait(turn, state, question)


    async def _practice_source_fallback(self, turn, state: RuntimeGraphState,
                                        topic: dict[str, str]) -> RuntimeGraphState:
        label = self._topic_label(topic)
        section = topic.get("section_code") or None
        query = label if public_query(label, None) else ""
        if not query and topic.get("method"):
            return self._finish_with_artifact(
                state, f"暂时没有可用的{label}练习。你可以把题面发给我，或换一个知识点。",
                "teaching_response", {},
            )
        arguments = {"query": query or label, "kind": "exercise", "online": "expand"}
        # 已知具体方法时，避免用小节的通用外部目录冒充同主题练习。
        if section and not topic.get("method"):
            arguments["section_code"] = section
        result = await self._decision_state(turn, state, self._tool_decision("find_reference", arguments, state))
        result["decision"]["practice_lookup"] = label
        return result


    async def _reviewed_wait(self, turn, state: RuntimeGraphState, question, *, hint_rung: int = 0) -> RuntimeGraphState:
        options = [{"id": key, "label": key, "description": text[:200]}
                   for key, text in question.options.items()]
        return await self._wait_state(turn, state, {
            "wait_kind": WaitKind.LEARNER_ANSWER.value,
            "prompt": question.description,
            "binding": {"section_code": question.section_code, "question_id": question.question_id,
                        "question_type": question.question_type},
            "wait_payload": {"reviewed_id": question.question_id, "section_code": question.section_code,
                             "reviewed_method": question.method, "practice_hint_rung": hint_rung,
                             "question_type": question.question_type},
            "options": options[:4], "allow_free_text": True, "free_text_label": "输入作答或请求提示",
        })


    async def _replace_chat_practice(self, turn, state, question: dict[str, Any], *,
                                     grade=None, recent=()) -> RuntimeGraphState | None:
        external = question.get("checkpoint_pilot") or {}
        if grade and await self._checkpoint_pilot_allowed(turn, state):
            if target := self._next_practice_target(question, grade, recent):
                return await self._adaptive_chat_practice(turn, state, target)
        if external.get("standalone") and await self._checkpoint_pilot_allowed(turn, state):
            record = pilot.PilotWait.model_validate(external)
            return await self._start_external_practice(turn, state, record.question.topic, previous=record.focus)
        reviewed = bool(question.get("reviewed_id") and question.get("section_code"))
        algorithm = (question.get("arguments") or {}).get("algorithm")
        simulated = bool(question.get("tool") == "simulate_example"
                         and question.get("missing") == ["prediction"] and algorithm)
        if not (reviewed or simulated):
            return None
        if await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(
                state, "先完成当前的独立验证题，再回到带练。", "teaching_response", {},
            )
        state = await self._switch_capability(turn, state, "practice")
        if reviewed:
            return await self._reviewed_practice(
                turn, state, question["section_code"], method=question.get("reviewed_method") or "",
            )
        old_example = question.get("example_id")
        candidate = select_example(
            algorithm=algorithm, capability="practice", exclude=[old_example] if old_example else (),
        )
        if candidate is not None and candidate.id != old_example:
            return await self._practice_from_example(turn, state, candidate)
        if section := METHOD_SECTION.get(algorithm):
            return await self._reviewed_practice(turn, state, section, method=algorithm)
        return await self._practice_source_fallback(turn, state, {"method": algorithm})


    @staticmethod
    def _reviewed_question(payload):
        section = str(payload.get("section_code") or "")
        rows = by_section().get(section, ())
        question = next((row for row in rows if row.question_id == payload["reviewed_id"]), None)
        if question is None and (method := payload.get("reviewed_method")):
            # 老等待没有题型字段，继续按原种子找原题。
            candidates = practice_variants(section, str(method))
            if payload.get("question_type") == "Fill_blanks" and method == "merge_sort_full":
                candidates += practice_variants(section, str(method), "Fill_blanks")
            question = next((row for row in candidates if row.question_id == payload["reviewed_id"]), None)
        return question


    def _next_practice_target(self, payload, grade, recent):
        method = form = case = shape = ""
        external = payload.get("checkpoint_pilot") or {}
        if external:
            question = pilot.PilotWait.model_validate(external).question
            method, form, shape = question.topic, question.field, question.shape
            if isinstance(question, course_checkpoints.RuleQuestion):
                case = question.practice_case
                if case and method == "circular_queue" and form == "queue_trace" and not grade["correct"]:
                    label = (grade.get("difference") or {}).get("label", "")
                    first_step = question.answer_fields[0].rsplit(" ", 1)[0]
                    if not label.startswith(f"{first_step} "):
                        case = ""
            elif isinstance(question.problem, pilot.Partition):
                case = partition_case(question.problem.values, question.problem.pivot_index)
                form = "high_stop" if form == "high_value" else form
        elif payload.get("reviewed_id") and (question := self._reviewed_question(payload)):
            facts = question.source.get("instance") or {}
            algorithm = question.method or facts.get("method", "")
            method = course_checkpoints.exercise_topic(
                {"section_code": question.section_code, "method": algorithm}, "",
            )
            if method == "quick_partition":
                form, case = "partition", partition_case(facts["values"])
                shape = pilot.source_shape(facts, method)
            elif method == "bfs":
                form, shape = "visit_order", pilot.source_shape(facts, method)
            else:
                topic = course_checkpoints.course_registry()[0].get(method)
                capability = topic.capability if topic else "queue.circular_counter"
                form = form_key(question, evidence_family(capability, algorithm)) or ""
        elif payload.get("tool") == "simulate_example" and payload.get("missing") == ["prediction"]:
            args = payload.get("arguments") or {}
            method = args.get("algorithm", "")
            if method == "quick_partition" and args.get("partition_scheme", "pit") == "pit" and len(args.get("values") or []) > 1:
                index = args.get("pivot_index", 0)
                form, case = "partition", partition_case(args["values"], index)
                shape = pilot.partition_shape(args["values"], index)
            elif method == "bfs":
                form = args.get("challenge") or "visit_order"
                edges, start = args.get("edges") or [], args.get("start")
                if edges and start and len({start, *(vertex for edge in edges for vertex in edge)}) <= 7:
                    shape = bfs_shape(edges, start)
            elif method == "circular_queue":
                form = "queue_result"
            else:
                return None
        if not (method and form):
            return None
        if method == "section:8.3" and form == "method:quick_partition":
            method = "quick_partition"
        successful = {item["form"] for item in recent if item.get("method") == method and item.get("form")
                      and item.get("correct") and not item.get("assisted")}
        check = grade.get("diagnostic") or {}
        skill = skills.resolve_skill(check["skill_id"]) if check.get("skill_id") else None
        matched = [item for item in check.get("matches", ()) if skill and skill.candidate(item)]
        if skill and matched and not grade["correct"]:
            candidates = [skill.candidate(item) for item in matched]
            chosen = next((item for item in candidates if item.next_form and item.next_form != form),
                          candidates[0])
            reason = (chosen.probe or skill.probe) if len(candidates) == 1 else (
                "先用一道短题区分：" + " / ".join(item.claim for item in candidates)
            )
            return practice_selection.NextPractice(
                skill.topic, chosen.next_form or skill.form, reason,
                field=chosen.next_field, previous_shape=shape,
            )
        target = practice_selection.next_practice(method, form, case, grade, successful)
        return replace(target, previous_shape=shape)


    async def _adaptive_chat_practice(self, turn, state, target, *, sources=None):
        if not await self._checkpoint_pilot_allowed(turn, state):
            return self._checkpoint_pilot_result(state, "请先完成当前的独立验证，再开始对话练习。", target.method)
        state = await self._switch_capability(turn, state, "practice")
        return await self._issue_checkpoint_pilot(
            turn, state, target.method, focus=target.focus, stage="practice",
            mode=settings.TEACHING_RUNTIME_CHECKPOINT_PILOT, seen=[], feedback=target.reason, case_id=turn.id,
            standalone=True, target=target, source_ids=sources,
        )


    async def _start_skill_practice(self, turn, state, key):
        if not await self._checkpoint_pilot_allowed(turn, state):
            return self._finish_with_artifact(
                state, "当前正式活动结束后可继续检查点练习。", "teaching_response", {},
            )
        skill = skills.resolve_skill(key) if isinstance(key, str) and len(key) <= 128 else None
        if not skill:
            return self._finish_with_artifact(state, "这个课程检查点无法识别。", "teaching_response", {})
        if not skill.form or skill.form.startswith("scenario_") or skill.form == "result":
            return await self._start_external_practice(turn, state, skill.topic)
        if skill.form == "bounds" and skill.topic == "quick_partition":
            skill = skills.resolve_skill("quick_partition.equal")
        target = practice_selection.NextPractice(skill.topic, skill.form, f"这题核对「{skill.label}」。")
        return await self._adaptive_chat_practice(turn, state, target)


    async def _versioned_example(self, turn, state, base_turn_id, *, field="parameters", artifact_id=None):
        base = self._reused_example(state, allow_missing=True)
        if base_turn_id:
            prior = await self.db.scalar(select(LearningTurn).where(
                LearningTurn.id == base_turn_id, LearningTurn.stu_id == turn.stu_id,
                LearningTurn.conversation_id == turn.conversation_id, LearningTurn.status == "finished",
                LearningTurn.revision < turn.revision, LearningTurn.deleted_at.is_(None),
            )) if isinstance(base_turn_id, str) else None
            candidates = [
                item for item in ((prior.result or {}).get("artifacts", []) if prior else [])
                if item.get("type") in ("simulate_example", "example_comparison", "licensed_example")
                and (item.get("data") or {}).get(field)
            ]
            if artifact_id:
                candidates = [item for item in candidates if item.get("artifact_id") == artifact_id]
            base = candidates[0]["data"][field] if candidates else None
        return base

    async def _example_revision(self, turn, base_turn_id, artifact_id=None) -> int:
        """读取基线产物自带的版本号；旧产物按第一版兼容。"""
        if not isinstance(base_turn_id, str):
            return 0
        prior = await self.db.scalar(select(LearningTurn).where(
            LearningTurn.id == base_turn_id, LearningTurn.stu_id == turn.stu_id,
            LearningTurn.conversation_id == turn.conversation_id, LearningTurn.status == "finished",
            LearningTurn.revision < turn.revision, LearningTurn.deleted_at.is_(None),
        ))
        artifacts = [
            item for item in ((prior.result or {}).get("artifacts", []) if prior else [])
            if item.get("type") in ("simulate_example", "example_comparison", "licensed_example")
            and (item.get("data") or {}).get("parameters")
        ]
        if artifact_id:
            artifacts = [item for item in artifacts if item.get("artifact_id") == artifact_id]
        value = ((artifacts[0].get("data") or {}).get("revision") if artifacts else 0)
        return max(0, int(value or 1)) if artifacts else 0


    async def _restore_example_baseline(self, turn, state, base_turn_id, *, focus=None):
        base_turn_id = base_turn_id or (focus or {}).get("base_turn_id")
        if not base_turn_id or not await self._checkpoint_pilot_allowed(turn, state):
            return self._finish_with_artifact(state, "当前无法恢复该算例。", "teaching_response", {})
        base = await self._versioned_example(
            turn, state, base_turn_id, field="before_parameters",
            artifact_id=(focus or {}).get("artifact_id"),
        )
        if not base:
            return self._finish_with_artifact(state, "找不到此对话中的基线版本。", "teaching_response", {})
        return await self._decision_state(turn, state, self._tool_decision("simulate_example", base, state))


    async def _start_scenario_practice(self, turn, state, base_turn_id, form, *, base=None, focus=None):
        if not await self._checkpoint_pilot_allowed(turn, state):
            return self._finish_with_artifact(state, "当前活动不开放算例练习。", "teaching_response", {})
        base_turn_id = base_turn_id or (focus or {}).get("base_turn_id")
        base = base or await self._versioned_example(
            turn, state, base_turn_id, artifact_id=(focus or {}).get("artifact_id"),
        )
        try:
            if not base or not isinstance(form, str):
                raise ValueError("missing example")
            frozen = interactive.exercise(interactive.public_parameters(base), form)
        except ValueError:
            return self._finish_with_artifact(
                state, "这个算例缺少可核对的对应步骤。可以选择其他练法。", "teaching_response", {},
            )
        topic = course_checkpoints.exercise_topic(
            {
                "method": base["algorithm"], "tree_variant": base.get("tree_variant", ""),
                "path_method": base.get("path_method", ""), "floyd_view": base.get("floyd_view", ""),
            },
            "",
        )
        await self._event(turn, "teaching_state_updated", {
            "kind": "scenario_exercise", "form": form,
            "trigger": "workbench_command" if base_turn_id else "message_intent",
        }, commit=False)
        return await self._scenario_wait(turn, state, frozen["prompt"], "scenario_practice",
                                         {**frozen, "topic": topic, "parameters": base, "base_turn_id": base_turn_id})


    async def _start_frame_checkpoint(self, turn, state, arguments):
        """在快排教学视图上出单题预测：题面与答案由服务端复算，作答前只给初态。"""
        if not await self._checkpoint_pilot_allowed(turn, state):
            return self._finish_with_artifact(state, "当前活动不开放检查点。", "teaching_response", {})
        try:
            args = {
                "algorithm": "quick_partition", "values": list(arguments["values"]),
                "pivot_index": int(arguments.get("pivot_index", 0)),
                "partition_scheme": arguments.get("partition_scheme") or "pit",
            }
            ExampleInput.model_validate(args)
            problem = pilot.Partition(values=args["values"], pivot_index=args["pivot_index"])
            question = pilot.Question(problem=problem, field="left_value")
            expected = pilot.expected(question)
            data = simulate_example(ExampleInput.model_validate({**args, "mode": "demonstrate"}))
        except (KeyError, TypeError, ValueError) as exc:
            return await self._problem_data_wait(turn, state, str(state.get("message") or ""), str(exc))
        options = pilot.checkpoint_options(question)
        checkpoint = {
            "version": 1, "field": "left_value", "expected": list(expected),
            "parameters": args, "options": options,
            "prompt": question.prompt() + "\n\n回答前不显示后面的帧；作答后展示完整一趟划分。",
        }
        text, artifact = self._artifact("simulate_example", data, state, {})
        artifact["data"] = {**data, "parameters": interactive.public_parameters(args)}
        state = {**state, "capability": "practice",
                 "artifacts": [*(state.get("artifacts") or []), artifact]}
        await self._event(turn, "teaching_state_updated", {
            "kind": "frame_checkpoint", "field": "left_value", "algorithm": "quick_partition",
        }, commit=False)
        return await self._frame_checkpoint_wait(turn, state, checkpoint, "先想一想，再点选或填写答案。")

    async def _frame_checkpoint_wait(self, turn, state, checkpoint, feedback):
        return await self._wait_state(turn, {**state, "capability": "practice", "partial_replies": [feedback]}, {
            "wait_kind": "learner_answer",
            "prompt": f"{feedback}\n\n{checkpoint['prompt']}"[:500],
            "binding": {"capability": "practice", "frame_checkpoint": "先想一想"},
            "wait_payload": {"frame_checkpoint": checkpoint},
            "options": checkpoint.get("options") or [],
            "allow_free_text": True, "free_text_label": "输入数值或「无」，也可以点选",
        })

    async def _resume_frame_checkpoint(self, turn, state, checkpoint, answer, selected):
        if not await self._checkpoint_pilot_allowed(turn, state):
            return self._finish_with_artifact(state, "已结束这次检查点。", "teaching_response", {})
        try:
            parameters = dict(checkpoint["parameters"])
            question = pilot.Question(
                problem=pilot.Partition(values=parameters["values"], pivot_index=parameters.get("pivot_index", 0)),
                field=checkpoint.get("field") or "left_value",
            )
            expected = tuple(str(item) for item in checkpoint["expected"])
        except (KeyError, TypeError, ValueError):
            return self._finish_with_artifact(
                state, "这道检查点的版本已变化，请重新发起一次。", "teaching_response", {},
            )
        raw = str(selected or answer or "").strip()
        parsed = pilot.parse_answer(question, raw) if raw else None
        if parsed is None:
            return await self._frame_checkpoint_wait(
                turn, state, checkpoint, "请点选一个选项，或只填写一个数值/「无」。",
            )
        correct = parsed == expected
        args = {**parameters, "algorithm": "quick_partition",
                "partition_scheme": parameters.get("partition_scheme") or "pit", "mode": "demonstrate"}
        try:
            data = simulate_example(ExampleInput.model_validate(args))
        except ValueError:
            return self._finish_with_artifact(
                state, "这个算例的条件已失效，请重新发起一次。", "teaching_response", {},
            )
        reply = ("这一步答对了：" if correct else "先核对这一步：")
        reply += f"复算得到 {'、'.join(expected)}。" + (
            "下面是完整一趟划分。" if correct else "对照完整一趟划分，看看差异从哪一步开始。"
        )
        teaching = TeachingState.model_validate(state["teaching"])
        add_evidence(teaching, kind="practice_feedback", ref=f"frame-checkpoint:{turn.id}", summary=reply, data={
            "correct": correct, "assisted": False, "recorded_grade": False,
            "form": "left_value", "expected": list(expected), "answer": list(parsed),
        })
        state = {**state, "teaching": dump_state(teaching)}
        await self._save_teaching(turn, state, event={
            "kind": "frame_checkpoint_observed", "field": checkpoint.get("field"),
            "correct": correct, "assisted": False,
        })
        text, artifact = self._artifact("simulate_example", data, state, {})
        artifact["data"] = {**data, "parameters": interactive.public_parameters(args)}
        return self._finish_explicit({**state, "text": reply, "artifact": artifact})

    async def _scenario_wait(self, turn, state, prompt, key, frozen):
        return await self._wait_state(turn, state, {
            "wait_kind": "learner_answer", "prompt": prompt,
            "binding": {"capability": "practice"}, "options": frozen.get("choices"),
            "allow_free_text": True, "free_text_label": "提交判断",
            "wait_payload": {key: frozen, "capability": "practice"},
        })


    async def _resume_scenario_practice(self, turn, state, practice, answer, selected):
        if await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(state, "请先完成当前的独立验证。", "teaching_response", {})
        from app.services.teaching_runtime.p4.intent import resumed_request

        if not selected and (request := resumed_request(answer)) is not None:
            if not request:
                return self._finish_with_artifact(state, "已结束这次算例练习。", "teaching_response", {})
            if not self._has_started_task(state):
                return await self._route_new_chat_request(turn, state, request)
            return await self._scenario_wait(turn, state, practice["prompt"], "scenario_practice", practice)
        if _HINT_REQUEST.search(answer):
            return await self._scenario_wait(
                turn, state, practice["prompt"] + "\n先从初态逐步写下每次操作的变化。", "scenario_practice", practice,
            )
        if selected:
            answer = next((item["label"] for item in practice.get("choices", ()) if item["id"] == selected), "")
        tokens = interactive.answer_tokens(answer)
        if not tokens or len(tokens) > 24:
            return await self._scenario_wait(turn, state, practice["prompt"], "scenario_practice", practice)
        expected = practice["expected"]
        if expected and all(re.fullmatch(r"-?\d+", value) for value in expected) and any(
            not re.fullmatch(r"-?\d+", value) for value in tokens
        ):
            return await self._scenario_wait(turn, state, practice["prompt"], "scenario_practice", practice)
        correct = tokens == [value.casefold() for value in expected]
        position = next((i for i, (chosen, actual) in enumerate(zip(tokens, expected), 1)
                         if chosen != actual.casefold()), min(len(tokens), len(expected)) + 1)
        difference = f"{practice['field']}第 {position} 项" if not correct else ""
        note = "已核验，回答正确。" if correct else f"先核对{difference}。本题复算得到 {' '.join(expected)}。"
        data = {"correct": correct, "assisted": True, "recorded_grade": False, "form": practice["form"]}
        skill = (skills.resolve_skill(practice["skill_id"]) if practice.get("skill_id")
                 else skills.skill_for(practice.get("topic") or "", "scenario_" + practice["form"]))
        if skill:
            matched = tokens == [item.casefold() for item in practice.get("alternative", ())]
            data["diagnostic"] = skills.observation(
                skill, correct=correct, assisted=True, rule_version="scenario.v1",
                shape=interactive.example_shape(practice["parameters"]), difference=difference, matched=matched,
                matched_candidates=(practice["candidate_id"],) if matched and practice.get("candidate_id") else (),
            )
            if matched and not correct:
                note += f"{skill.claim}。{skill.probe}"
        return self._finish_with_artifact(state, note, "practice_feedback", data)


    async def _start_example_comparison(self, turn, state, changes, base_turn_id=None, *,
                                        base=None, apply=False, focus=None):
        if (not turn.conversation_id.startswith("chat-") or (state.get("task_context") or {}).get("run_id")
                or await self._independent_check(turn.stu_id, state["course_id"], state=state)):
            return self._finish_with_artifact(state, "当前可在普通对话里对照这个算例。", "teaching_response", {})
        base_turn_id = base_turn_id or (focus or {}).get("base_turn_id")
        artifact_id = (focus or {}).get("artifact_id")
        base = base or await self._versioned_example(
            turn, state, base_turn_id, artifact_id=artifact_id,
        )
        if base and state.get("visual_spec"):
            try:
                edited = self._visual_spec_arguments(state)
                changes = interactive.visual_changes(base, edited or {})
            except ValueError:
                changes = None
        if not base or not isinstance(changes, dict):
            return self._finish_with_artifact(state, "先打开一个同会话的算例，再选择要改的条件。", "teaching_response", {})
        revision = (await self._example_revision(turn, base_turn_id, artifact_id)) + 1
        try:
            compared = interactive.comparison(
                interactive.public_parameters(base), changes,
                revision=revision, base_turn_id=base_turn_id,
            )
        except ValueError:
            return self._finish_with_artifact(
                state, "改动后的算例条件不完整或超出演算范围，请检查输入。", "teaching_response", {},
            )
        names = {"capacity": "容量", "start": "起点", "neighbor_order": "邻接顺序", "edges": "边",
                 "values": "数组", "operations": "操作序列", "pivot_index": "枢轴下标",
                 "weighted_edges": "带权边", "target_vertex": "终点", "path_method": "最短路方法"}
        description = "；".join(f"{names.get(key, key)}从 {value['before']} 改为 {value['after']}"
                                for key, value in compared["changes"].items())
        event = {
            "kind": "scenario_revision", "fields": list(compared["changes"]), "revision": revision,
            "applied": bool(apply),
            "trigger": "canvas" if state.get("visual_spec") else "workbench_command" if base_turn_id else "message_intent",
        }
        if apply:
            teaching = TeachingState.model_validate(state["teaching"])
            teaching.example_arguments = compared["parameters"]
            add_artifact(teaching, artifact_type="example_comparison",
                         data={**compared, "applied": True}, status="validated")
            state["teaching"] = dump_state(teaching)
            await self._save_teaching(turn, state, event=event)
            detail = self._comparison_outcome(compared)
            return self._finish_with_artifact(
                state, f"已应用为 V{revision}：{description}。{detail}",
                "example_comparison", {**compared, "applied": True},
            )
        await self._event(turn, "teaching_state_updated", event, commit=False)
        prompt = f"{description}。预测从第几步开始出现状态差异？输入步号。如果整段状态相同，填 0。"
        return await self._scenario_wait(turn, state, prompt, "example_comparison",
                                         {**compared, "base_turn_id": base_turn_id, "prompt": prompt})

    @staticmethod
    def _comparison_outcome(compared: dict) -> str:
        after = compared.get("after") or {}
        parameters = compared.get("parameters") or {}
        target = parameters.get("target_vertex") or after.get("target")
        routes = after.get("routes") or {}
        route = routes.get(target) if target else None
        parts = []
        if route:
            parts.append(f"最短路径 {' → '.join(map(str, route))}")
        if after.get("distance") is not None:
            parts.append(f"距离 {after['distance']}")
        ties = (after.get("ties") or {}).get(target or "") if target else None
        if ties:
            alternate = "、".join(" → ".join(map(str, item.get("route") or [])) for item in ties)
            parts.append(f"并列路径：{alternate}，长度相同，不能宣称唯一")
        if not parts and compared.get("first"):
            parts.append(f"第一次状态差异在第 {compared['first']} 步")
        return "；".join(parts) + "。" if parts else ""


    async def _resume_example_comparison(self, turn, state, revision, answer):
        if await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(state, "请先完成当前的独立验证。", "teaching_response", {})
        matched = re.fullmatch(r"(?:第\s*)?(\d{1,3})(?:\s*步)?[。 ]*", unicodedata.normalize("NFKC", answer).strip())
        if answer.strip() in ("退出", "跳过", "结束练习"):
            return self._finish_with_artifact(state, "已退出算例对照。", "teaching_response", {})
        if not matched:
            return await self._scenario_wait(turn, state, revision["prompt"], "example_comparison", revision)
        teaching = TeachingState.model_validate(state["teaching"])
        teaching.example_arguments = revision["parameters"]
        state["teaching"] = dump_state(teaching)
        first = revision["first"]
        prediction = int(matched[1])
        note = f"第一次状态差异出现在第 {first} 步。" if first else "这两组条件在本次演算中得到相同的步骤状态。"
        return self._finish_with_artifact(
            state, ("预测正确。" if prediction == first else "请对照两份轨迹。") + note,
            "example_comparison", {**revision, "prediction": prediction},
        )


    async def _resume_reviewed_question(self, turn, state: RuntimeGraphState, resume, payload) -> RuntimeGraphState:
        if await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(
                state, "先完成当前的独立验证题，再回到带练。", "teaching_response", {},
            )
        question = self._reviewed_question(payload)
        if question is None:
            return self._finish_with_artifact(
                state, "原题版本已更新，请重新出题。", "teaching_response", {},
            )
        answer = str(resume.get("answer") or "").strip()
        hint_rung = int(payload.get("practice_hint_rung") or 0)
        assisted = hint_rung > 0
        if _HINT_REQUEST.search(answer) or _HINT_ONLY.search(answer):
            await self._record_scaffold(turn, state, outcome="hint_requested", observed_rung=1,
                                        evidence_ref=f"question:{question.question_id}")
            return await self._reviewed_wait(turn, {
                **state, "partial_replies": [question.hint or "先指出题目给了哪些条件，再做第一步。"],
            }, question, hint_rung=1)
        if _NEXT_PRACTICE.fullmatch(answer):
            return await self._reviewed_practice(turn, state, question.section_code, method=question.method)
        if question.question_type == "single_choice":
            selected = str(resume.get("selected_option") or "").upper()
            typed = re.fullmatch(r"(?:我选|选|答案是)?\s*([ABCD])[。.!！ ]*", answer.upper())
            answer = selected if selected in question.options else typed[1] if typed else ""
            if answer not in question.options:
                return await self._reviewed_wait(turn, {
                    **state, "partial_replies": ["可以选一个选项，或者告诉我你想核对哪一步。"],
                }, question, hint_rung=hint_rung)
        if question.item_kind == "practice_sequence_fill":
            normalized = unicodedata.normalize("NFKC", answer).strip("[] ")
            if not re.fullmatch(r"[+-]?\d+(?:[\s,、]+[+-]?\d+)*", normalized):
                return await self._reviewed_wait(turn, {
                    **state, "partial_replies": ["请按题面顺序填写各个整数。"],
                }, question, hint_rung=hint_rung)
            answer = ",".join(re.findall(r"[+-]?\d+", normalized))
        grade = grade_question(question, answer)
        if grade["status"] != "graded":
            return self._finish_with_artifact(
                state, "这道题需要人工复核，当前无法给出确定的评分。",
                "practice_feedback", {"question_id": question.question_id, "requires_manual_review": True},
            )
        await self._record_scaffold(
            turn, state,
            outcome=("assisted" if assisted else "independent") + ("_correct" if grade["correct"] else "_incorrect"),
            evidence_ref=f"question:{question.question_id}", observed_rung=hint_rung,
        )
        reply = "回答正确。" if grade["correct"] else f"这次的答案是 {grade['expected']}。"
        if grade["correct"] and assisted:
            reply += " 这次用过提示，可以换一道同类题自己试一遍。"
        diagnostic = skills.resource_skill({"source": question.source}, f"section.{question.section_code}", question.method)
        matched_candidates = ()
        if diagnostic and not grade["correct"]:
            bound = question.option_misconceptions.get(answer, {})
            if bound.get("id") and diagnostic.candidate(str(bound["id"])):
                matched_candidates = (str(bound["id"]),)
        return self._finish_with_artifact(
            state, f"{reply}\n\n{grade['explanation']}" if grade["explanation"] else reply,
            "practice_feedback", {"question_id": question.question_id, "section_code": question.section_code,
                                  "correct": grade["correct"], "assisted": assisted, "recorded_grade": False,
                                  **({"diagnostic": skills.observation(
                                      diagnostic, correct=grade["correct"], assisted=assisted,
                                      rule_version=str(question.source.get("rule_version", question.rule_id)),
                                      shape=f"rule:{question.structure_signature}",
                                      matched_candidates=matched_candidates,
                                  )} if diagnostic else {})},
        )


    async def _practice_from_arguments(self, turn, state: RuntimeGraphState,
                                       arguments: dict[str, Any], *,
                                       example_id: str | None = None,
                                       title: str = "") -> RuntimeGraphState:
        teaching = TeachingState.model_validate(state["teaching"])
        args = dict(arguments)
        args["mode"] = "practice"
        args.pop("prediction", None)
        if (args.get("algorithm") == "bfs" and not args.get("challenge")
                and re.search(r"下一步|单步|考我一步", str(state.get("message") or ""))):
            args["challenge"] = "next_vertex"
        if (args.get("algorithm") == "quick_partition" and args.get("partition_scheme", "pit") == "pit"
                and args.get("values") and await self._checkpoint_pilot_allowed(turn, state)):
            try:
                problem = pilot.Partition(values=args["values"], pivot_index=args.get("pivot_index", 0))
            except ValueError as exc:
                return self._checkpoint_pilot_result(state, self._pilot_input_error(exc), "quick_partition")
            return await self._start_checkpoint_pilot(turn, state, "quick_partition", problem, state["message"])
        try:
            result = simulate_example(ExampleInput.model_validate(args))
        except Exception as exc:
            return await self._apply_decision(turn, state, TeachingDecision(
                kind="wait", strategy="clarify", rationale="练习参数不完整或不合 Schema。",
                expected_observation="学生补充合法题目数据或改用画布。",
                wait=WaitDirective(
                    kind="clarification",
                    prompt=f"这道题的数据还不完整，不能直接出题：{str(exc)[:160]}。请补充题目或换一个示例。",
                    expected_fields=["visual_spec"], allow_free_text=True,
                    options=[{"id": "random_example", "label": "换一个随机示例（推荐）",
                              "recommended": True, "description": "从预置题池重新抽一道"}],
                    binding={"capability": "practice"},
                ),
            ))
        question = str(result.get("question") or "").strip()
        if not question:
            return await self._apply_decision(turn, state, TeachingDecision(
                kind="wait", strategy="clarify", rationale="该示例没有可判分的题面。",
                expected_observation="学生选择演示或换一个示例。",
                wait=WaitDirective(
                    kind="clarification", prompt="这个知识点目前只有演示示例。要先看演示，还是换一道可判分的题？",
                    expected_fields=["choice"],
                    options=[
                        {"id": "demo", "label": "先完整演示（推荐）", "recommended": True,
                         "description": "展示确定性步骤"},
                        {"id": "random_example", "label": "换一道可判分的题", "description": "从预置题池重抽"},
                    ],
                    allow_free_text=True, binding={"capability": "practice"},
                ),
            ))
        capability_state = {
            "pending_example_id": example_id,
            "pending_arguments": args,
            "pending_question": question[:500],
            "last_example_id": example_id or teaching.capability_state.get("last_example_id"),
        }
        teaching.example_arguments = {k: v for k, v in args.items() if k not in {"prediction", "mode", "challenge"}}
        set_capability(teaching, "practice", capability_state=capability_state)
        state["teaching"] = dump_state(teaching)
        prompt = f"{result.get('description') or ''}\n\n{question}".strip()
        decision = TeachingDecision(
            kind="wait", strategy="practice", rationale="先给题并等待作答，作答前不展示步骤。",
            expected_observation="学生提交预测答案。",
            wait=WaitDirective(
                kind="learner_answer", prompt=prompt[:500], expected_fields=["prediction"],
                options=[
                    {"id": "change_example", "label": "换一个示例", "description": "重新随机抽一道"},
                    *([] if state.get("hints_only") or any(
                        action.get("after_answer") for action in state.get("pending_actions", [])
                    ) else [{"id": "demo", "label": "先完整演示", "description": "放弃本题，查看完整步骤"}]),
                ],
                allow_free_text=True, free_text_label="直接输入答案",
                binding={
                    "capability": "practice",
                    "tool": "simulate_example", "arguments": args, "missing": ["prediction"],
                    "example_id": example_id or "", "title": title,
                    "source_message": str(state.get("message") or "")[:400],
                },
            ),
        )
        return await self._apply_decision(turn, state, decision)


