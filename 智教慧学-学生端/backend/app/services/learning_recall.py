"""用已有复习项排期，在到期时核验新变式（循环队列、中序、P6 方法）。"""
from app.core.unit_of_work import commit_or_flush
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.models.consolidation import ReviewGradeLog, ReviewItem
from app.services.consolidation_service import (
    CARD_TARGET,
    LEARNING_RECALL,
    METHOD_RECALL,
    ReviewService,
    _utcnow,
    course_id_from_card_meta,
)
from app.services.learning_goal_focus import METHOD_NAMES
from app.services.learning_two_evidence import evidence_family, form_key, forms_for
from app.services.learning_verification_rules import generate_variants, has_verification_rule, instance_content, method_rule_id

async def schedule_queue_recall(db, run):
    """调用方已持有学生行锁，与正式任务回执同事务提交。"""
    kind = ReviewItem.card_meta["kind"].as_string()
    existing = (await db.execute(select(ReviewItem.id).where(
        ReviewItem.stu_id == run.stu_id, ReviewItem.target_type == CARD_TARGET, kind == LEARNING_RECALL,
        ReviewItem.card_meta["course_id"].as_integer() == run.course_id,
        ReviewItem.card_meta["kg_id"].as_integer() == run.kg_id,
        ReviewItem.card_meta["node_uid"].as_string() == run.node_uid,
    ).limit(1))).scalar_one_or_none()
    if existing is None:
        now = _utcnow()
        db.add(ReviewItem(
            stu_id=run.stu_id, target_type=CARD_TARGET, interval_days=1, due_date=now + timedelta(days=1),
            card_meta=dict(kind=LEARNING_RECALL, title="循环队列计数器", verified_at=now.isoformat(),
                           course_id=run.course_id, kg_id=run.kg_id, node_uid=run.node_uid, seen=[]),
        ))


async def schedule_method_recall(db, run, capability_id: str, method: str, *, verify_run: bool = False,
                                 preferred_form: str = "", form_labels: dict | None = None):
    """为已完成的方法任务安排次日新变式；调用方已持学生行锁。"""
    binding = ReviewItem.card_meta["verification_run_id"].as_string()
    existing = (await db.execute(select(ReviewItem.id).where(
        ReviewItem.stu_id == run.stu_id, ReviewItem.target_type == CARD_TARGET,
        ReviewItem.card_meta["kind"].as_string() == METHOD_RECALL,
        ReviewItem.card_meta["method"].as_string() == method,
        ReviewItem.card_meta["course_id"].as_integer() == run.course_id,
        ReviewItem.card_meta["kg_id"].as_integer() == run.kg_id,
        ReviewItem.card_meta["node_uid"].as_string() == run.node_uid,
        binding == run.id if verify_run else binding.is_(None),
    ).limit(1))).scalar_one_or_none()
    if existing is None:
        now = _utcnow()
        meta = dict(kind=METHOD_RECALL, title=METHOD_NAMES.get(method, method),
                    verified_at=now.isoformat(), course_id=run.course_id, kg_id=run.kg_id,
                    node_uid=run.node_uid, capability_id=capability_id, method=method, seen=[])
        if verify_run:
            meta["verification_run_id"] = run.id
            meta["title"] += " · 隔日复验"
        if preferred_form:
            meta["preferred_form"] = preferred_form
        if form_labels:
            meta["form_labels"] = form_labels
            meta["preferred_label"] = form_labels.get(preferred_form)
        db.add(ReviewItem(
            stu_id=run.stu_id, target_type=CARD_TARGET, interval_days=1, due_date=now + timedelta(days=1),
            card_meta=meta,
        ))


async def schedule_verification_recall(db, run, capability_id: str, *, title: str = "",
                                       preferred_form: str = "", form_labels: dict | None = None):
    """为没有细方法的知识点安排次日新变式；调用方已持学生行锁。"""
    binding = ReviewItem.card_meta["verification_run_id"].as_string()
    existing = (await db.execute(select(ReviewItem.id).where(
        ReviewItem.stu_id == run.stu_id, ReviewItem.target_type == CARD_TARGET,
        ReviewItem.card_meta["kind"].as_string() == METHOD_RECALL,
        ReviewItem.card_meta["course_id"].as_integer() == run.course_id,
        ReviewItem.card_meta["kg_id"].as_integer() == run.kg_id,
        ReviewItem.card_meta["node_uid"].as_string() == run.node_uid,
        binding == run.id,
    ).limit(1))).scalar_one_or_none()
    if existing is None:
        now = _utcnow()
        meta = dict(kind=METHOD_RECALL, title=f"{title or '本知识点'} · 隔日复验",
                    verified_at=now.isoformat(), course_id=run.course_id, kg_id=run.kg_id,
                    node_uid=run.node_uid, capability_id=capability_id, method="", seen=[])
        meta["verification_run_id"] = run.id
        if preferred_form:
            meta["preferred_form"] = preferred_form
        if form_labels:
            meta["form_labels"] = form_labels
            meta["preferred_label"] = form_labels.get(preferred_form)
        db.add(ReviewItem(
            stu_id=run.stu_id, target_type=CARD_TARGET, interval_days=1, due_date=now + timedelta(days=1),
            card_meta=meta,
        ))


async def quick_retest_status(db, run):
    item = (await db.execute(select(ReviewItem).where(
        ReviewItem.stu_id == run.stu_id, ReviewItem.target_type == CARD_TARGET,
        ReviewItem.card_meta["kind"].as_string() == METHOD_RECALL,
        ReviewItem.card_meta["verification_run_id"].as_string() == run.id,
    ).limit(1).execution_options(populate_existing=True))).scalar_one_or_none()
    if item is None:
        return None
    result = (item.card_meta or {}).get("first_retest")
    if result:
        return {"status": "passed" if result["correct"] else "needs_practice", "checked_at": result["checked_at"],
                "focus": result.get("focus")}
    return {"status": "due" if item.due_date <= _utcnow() else "scheduled", "due_at": item.due_date.isoformat(),
            "preferred_label": (item.card_meta or {}).get("preferred_label")}


def _recall_variant(capability_id, method, meta, excluded, seed):
    from app.services.learning_external_exercises import adapt_bfs_exercise
    from app.services.learning_quick_partition_checks import METHOD, boundary_instance, verification_content
    from app.services.teaching_runtime.p4.pilot import source_shape

    special = bool(meta.get("verification_run_id"))
    preferred = str(meta.get("preferred_form") or "")
    family = evidence_family(capability_id, method)
    labels = {**dict(forms_for(capability_id, method)), **(meta.get("form_labels") or {})}
    forced = None
    if special and method == METHOD:
        forced = preferred if preferred in ("partition", "bounds") else "bounds"
    elif special and method == "bfs":
        forced = preferred if preferred in ("queue_state", "visit_order") else "visit_order"

    def suitable(item):
        variant = boundary_instance(item) if forced == "bounds" else item
        if (shape := source_shape(variant.source["instance"], method)) and shape in excluded:
            return False
        if forced == "bounds":
            return f"rule:{variant.signature}" not in excluded
        return len(item.options) == 4 or bool(item.answer_fields)

    def matches(item):
        return suitable(item) and form_key(item, family) == preferred

    candidates = []
    if preferred and not forced:
        candidates = generate_variants(capability_id, 1, seed, method=method or None, excluded=excluded,
                                       suitable=matches, minimum=0)
    if not candidates:
        candidates = generate_variants(capability_id, 1, seed, method=method or None,
                                       excluded=excluded, suitable=suitable, minimum=0)
    if not candidates and forced == "bounds":
        forced = "partition"
        candidates = generate_variants(capability_id, 1, seed, method=method or None,
                                       excluded=excluded, suitable=suitable, minimum=0)
    if not candidates:
        raise ValueError("没有可用的复验变式")
    variant = candidates[0]
    question = instance_content(boundary_instance(variant) if forced == "bounds" else variant)
    if forced == "partition":
        question = verification_content(variant, forced)
    elif forced in ("queue_state", "visit_order"):
        adapt_bfs_exercise(variant, question, forced)
    actual = forced or form_key(variant, family)
    if special and (preferred or actual):
        question["recall_focus"] = {
            "requested": meta.get("preferred_label") or labels.get(preferred),
            "actual": labels.get(actual) or "同方法的其他新题",
            "matched": bool(preferred and actual == preferred),
        }
    return question


def _record_diagnostic_recall(meta, receipt, question, capability, method, now):
    from app.services.learning_checkpoint_coaching import checkpoint_issue
    from app.services.learning_skill_diagnostics import misconception_answers, observation, resource_skill

    if not (skill := resource_skill(question, capability, method)):
        return
    correct, answer = receipt["correct"], receipt["answer"]
    issue = checkpoint_issue(question, answer) if not correct else None
    check = {
        **observation(skill, correct=correct, assisted=False, rule_version=question["source"].get("rule_version", "1"),
                      shape=question["variant_id"], difference=issue.label if issue else "",
                      matched=not correct and answer in misconception_answers(skill, question)),
        "ref": f"recall:{receipt['attempt_id']}", "at": now.isoformat(), "section_uid": meta.get("node_uid"),
    }
    receipt["diagnostic_skill"] = skill.id
    receipt["course_id"] = course_id_from_card_meta(meta)
    prior = meta.get("diagnostic_history") or ([meta["diagnostic"]] if meta.get("diagnostic") else [])
    meta.update(diagnostic=check, diagnostic_history=[check, *prior][:12])


async def _method_recall(db, student: int, item, meta: dict, course, *, attempt_id=None, answer=None):
    from app.services.learning_general_resources import exposed_rule_variants

    receipt = meta.get("receipt")
    if attempt_id and receipt and attempt_id == receipt["attempt_id"]:
        if answer != receipt["answer"]:
            raise HTTPException(409, "这次复习已经提交")
        return receipt
    if item.due_date > _utcnow():
        raise HTTPException(409, "这张复习卡还未到期")
    active = meta.get("active")
    method = str(meta.get("method") or "")
    capability_id = str(meta.get("capability_id") or "")
    if attempt_id is None:
        if active is None:
            valid_rule = method_rule_id(capability_id, method) if method else has_verification_rule(capability_id)
            if not valid_rule:
                raise HTTPException(409, "这张复习卡的知识点规则已变化")
            excluded = await exposed_rule_variants(db, student, course.course_id,
                                                   include_pilot_shapes=method in ("bfs", "quick_partition"))
            excluded.update(str(value) for value in meta.get("seen") or [])
            try:
                from app.services.learning_skill_diagnostics import open_diagnostics, resolve_skill

                scoped = (row for row in await open_diagnostics(db, student, course.course_id)
                          if row["status"] == "observed" and row["latest"].get("section_uid") in (None, meta.get("node_uid")))
                preferred = next((row for row in scoped if row.get("form")
                                  and (skill := resolve_skill(row["skill_id"])) and
                                  (skill.topic in (method, f"method:{method}")
                                   if method else skill.topic in (capability_id, capability_id.replace("section.", "section:", 1)))), None)
                selection = dict(meta)
                if preferred:
                    form = {"duplicate_enqueue": "queue_state", "equal_scan": "bounds"}.get(preferred["form"], preferred["form"])
                    selection.update(preferred_form=form, preferred_label=preferred["label"])
                question = _recall_variant(capability_id, method, selection, excluded, uuid4().hex)
            except ValueError:
                raise HTTPException(409, f"暂时没有新的{METHOD_NAMES.get(method, method)}复习题") from None
            active = dict(attempt_id=uuid4().hex, content=question)
            meta["active"] = active
            from app.services.teaching_runtime.p4.pilot import source_shape

            shape = source_shape(question["source"]["instance"], method)
            signatures = [question["variant_id"], shape] if shape else [question["variant_id"]]
            meta["seen"] = list(dict.fromkeys([*meta.get("seen", []), *signatures]))
            item.card_meta = meta
            await commit_or_flush(db)
        question = active["content"]
        return dict(attempt_id=active["attempt_id"], question=question["question_description"],
                    options=question["question_options"],
                    answer_fields=question.get("answer_fields"),
                    field_input=question.get("field_input"), focus=question.get("recall_focus"))
    if active is None or attempt_id != active["attempt_id"]:
        raise HTTPException(409, "复习题已更新，请重新打开复习卡")
    question = active["content"]
    key = question["question_answer"]
    if question.get("answer_fields"):
        fields = [part.strip() for part in str(answer or "").split(",")]
        if len(fields) != len(question["answer_fields"]) or not all(fields):
            raise HTTPException(422, "请填写所有复验项")
        if question.get("field_input") == "integer":
            if any(not value.isascii() or not value.isdecimal() or len(value) > 2 for value in fields):
                raise HTTPException(422, "请填写 0 到 99 的整数")
            fields = [str(int(value)) for value in fields]
        correct = fields == [part.strip() for part in key.split(",")]
    else:
        if answer not in question["question_options"]:
            raise HTTPException(422, "请选择有效的复验选项")
        correct = answer == key
    rating = "good" if correct else "forget"
    now = _utcnow()
    ReviewService.schedule_rating(item, rating, now)
    try:
        from app.services.ability_mastery_service import AbilityMasteryService

        await AbilityMasteryService().record_review_evidence(
            db, student, course_id=meta.get("course_id"), kg_id=meta.get("kg_id"),
            kg_node_uid=meta.get("node_uid"), kg_node_name=item.kg_node_name,
            correct=correct, independent=True, different_shape=True, occurred_at=now,
        )
    except Exception:
        pass
    receipt = dict(attempt_id=attempt_id, answer=answer, correct=correct,
                   expected=(question.get("question_options") or {}).get(key, key),
                   explanation=question["question_explanation"],
                   due_date=item.due_date.isoformat(), focus=question.get("recall_focus"))
    _record_diagnostic_recall(meta, receipt, question, capability_id, method, now)
    meta.update(active=None, receipt=receipt)
    if meta.get("verification_run_id"):
        meta.setdefault("first_retest", {"correct": correct, "checked_at": now.isoformat(),
                                         "focus": question.get("recall_focus")})
    item.card_meta = meta
    db.add(ReviewGradeLog(stu_id=student, review_item_id=item.id, target_type=CARD_TARGET,
                          grade=rating, course_id=course_id_from_card_meta(meta)))
    await commit_or_flush(db)
    return receipt


async def queue_recall(db, student: int, item_id: int, *, attempt_id=None, answer=None):
    from app.services.learning_general_resources import exposed_rule_variants
    from app.services.learning_run_service import LearningRunService

    runs = LearningRunService()
    await runs._lock_student(db, student)
    item = (await db.execute(select(ReviewItem).where(
        ReviewItem.id == item_id, ReviewItem.stu_id == student, ReviewItem.target_type == CARD_TARGET,
        ReviewItem.card_meta["kind"].as_string().in_([LEARNING_RECALL, METHOD_RECALL]),
    ).with_for_update())).scalar_one_or_none()
    if item is None:
        raise HTTPException(404, "复习卡不存在或不可访问")
    meta = item.card_meta.copy()
    course = await runs._course(db, student, meta["course_id"])
    if course.kg_id != meta["kg_id"]:
        raise HTTPException(409, "课程图谱已变化，请完成新版任务后再复习")
    if meta.get("kind") == METHOD_RECALL:
        return await _method_recall(db, student, item, meta, course, attempt_id=attempt_id, answer=answer)
    if attempt_id and answer not in ("A", "B", "C", "D"):
        raise HTTPException(422, "请选择有效的复验选项")
    if meta.get("scope") == "binary_tree.inorder":
        from app.services.learning_inorder_recall import inorder_recall
        return await inorder_recall(db, student, item, meta, course, attempt_id=attempt_id, answer=answer)
    receipt = meta.get("receipt")
    if attempt_id and receipt and attempt_id == receipt["attempt_id"]:
        if answer != receipt["answer"]:
            raise HTTPException(409, "这次复习已经提交")
        return receipt
    if item.due_date > _utcnow():
        raise HTTPException(409, "这张复习卡还未到期")
    active = meta.get("active")
    if attempt_id is None:
        if active is None:
            excluded = await exposed_rule_variants(db, student, course.course_id)
            try:
                variant = generate_variants("queue.circular_counter", 1, uuid4().hex, excluded=excluded)[0]
            except ValueError:
                raise HTTPException(409, "暂时没有新的循环队列复习题") from None
            question = instance_content(variant)
            active = dict(attempt_id=uuid4().hex, content=question)
            meta["active"] = active
            meta["seen"] = [*meta["seen"], question["variant_id"]]
            item.card_meta = meta
            await commit_or_flush(db)
        question = active["content"]
        return dict(attempt_id=active["attempt_id"], question=question["question_description"],
                    options=question["question_options"])
    if active is None or attempt_id != active["attempt_id"]:
        raise HTTPException(409, "复习题已更新，请重新打开复习卡")
    question = active["content"]
    key = question["question_answer"]
    correct = answer == key
    rating = "good" if correct else "forget"
    ReviewService.schedule_rating(item, rating, _utcnow())
    try:
        from app.services.ability_mastery_service import AbilityMasteryService

        await AbilityMasteryService().record_review_evidence(
            db, student, course_id=meta.get("course_id"), kg_id=meta.get("kg_id"),
            kg_node_uid=meta.get("node_uid"), kg_node_name=item.kg_node_name,
            correct=correct, independent=True, different_shape=True, occurred_at=_utcnow(),
        )
    except Exception:
        pass
    receipt = dict(attempt_id=attempt_id, answer=answer, correct=correct,
                   expected=question["question_options"][key], explanation=question["question_explanation"],
                   due_date=item.due_date.isoformat())
    _record_diagnostic_recall(meta, receipt, question, "queue.circular_counter", "", _utcnow())
    meta.update(active=None, receipt=receipt)
    item.card_meta = meta
    db.add(ReviewGradeLog(stu_id=student, review_item_id=item.id, target_type=CARD_TARGET,
                          grade=rating, course_id=course_id_from_card_meta(meta)))
    await commit_or_flush(db)
    return receipt
