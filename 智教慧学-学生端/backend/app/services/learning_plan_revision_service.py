# -*- coding: utf-8 -*-
"""P7/A702 路线修订建议：按现有学情提议，不自动建任务或改计划。"""
from __future__ import annotations

from app.services.learning_skill_diagnostics import section_targets
from app.schemas.learning_course_status import (
    CourseStatus,
    CourseStatusRequest,
    StudyPlanRead,
    StudyPlanRevisionChange,
    StudyPlanRevisionProposal,
)
from app.services.learning_course_status_service import (
    LearningCourseStatusService,
    LearningStudyPlanService,
)


class LearningPlanRevisionService:
    async def propose(self, db, student: int, course_id: int) -> StudyPlanRevisionProposal:
        current = await LearningStudyPlanService().current(db, student, course_id)
        if current.current is None:
            return StudyPlanRevisionProposal(
                status="none", message="当前没有已确认路线，先生成并确认草案。",
                course_id=course_id,
            )
        status = await LearningCourseStatusService().status(
            db, student, CourseStatusRequest(course_id=course_id)
        )
        from app.services.learning_skill_diagnostics import open_diagnostics

        diagnostics = await open_diagnostics(db, student, course_id)
        return self.from_status_and_plan(status, current.current, course_id, diagnostics)

    @classmethod
    def from_status_and_plan(cls, status: CourseStatus, plan: StudyPlanRead,
                             course_id: int, diagnostics: list[dict] | None = None) -> StudyPlanRevisionProposal:
        sections = {
            section.section_uid: section
            for chapter in status.chapters for section in chapter.sections
        }
        difficult = section_targets(diagnostics or [], sections.values())

        def diagnostic_fields(check):
            return {
                "diagnostic_skill": check["skill_id"],
                "reason": f"「{check['label']}」在 {check['wrong_shapes']} 种题目结构中出现差异，建议安排一次短核验。",
                "evidence_refs": check["wrong_refs"][:12],
            }

        changes: list[StudyPlanRevisionChange] = []
        planned: set[str] = set()
        for step in plan.steps:
            planned.add(step.section_uid)
            section = sections.get(step.section_uid)
            check = difficult.get(step.section_uid)
            if check and step.available:
                changes.append(StudyPlanRevisionChange(
                    kind="keep_weak", section_uid=step.section_uid, section_name=step.section_name,
                    method=step.method, **diagnostic_fields(check),
                ))
            elif step.completed or (section is not None and section.status == "verified"):
                changes.append(StudyPlanRevisionChange(
                    kind="remove_verified", section_uid=step.section_uid,
                    section_name=step.section_name, method=step.method,
                    reason="该小节已独立验证，可从路线移除",
                    evidence_refs=(section.evidence.refs if section else [])[:12],
                ))
            elif not step.available:
                changes.append(StudyPlanRevisionChange(
                    kind="stale", section_uid=step.section_uid,
                    section_name=step.section_name, method=step.method,
                    reason="小节能力或图谱身份已变化，需重新核对",
                ))
            elif section is not None and section.status == "observed_difficulty":
                changes.append(StudyPlanRevisionChange(
                    kind="keep_weak", section_uid=step.section_uid,
                    section_name=step.section_name, method=step.method,
                    reason="有错题/卡点/到期复习，建议保留并前置",
                    evidence_refs=section.evidence.refs[:12],
                ))
            else:
                changes.append(StudyPlanRevisionChange(
                    kind="keep", section_uid=step.section_uid,
                    section_name=step.section_name, method=step.method,
                    reason="暂无新证据，保留原安排",
                ))
        for section in sections.values():
            if section.section_uid in planned:
                continue
            if check := difficult.get(section.section_uid):
                changes.append(StudyPlanRevisionChange(
                    kind="add_weak", section_uid=section.section_uid, section_name=section.section_name,
                    **diagnostic_fields(check),
                ))
            elif section.status == "observed_difficulty":
                changes.append(StudyPlanRevisionChange(
                    kind="add_weak", section_uid=section.section_uid,
                    section_name=section.section_name,
                    reason="不在当前路线，但观察到困难，建议新增",
                    evidence_refs=section.evidence.refs[:12],
                ))
            elif section.status == "pending_verification":
                changes.append(StudyPlanRevisionChange(
                    kind="add_weak", section_uid=section.section_uid,
                    section_name=section.section_name,
                    reason="不在当前路线，但有学习记录未独立验证，建议新增",
                    evidence_refs=section.evidence.refs[:12],
                ))
        counts = {kind: sum(1 for change in changes if change.kind == kind)
                  for kind in ("remove_verified", "keep_weak", "keep", "add_weak", "stale")}
        summary = (
            f"可移除已验证 {counts['remove_verified']} 步；保留薄弱 {counts['keep_weak']} 步；"
            f"新增薄弱 {counts['add_weak']} 步；身份变化 {counts['stale']} 步；"
            f"其余保留 {counts['keep']} 步。"
        )
        return StudyPlanRevisionProposal(
            status="resolved", message="已生成只读修订建议",
            course_id=course_id, plan_id=plan.plan_id, plan_version=plan.plan_version,
            evidence_version=status.evidence_version,
            changes=changes, summary=summary,
        )
