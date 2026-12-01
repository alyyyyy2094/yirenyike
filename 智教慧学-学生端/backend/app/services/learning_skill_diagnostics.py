"""课程细项和本人诊断证据。按规则标识复用已有的题面和作答。"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select

from app.models.consolidation import ReviewItem, UserPreference
from app.models.teaching_runtime import LearningTurn
from app.services.learning_two_evidence import evidence_family, form_key


@dataclass(frozen=True)
class Candidate:
    """同一题面下的一个候选错因；只记录可观察支持/反证，不写死学生思路。"""

    id: str
    claim: str
    probe: str = ""
    next_form: str = ""
    next_field: str = ""
    support: str = ""
    refutation: str = ""


@dataclass(frozen=True)
class Skill:
    id: str
    topic: str
    form: str
    label: str
    hypothesis: str = ""
    claim: str = ""
    probe: str = ""
    hint: str = ""
    convention: str = ""
    observable: str = ""
    support: str = ""
    refutation: str = ""
    candidates: tuple[Candidate, ...] = ()

    @property
    def all_candidates(self) -> tuple[Candidate, ...]:
        if self.candidates:
            return self.candidates
        if not self.hypothesis:
            return ()
        return (Candidate(
            self.hypothesis, self.claim, self.probe, self.form, "",
            self.support, self.refutation,
        ),)

    def candidate(self, candidate_id: str) -> Candidate | None:
        return next((item for item in self.all_candidates if item.id == candidate_id), None)


def _skill(entry: dict) -> Skill:
    values = dict(entry)
    candidates = tuple(Candidate(**item) for item in values.pop("candidates", ()))
    return Skill(**values, candidates=candidates)


@lru_cache(maxsize=1)
def _rules() -> tuple[str, dict]:
    definition = json.loads(Path(__file__).with_name("learning_diagnostic_rules.json").read_text(encoding="utf-8"))
    rules = [_skill(entry) for entry in definition["skills"]]
    return definition["version"], {(rule.topic, rule.form): rule for rule in rules}


_FORM_LABELS = {
    "next_vertex": "下一次出队", "queue_state": "队列状态", "visit_order": "完整访问顺序",
    "connectivity": "连通性判断", "insert_slot": "写入下标", "queue_trace": "操作状态",
    "queue_result": "操作结果", "high_stop": "右指针首次停位", "high_value": "右指针首次停位",
    "left_fill": "首次填左坑", "pivot_index": "枢轴归位", "partition": "完整划分",
    "ask:count": "元素计数", "ask:contents": "队列内容", "ask:front": "队头",
    "ask:stack_top": "栈顶元素", "ask:stack_sequence": "栈顶到栈底序列",
    "ask:array": "完整数组", "ask:entry": "单项值", "ask:collisions": "冲突次数",
    "ask:index": "目标下标", "method:quick_partition": "一次划分",
    "scenario_operation": "单步操作", "scenario_state": "中间状态",
    "scenario_fault": "找错", "scenario_order": "步骤排序", "result": "规则应用",
}


def skill_for(topic: str, form: str = "") -> Skill | None:
    from app.services.teaching_runtime.p4.course_checkpoints import course_registry, exercise_scope

    if topic not in course_registry()[0] and topic != "circular_queue":
        return None
    if topic == "quick_partition" and form == "bounds":
        form = "equal_scan"
    if topic == "section:3.3":
        topic = "circular_queue"
    if skill := _rules()[1].get((topic, form)):
        return skill
    label, _ = exercise_scope(topic)
    if form:
        label = f"{label} · {_FORM_LABELS.get(form, '核对当前题型')}"
    return Skill(f"{topic}/{form}" if form else topic, topic, form, label,
                 probe="用同一知识点的新题核对实际作答。")


def resolve_skill(skill_id: str) -> Skill | None:
    for skill in _rules()[1].values():
        if skill.id == skill_id:
            return skill
    topic, _, form = skill_id.partition("/")
    return skill_for(topic, form)


def course_topics() -> list[dict]:
    from app.services.teaching_runtime.p4.course_checkpoints import course_registry, exercise_scope

    return [{"id": key, "label": topic.label, "section": exercise_scope(key)[1]}
            for key, topic in course_registry()[0].items()]


def public_diagnostic_rules() -> list[dict]:
    """只读诊断规则目录：供方法覆盖矩阵和注册表一致性校验使用。"""
    return [
        {
            "id": rule.id,
            "topic": rule.topic,
            "form": rule.form,
            "label": rule.label,
            "candidate_ids": [item.id for item in rule.all_candidates],
            "candidate_count": len(rule.all_candidates),
        }
        for rule in _rules()[1].values()
    ]


def topic_diagnostics() -> list[dict]:
    from app.services.teaching_runtime.p4.course_checkpoints import exercise_scope

    return [{"id": rule.id, "label": rule.label, "section": exercise_scope(rule.topic)[1]}
            for rule in _rules()[1].values()]


def resource_skill(content: dict, capability: str, method: str = "", *, prefer_method: bool = True) -> Skill | None:
    from app.services.teaching_runtime.p4.course_checkpoints import course_registry, exercise_topic

    source = content.get("source") or {}
    if not source.get("rule_id"):
        return None
    facts = source.get("instance") or {}
    actual_method = method or (facts.get("method", "") if prefer_method else "")
    if capability == "queue.circular_counter":
        topic = "circular_queue"
    elif capability in course_registry()[0]:
        topic = capability
    else:
        topic = exercise_topic({"section_code": capability.removeprefix("section."), "method": actual_method}, "")
    if capability == "queue.circular_counter" and content.get("answer_fields"):
        exercise = content.get("external_exercise") or {}
        if exercise.get("checkpoints"):
            from app.services.learning_example_algorithms import circular_queue_trace
            from app.services.learning_exercise_features import queue_boundaries

            capacity, operations = exercise["capacity"], exercise["operations"]
            boundaries = queue_boundaries(capacity, operations, circular_queue_trace(capacity, operations))
            first = exercise["checkpoints"][0] - 1
            if form := next((name for name, index in boundaries.items() if index == first), None):
                return skill_for(topic, form)
    public_form = (content.get("external_exercise") or {}).get("form")
    if public_form in {"queue_state", "visit_order", "next_vertex"}:
        if topic == "bfs" and public_form == "queue_state":
            from app.services.learning_exercise_features import bfs_duplicate_checkpoint

            exercise = content["external_exercise"]
            edges = [(str(a), str(b)) for a, b in exercise.get("edges", ())]
            start = str(exercise.get("start") or "1")
            duplicate = bfs_duplicate_checkpoint(edges, start) if edges else None
            if duplicate is not None and exercise.get("checkpoint") == duplicate:
                return skill_for(topic, "duplicate_enqueue")
        return skill_for(topic, public_form)
    if (info := content.get("quick_partition_verification")) and topic == "quick_partition":
        return skill_for(topic, info.get("form", ""))
    form = form_key(SimpleNamespace(source=source), evidence_family(capability, actual_method)) or ""
    return skill_for(topic, form)


def misconception_answers(skill: Skill, content: dict) -> list[str]:
    """仅在原题选项与已登记错误算法的可观察结果完全吻合时绑定。"""
    source = content.get("source") or {}
    facts = source.get("instance") or {}
    options = content.get("question_options") or {}
    if skill.id == "kmp.next" and source.get("rule_id") == "section.4.1.v1":
        from app.services.learning_section_rules import _kmp_next

        expected = _kmp_next(facts["pattern"])
        alternative = [0, *(value - 1 for value in expected[1:])]
        result = " ".join(map(str, alternative))
        return [key for key, choice in options.items() if " ".join(choice.split()) == result]
    if skill.id == "bfs.discovery" and options:
        from app.services.learning_example_algorithms import bfs_trace

        exercise = content.get("external_exercise") or {}
        edges = [tuple(map(str, pair)) for pair in exercise.get("edges", [])]
        if edges and (index := exercise.get("checkpoint")) is not None:
            _, late = bfs_trace(edges, str(exercise.get("start") or "1"), late_marking=True)
            if index < len(late):
                result = " → ".join(late[index]["queue"])
                return [key for key, choice in options.items() if choice == result and key != content["question_answer"]]
    if skill.id == "quick_partition.equal" and (verification := content.get("quick_partition_verification")):
        values = verification["values"]
        if len(values) > 1 and values[0] == values[-1]:
            reasons = verification.get("reasons") or {}
            return [f"{len(values) - 1},{key}" for key, reason in reasons.items() if reason == "当前位置的值等于枢轴"]
    return []


def observation(skill: Skill, *, correct: bool, assisted: bool, rule_version: str, shape: str,
                difference: str = "", matched: bool = False,
                matched_candidates: tuple[str, ...] | list[str] = ()) -> dict:
    matches = [str(item) for item in matched_candidates if item]
    if not matches and skill.hypothesis and matched and not correct:
        matches = [skill.hypothesis]
    if correct:
        matches = []
    return {
        "skill_id": skill.id, "rule_version": rule_version, "catalog_version": _rules()[0],
        "shape": shape, "correct": correct, "assisted": assisted, "difference": difference[:180],
        "matches": matches,
    }


async def observations(db, student: int, course_id: int) -> list[dict]:
    """读取本人可回看证据。图谱和掌握度由原聚合维护。"""
    from app.models.learning_run import LearningAttempt, LearningResource, LearningRun
    from app.services.learning_topics import policy_for
    from app.services.learning_checkpoint_coaching import checkpoint_issue

    graded = await db.execute(
        select(LearningAttempt, LearningResource, LearningRun)
        .join(LearningRun, LearningRun.id == LearningAttempt.run_id)
        .join(LearningResource, LearningResource.id == LearningAttempt.resource_id)
        .where(LearningAttempt.stu_id == student, LearningRun.stu_id == student, LearningRun.course_id == course_id,
               LearningResource.course_id == course_id, LearningAttempt.status == "synced",
               LearningAttempt.resource_version == LearningResource.version, LearningAttempt.correct.is_not(None))
        .order_by(LearningAttempt.submitted_at.desc()).limit(100)
    )
    checks = []
    for attempt, resource, run in graded:
        payload = run.planning_input or {}
        policy = policy_for(run)
        target = payload.get("target") or {}
        capability = (policy.get("capability_id") or target.get("capability_id")
                      or (resource.content.get("source") or {}).get("capability_id", ""))
        if not capability:
            continue
        skill = resource_skill(resource.content, capability, payload.get("general_method", ""))
        if skill and attempt.submitted_at:
            issue = checkpoint_issue(resource.content, attempt.answer) if not attempt.correct else None
            checks.append({**observation(skill, correct=attempt.correct, assisted=attempt.assisted,
                                         rule_version=(resource.content.get("source") or {}).get("rule_version", resource.version),
                                         shape=resource.content.get("variant_id", resource.id),
                                         difference=issue.label if issue else "",
                                         matched=not attempt.correct and attempt.answer in misconception_answers(skill, resource.content)),
                           "ref": f"attempt:{attempt.id}", "run_id": run.id,
                           "section_uid": run.node_uid, "at": attempt.submitted_at.isoformat()})

    turns = (await db.scalars(select(LearningTurn).where(
        LearningTurn.stu_id == student, LearningTurn.input["course_id"].as_integer() == course_id,
        LearningTurn.status == "finished",
        LearningTurn.kind == "resume", LearningTurn.deleted_at.is_(None),
    ).order_by(LearningTurn.created_at.desc()).limit(160))).all()
    for turn in turns:
        for artifact in (turn.result or {}).get("artifacts", []):
            if artifact.get("type") != "practice_feedback":
                continue
            check = (artifact.get("data") or {}).get("diagnostic")
            if check:
                checks.append({**check, "ref": f"turn:{turn.id}", "turn_id": turn.id,
                               "conversation_id": turn.conversation_id, "at": turn.created_at.isoformat()})
                break
    recalls = (await db.scalars(select(ReviewItem.card_meta).where(
        ReviewItem.stu_id == student, ReviewItem.target_type == "card",
        ReviewItem.card_meta["course_id"].as_integer() == course_id,
        ReviewItem.card_meta["diagnostic"]["at"].as_string().is_not(None),
    ).limit(100))).all()
    for meta in recalls:
        checks.extend(meta.get("diagnostic_history") or [meta["diagnostic"]])
    checks.sort(key=lambda row: row["at"], reverse=True)
    return checks


async def open_diagnostics(db, student: int, course_id: int) -> list[dict]:
    preference = await db.scalar(select(UserPreference.personalization).where(UserPreference.stu_id == student))
    return summarize(await observations(db, student, course_id)) if preference is not False else []


def attach_sections(diagnostics: list[dict], sections) -> list[dict]:
    by_uid = {section.section_uid: section for section in sections}
    codes = {}
    for uid, section in by_uid.items():
        code, _, _ = section.section_name.partition(" ")
        codes.setdefault(code, []).append(uid)
    result = []
    for check in diagnostics:
        key = check["latest"].get("section_uid")
        if key not in by_uid:
            matches = codes.get(check["section"], ())
            key = matches[0] if len(matches) == 1 else None
        result.append({**check, "section_uid": key})
    return result


def section_targets(diagnostics: list[dict], sections) -> dict:
    result = {}
    for check in attach_sections(diagnostics, sections):
        if check["section_uid"] and check["status"] == "observed" and check["wrong_shapes"] >= 2:
            result.setdefault(check["section_uid"], check)
    return result


def summarize(checks: list[dict]) -> list[dict]:
    """相同结构的重试不提升独立证据强度。新版规则单独保留。"""
    from app.services.teaching_runtime.p4.course_checkpoints import exercise_scope

    groups: dict[str, list] = {}
    for row in checks:
        skill_id = row["skill_id"]
        current = groups.setdefault(skill_id, [])
        if len(current) < 12 and row["ref"] not in {item["ref"] for item in current}:
            current.append(row)
    result = []
    for skill_id, rows in groups.items():
        skill = resolve_skill(skill_id)
        if not skill:
            continue
        latest = rows[0]
        _, section = exercise_scope(skill.topic)
        current = [row for row in rows if row["catalog_version"] == latest["catalog_version"]]
        # 错误模型的支持与反证仅比较同一登记口径。
        comparable = [row for row in current if row["rule_version"] == latest["rule_version"]]
        refute = [row["ref"] for row in comparable if row["correct"] and not row["assisted"]]
        independent = bool(latest["correct"] and not latest["assisted"])
        wrong = [row for row in current if not row["correct"]]
        candidates = []
        for candidate in skill.all_candidates:
            support = [row["ref"] for row in comparable if candidate.id in row.get("matches", ())]
            if support:
                candidates.append(dict(
                    id=candidate.id, claim=candidate.claim, support=support, counter=refute,
                    status="mixed" if refute else "tentative", probe=candidate.probe,
                    next_form=candidate.next_form, next_field=candidate.next_field,
                    support_rule=candidate.support, refutation_rule=candidate.refutation,
                ))
        support = next((item["support"] for item in candidates if item["id"] == skill.hypothesis), [])
        result.append(dict(
            skill_id=skill.id, topic=skill.topic, form=skill.form, label=skill.label, section=section,
            status="independent" if independent else "pending" if latest["correct"] else "observed",
            next_probe=skill.probe, latest=latest, count=len(rows), matched_candidates=latest.get("matches", []),
            convention=skill.convention, observable=skill.observable,
            wrong_shapes=len({row["shape"] for row in wrong}),
            wrong_refs=[row["ref"] for row in wrong],
            independent_shapes=len({row["shape"] for row in current if row["correct"] and not row["assisted"]}),
            candidates=candidates,
            hypothesis=(dict(id=skill.hypothesis, claim=skill.claim, support=support, counter=refute,
                             status="mixed" if refute else "tentative", support_rule=skill.support,
                             refutation_rule=skill.refutation) if support else None),
        ))
    return result[:50]
