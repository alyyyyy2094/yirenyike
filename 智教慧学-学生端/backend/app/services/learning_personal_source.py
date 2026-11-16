"""复习来源核验；名字只经当前课程图出口解析，不另建归一化规则。

复习项缺少完整图身份，必须先按当前课程图做唯一名字解析；解析不唯一或不在图中一律拒绝，
不按名字猜挂。复习自评与任务独立验证分开。旧版计划项来源已删除。
"""
from fastapi import HTTPException
from sqlalchemy import select

from app.core.account_scope import visible
from app.models.consolidation import ReviewItem
from app.models.course import Course
from app.models.learning_run import LearningTopic
from app.models.operation import OperationQuestion, OperationRecord
from app.models.question import Question
from app.services.course_scope import load_scope
from app.services.learning_catalog import digest, verify_catalog

COURSE = '数据结构'


async def _course(db, student, course_id):
    from app.services.learning_run_service import LearningRunService
    return await LearningRunService()._course(db, student, course_id)


async def _resolve(db, student, course_id, node_name, verify=True):
    """把来源里的节点名字解析成当前课程图唯一 UID，并要求已接入审核专题。"""
    course = await _course(db, student, course_id)
    try:
        _, _, nodes = await load_scope(db, course_id)
    except (ValueError, RuntimeError, TimeoutError):
        raise HTTPException(503, '课程图事实暂不可读，请稍后重试') from None
    node = nodes.get(node_name)
    if node is None or not node.get('uid'):
        raise HTTPException(422, '无法唯一核对知识点身份，请返回原入口重新选择')
    topics = (await db.execute(select(LearningTopic).where(LearningTopic.course_id == course_id,
        LearningTopic.kg_id == course.kg_id, LearningTopic.node_uid == node['uid']))).scalars().all()
    if len(topics) != 1:
        raise HTTPException(409, '该知识点尚未接入持续任务专题，请按原方式复习')
    catalog = await verify_catalog(db, course_id, topics[0].scope) if verify else topics[0]
    if (catalog.kg_id, catalog.node_uid) != (course.kg_id, node['uid']):
        raise HTTPException(409, '知识点与审核专题身份不一致，请返回原入口核对')
    return course, catalog


async def _only_course(db, student):
    courses = (await db.execute(select(Course).where(Course.course_name == COURSE,
        visible(Course, student)))).scalars().all()
    if len(courses) != 1:
        raise HTTPException(409, '复习来源尚未唯一关联当前数据结构课程，请核对课程图谱')
    return courses[0]


async def _review_item(db, student, item_id):
    item = (await db.execute(select(ReviewItem).where(ReviewItem.id == item_id, ReviewItem.stu_id == student)
        .execution_options(populate_existing=True))).scalars().first()
    if item is None:
        raise HTTPException(404, '复习项不存在或不可访问')
    return item


async def _review_target(db, student, item):
    if item.target_type != 'question':
        if not item.kg_node_name:
            raise HTTPException(409, '复习项缺少知识点身份，请返回今日复习核对')
        return item.kg_node_name, (item.card_meta or {}).get("identity")
    question = None
    if item.question_id:
        query = select(Question).where(Question.question_id == item.question_id,
                                       visible(Question, student)).execution_options(populate_existing=True)
        question = (await db.execute(query)).scalars().first()
    if question is None or not question.kg_node_name:
        raise HTTPException(409, '复习题目已不可用，请返回今日复习核对')
    return question.kg_node_name, dict(course_id=question.course_id, kg_id=question.kg_id, uid=question.kg_node_uid)


def _review_binding(item, course, catalog, node_name):
    binding = dict(kind='review_item', id=item.id, target_type=item.target_type, course_id=course.course_id,
        kg_id=catalog.kg_id, node_uid=catalog.node_uid, node_name=catalog.node_name, scope=catalog.scope)
    binding['version'] = 'sha256:' + digest(dict(binding, resolved_name=node_name))
    return binding


async def review_prepare(db, student, item_id, course_id=None, verify=True):
    """生成复习项来源草稿；不评复习分、不改 SM-2 调度。"""
    item = await _review_item(db, student, item_id)
    node_name, anchor = await _review_target(db, student, item)
    if anchor is not None:
        if not all(anchor.get(field) for field in ("course_id", "kg_id", "uid")):
            raise HTTPException(409, "复习来源缺少稳定图谱身份")
        if course_id is not None and course_id != anchor["course_id"]:
            raise HTTPException(409, "复习来源课程与任务不一致")
        course_id = anchor["course_id"]
    elif course_id is None:
        course_id = (await _only_course(db, student)).course_id
    course, catalog = await _resolve(db, student, course_id, node_name, verify)
    if anchor is not None and (anchor["kg_id"], anchor["uid"]) != (catalog.kg_id, catalog.node_uid):
        raise HTTPException(409, "复习来源的图谱或节点已有变化")
    binding = _review_binding(item, course, catalog, node_name)
    return dict(source={key: binding[key] for key in ('kind', 'id', 'version')}, course_id=course.course_id,
        scope=catalog.scope, node_name=catalog.node_name,
        goal=f'我想学会{catalog.node_name}。'[:400]), binding


def _state(binding, state, message):
    return dict(**binding, state=state, message=message, can_resolve=False)


async def operation_prepare(db, student, record_id, course_id=None, verify=True):
    from app.services.operation_service import operation_question_version
    pair = (await db.execute(select(OperationRecord, OperationQuestion).join(
        OperationQuestion, OperationQuestion.id == OperationRecord.question_id).where(
        OperationRecord.id == record_id, OperationRecord.stu_id == student,
        visible(OperationQuestion, student)).execution_options(populate_existing=True))).first()
    if pair is None:
        raise HTTPException(404, "操作题作答不存在或不可访问")
    record, question = pair
    if not question.enabled or question.course_id is None or not question.kg_node_name:
        raise HTTPException(409, "操作题停用或缺少可核验的课程知识点")
    if course_id is not None and course_id != question.course_id:
        raise HTTPException(409, "操作题课程与任务不一致")
    course, catalog = await _resolve(db, student, question.course_id, question.kg_node_name, verify)
    expected = dict(course_id=course.course_id, kg_id=catalog.kg_id, node_uid=catalog.node_uid,
                    node_name=catalog.node_name, question_version=operation_question_version(question))
    if record.learning_source != expected:
        raise HTTPException(409, "原作答缺少可信快照，或操作题与当前专题的身份已有变化")
    binding = dict(kind="operation_record", id=record.id, question_id=question.id, course_id=course.course_id,
                   kg_id=catalog.kg_id, node_uid=catalog.node_uid, node_name=catalog.node_name, scope=catalog.scope)
    binding["version"] = "sha256:" + digest(dict(binding=binding, snapshot=record.learning_source,
        action_log=record.action_log, steps=record.step_results, correct=record.is_correct))
    return dict(source={key: binding[key] for key in ("kind", "id", "version")}, course_id=course.course_id,
                scope=catalog.scope, node_name=catalog.node_name, goal=f"我想练习{catalog.node_name}，并用新题检验。"), binding


async def operation_public(db, run, binding):
    try:
        _, current = await operation_prepare(db, run.stu_id, binding["id"], run.course_id, verify=False)
    except HTTPException as error:
        if error.status_code not in (404, 409, 422, 503):
            raise
        return _state(binding, "unavailable", "原操作题作答或题目已不可用，保留任务历史。")
    if current != binding:
        return _state(binding, "changed", "操作题或课程知识点已有变化，请回到原练习核对。")
    return _state(binding, "available", "操作题结果和本任务独立验证分别保存。")


async def review_public(db, run, binding):
    """只读展示复习来源状态；复习进度独立，任务完成不代评分或删除复习项。"""
    try:
        _, current = await review_prepare(db, run.stu_id, binding['id'], run.course_id, verify=False)
    except HTTPException as error:
        if error.status_code not in (404, 409, 422, 503):
            raise
        return _state(binding, 'unavailable', '原复习项不存在或当前身份无法核验；任务历史保留，请返回今日复习核对。')
    if current != binding:
        return _state(binding, 'changed', '复习项或知识点身份已变化；任务历史保留，请返回今日复习核对。')
    return _state(binding, 'available', '复习来源仍有效；复习自评与本次任务验证分别记录。')



