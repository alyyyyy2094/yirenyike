"""P4 诊断、计划、复习与任务对话方法组；由 P4TeachingRuntime 组合。"""
from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.core.config import settings
from app.services.teaching_runtime.p3.runtime import RuntimeGraphState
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
        node_uid = str(task_context.get("node_uid") or teaching.goal.node_uid or "").strip()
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
        if prerequisite_mode != "off" and node_uid:
            try:
                from app.services.prerequisite_gap_service import (
                    PrerequisiteGapRequest,
                    PrerequisiteGapService,
                )

                gap = await PrerequisiteGapService().build(
                    self.db, int(state["student_id"]),
                    PrerequisiteGapRequest(
                        course_id=int(state["course_id"]),
                        node_uid=node_uid,
                        section_uid=section_uid or None,
                        focus=str((state.get("current_action") or {}).get("focus") or "") or None,
                        max_depth=2,
                    ),
                )
                if prerequisite_mode == "shadow":
                    await self._event(turn, "prerequisite_gap", gap, commit=False)
                else:
                    data["prerequisite_gap"] = gap
                    if gap.get("status") == "ok" and gap.get("gaps"):
                        top = gap["gaps"][0]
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
        return self._finish_with_artifact(state, "\n".join(text_lines), "diagnosis_report", data)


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
