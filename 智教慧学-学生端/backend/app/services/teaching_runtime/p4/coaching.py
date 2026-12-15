"""P4 检查点试点与 BFS 带练：从主运行时拆出的方法组，仍由 P4TeachingRuntime 组合。"""
from __future__ import annotations

import asyncio
import re
import unicodedata
from dataclasses import asdict
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from app.core.config import settings
from app.models.teaching_runtime import LearningTurn
from app.services import learning_interactive_examples as interactive, learning_skill_diagnostics as skills
from app.services.learning_examples.catalog import select_example
from app.services.learning_external_exercises import exercise_reference, inline_exercise_reference
from app.services.learning_online_search import public_query
from app.services.learning_preview_exposure import record_preview_exposure
from app.services.learning_tool_topics import topic_from_message as _topic_from_message
from app.services.teaching_runtime.p3.runtime import RuntimeGraphState, iso, utcnow
from app.services.teaching_runtime.p4 import actions, contract, course_checkpoints, pilot, practice_selection
from app.services.teaching_runtime.p4.bfs_coaching import (
    BFS_SKILL_HELP, bfs_probe, bfs_shape, observed_queue, verification_question,
)
from app.services.teaching_runtime.p4.common import (
    _ACTION_BOUNDARY, _EXERCISE_CARD_REQUEST, _EXERCISE_ONLINE, _HINT_ONLY,
    _HINT_REQUEST, _NEXT_PRACTICE, _TOPIC_SWITCH,
)
from app.services.teaching_runtime.p4.coordinator import CoordinatorError, build_step_input
from app.services.teaching_runtime.p4.decisions import TeachingDecision, WaitDirective
from app.services.teaching_runtime.p4.preflight import graph_data_supplied
from app.services.teaching_runtime.p4.state import (
    TeachingState, add_artifact, add_evidence, dump_state,
)


class CoachingMixin:
    async def _checkpoint_pilot_allowed(self, turn, state: RuntimeGraphState) -> bool:
        return (
            settings.TEACHING_RUNTIME_CHECKPOINT_PILOT != "off"
            and turn.conversation_id.startswith("chat-")
            and not (state.get("task_context") or {}).get("run_id")
            and not state.get("current_action")
            and not state.get("pending_actions")
            and not (turn.input or {}).get("material")
            and not await self._independent_check(turn.stu_id, state["course_id"], state=state)
        )

    def _checkpoint_pilot_result(self, state, message, method, **details):
        return self._finish_with_artifact(
            {**state, "capability": "practice"}, message, "practice_feedback",
            {"checkpoint_pilot": method, "recorded_grade": False, **details},
        )

    @staticmethod
    def _pilot_skill(record, focus: str):
        method = record.question.topic
        if method == "bfs":
            form = "duplicate_enqueue" if focus == "discovery" else record.question.field
        elif method == "section:4.1" and record.question.field in {"ask:array", "ask:entry", "ask:index"}:
            form = "ask:array"
        else:
            form = record.question.field
        return skills.skill_for(method, form)

    def _pilot_diagnostic(self, record, correct: bool, *, focus: str = "") -> dict:
        """把对话小测的最终判分接到现有诊断规则；不写掌握度。"""
        focus = focus or record.focus
        skill = self._pilot_skill(record, focus)
        if skill is None:
            return {}
        rule_version = getattr(record.question, "rule_version", "") or record.problem_version or "pilot/1"
        shape = getattr(record.question, "shape", "") or record.case_id
        matched = record.question.topic == "bfs" and focus == "discovery" and not correct
        return {"diagnostic": skills.observation(
            skill, correct=correct, assisted=record.assisted, rule_version=rule_version,
            shape=shape, difference="" if correct else focus, matched=matched,
            matched_candidates=(skill.hypothesis,) if matched and skill.hypothesis else (),
        )}

    @staticmethod
    def _pilot_input_error(exc: ValueError) -> str:
        if hasattr(exc, "errors"):
            return str(exc.errors(include_url=False)[0]["msg"]).removeprefix("Value error, ")
        return str(exc)

    async def _checkpoint_pilot_entry(self, turn, state, message, *, clarification_retry=False):
        entry = pilot.ENTRY.match(message)
        topic = entry["topic"] if entry else "快排"
        method: pilot.Method = "quick_partition" if topic in ("快排", "快速排序") else "bfs"
        if entry and entry["kind"] == "隔日复验":
            return await self._checkpoint_pilot_recall(turn, state, method)
        try:
            problem = pilot.parse_prompt(method, message)
        except ValueError as exc:
            reason = self._pilot_input_error(exc)
            if clarification_retry:
                return self._checkpoint_pilot_result(state, reason, method)
            return await self._wait_state(turn, {**state, "capability": "practice"}, {
                "wait_kind": "clarification", "prompt": reason[:350],
                "binding": {"capability": "practice"},
                "wait_payload": {"checkpoint_pilot_input": method},
            })
        if clarification_retry and problem is None:
            return self._checkpoint_pilot_result(state, "题面仍不完整，本轮未判对错。", method)
        if method == "bfs" and problem is None and graph_data_supplied(unicodedata.normalize("NFKC", message)):
            state = await self._switch_capability(turn, state, "practice")
            if arguments := self._explicit_arguments(message, algorithm="bfs"):
                return await self._practice_from_arguments(turn, state, arguments)
            return await self._problem_data_wait(turn, state, message)
        return await self._start_checkpoint_pilot(turn, state, method, problem, message)

    async def _checkpoint_pilot_history(self, turn, state, method, *, same_chat=False):
        query = select(LearningTurn).where(
            LearningTurn.stu_id == turn.stu_id,
            LearningTurn.input["course_id"].as_integer() == state["course_id"],
            LearningTurn.id != turn.id, LearningTurn.deleted_at.is_(None),
            LearningTurn.status == "finished",
            LearningTurn.wait_payload["checkpoint_completion"]["method"].as_string() == method,
        )
        if same_chat:
            query = query.where(LearningTurn.conversation_id == turn.conversation_id)
        else:
            query = query.where(LearningTurn.created_at >= utcnow() - timedelta(days=30))
        return await self.db.scalar(query.order_by(LearningTurn.created_at.desc(), LearningTurn.id.desc()).limit(1))

    async def _checkpoint_course_entry(self, turn, state, entry):
        action, topics, related = entry
        if len(topics) != 1 or related:
            prompt = ("这个细知识点暂无单独核验规则。可以选一个相关小节做通用带练。"
                      if related else "这个名称对应多个规则，请选一个。")
            return await self._wait_state(turn, {**state, "capability": "practice"}, {
                "wait_kind": "clarification", "prompt": prompt,
                "binding": {"capability": "practice"},
                "options": [{"id": topic, "label": pilot.topic_label(topic)} for topic in topics[:4]],
                "allow_free_text": False,
                "wait_payload": {"checkpoint_course_topics": topics[:4], "checkpoint_course_action": action},
            })
        method = topics[0]
        if action == "外部带练":
            return await self._request_external_practice(turn, state, method, "外部出题")
        if action == "隔日复验":
            return await self._checkpoint_pilot_recall(turn, state, method)
        return await self._start_checkpoint_pilot(turn, state, method, None, "")

    async def _request_external_practice(self, turn, state, method, message, *, previous=""):
        await self._remember_topic(turn, state, message)
        focus = course_checkpoints.exercise_focus(method, message)
        if _EXERCISE_ONLINE.search(message):
            label, section = course_checkpoints.exercise_scope(method)
            query = public_query(message, section or None) or label
            language = " 英文" if "英文" in message else " 中文" if "中文" in message else ""
            arguments = {"query": query + language, "kind": "exercise", "online": "expand"}
            if section:
                arguments["section_code"] = section
            decision = self._tool_decision("find_reference", arguments, state)
            result = await self._decision_state(turn, state, decision)
            result["decision"]["external_practice"] = {"method": method, "focus": focus, "previous": previous}
            return result
        return await self._start_external_practice(turn, state, method, focus=focus, previous=previous)

    async def _start_external_practice(self, turn, state, method, *, focus="", previous="", online_status=""):
        if not await self._checkpoint_pilot_allowed(turn, state):
            return self._checkpoint_pilot_result(state, "请先完成当前的独立验证，再开始对话练习。", method)
        label, _ = course_checkpoints.exercise_scope(method)
        state = await self._switch_capability(turn, state, "practice")
        teaching = TeachingState.model_validate(state["teaching"])
        prior = teaching.capability_state.get("external_practice") or {}
        if not previous and prior.get("method") == method:
            previous = prior.get("form", "")
        feedback = f"为你选了一道{label}新题。"
        if online_status in {"unavailable", "disabled"}:
            feedback = "在线检索暂不可用，继续使用站内可核验的新题。"
        elif online_status == "searched":
            feedback = "下面是站内可核验的新题。找到的原站入口可在资料卡中查看。"
        elif online_status:
            feedback = "在线暂未发现新的练习入口，先做一道站内可核验的新题。"
        return await self._issue_checkpoint_pilot(
            turn, state, method, focus=focus, stage="practice", mode=settings.TEACHING_RUNTIME_CHECKPOINT_PILOT,
            seen=[], feedback=feedback, case_id=turn.id, prior_focus=previous, standalone=True,
            prefer_inline=bool(online_status),
        )

    async def _start_checkpoint_pilot(self, turn, state, method, problem, message, *, wrong_answer=False):
        mode = settings.TEACHING_RUNTIME_CHECKPOINT_PILOT
        stage: pilot.Stage = "probe"
        focus = {"bfs": "fifo", "quick_partition": "scan"}.get(method, "")
        feedback = ("最终答案和按题面复算的结果不同，先核对一个中间步骤。" if wrong_answer
                    else "先核对一个步骤。可以直接回答，也可以说「结束小测」。")
        question = None
        seen = [problem.shape] if problem else []
        if problem:
            try:
                if observation := pilot.supplied_observation(problem, message):
                    selected, raw = observation
                    target = pilot.expected(selected)
                    answer = pilot.parse_answer(selected, raw)
                    if answer is None:
                        return self._checkpoint_pilot_result(state, "这条记录的格式还无法核对，请重写该步骤。", method)
                    focus = pilot.focus_for(selected, answer)
                    stage = "transfer" if answer == target else "practice"
                    feedback = ("你提交的这一步与题面复算一致。换一题独立试试。" if stage == "transfer"
                                else f"你写的 {pilot.display_answer(selected, answer)} 与这一步的复算有差异。"
                                     f"{pilot.teaching_hint(method, focus)}")
                elif re.search(r"队列\s*[:：=]|high\s*(?:=|停在)|归位\s*[:：=]", message, re.I):
                    return self._checkpoint_pilot_result(
                        state, "请明确要核对的操作位置和答案，例如「处理完 C 后队列=[D]」或「high=2」。", method,
                    )
                elif isinstance(problem, pilot.Graph):
                    question = pilot.Question(problem=problem, field="queue", vertex=problem.start)
                    stage = "practice"
                else:
                    question = pilot.Question(problem=problem, field="high_stop")
                    stage = "practice"
            except ValueError as exc:
                return self._checkpoint_pilot_result(state, self._pilot_input_error(exc), method)
        prior_focus = None
        if problem is None and not wrong_answer and await self._personalization_enabled(turn.stu_id):
            previous = await self._checkpoint_pilot_history(turn, state, method)
            if previous:
                earlier = previous.wait_payload["checkpoint_completion"]
                if not earlier["correct"]:
                    focus = prior_focus = earlier["focus"]
                    stage = "practice"
                    feedback = "上次的新题还没独立做对，这次先核对同一个检查点。"
        return await self._issue_checkpoint_pilot(
            turn, state, method, focus=focus, stage=stage, mode=mode, seen=seen,
            feedback=feedback, case_id=turn.id, question=question, prior_focus=prior_focus,
        )

    async def _issue_checkpoint_pilot(self, turn, state, method, *, focus, stage, mode, seen, feedback,
                                      case_id, question=None, probes=0, prior_focus=None, recall_origin=None,
                                      locked=False, standalone=False, prefer_inline=False, target=None, source_ids=None,
                                      action="continue_hint"):
        from app.services.learning_general_resources import exposed_rule_variants, reserved_verification_variants
        from app.services.learning_run_service import LearningRunService

        if stage != "recall" and len(seen) >= 8:
            return self._checkpoint_pilot_result(state, "这次带练已到题数上限。可以稍后重新开始。", method)
        if not locked:
            await LearningRunService()._lock_student(self.db, turn.stu_id)
        known = set(seen)
        pilot_shapes = method in pilot.TOPICS
        known.update(await exposed_rule_variants(self.db, turn.stu_id, state["course_id"], include_pilot_shapes=pilot_shapes))
        known.update(await reserved_verification_variants(
            self.db, turn.stu_id, state["course_id"], include_pilot_shapes=pilot_shapes,
        ))
        alternative = False
        shadow = None
        if target:
            if target.previous_shape:
                known.add(target.previous_shape)
            question = practice_selection.select(target, known, source_ids)
            if source_ids is None and (question is None or practice_selection.has_inline_target(target, known)):
                _, section = course_checkpoints.exercise_scope(method)
                arguments = {"query": target.query, "section_code": section, "kind": "exercise", "online": "expand"}
                result = await self._decision_state(turn, state, self._tool_decision("find_reference", arguments, state))
                result["decision"]["adaptive_practice"] = asdict(target)
                return result
            if question is None:
                return self._checkpoint_pilot_result(
                    state, "暂时没有符合这次练习目标的未见题。可以换个考法，或发来想练的题。", method,
                )
            if source_ids is not None and not question.inline_source:
                feedback += "\n\n这次使用站内可复算题。"
        elif standalone:
            question = course_checkpoints.select_external_question(
                method, focus, prior_focus or "", known, prefer_inline=prefer_inline,
            )
            if question and question.inline_source:
                feedback = "下面这道授权外部练习可直接在对话里作答。"
        elif question is None:
            if mode == "shadow":
                shadow = pilot.shadow_decision(method, focus, stage, known)
            question, alternative = pilot.choose_question(method, focus, stage, known, mode)
        if question is None:
            if standalone and not any(item["type"] == "find_reference" for item in state.get("artifacts") or []):
                _, section = course_checkpoints.exercise_scope(method)
                return await self._practice_source_fallback(turn, state, {"section_code": section})
            return self._checkpoint_pilot_result(state, f"{feedback}\n\n暂时没有合适的未见新题。", method)
        shape = question.shape
        async with self.db.begin_nested() as reservation:
            for signature in dict.fromkeys([*seen, shape] if case_id == turn.id else [shape]):
                exposure = await record_preview_exposure(
                    self.db, student=turn.stu_id, course_id=state["course_id"], source_kind="runtime_preview",
                    source_id=f"pilot:{turn.id}", variant_signature=signature,
                )
                if exposure is None:
                    await reservation.rollback()
                    return self._checkpoint_pilot_result(state, "这道题的曝光状态无法确认，请稍后重试。", method)
        causes = pilot.initial_causes(method) if method in pilot.TOPICS else {}
        if prior_focus and prior_focus in causes:
            causes[prior_focus] = 1
        record = contract.freeze(pilot.PilotWait(
            case_id=case_id, mode=mode, question=question, stage=stage,
            focus=question.field if isinstance(question, course_checkpoints.RuleQuestion) else focus,
            causes=causes,
            seen=list(dict.fromkeys([*seen, shape])), probes=probes + int(stage == "probe"),
            prior_focus=prior_focus, recall_origin=recall_origin, standalone=standalone,
            action=action,
        ))
        await self._event(turn, "teaching_state_updated", {
            "kind": "checkpoint_pilot_selected", "method": method, "stage": stage, "mode": mode,
            "case_id": case_id, "field": question.field, "action": action,
            "selection": "active" if alternative else "fixed",
            **contract.summary(record),
            **({"active_has_advantage": alternative}
               if stage == "probe" and mode != "fixed" and method in pilot.TOPICS else {}),
            **({"shadow": shadow} if shadow else {}),
        }, commit=False)
        return await self._checkpoint_pilot_wait(turn, state, record, feedback)

    async def _checkpoint_pilot_wait(self, turn, state, record: pilot.PilotWait, feedback: str):
        stage_label = {"probe": "核对一步", "practice": "定向练习", "contrast": "换一种做法",
                       "transfer": "独立新题", "recall": "隔日无提示新题"}
        question = record.question
        course_question = isinstance(question, course_checkpoints.RuleQuestion)
        if record.standalone:
            if question.inline_source:
                source = inline_exercise_reference(question.reference_id)
                if source is None:
                    return self._checkpoint_pilot_result(state, "这道外部题的来源已撤回。可以说「换一道」继续。", question.topic)
                heading = f"授权外部题 · {source['publisher']}《{source['title']}》· 中文改编 · CC BY 2.5 CA"
            else:
                source = exercise_reference(question.topic, reference_id=question.reference_id) if question.reference_id else None
                heading = f"站内新题 · 题型参考 {source['publisher']}" if source else "站内新题"
            existing_urls = {item.get("url") for artifact in state.get("artifacts") or []
                             if artifact.get("type") == "find_reference"
                             for item in artifact.get("data", {}).get("sources", [])}
            if source and source["url"] not in existing_urls and not record.assisted and not record.format_retry:
                sources = dict(source, kind="exercise", guide=source.get("guide") or "原站可另行练习。")
                _, artifact = self._artifact("find_reference", {"sources": [sources]}, state, {})
                state = {**state, "artifacts": [*(state.get("artifacts") or []), artifact]}
        else:
            heading = stage_label[record.stage]
        return await self._wait_state(turn, {**state, "capability": "practice", "partial_replies": [feedback]}, {
            "wait_kind": "learner_answer",
            "prompt": f"{heading}\n\n{question.prompt()}",
            "binding": {"capability": "practice", "checkpoint_pilot": heading},
            "wait_payload": {"checkpoint_pilot": record.model_dump(mode="json")},
            "options": [{"id": key, "label": key} for key in question.choices] if course_question else [],
            "allow_free_text": True, "free_text_label": "输入答案，或说结束小测",
        })

    async def _resume_checkpoint_pilot(self, turn, state, message, raw):
        try:
            record = pilot.PilotWait.model_validate(raw)
        except ValueError:
            return self._finish_with_artifact(
                state, "这道核对题的规则版本已变化，请重新开始带练。", "teaching_response", {},
            )
        if not contract.verify(record):
            return self._finish_with_artifact(
                state, "这道核对题的契约版本已变化，请重新开始带练。", "teaching_response", {},
            )
        question = record.question
        course_question = isinstance(question, course_checkpoints.RuleQuestion)
        method = question.topic
        if not await self._checkpoint_pilot_allowed(turn, state):
            return self._checkpoint_pilot_result(state, "已结束本轮对话小测，当前可继续原有学习流程。", method)
        if record.standalone:
            return await self._resume_external_practice(turn, state, record, message)
        if not _ACTION_BOUNDARY.search(message):
            legacy_entry = pilot.ENTRY.match(message) or pilot.QUICK_PRACTICE.fullmatch(message)
            course_entry = course_checkpoints.request(message) if not legacy_entry else None
            if legacy_entry or course_entry:
                if record.stage == "recall":
                    self._checkpoint_recall_receipt(turn, record)
                if course_entry:
                    return await self._checkpoint_course_entry(turn, state, course_entry)
                return await self._checkpoint_pilot_entry(turn, state, message)
        if re.fullmatch(r"(?:结束(?:小测)?|暂停(?:小测)?|跳过|退出|算了|换题|换图)[。！! ]*", message.strip()) or _TOPIC_SWITCH.search(message):
            if record.stage == "recall":
                self._checkpoint_recall_receipt(turn, record)
            return self._checkpoint_pilot_result(state, "已结束这道题。可以发来新题面继续。", method)
        if _HINT_REQUEST.search(message) or _HINT_ONLY.search(message) or re.fullmatch(r"提示[。？?！! ]*", message):
            if record.stage == "recall":
                self._checkpoint_recall_receipt(turn, record)
                return self._checkpoint_pilot_result(
                    state, "本次隔日复验已结束。若想看提示，可以开始普通带练。", method, assisted=True,
                )
            if record.stage == "transfer":
                return await self._advance_checkpoint_pilot(
                    turn, state, record, "practice", record.focus, "先切回带练。完成后会换一道新题独立尝试。",
                )
            if record.assisted:
                return await self._checkpoint_pilot_wait(turn, state, record, "刚才的提示仍适用，可以先试一次。")
            record = record.model_copy(update={"assisted": True})
            return await self._checkpoint_pilot_wait(
                turn, state, record, question.help() if course_question else
                pilot.teaching_hint(method, record.focus, contrast=record.stage == "contrast"),
            )
        answer = pilot.parse_answer(record.question, message)
        if answer is None:
            if record.format_retry:
                if record.stage == "recall":
                    self._checkpoint_recall_receipt(turn, record)
                return self._checkpoint_pilot_result(
                    state, "仍无法识别作答格式。本次未判对错，可以重新开始带练。", method,
                )
            record = record.model_copy(update={"format_retry": True})
            return await self._checkpoint_pilot_wait(
                turn, state, record, "请按题面格式填写答案，也可以点击选项。" if course_question else
                "请按题目要求只填写队列、数组、数值或下标。",
            )
        target = pilot.expected(record.question)
        correct = answer == target
        direction_needed = (record.stage == "probe" and record.probes < 2
                            and pilot.needs_direction_check(record.question, answer))
        focus = pilot.focus_for(record.question, answer)
        causes = pilot.update_causes(record.causes, focus, correct)
        record = record.model_copy(update={"causes": causes})
        focus = pilot.preferred_focus(causes, focus)
        decision = actions.next_pilot_action(
            stage=record.stage, focus=record.focus, correct=correct,
            direction_needed=direction_needed, probes=record.probes,
        )
        await self._event(turn, "teaching_state_updated", {
            "kind": "checkpoint_pilot_observed", "method": method, "case_id": record.case_id,
            "stage": record.stage, "field": record.question.field, "correct": correct, "assisted": record.assisted,
            "format_retry": record.format_retry, "prior_checkpoint_used": record.prior_focus is not None,
            "action": decision.action, "action_reason": decision.reason, "focus": focus,
            "candidate_causes": dict(causes),
            "diagnostic": self._pilot_diagnostic(record, correct, focus=focus).get("diagnostic"),
            "response_elapsed_ms": pilot.response_elapsed_ms(record),
            **contract.summary(record),
        }, commit=False)
        if record.stage in ("transfer", "recall"):
            return self._finish_checkpoint_pilot(turn, state, record, correct)
        if correct or record.stage == "contrast":
            note = ("这一步答对了。" if correct and not record.assisted else
                    "这一步用过提示。" if correct else "这个检查点仍需练习。")
            return await self._advance_checkpoint_pilot(
                turn, state, record, "transfer", record.focus,
                f"{note}接下来换一道未见题，自己试一次。", action=decision.action,
            )
        if direction_needed:
            return await self._advance_checkpoint_pilot(
                turn, state, record, "probe", "orientation",
                "这一步有几种可能，请再核对一次队列的书写方向。", action=decision.action,
            )
        next_stage: pilot.Stage = "practice" if record.stage == "probe" else "contrast"
        if course_question:
            teaching = (f"先核对刚才那道题：{question.explanation}\n\n换一种问法再试一次。"
                        if next_stage == "contrast" else f"这道题有一步需要再练。{question.help()}")
        else:
            direction = pilot.direction_feedback(question, answer) if record.focus == "orientation" else ""
            teaching = direction or pilot.teaching_hint(method, focus, contrast=next_stage == "contrast")
        return await self._advance_checkpoint_pilot(
            turn, state, record, next_stage, focus, teaching, action=decision.action,
        )

    async def _resume_external_practice(self, turn, state, record: pilot.PilotWait, message: str):
        question = record.question
        method = question.topic
        message = message.strip()
        if re.fullmatch(r"(?:结束(?:小测|练习)?|跳过|退出|算了)[。！! ]*", message):
            return self._checkpoint_pilot_result(state, "这道练习已结束。", method)
        if not _ACTION_BOUNDARY.search(message) and (
            _NEXT_PRACTICE.fullmatch(message) or _EXERCISE_CARD_REQUEST.search(message) or _TOPIC_SWITCH.search(message)
            or re.match(r"^换(?:题|图)(?:[。！! ]|$)", message)
        ):
            topic = _topic_from_message(message)
            target = course_checkpoints.exercise_topic(topic, message)
            if (not target and _EXERCISE_ONLINE.search(message)
                    and (related := course_checkpoints.related_exercise_topics(message))):
                return await self._checkpoint_course_entry(turn, state, ("外部带练", related, True))
            if ((any(topic.values()) and not target)
                    or self._problem_data_supplied(message, topic_algorithm=topic.get("algorithm", ""))):
                return await self._practice_turn(turn, state, message, force_random=True)
            return await self._request_external_practice(turn, state, target or method, message, previous=record.focus)
        if _HINT_REQUEST.search(message) or _HINT_ONLY.search(message) or re.fullmatch(r"提示[。？?！! ]*", message):
            record = record.model_copy(update={"assisted": True})
            return await self._checkpoint_pilot_wait(turn, state, record, question.help())
        choice = re.fullmatch(r"(?:我选|选|答案是)\s*([ABCD])[。！!]*", message, re.I)
        answer = question.answer(choice[1] if choice else message)
        if answer is None:
            record = record.model_copy(update={"format_retry": True})
            return await self._checkpoint_pilot_wait(turn, state, record, "请按题面顺序填数值，或点击一个选项。")

        target = pilot.expected(question)
        correct = answer == target
        difference = None
        if correct:
            text = "已核验，回答正确。" + ("这次用过提示。" if record.assisted else "")
        elif question.answer_fields:
            label, chosen, expected = next((label, chosen, expected)
                                           for label, chosen, expected in zip(question.answer_fields, answer, target)
                                           if chosen != expected)
            difference = {"label": label, "chosen": chosen, "expected": expected}
            text = f"第一个填写有差异的位置是「{label}」。你填了 {chosen}，复算结果为 {expected}。"
        else:
            chosen, expected = (question.choices[value[0]] for value in (answer, target))
            label = {"queue_state": "该步的队列状态", "duplicate_enqueue": "该步的队列状态",
                     "visit_order": "完整访问顺序", "next_vertex": "下一顶点"}.get(
                question.field, "最终结果",
            )
            if question.field == "visit_order":
                position = next((i for i, pair in enumerate(zip(chosen.split(), expected.split()), 1)
                                 if pair[0] != pair[1]), min(len(chosen.split()), len(expected.split())) + 1)
                label = f"访问序列第 {position} 项"
            difference = {"label": label, "chosen": chosen, "expected": expected}
            text = f"「{label}」需要再核对。你选了 {chosen}，复算结果为 {expected}。"
        if not correct and question.checkpoint_content:
            from app.services.learning_checkpoint_coaching import checkpoint_issue

            issue = checkpoint_issue(question.checkpoint_content, ",".join(answer))
            if issue:
                difference = {"label": issue.label, "chosen": issue.selected, "expected": issue.expected,
                              "position": issue.position}
                text = f"{issue.observation}。{issue.hint}"
        result = {"method": method, "form": question.field, "correct": correct, "assisted": record.assisted,
                  "difference": difference, "reference_id": question.reference_id, "recorded_grade": False,
                  "inline_source": question.inline_source}
        if question.practice_case:
            result["practice_case"] = question.practice_case
        if skill := skills.skill_for(method, question.field):
            raw_answer = ",".join(answer)
            matched_candidates = tuple(
                value for value in [getattr(question, "candidate_answers", {}).get(raw_answer)] if value
            )
            result["diagnostic"] = skills.observation(
                skill, correct=correct, assisted=record.assisted, rule_version=question.rule_version,
                shape=question.shape, difference=(difference or {}).get("label", ""),
                matched=raw_answer in question.misconception_answers,
                matched_candidates=matched_candidates,
            )
            matched = [item for item in result["diagnostic"]["matches"] if skill.candidate(item)]
            if len(matched) > 1:
                claims = "；".join(skill.candidate(item).claim for item in matched)
                text += f"\n\n这次作答还不能区分：{claims}。下一步会用一道短题补足证据。"
            elif matched:
                candidate = skill.candidate(matched[0])
                text += f"\n\n{candidate.claim}。{candidate.probe or skill.probe}"
        teaching = TeachingState.model_validate(state["teaching"])
        teaching.capability_state["external_practice"] = {"method": method, "form": question.field}
        add_evidence(teaching, kind="practice_feedback", ref=f"exercise:{turn.id}", summary=text, data=result)
        state["teaching"] = dump_state(teaching)
        await self._record_scaffold(turn, state, evidence_ref=f"exercise:{turn.id}", observed_rung=int(record.assisted),
                                    outcome=("assisted" if record.assisted else "independent")
                                    + ("_correct" if correct else "_incorrect"))
        suggestion = await self._external_practice_suggestion(turn, state, question, result)
        if question.inline_source:
            text = f"{text}\n\n{question.explanation}"
            if example := interactive.licensed_example(question.reference_id):
                artifact = add_artifact(teaching, artifact_type="licensed_example", data=example,
                                        status="validated", source_refs=[question.reference_id])
                state["teaching"] = dump_state(teaching)
                state["artifacts"] = [*(state.get("artifacts") or []), artifact.model_dump(mode="json")]
        return self._finish_with_artifact(state, f"{text}\n\n{suggestion}", "practice_feedback", result)

    async def _external_practice_suggestion(self, turn, state, question, result: dict) -> str:
        # 模型只选教学建议。判分、首差和确定性讲解始终来自冻结题面。
        if question.field == "duplicate_enqueue":
            choices = {"rule": "一个顶点首次入队时就标记。", "trace": "每次从队首取出顶点后，只写出首次发现的邻点。"}
        elif question.topic == "bfs" and not question.inline_source:
            choices = {"rule": "按队首先出和入队即标记的规则复查。",
                       "trace": "把每次处理后的队列和已访问序列分两行记下来，再核对一次。"}
        elif question.topic == "circular_queue" and not question.inline_source:
            choices = {"rule": "先判断这次操作是否成功，再更新下标和 count。",
                       "trace": "每一步分别记录 front、rear、count，遇到末尾下标时检查取模。"}
        else:
            choices = {"rule": question.help(), "trace": "把题面给出的条件和你用到的规则逐项对照，再试一道同类题。"}
        selected = "rule" if result["correct"] else "trace"
        remaining = self._remaining(state)
        if remaining["model_calls"] > 0 and not state.get("hints_only"):
            payload = build_step_input(
                state=TeachingState.model_validate(state["teaching"]),
                message="请根据本次练习的程序回执，选择一条最合适的后续建议。用 respond 或 finish，reply 只填 rule 或 trace。",
                last_observation={"kind": "practice_feedback", "receipt": result, "suggestions": choices},
                student_id=turn.stu_id, course_id=state["course_id"], section_uid=None, independent_check=False,
                remaining={**remaining, "model_calls": 1, "tool_calls": 0, "expert_calls": 0},
                finalize_only=True, capability="practice",
            )
            payload.update(available_actions=[], available_experts=[])
            if payload["context_budget"].get("fits") is not False:
                self._bump(state, "model_calls")
                await self._event(turn, "model_started", {"purpose": "practice_feedback"})
                try:
                    decision, usage = await asyncio.wait_for(
                        self.coordinator.decide(student_id=turn.stu_id, payload=payload), timeout=3,
                    )
                except (CoordinatorError, TimeoutError):
                    pass
                else:
                    self._record_tokens(state, usage)
                    if decision.kind in {"respond", "finish"} and (reply := (decision.reply or "").strip()) in choices:
                        selected = reply
                await self._event(turn, "model_finished", {"purpose": "practice_feedback"})
        return choices[selected] + " 想继续时可以说「换一道」。"

    async def _advance_checkpoint_pilot(self, turn, state, record, stage, focus, feedback,
                                        action="continue_hint"):
        return await self._issue_checkpoint_pilot(
            turn, state, record.question.topic, stage=stage, focus=focus,
            mode=record.mode, seen=record.seen, feedback=feedback, case_id=record.case_id,
            probes=record.probes, prior_focus=record.prior_focus, action=action,
        )

    @staticmethod
    def _checkpoint_recall_receipt(turn, record):
        turn.wait_payload = {**(turn.wait_payload or {}), "checkpoint_recall": record.recall_origin}

    def _finish_checkpoint_pilot(self, turn, state, record, correct):
        method = record.question.topic
        diagnostic = self._pilot_diagnostic(record, correct)
        receipt = f"这道独立新题{'答对了' if correct else '还需要再练'}。"
        if record.stage == "recall":
            self._checkpoint_recall_receipt(turn, record)
            return self._checkpoint_pilot_result(
                state, receipt, method, correct=correct, phase="delayed_transfer",
                contract=contract.summary(record), **diagnostic,
            )
        turn.wait_payload = {**(turn.wait_payload or {}), "checkpoint_completion": {
            "version": 1, "method": method, "focus": record.focus, "correct": correct,
            "case_id": record.case_id, "mode": record.mode, "seen": record.seen,
            "contract": contract.summary(record),
        }}
        due = iso(turn.created_at + timedelta(days=1))
        return self._checkpoint_pilot_result(
            state, f"{receipt}24～72 小时内回到这个对话，输入「{pilot.topic_label(method)}隔日复验」可做一题不同结构的无提示新题。",
            method, correct=correct, phase="immediate_transfer", recall_available_at=due,
            contract=contract.summary(record), **diagnostic,
        )

    async def _checkpoint_pilot_recall(self, turn, state, method):
        from app.services.learning_run_service import LearningRunService

        await LearningRunService()._lock_student(self.db, turn.stu_id)
        recent = await self._checkpoint_pilot_history(turn, state, method, same_chat=True)
        if recent is None:
            return self._checkpoint_pilot_result(state, "这个对话还没有该方法的独立小测，请先完成一次带练。", method)
        elapsed = utcnow() - recent.created_at
        if elapsed < timedelta(days=1):
            return self._checkpoint_pilot_result(
                state, "现在还未满 24 小时，请到期后回来做无提示新题。", method,
                recall_available_at=iso(recent.created_at + timedelta(days=1)),
            )
        if elapsed > timedelta(days=3):
            return self._checkpoint_pilot_result(state, "本轮隔日复验窗口已结束，可以重新开始带练。", method)
        previous = await self.db.scalar(select(LearningTurn.id).where(
            LearningTurn.stu_id == turn.stu_id, LearningTurn.conversation_id == turn.conversation_id,
            LearningTurn.deleted_at.is_(None),
            (LearningTurn.wait_payload["checkpoint_recall"].as_string() == recent.id)
            | ((LearningTurn.wait_payload["checkpoint_pilot"]["recall_origin"].as_string() == recent.id)
               & (LearningTurn.wait_status == "open") & (LearningTurn.wait_expires_at > utcnow()))
            | ((LearningTurn.input["wait_payload"]["checkpoint_pilot"]["recall_origin"].as_string() == recent.id)
               & LearningTurn.status.in_(("accepted", "running"))),
        ).limit(1))
        if previous:
            return self._checkpoint_pilot_result(state, "这个对话中已有同一轮隔日复验，请查看之前的题或结果。", method)
        summary = recent.wait_payload["checkpoint_completion"]
        return await self._issue_checkpoint_pilot(
            turn, state, method, stage="recall", focus=summary["focus"], mode=summary["mode"],
            seen=summary["seen"], feedback="请自己完成这道新题。", case_id=summary["case_id"],
            recall_origin=recent.id, locked=True,
        )

    async def _start_bfs_coaching(self, turn, state, arguments, message, *, wrong_answer=False):
        if await self._checkpoint_pilot_allowed(turn, state):
            try:
                problem = pilot.parse_prompt("bfs", message)
                if problem is None and arguments.get("edges") and arguments.get("start"):
                    problem = pilot.Graph(
                        edges=arguments["edges"], start=arguments["start"],
                        neighbor_order=arguments.get("neighbor_order") or {},
                    )
            except ValueError as exc:
                return self._checkpoint_pilot_result(state, self._pilot_input_error(exc), "bfs")
            return await self._start_checkpoint_pilot(
                turn, state, "bfs", problem, message, wrong_answer=wrong_answer,
            )
        feedback = "这次遍历答案和按题面复算的结果不同。" if wrong_answer else ""
        skill = "queue"
        shapes = []
        if arguments.get("algorithm") == "bfs" and arguments.get("edges") and arguments.get("start"):
            try:
                shapes = [bfs_shape(arguments["edges"], arguments["start"])]
                observation = observed_queue(arguments, message)
            except ValueError as exc:
                feedback = f"这组队列记录暂不能核对。{str(exc)[:120]}"
            else:
                if observation["status"] == "difference":
                    chosen, expected = observation["chosen"], observation["expected"]
                    skill = "discovery" if len(chosen) > len(set(chosen)) else "queue"
                    feedback = f"第 {observation['step']} 步是最早有记录的差异，你写的是 {chosen}。"
                    if not state.get("hints_only"):
                        feedback += f"按题面复算，这一步的队列是 {expected}。"
                    try:
                        teaching = TeachingState.model_validate(state["teaching"])
                        task = state.get("task_context") or {}
                        add_evidence(
                            teaching, kind="first_deviation", ref=f"bfs_observation:{turn.id}",
                            summary=feedback[:600],
                            data={
                                "step": observation.get("step"), "field": observation.get("field"),
                                "chosen": chosen, "expected": expected, "focus": skill,
                            },
                            run_id=str(task.get("run_id") or "") or None,
                            section_uid=str(task.get("section_uid") or "") or None,
                        )
                        state["teaching"] = dump_state(teaching)
                    except Exception:
                        pass
                elif observation["status"] == "observed_match":
                    feedback = "你写出的队列检查点都与复算相符。"
        if not feedback:
            feedback = "先用一个小问题区分队列顺序和入队标记，再针对卡住的地方练。"
        coach = {"stage": "probe", "seed": turn.id, "skill": skill, "first_skill": skill,
                 "missed": [], "steps": 0, "passed": 0, "shapes": shapes}
        return await self._bfs_coaching_wait(turn, state, coach, feedback)

    async def _bfs_coaching_wait(self, turn, state, coach, feedback):
        if coach["stage"] == "probe":
            question, _ = bfs_probe(coach["seed"], coach["skill"])
            prompt = question["question"]
            options = [{"id": item["value"], "label": item["value"], "description": item["text"]}
                       for item in question["options"]]
        else:
            from app.services.learning_general_resources import exposed_rule_variants
            from app.services.learning_run_service import LearningRunService

            await LearningRunService()._lock_student(self.db, turn.stu_id)
            seen = await exposed_rule_variants(self.db, turn.stu_id, state["course_id"])
            seen.update(coach["shapes"])
            question = verification_question(
                f"{coach['seed']}:{coach['steps']}", coach["skill"], seen, include_new=coach["passed"] == 0,
            )
            if question is None:
                return self._finish_with_artifact(
                    state, f"{feedback}\n\n暂时没有符合这项能力的新变式。", "practice_feedback",
                    {"independent_passed": coach["passed"], "recorded_grade": False},
                )
            async with self.db.begin_nested() as reservation:
                for signature in (question["signature"], question["shape"]):
                    exposure = await record_preview_exposure(
                        self.db, student=turn.stu_id, course_id=state["course_id"],
                        source_kind="runtime_preview", source_id=question["signature"], variant_signature=signature,
                    )
                    if exposure is None:
                        await reservation.rollback()
                        return self._finish_with_artifact(
                            state, f"{feedback}\n\n暂时无法确认题目是未见变式，请稍后再测。", "practice_feedback",
                            {"independent_passed": coach["passed"], "recorded_grade": False},
                        )
            coach = {**coach, "expected": question["expected"],
                     "shapes": [*coach["shapes"], question["shape"]]}
            prompt = f"独立小测 {coach['passed'] + 1}/2\n\n{question['prompt']}"
            options = []
        coach = {**coach, "prompt": prompt, "options": options}
        return await self._wait_state(turn, {**state, "partial_replies": [feedback]}, {
            "wait_kind": "learner_answer", "prompt": prompt,
            "binding": {"capability": "practice", "coaching": coach["stage"]},
            "wait_payload": {"bfs_coaching": coach}, "options": options,
            "allow_free_text": True, "free_text_label": "输入答案，或说结束小测",
        })

    async def _resume_bfs_coaching(self, turn, state, resume, coach):
        answer = str(resume.get("answer") or "").strip()
        if (re.fullmatch(r"(?:结束(?:小测)?|暂停(?:小测)?|算了|退出)[。！ ]*", answer)
                or await self._independent_check(turn.stu_id, state["course_id"], state=state)):
            return self._finish_with_artifact(
                state, f"小测到这里。本次独立答对 {coach['passed']} 道。", "practice_feedback",
                {"independent_passed": coach["passed"], "recorded_grade": False},
            )
        skill = coach["skill"]
        help_requested = bool(_HINT_REQUEST.search(answer) or _HINT_ONLY.search(answer))
        if coach["stage"] == "probe":
            typed = re.fullmatch(r"(?:我选|选|答案是)?\s*([ABCD])[。.!！ ]*", answer.upper())
            choice = resume.get("selected_option") or (typed[1] if typed else "")
            if not choice:
                message = BFS_SKILL_HELP[skill] if help_requested else "请选择一个选项，再核对这一项。"
                return await self._repeat_bfs_coaching_wait(turn, state, {
                    **coach, "assisted_probe": bool(coach.get("assisted_probe") or help_requested),
                }, message)
            _, expected = bfs_probe(coach["seed"], skill)
            observed_gap = choice != expected
            assisted = bool(coach.get("assisted_probe") or help_requested)
            await self._record_scaffold(
                turn, state,
                outcome=("assisted" if assisted else "independent") + ("_incorrect" if observed_gap else "_correct"),
                evidence_ref=f"bfs:{skill}:{coach.get('seed')}",
            )
            missed = [*coach["missed"], skill] if observed_gap or assisted else coach["missed"]
            difficulty = (BFS_SKILL_HELP[skill] if observed_gap
                          else "这一题答对了。")
            if coach["steps"] == 0:
                other = "queue" if skill == "discovery" else "discovery"
                return await self._bfs_coaching_wait(
                    turn, state, {**coach, "skill": other, "missed": missed, "steps": 1, "assisted_probe": False},
                    difficulty,
                )
            next_skill = missed[0] if missed else coach["first_skill"]
            return await self._bfs_coaching_wait(
                turn, state, {**coach, "stage": "verify", "skill": next_skill, "steps": 0},
                f"{difficulty}\n\n接下来换两张新图，看看你能不能自己完成这一项。",
            )

        if not help_requested:
            answer = unicodedata.normalize("NFKC", answer).upper().rstrip("。!. ")
            if re.fullmatch(r"[A-F，,、→\-\s]+", answer):
                answer = re.sub(r"[^A-F]", "", answer)
            elif skill == "discovery" and answer in {"无", "没有", "没有节点"}:
                answer = "无"
            else:
                format_hint = ("请按入队顺序输入节点字母，没有就写「无」。" if skill == "discovery"
                               else "请从队首到队尾输入节点字母。")
                return await self._repeat_bfs_coaching_wait(turn, state, coach, format_hint)
        correct = not help_requested and answer == coach["expected"]
        await self._record_scaffold(
            turn, state,
            outcome=("hint_requested" if help_requested else
                     "independent_correct" if correct else "independent_incorrect"),
            evidence_ref=f"bfs:{skill}:{coach.get('seed')}",
        )
        passed = coach["passed"] + 1 if correct else 0
        feedback = ("这题独立答对了。" if correct else
                    f"{'这题使用了提示。' if help_requested else '这题的答案需要再核对。'}{BFS_SKILL_HELP[skill]}")
        if passed == 2 or coach["steps"] >= 3:
            ending = ("两道不同结构的新题均已独立答对。可从学习目标正式验证，进入到期复测。"
                      if passed == 2 else "本轮小测告一段落，可以继续定向补练后再测。")
            return self._finish_with_artifact(
                state, f"{feedback}\n\n{ending}", "practice_feedback",
                {"independent_passed": passed, "recorded_grade": False, "skill": skill,
                 "coaching_verification": "bfs"},
            )
        return await self._bfs_coaching_wait(turn, state, {
            **coach, "passed": passed, "steps": coach["steps"] + 1,
        }, feedback)

    async def _repeat_bfs_coaching_wait(self, turn, state, coach, feedback):
        return await self._wait_state(turn, {**state, "partial_replies": [feedback]}, {
            "wait_kind": "learner_answer", "prompt": coach["prompt"],
            "binding": {"capability": "practice", "coaching": coach["stage"]},
            "wait_payload": {"bfs_coaching": coach}, "options": coach["options"],
            "allow_free_text": True, "free_text_label": "输入答案，或说结束小测",
        })
