"""P4 诊断、计划、复习与任务对话方法组；由 P4TeachingRuntime 组合。"""
from __future__ import annotations

from typing import Any
from uuid import uuid4
import json
import re

from app.core.config import settings
from app.services.teaching_runtime.capabilities import FREE_TEXT_OPTION
from app.services.teaching_runtime.p3.runtime import RuntimeGraphState
from app.services.teaching_runtime.p4.actions import consecutive_misses
from app.services.teaching_runtime.p4.decisions import TeachingDecision, WaitDirective
from app.services.teaching_runtime.p4.state import TeachingState


class RolesMixin:
    async def _keep_plan_wait(self, turn, state, payload, feedback):
        return await self._wait_state(turn, {**state, "partial_replies": [feedback]}, {
            "wait_kind": (turn.input or {}).get("wait_kind"), "prompt": payload.get("prompt"),
            "binding": payload.get("binding"), "wait_payload": payload,
            "options": payload.get("options"), "allow_free_text": payload.get("allow_free_text", True),
            "free_text_label": payload.get("free_text_label"),
        })


    async def _diagnose_turn(self, turn, state: RuntimeGraphState,
                             message: str) -> RuntimeGraphState:
        teaching = TeachingState.model_validate(state["teaching"])
        task_context = state.get("task_context") or {}
        section_uid = str(task_context.get("section_uid") or "") or (
            teaching.goal.scope[5:] if teaching.goal.scope.startswith("node:") else "")
        task_node_uid = str(task_context.get("node_uid") or "").strip()
        node_uid = task_node_uid
        if not node_uid:
            resolved_uid, resolved_section = await self._resolve_node_context(state, message)
            if resolved_uid:
                node_uid = resolved_uid
                if not section_uid and resolved_section:
                    section_uid = resolved_section
        if not node_uid:
            node_uid = str(teaching.goal.node_uid or "").strip()
        if not node_uid and teaching.goal.scope.startswith("node:"):
            node_uid = teaching.goal.scope[5:]
        facts: list[str] = []
        hypotheses: list[str] = []
        unknowns: list[str] = []
        data: dict[str, Any] = {"facts": facts, "hypotheses": hypotheses, "unknowns": unknowns}
        if section_uid:
            try:
                from app.schemas.learning_section import DiagnoseSectionRequest
                from app.services.learning_section_service import LearningSectionService

                report = await LearningSectionService().diagnose(
                    self.db, int(state["student_id"]),
                    DiagnoseSectionRequest(course_id=int(state["course_id"]),
                                           section_uid=section_uid, limit=5),
                )
                payload = report.model_dump(mode="json")
                facts.append(f"小节：{payload.get('section_name') or section_uid}；状态：{payload.get('status') or '未知'}。")
                facts.append(f"最近错题 {len(payload.get('recent_errors') or [])} 条；"
                             f"卡点 {len(payload.get('stuck_points') or [])} 条；"
                             f"错题共性 {len(payload.get('mistake_patterns') or [])} 条。")
                hypotheses.extend(
                    str(item.get("description") or item.get("pattern") or "")[:160]
                    for item in (payload.get("mistake_patterns") or [])[:3]
                    if item.get("description") or item.get("pattern"))
                unknowns.append("是否真正掌握仍需独立验证；本诊断不写掌握度。")
                data["section_name"] = payload.get("section_name")
            except Exception as exc:
                unknowns.append(f"小节证据读取失败：{str(exc)[:120]}")
        else:
            try:
                from app.services.learning_evidence_snapshot import LearningEvidenceSnapshotService

                snapshot = await LearningEvidenceSnapshotService().build(
                    self.db, int(state["student_id"]), int(state["course_id"]))
                payload = snapshot.model_dump(mode="json")
                for item in (payload.get("facts") or [])[:5]:
                    facts.append(str(item.get("detail") or item.get("text") or item.get("kind") or "")[:160])
                for item in (payload.get("hypotheses") or [])[:5]:
                    hypotheses.append(str(item.get("detail") or item.get("claim") or item.get("kind") or "")[:160])
                for item in (payload.get("unknowns") or [])[:5]:
                    unknowns.append(str(item.get("detail") or item.get("text") or item.get("kind") or "")[:160])
                data["section_name"] = "整课"
            except Exception as exc:
                unknowns.append(f"学情证据暂不可用：{str(exc)[:120]}")
        prerequisite_mode = settings.TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS
        focus = self._resolve_focus(teaching, state, str(message or ""))
        trigger = bool(re.search(
            r"为什么|是不是|基础|先修|前置|卡在哪|诊断|总错|没学好", str(message or ""),
        ))
        if not trigger and focus:
            evidence_focus = "queue" if focus == "fifo" else focus
            trigger = consecutive_misses(teaching.strategy_attempts, focus=evidence_focus) >= 2
        deviation = self._first_deviation(teaching, state)
        gap: dict[str, Any] | None = None
        if prerequisite_mode != "off" and node_uid:
            try:
                builder = getattr(self, "_knowledge_pack_bundle", None)
                request_kwargs = dict(
                    course_id=int(state["course_id"]), node_uid=node_uid,
                    section_uid=section_uid or None, focus=focus, message=str(message or ""),
                    step=deviation.get("step"), field=deviation.get("field"),
                    chosen=deviation.get("chosen"), expected=deviation.get("expected"),
                    capability="diagnose", diagnostic=True, max_depth=2,
                )
                if builder is not None:
                    pack, gap = await builder(
                        turn, state, str(message or ""),
                        node_uid=node_uid, section_uid=section_uid or None,
                        focus=focus, capability="diagnose", diagnostic=True,
                        step=deviation.get("step"), field=deviation.get("field"),
                        chosen=deviation.get("chosen"), expected=deviation.get("expected"),
                    )
                else:
                    from app.services.kg_knowledge_pack import KnowledgePackService
                    _, gap = await KnowledgePackService().build_with_gap(
                        self.db, int(state["student_id"]), **request_kwargs,
                    )
                if gap is not None:
                    await self._event(turn, "prerequisite_gap", gap, commit=False)
                if prerequisite_mode == "on" and trigger and gap is not None:
                    if deviation:
                        data["first_deviation"] = deviation
                    data["prerequisite_gap"] = gap
                    top_top = self._gap_top(gap)
                    if gap.get("status") == "ok" and top_top:
                        top = top_top
                        mastery = top.get("mastery") or {}
                        facts.append(
                            f"前置：{top.get('node_name')}；掌握度 {mastery.get('degree')}/5；"
                            f"答过 {mastery.get('answered')} 次；状态 {mastery.get('status')}；"
                            f"证据：{str((top.get('evidence') or {}).get('text') or '')[:100]}"
                        )
                        decision = gap.get("decision") or {}
                        hypotheses.append(
                            f"可能与前置“{top.get('node_name')}”未稳住有关；"
                            f"建议 {decision.get('recommended')}，需检查题验证。"
                        )
                        unknowns.append("是否为前置缺口尚未验证；本诊断不写掌握度。")
                    else:
                        unknowns.append(
                            f"先修诊断状态：{gap.get('status')}；{gap.get('message') or ''}"
                        )
            except Exception as exc:
                unknowns.append(f"先修诊断暂不可用：{str(exc)[:120]}")

        text_lines = ["诊断（只读，不写掌握度）"]
        text_lines += [f"事实：{item}" for item in facts[:5]] or ["事实：暂时没有可核验的本人证据。"]
        text_lines += [f"暂定假设：{item}" for item in hypotheses[:4]]
        text_lines += [f"未知：{item}" for item in unknowns[:4]]
        text_lines.append("下一步：先做一道独立验证或补先修，再根据结果更新判断。")
        text = "\n".join(text_lines)
        top = self._gap_top(gap) if (
            prerequisite_mode == "on" and trigger and gap
            and gap.get("status") == "ok"
        ) else None
        if top:
            decision = gap.get("decision") or {}
            recommended = str(decision.get("recommended") or "keep_current")
            mastery_status = (top.get("mastery") or {}).get("status")
            if recommended == "probe_prerequisite" and (top.get("probe") or {}).get("available"):
                issued = await self._issue_prerequisite_probe(turn, state, data, text, gap, top)
                if issued is not None:
                    return issued
                text += (
                    f"\n\n暂时没有可用的前置检查题，建议先回看或补练前置"
                    f"“{top.get('node_name')}”。"
                )
            elif recommended == "explain_only" and mastery_status == "unseen":
                text += (
                    f"\n\n前置“{top.get('node_name')}”还没有作答记录，只能算“未确认”，不判薄弱。"
                    "要不要先做一道检查题确认？"
                )
            elif recommended in {"review_prerequisite", "probe_prerequisite"}:
                text += f"\n\n建议先回看或补练前置“{top.get('node_name')}”，再回到当前知识点。"
        return self._finish_with_artifact(state, text, "diagnosis_report", data)


    async def _resolve_node_context(self, state: RuntimeGraphState,
                                    message: str) -> tuple[str | None, str | None]:
        from app.services.course_scope import load_scope
        from app.services.kg_knowledge_pack import _resolve_message_node
        from app.services.learning_target_service import build_index, direct_sections

        try:
            _, graph_data, _ = await load_scope(self.db, int(state["course_id"]))
        except Exception:
            return None, None
        nodes = graph_data.get("nodes") or []
        node = _resolve_message_node(graph_data, message)
        if node is None:
            return None, None
        node_uid = str(node.get("uid") or "").strip() or None
        section_uid = None
        try:
            sections = direct_sections(build_index(graph_data), node)
            if len(sections) == 1:
                section_uid = str(sections[0].get("uid") or "").strip() or None
        except Exception:
            pass
        return node_uid, section_uid

    @staticmethod
    def _focus_from_text(value: str) -> str | None:
        text = str(value or "").strip().lower()
        if not text:
            return None
        if any(key in text for key in ("队首", "出队", "先进先出", "front", "next_vertex", "queue_state")):
            return "fifo"
        if any(key in text for key in (
            "重复入队", "标记", "发现", "visited", "duplicate_enqueue", "访问序列",
        )):
            return "discovery"
        if any(key in text for key in ("方向", "队尾")):
            return "orientation"
        if any(key in text for key in ("枢轴", "pivot")):
            return "pivot"
        if any(key in text for key in ("扫描", "指针")):
            return "scan"
        if any(key in text for key in ("坑", "填")):
            return "hole"
        return None

    def _resolve_focus(self, teaching: TeachingState, state: RuntimeGraphState,
                       message: str) -> str | None:
        explicit = str(
            (state.get("current_action") or {}).get("focus") or state.get("focus") or ""
        ).strip()
        if explicit:
            return explicit
        from_message = self._focus_from_text(message)
        if from_message:
            return from_message
        for item in reversed(teaching.evidence):
            data = item.data or {}
            if item.kind == "first_deviation":
                raw = str(data.get("focus") or "").strip()
                if raw in {"queue", "fifo"}:
                    return "fifo"
                if raw in {"discovery", "orientation", "scan", "hole", "pivot"}:
                    return raw
            if item.kind == "practice_feedback":
                difference = data.get("difference")
                values = [
                    data.get("form"), data.get("field"),
                    difference.get("label") if isinstance(difference, dict) else None,
                ]
                for value in values:
                    focus = self._focus_from_text(str(value or ""))
                    if focus:
                        return focus
            if item.kind in {"compare_trace", "first_deviation"} and (
                data.get("status") == "difference" or data.get("step") is not None
            ):
                field = str(data.get("field") or "").strip()
                if field in {"queue", "front", "rear", "count", "next_vertex", "queue_state"}:
                    return "fifo"
                if field in {"visited", "node", "stack"}:
                    return "discovery"
        return None

    @staticmethod
    def _gap_top(gap: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(gap, dict):
            return None
        gaps = gap.get("gaps") or []
        if not gaps:
            return None
        uid = (gap.get("decision") or {}).get("node_uid")
        if uid:
            for item in gaps:
                if isinstance(item, dict) and item.get("node_uid") == uid:
                    return item
        return gaps[0] if isinstance(gaps[0], dict) else None

    @staticmethod
    def _deviation_text(value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, (list, tuple)):
            text = " ".join(str(item) for item in value)
        elif isinstance(value, dict):
            text = json.dumps(value, ensure_ascii=False)
        else:
            text = str(value)
        text = " ".join(text.split())
        return text[:120] or None

    def _deviation_payload(self, data: dict[str, Any]) -> dict[str, Any]:
        raw_step = data.get("step")
        try:
            step = int(raw_step) if raw_step is not None else None
        except (TypeError, ValueError):
            step = None
        field = str(data.get("field") or "").strip()[:40] or None
        return {
            "step": step,
            "field": field,
            "chosen": self._deviation_text(data.get("chosen")),
            "expected": self._deviation_text(data.get("expected")),
        }

    def _first_deviation(self, teaching: TeachingState, state: RuntimeGraphState) -> dict[str, Any]:
        tool = state.get("tool_result") or {}
        if isinstance(tool, dict) and tool.get("status") == "difference":
            payload = self._deviation_payload(tool)
            if any(payload.values()):
                return payload
        for item in reversed(teaching.evidence):
            data = item.data or {}
            if item.kind in {"compare_trace", "first_deviation"} and (
                data.get("status") == "difference" or data.get("step") is not None
            ):
                payload = self._deviation_payload(data)
                if any(payload.values()):
                    return payload
        for item in reversed(teaching.evidence):
            if item.kind != "practice_feedback":
                continue
            difference = (item.data or {}).get("difference")
            if not isinstance(difference, dict) or difference.get("chosen") is None:
                continue
            label = str(difference.get("label") or "").strip()
            step = None
            field = label[:40] or None
            matched = re.fullmatch(r"第\s*(\d+)\s*步\s*(.+)", label)
            if matched:
                step = int(matched.group(1))
                field = matched.group(2).strip()[:40] or None
            return {
                "step": step,
                "field": field,
                "chosen": self._deviation_text(difference.get("chosen")),
                "expected": self._deviation_text(difference.get("expected")),
            }
        return {}


    async def _issue_prerequisite_probe(self, turn, state: RuntimeGraphState,
                                        data: dict[str, Any], text: str,
                                        gap: dict[str, Any], top: dict[str, Any]) -> RuntimeGraphState | None:
        from app.services.learning_general_resources import exposed_rule_variants
        from app.services.learning_preview_exposure import record_preview_exposure
        from app.services.prerequisite_probe import select_probe

        student = int(state["student_id"])
        course_id = int(state["course_id"])
        try:
            seen = await exposed_rule_variants(self.db, student, course_id)
        except Exception:
            seen = set()
        question = select_probe(top.get("node_name"), seen=seen)
        if question is None:
            return None
        try:
            exposure = await record_preview_exposure(
                self.db, student=student, course_id=course_id,
                source_kind="runtime_preview", source_id=f"probe:{getattr(turn, 'id', '')}",
                variant_signature=question.shape,
            )
            if exposure is None:
                return None
        except Exception:
            # 曝光记录失败不阻断诊断；题目仍带结构签名，后续判分不写掌握度。
            pass
        probe_descriptor = top.get("probe") or {}
        prerequisite = {
            "node_uid": top.get("node_uid"),
            "node_name": top.get("node_name"),
            "depth": top.get("depth"),
            "mastery": top.get("mastery"),
            "why": top.get("why"),
            "where": top.get("where"),
            "what_if_missing": top.get("what_if_missing"),
            "evidence": top.get("evidence"),
            "decision": gap.get("decision"),
        }
        payload = {
            "version": 1,
            "prerequisite": prerequisite,
            "current": gap.get("current"),
            "question": question.model_dump(mode="json"),
            "section_code": str(probe_descriptor.get("section_code") or ""),
            "topic_key": str(probe_descriptor.get("topic_key") or ""),
            "recorded_grade": False,
        }
        lines = [text]
        why = top.get("why") or {}
        where = top.get("where") or {}
        what_if = top.get("what_if_missing") or {}
        if why.get("available"):
            lines.append(f"为什么：{why.get('text')}")
        if where.get("available"):
            lines.append(f"在哪一步：{where.get('text')}")
        if what_if.get("available"):
            lines.append(f"不补会怎样：{what_if.get('text')}")
        lines.append("下面是一道前置检查题（不计分、不写掌握度）。答对回当前知识点，答错先补这个前置。")
        diagnosis_text = "\n".join(lines)
        options = [
            {"id": key, "label": key, "description": str(value)[:200]}
            for key, value in (question.choices or {}).items()
        ]
        artifact = {
            "artifact_id": f"artifact-{uuid4().hex[:20]}",
            "type": "diagnosis_report", "version": "1.0.0", "status": "validated",
            "source_refs": ["prerequisite_gap:v1"], "dependency_refs": [],
            "data": {**data, "probe_issued": True},
        }
        next_state = {
            **state,
            "partial_replies": [diagnosis_text],
            "artifacts": [*(state.get("artifacts") or []), artifact],
        }
        return await self._wait_state(turn, next_state, {
            "wait_kind": "learner_answer",
            "prompt": question.prompt(),
            "binding": {"capability": "diagnose", "prerequisite_probe": True},
            "wait_payload": {
                "prerequisite_probe": payload,
                "current_action": state.get("current_action"),
            },
            "options": options[:4],
            "allow_free_text": True,
            "free_text_label": "输入作答",
        })


    async def _prerequisite_probe_wait(self, turn, state: RuntimeGraphState,
                                       probe: dict[str, Any], feedback: str = "") -> RuntimeGraphState:
        from app.services.teaching_runtime.p4 import course_checkpoints

        try:
            question = course_checkpoints.RuleQuestion.model_validate(probe.get("question") or {})
        except Exception:
            return self._finish_with_artifact(
                state, "这道前置检查题已失效，可以继续当前知识点。", "teaching_response", {},
            )
        prompt = question.prompt()
        if feedback:
            prompt = f"{feedback}\n\n{prompt}"
        options = [
            {"id": key, "label": key, "description": str(value)[:200]}
            for key, value in (question.choices or {}).items()
        ]
        return await self._wait_state(turn, state, {
            "wait_kind": "learner_answer",
            "prompt": prompt,
            "binding": {"capability": "diagnose", "prerequisite_probe": True},
            "wait_payload": {
                "prerequisite_probe": probe,
                "current_action": state.get("current_action"),
            },
            "options": options[:4],
            "allow_free_text": True,
            "free_text_label": "输入作答",
        })


    async def _resume_prerequisite_probe(self, turn, state: RuntimeGraphState,
                                         resume: dict[str, Any],
                                         probe: dict[str, Any]) -> RuntimeGraphState:
        from app.services.teaching_runtime.p4 import course_checkpoints

        try:
            question = course_checkpoints.RuleQuestion.model_validate(probe.get("question") or {})
        except Exception:
            return self._finish_with_artifact(
                state, "这道前置检查题已失效，可以继续当前知识点。", "teaching_response", {},
            )
        selected = str(resume.get("selected_option") or "").strip()
        raw = selected if selected and selected != FREE_TEXT_OPTION else str(resume.get("answer") or "").strip()
        if not raw:
            return await self._prerequisite_probe_wait(turn, state, probe, "请选择一个选项，或输入答案。")
        parsed = question.answer(raw)
        if parsed is None:
            return await self._prerequisite_probe_wait(
                turn, state, probe, "请按题面要求作答：选择一个选项，或按顺序填写答案。",
            )
        expected = tuple(question.key.split(",")) if question.answer_fields else (question.key,)
        correct = parsed == expected
        prerequisite = probe.get("prerequisite") or {}
        current = probe.get("current") or {}
        branch = "return_to_current" if correct else "remediate_prerequisite"
        result_data = {
            "prerequisite_probe": True,
            "prerequisite": prerequisite.get("node_name"),
            "prerequisite_uid": prerequisite.get("node_uid"),
            "current_node": current.get("node_name"),
            "mastery": prerequisite.get("mastery"),
            "evidence": prerequisite.get("evidence"),
            "why": prerequisite.get("why"),
            "where": prerequisite.get("where"),
            "what_if_missing": prerequisite.get("what_if_missing"),
            "correct": correct,
            "recorded_grade": False,
            "branch": branch,
            "recommended": "keep_current" if correct else "remediate_prerequisite",
        }
        await self._event(turn, "prerequisite_probe_observed", {
            "prerequisite": prerequisite.get("node_name"),
            "prerequisite_uid": prerequisite.get("node_uid"),
            "correct": correct,
            "recorded_grade": False,
            "branch": branch,
            "question_shape": question.shape,
        }, commit=False)
        if correct:
            text = (
                f"前置“{prerequisite.get('node_name')}”检查通过。"
                f"回到当前知识点“{current.get('node_name') or '当前知识点'}”继续补练；"
                "本题不计分、不写掌握度。"
            )
            return self._finish_with_artifact(state, text, "practice_feedback", result_data)
        feedback = (
            f"前置“{prerequisite.get('node_name')}”这一步还没稳住。"
            f"先补这个前置，再回到“{current.get('node_name') or '当前知识点'}”。"
            "本题不计分、不写掌握度。"
        )
        artifact = {
            "artifact_id": f"artifact-{uuid4().hex[:20]}",
            "type": "practice_feedback", "version": "1.0.0", "status": "validated",
            "source_refs": ["prerequisite_probe:v1"], "dependency_refs": [],
            "data": result_data,
        }
        state = {
            **state,
            "partial_replies": [feedback],
            "artifacts": [*(state.get("artifacts") or []), artifact],
        }
        section_code = str(probe.get("section_code") or "").strip()
        if section_code:
            state = await self._switch_capability(turn, state, "practice")
            return await self._reviewed_practice(turn, state, section_code)
        return self._finish_with_artifact(
            {**state, "partial_replies": []}, feedback, "practice_feedback", result_data,
        )


    async def _issue_misconception_probe(
        self, turn, state: RuntimeGraphState, message: str, *,
        prefix_text: str = "", artifact_data: dict[str, Any] | None = None,
        artifact_type: str = "practice_feedback",
    ) -> RuntimeGraphState | None:
        """从已核验小包挑一道不计分误区检查；无来源或独立验证期返回 None。"""
        from app.services.learning_misconception_probe import select_probe

        try:
            if await self._independent_check(
                int(state["student_id"]), int(state["course_id"]), state=state,
            ):
                return None
        except Exception:  # noqa: BLE001 — 判定异常按保护处理
            return None
        builder = getattr(self, "_knowledge_pack_bundle", None)
        pack = None
        if builder is not None:
            try:
                pack, _ = await builder(
                    turn, state, message, capability=str(state.get("capability") or "practice"),
                )
            except Exception:  # noqa: BLE001
                pack = None
        else:
            try:
                from app.services.kg_knowledge_pack import KnowledgePackService
                pack = await KnowledgePackService().build_for_turn(
                    self.db, int(state["student_id"]), course_id=int(state["course_id"]),
                    node_uid=str((state.get("task_context") or {}).get("node_uid") or "") or None,
                    section_uid=(state.get("task_context") or {}).get("section_uid"),
                    message=message, capability=str(state.get("capability") or "practice"),
                )
            except Exception:  # noqa: BLE001
                pack = None
        if not pack:
            return None
        from app.services.learning_misconception_probe import (
            candidates_from_pack, select_probe,
        )
        if not candidates_from_pack(pack):
            # 预算裁剪可能去掉卡片扩展/微知识点；检查题需要完整白名单来源，
            # 只在内部重建同样经核验的只读来源，不改变发给模型的小包。
            try:
                from app.services.kg_knowledge_pack import KnowledgePackService
                teaching = TeachingState.model_validate(state["teaching"])
                task_context = state.get("task_context") or {}
                node_uid = (
                    str(task_context.get("node_uid") or "").strip()
                    or str(teaching.goal.node_uid or "").strip()
                    or (teaching.goal.scope[5:] if teaching.goal.scope.startswith("node:") else "")
                ) or None
                full_pack = await KnowledgePackService().build_for_probe(
                    self.db, int(state["student_id"]), course_id=int(state["course_id"]),
                    node_uid=node_uid,
                    section_uid=task_context.get("section_uid") or self._section_uid,
                    message=message, focus=str((state.get("current_action") or {}).get("focus") or "") or None,
                )
                if candidates_from_pack(full_pack):
                    pack = full_pack
            except Exception:  # noqa: BLE001 — 来源重建失败则跳过检查题
                pass
        try:
            selected = await select_probe(
                self.db, int(state["student_id"]), int(state["course_id"]), pack,
            )
        except Exception:  # noqa: BLE001 — 曝光失败不阻断教学
            selected = None
        if selected is None:
            return None
        candidate, probe = selected
        await self._event(turn, "misconception_probe_issued", {
            "probe_id": candidate.item_id,
            "source": candidate.source,
            "item_id": candidate.item_id,
            "scored": False,
        }, commit=False)
        next_state: RuntimeGraphState = {**state}
        if prefix_text:
            next_state["partial_replies"] = [
                *(state.get("partial_replies") or []), prefix_text,
            ]
        if artifact_data is not None:
            from uuid import uuid4
            artifact = {
                "artifact_id": f"artifact-{uuid4().hex[:20]}",
                "type": artifact_type, "version": "1.0.0", "status": "validated",
                "source_refs": [], "dependency_refs": [], "data": artifact_data,
            }
            next_state["artifacts"] = [*(state.get("artifacts") or []), artifact]
        return await self._misconception_probe_wait(turn, next_state, probe)


    async def _misconception_probe_wait(
        self, turn, state: RuntimeGraphState, probe: dict[str, Any], feedback: str = "",
    ) -> RuntimeGraphState:
        choices = probe.get("choices") if isinstance(probe.get("choices"), dict) else {
            "A": "正确", "B": "错误",
        }
        options = [
            {"id": key, "label": f"{key}. {value}", "description": ""}
            for key, value in choices.items()
        ]
        prompt = str(probe.get("prompt") or "判断以下说法是否正确。")
        if feedback:
            prompt = f"{feedback}\n\n{prompt}"
        return await self._wait_state(turn, state, {
            "wait_kind": "learner_answer",
            "prompt": prompt[:500],
            "binding": {
                "kind": "misconception_probe",
                "source": probe.get("source"),
                "item_id": probe.get("item_id"),
                "scored": False,
            },
            "wait_payload": {
                "misconception_probe": probe,
                "current_action": state.get("current_action"),
            },
            "options": options[:4],
            "allow_free_text": True,
            "free_text_label": "选择 A/B，或输入 正确/错误",
        })


    async def _resume_misconception_probe(
        self, turn, state: RuntimeGraphState, resume: dict[str, Any],
        probe: dict[str, Any],
    ) -> RuntimeGraphState:
        from app.services.learning_misconception_probe import feedback_text, grade_probe

        selected = str(resume.get("selected_option") or "").strip()
        answer = str(resume.get("answer") or "").strip()
        correct = grade_probe(probe, answer, selected)
        if correct is None:
            return await self._misconception_probe_wait(
                turn, state, probe, "请选择 A 或 B，或直接回答“正确/错误”。",
            )
        await self._event(turn, "misconception_probe_observed", {
            "probe_id": probe.get("probe_id") or probe.get("item_id"),
            "source": probe.get("source"),
            "item_id": probe.get("item_id"),
            "correct": correct,
            "recorded_grade": False,
            "scored": False,
        }, commit=False)
        data = {
            "misconception_probe": True,
            "probe_id": probe.get("probe_id") or probe.get("item_id"),
            "source": probe.get("source"),
            "item_id": probe.get("item_id"),
            "node_name": probe.get("node_name"),
            "correct": correct,
            "recorded_grade": False,
            "scored": False,
            "branch": "acknowledged" if correct else "recheck_claim",
        }
        return self._finish_with_artifact(
            state, feedback_text(probe, correct), "practice_feedback", data,
        )


    async def _plan_turn(self, turn, state: RuntimeGraphState,
                         message: str) -> RuntimeGraphState:
        teaching = TeachingState.model_validate(state["teaching"])
        goal = (message or teaching.goal.text).strip()
        if not goal:
            return await self._apply_decision(turn, state, TeachingDecision(
                kind="wait", strategy="clarify", rationale="规划需要先知道学习目标。",
                expected_observation="学生给出想学的小节/章节/整门课。",
                wait=WaitDirective(
                    kind="clarification", prompt="你想学哪一节、哪一章，还是先做整门课规划？",
                    expected_fields=["goal"], allow_free_text=True,
                    options=[
                        {"id": "tutor", "label": "先讲清楚目标", "description": "让助手先解释可选范围"},
                        {"id": "practice", "label": "直接练一道（推荐）", "recommended": True,
                         "description": "不知道学什么时，先做题找薄弱点"},
                    ],
                    binding={"capability": "plan"},
                ),
            ))
        try:
            from app.schemas.learning_target import ResolveTarget
            from app.services.learning_target_service import LearningTargetService

            resolution = await LearningTargetService().resolve(
                self.db, int(state["student_id"]),
                ResolveTarget(course_id=int(state["course_id"]), goal=goal[:400]),
            )
            candidates = [
                {"section_uid": item.section_uid, "section_name": item.section_name,
                 "node_uid": getattr(item, "node_uid", None)}
                for item in (getattr(resolution, "candidates", []) or [])[:5]
                if getattr(item, "section_uid", None)
            ]
        except Exception as exc:
            candidates = []
            error = str(exc)[:120]
        else:
            error = ""
        if not candidates:
            text = "还没有匹配到明确的小节目标。" + (f"（{error}）" if error else "") \
                + " 请补充章节/小节名，或先做一次练习让系统观察薄弱点。"
            return self._finish_with_artifact(state, text, "plan_draft",
                                              {"candidates": [], "goal": goal})
        lines = [f"目标草案：{goal}", "可选小节："]
        lines += [f"{index}. {item['section_name']}" for index, item in enumerate(candidates, 1)]
        lines.append("确认目标后会走原目标会话/路线流程；本回合不会创建任务。")
        return self._finish_with_artifact(state, "\n".join(lines), "plan_draft",
                                          {"goal": goal, "candidates": candidates,
                                           "creates_task": False})


    async def _review_turn(self, turn, state: RuntimeGraphState,
                           message: str) -> RuntimeGraphState:
        try:
            from app.services.consolidation_service import ReviewService

            due = await ReviewService().due_items(int(state["student_id"]), self.db, 10)
        except Exception as exc:
            return self._finish_with_artifact(
                state, f"复习队列暂不可用：{str(exc)[:120]}", "review_card",
                {"items": [], "error": str(exc)[:120]})
        items = list(due.get("items") or []) if isinstance(due, dict) else []
        if not items:
            return self._finish_with_artifact(
                state, "今天没有到期复习项。可以继续当前任务，或让我出一道新题。",
                "review_card", {"items": [], "due": 0})
        lines = [f"今天有 {len(items)} 个到期复习项："]
        public_items = []
        for index, item in enumerate(items[:8], 1):
            title = str(item.get("concept") or item.get("question") or item.get("kg_node_name") or "复习项")
            lines.append(f"{index}. {title}")
            public_items.append({"item_id": item.get("item_id") or item.get("id"),
                                 "title": title, "due_date": item.get("due_date")})
        lines.append("选择一项后我再读取题面/答案；作答前不会展示答案。")
        return self._finish_with_artifact(state, "\n".join(lines), "review_card",
                                          {"items": public_items, "due": len(items)})


    def _task_chat(self, turn, state: RuntimeGraphState) -> RuntimeGraphState:
        context = dict(state.get("task_context") or {})
        text = (
            f"当前任务是「{context.get('goal') or '学习任务'}」。"
            "开始/暂停/继续/结束/换题/提交必须使用正式操作按钮；"
            "普通聊天不会写任务、作答或掌握度。"
        )
        return self._finish_with_artifact(state, text, "teaching_response",
                                          {"run_id": context.get("run_id"),
                                           "status": context.get("status")})
