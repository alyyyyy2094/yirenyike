"""检查点反馈、覆盖与待核验查询。"""
from __future__ import annotations

from app.services.learning_checkpoint_coaching import (CAPABILITY_METHODS, CHECKED_ACTIONS, FOCUSED_PROOFS,
                                                       checkpoint_issue, checkpoint_method)
from app.services.learning_topics import policy_for, required_checks, variant
from app.services.learning_general_resources import (focused_verification_resources)
from app.services.learning_two_evidence import check_forms, evidence_of


class LearningRunCheckpointMixin:
    @staticmethod
    def _checkpoint_outcome(run, policy, activities, attempts, resources):
        method = CAPABILITY_METHODS.get(policy.get("capability_id"))
        if not method or run.status not in ("completed", "ended", "blocked"):
            return None
        proofs = set()
        tested_actions = {}
        last_wrong = None
        for activity in activities:
            attempt = attempts.get(activity.id)
            resource = resources.get(activity.resource_id)
            if (not attempt or attempt.status != "synced" or not resource or not resource.reviewed
                    or not (resource.version == attempt.resource_version == activity.resource_version)
                    or checkpoint_method(resource.content) != method):
                continue
            if attempt.correct is False:
                issue = checkpoint_issue(resource.content, attempt.answer)
                if issue:
                    last_wrong = {"attempt_id": attempt.id, "label": issue.label, "observation": issue.observation}
            elif attempt.correct and not attempt.assisted and activity.mode == "independent_check" \
                    and activity.status == "completed" and variant(resource):
                proofs.add(variant(resource))
                instance = resource.content["source"]["instance"]
                targeted = FOCUSED_PROOFS.get(resource.content.get("checkpoint_skill"))
                key = "next" if method == "kmp_next" else instance.get("ask")
                if targeted:
                    tested_actions[targeted[0]] = targeted[1]
                elif key in CHECKED_ACTIONS[method]:
                    tested_actions[key] = CHECKED_ACTIONS[method][key]
        needed = required_checks(run)
        verified = run.phase == "verified" and needed > 0 and len(proofs) >= needed
        actions = CHECKED_ACTIONS[method]
        verified_actions = "、".join(tested_actions.values())
        untested = "、".join(label for key, label in actions.items() if key not in tested_actions)
        if verified:
            pending = (f"这组题还没有验证「{untested}」。" if untested
                       else "隔一段时间能否保持这项能力，还需要复习验证。")
            next_action = (f"按学习路线继续。下次复习优先核对「{untested}」。" if untested
                           else "按学习路线继续。复习到期时再用一道新题检验。")
        elif needed > len(proofs):
            pending = f"还缺 {needed - len(proofs)} 道未受助新题的正确作答。"
            next_action = "继续完成未验证的题；有卡点时先回看相应检查值。"
        else:
            pending = "尚无完整的独立验证结论。"
            next_action = "回到学习路线，选择适合的后续验证。"
        return {"method": method, "last_difficulty": last_wrong,
                "verified_action": verified_actions if verified else None, "unverified": pending,
                "next_action": next_action, "passed": len(proofs), "required": needed}

    @staticmethod
    def _checkpoint_review(run, activities, activity):
        """只把最近一次检查点反馈带到其后的第一项阅读/练习，不进入独立验证。"""
        if activity.mode not in ("learn", "practice"):
            return None
        feedback = (run.planning_input or {}).get("checkpoint_feedback") or {}
        source_id = feedback.get("activity_id")
        if not source_id:
            return None
        source = next((item for item in activities if item.id == source_id), None)
        if source is None:
            return None
        following = sorted((item for item in activities if item.position > source.position),
                           key=lambda item: item.position)
        first = next((item for item in following
                      if item.mode in ("learn", "practice", "independent_check")), None)
        if first is None or first.id != activity.id:
            return None
        return {
            "label": feedback.get("label", ""),
            "hint": feedback.get("hint", ""),
            "attempt_id": feedback.get("attempt_id", ""),
        }

    async def _focus_pending_checks(self, db, run, activity, attempt, reserve):
        capability = policy_for(run).get("capability_id")
        if capability not in ("queue.circular_counter", "section.7.4"):
            return
        planning = run.planning_input or {}
        if "bound_resources" not in planning:
            return
        original = await self._resource(db, run, activity)
        issue = checkpoint_issue(original.content, attempt.answer)
        if issue is None:
            return
        checks = [item for item in await self._activities(db, run)
                  if item.mode == "independent_check" and item.status == "pending"]
        if len(checks) != required_checks(run):
            return
        course = await self._course(db, run.stu_id, run.course_id)
        forms = [(item["form"], item["label"]) for item in check_forms(planning)]
        resources = await focused_verification_resources(db, course, run, capability, issue.skill,
                                                          len(checks), reserve, forms=forms)
        if not resources:
            return
        versions = {**planning["bound_resources"], **{resource.id: resource.version for resource in resources}}
        run.planning_input = {**planning, "bound_resources": versions, "checkpoint_check_skill": issue.skill}
        for row, resource in zip(checks, resources):
            await self._validate_bound_resource(db, run, resource)
            row.resource_id, row.resource_version = resource.id, resource.version

    @staticmethod
    def _verification_form(resource):
        return ((evidence_of(resource.content) or {}).get("form")
                or (resource.content.get("quick_partition_verification") or {}).get("form"))

    def _missing_verification(self, run, activities, resources):
        planning = run.planning_input or {}
        if (run.status != "blocked" or run.phase != "needs_resources" or not planning.get("target")
                or any(row.status in ("pending", "in_progress") for row in activities)):
            return []
        passed = [row for row in activities if row.mode == "independent_check" and row.status == "completed"]
        remaining = required_checks(run) - len(passed)
        if remaining <= 0:
            return []
        covered = {self._verification_form(resources[row.resource_id]) for row in passed if row.resource_id in resources}
        missing = []
        for row in reversed(activities):
            resource = resources.get(row.resource_id)
            if (row.mode != "independent_check" or row.status != "replaced" or resource is None
                    or not (resource.content.get("source") or {}).get("rule_id")):
                continue
            form = self._verification_form(resource)
            if form and form in covered:
                continue
            missing.append(row)
            if form:
                covered.add(form)
            if len(missing) >= remaining:
                break
        return missing
