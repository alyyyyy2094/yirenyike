"""中序专题延后复测；复用审核题池，曝光后不再计作新验证题。"""
from app.core.unit_of_work import commit_or_flush
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.models.consolidation import ReviewGradeLog, ReviewItem
from app.models.learning_run import LearningExposure, LearningResource
from app.models.learning_receipt import LearningReviewExposure
from app.services.consolidation_service import (
    CARD_TARGET,
    LEARNING_RECALL,
    ReviewService,
    _utcnow,
    course_id_from_card_meta,
)
from app.services.learning_catalog import SCOPE


async def exposed_review_resources(db, student, course_id):
    rows = (await db.scalars(select(ReviewItem.card_meta).where(
        ReviewItem.stu_id == student, ReviewItem.target_type == CARD_TARGET,
        ReviewItem.card_meta["kind"].as_string() == LEARNING_RECALL,
        ReviewItem.card_meta["course_id"].as_integer() == course_id,
    ))).all()
    seen = set((await db.scalars(select(LearningReviewExposure.resource_id).join(
        LearningResource, LearningResource.id == LearningReviewExposure.resource_id).where(
        LearningReviewExposure.stu_id == student, LearningResource.course_id == course_id
    ))).all())
    return seen | {resource for meta in rows for resource in meta.get("seen_resource_ids", [])}


async def schedule_inorder_recall(db, run):
    existing = await db.scalar(select(ReviewItem.id).where(
        ReviewItem.stu_id == run.stu_id, ReviewItem.target_type == CARD_TARGET,
        ReviewItem.card_meta["kind"].as_string() == LEARNING_RECALL,
        ReviewItem.card_meta["course_id"].as_integer() == run.course_id,
        ReviewItem.card_meta["kg_id"].as_integer() == run.kg_id,
        ReviewItem.card_meta["node_uid"].as_string() == run.node_uid,
        ReviewItem.card_meta["scope"].as_string() == SCOPE,
    ).limit(1))
    if existing is None:
        now = _utcnow()
        db.add(ReviewItem(stu_id=run.stu_id, target_type=CARD_TARGET, interval_days=1,
                         due_date=now + timedelta(days=1),
                         card_meta=dict(kind=LEARNING_RECALL, title="中序遍历延后复测", scope=SCOPE,
                                        course_id=run.course_id, kg_id=run.kg_id, node_uid=run.node_uid,
                                        verified_at=now.isoformat(), seen_resource_ids=[])))


async def inorder_recall(db, student, item, meta, course, *, attempt_id, answer):
    from app.services.learning_catalog import resource_version, verify_catalog
    from app.services.learning_run_service import LearningRunService

    catalog = await verify_catalog(db, course.course_id, SCOPE)
    if catalog.node_uid != meta["node_uid"] or catalog.kg_id != meta["kg_id"]:
        raise HTTPException(409, "复测知识点身份已变化，请重新核验资源")
    saved = meta.get("receipt")
    if attempt_id and saved and saved["attempt_id"] == attempt_id:
        if saved["answer"] != answer:
            raise HTTPException(409, "这次复测已经提交")
        return saved
    if item.due_date > _utcnow():
        raise HTTPException(409, "这张复习卡还未到期")
    resources = await LearningRunService()._resources(db, course.course_id, SCOPE)
    active = meta.get("active")
    if attempt_id is None and active is None:
        seen = await exposed_review_resources(db, student, course.course_id)
        seen.update((await db.scalars(select(LearningExposure.resource_id).where(
            LearningExposure.stu_id == student, LearningExposure.resource_id.in_([r.id for r in resources])
        ))).all())
        resource = next((r for r in resources if "independent_check" in r.modes and r.id not in seen), None)
        if resource is None:
            raise HTTPException(409, "没有足够的未见中序复测题，请补充审核资源；不重复旧题冒充新题")
        active = dict(attempt_id=uuid4().hex, resource_id=resource.id, resource_version=resource.version,
                      content=resource.content.copy())
        meta.update(active=active, seen_resource_ids=[*meta.get("seen_resource_ids", []), resource.id])
        item.card_meta = meta
        db.add(LearningReviewExposure(stu_id=student, resource_id=resource.id))
        await commit_or_flush(db)
    if active is None or (attempt_id is not None and active["attempt_id"] != attempt_id):
        raise HTTPException(409, "复测题已更新，请重新打开")
    resource = next((r for r in resources if r.id == active["resource_id"]), None)
    if resource is None or resource_version(resource) != active["resource_version"]:
        raise HTTPException(409, "复测题版本已变化，请重新核验资源")
    content = active["content"]
    options = {value.split(". ", 1)[0]: value.split(". ", 1)[1] for value in content["question_options"]}
    if attempt_id is None:
        return dict(attempt_id=active["attempt_id"], question=content["question_description"], options=options)
    correct = answer == content["question_answer"]
    rating = "good" if correct else "forget"
    ReviewService.schedule_rating(item, rating, _utcnow())
    try:
        from app.services.ability_mastery_service import AbilityMasteryService

        await AbilityMasteryService().record_review_evidence(
            db, student, course_id=meta.get("course_id"), kg_id=meta.get("kg_id"),
            kg_node_uid=meta.get("node_uid"), kg_node_name=meta.get("title"),
            correct=correct, independent=True, different_shape=True, occurred_at=_utcnow(),
        )
    except Exception:
        pass
    receipt = dict(attempt_id=attempt_id, answer=answer, correct=correct,
                   expected=options[content["question_answer"]], explanation=content["question_explanation"],
                   due_date=item.due_date.isoformat())
    item.card_meta = dict(meta, active=None, receipt=receipt)
    db.add(ReviewGradeLog(stu_id=student, review_item_id=item.id, target_type=CARD_TARGET,
                          grade=rating, course_id=course_id_from_card_meta(meta)))
    # 复测只更新复习排期与日志；不能改写原任务通过结论或凭空增加掌握度。
    await commit_or_flush(db)
    return receipt
