"""复习项与已有计划项来源核验；名字只经当前课程图出口解析，不另建归一化规则。

两类来源都缺少完整图身份（复习项无图/课程列，计划项只有名字和生成时的 kg_id），
因此必须先按当前课程图做唯一名字解析；解析不唯一或不在图中一律拒绝，不按名字猜挂。
完成语义保持原样：复习自评与任务独立验证分开，计划项仍只由掌握度钩子核销。
"""
from fastapi import HTTPException
from sqlalchemy import select

from app.core.account_scope import visible
from app.models.consolidation import ReviewItem
from app.models.course import Course
from app.models.learning_run import LearningTopic
from app.models.plan import LearningPlan, PlanItem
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


async def _review_node_name(db, item):
    if item.target_type != 'question':
        if not item.kg_node_name:
            raise HTTPException(409, '复习项缺少知识点身份，请返回今日复习核对')
        return item.kg_node_name
    question = None
    if item.question_id:
        query = select(Question).where(Question.question_id == item.question_id).execution_options(populate_existing=True)
        question = (await db.execute(query)).scalars().first()
    if question is None or not question.kg_node_name:
        raise HTTPException(409, '复习题目已不可用，请返回今日复习核对')
    return question.kg_node_name


def _review_binding(item, course, catalog, node_name):
    binding = dict(kind='review_item', id=item.id, target_type=item.target_type, course_id=course.course_id,
        kg_id=catalog.kg_id, node_uid=catalog.node_uid, node_name=catalog.node_name, scope=catalog.scope)
    binding['version'] = 'sha256:' + digest(dict(binding, resolved_name=node_name))
    return binding


async def review_prepare(db, student, item_id, course_id=None, verify=True):
    """生成复习项来源草稿；不评复习分、不改 SM-2 调度。"""
    item = await _review_item(db, student, item_id)
    node_name = await _review_node_name(db, item)
    if course_id is None:
        course_id = (await _only_course(db, student)).course_id
    course, catalog = await _resolve(db, student, course_id, node_name, verify)
    binding = _review_binding(item, course, catalog, node_name)
    return dict(source={key: binding[key] for key in ('kind', 'id', 'version')}, course_id=course.course_id,
        scope=catalog.scope, node_name=catalog.node_name,
        goal=f'我想学会{catalog.node_name}。'[:400]), binding


async def _plan_pair(db, student, item_id):
    item = (await db.execute(select(PlanItem).where(PlanItem.id == item_id)
        .execution_options(populate_existing=True))).scalars().first()
    plan = (await db.execute(select(LearningPlan).where(LearningPlan.id == item.plan_id,
        LearningPlan.stu_id == student).execution_options(populate_existing=True))).scalars().first() \
        if item is not None else None
    if item is None or plan is None:
        raise HTTPException(404, '计划项不存在或不可访问')
    return plan, item


def _plan_binding(plan, item, course, catalog):
    binding = dict(kind='plan_item', plan_id=plan.id, id=item.id, course_id=course.course_id,
        kg_id=catalog.kg_id, node_uid=catalog.node_uid, node_name=catalog.node_name, scope=catalog.scope)
    binding['version'] = 'sha256:' + digest(dict(binding, plan_status=plan.status, item_status=item.status))
    return binding


async def plan_prepare(db, student, item_id, course_id=None, verify=True):
    """生成计划项来源草稿；不核销计划项、不改掌握度。"""
    plan, item = await _plan_pair(db, student, item_id)
    if plan.status != 'active' or item.status != 'pending':
        raise HTTPException(409, '该计划项已完成或计划已更新，请查看最新学习计划')
    if course_id is not None and course_id != plan.course_id:
        raise HTTPException(409, '计划项课程与本次目标不一致，请重新核对')
    course, catalog = await _resolve(db, student, plan.course_id, item.kg_node_name, verify)
    if plan.kg_id is not None and plan.kg_id != course.kg_id:
        raise HTTPException(409, '计划生成时的课程图已变化，请重新生成学习计划')
    binding = _plan_binding(plan, item, course, catalog)
    return dict(source={key: binding[key] for key in ('kind', 'id', 'version')}, course_id=course.course_id,
        scope=catalog.scope, node_name=catalog.node_name,
        goal=f'我想学会{catalog.node_name}。'[:400]), binding


def _state(binding, state, message):
    return dict(**binding, state=state, message=message, can_resolve=False)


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


async def plan_public(db, run, binding):
    """只读展示计划项来源状态；核销仍只由掌握度钩子完成。"""
    try:
        plan, item = await _plan_pair(db, run.stu_id, binding['id'])
    except HTTPException as error:
        if error.status_code not in (404, 409):
            raise
        return _state(binding, 'unavailable', '原计划项不存在或当前身份无法核验；任务历史保留，请查看最新学习计划。')
    if item.status == 'done' or plan.status != 'active':
        return _state(binding, 'resolved', '原计划项已完成或计划已更新；任务历史保留。')
    try:
        _, current = await plan_prepare(db, run.stu_id, binding['id'], run.course_id, verify=False)
    except HTTPException as error:
        if error.status_code not in (404, 409, 422, 503):
            raise
        return _state(binding, 'unavailable', '原计划项暂时无法核验；任务历史保留，请查看最新学习计划。')
    if current != binding:
        return _state(binding, 'changed', '计划项或知识点身份已变化；任务历史保留，请查看最新学习计划。')
    return _state(binding, 'available', '计划项来源仍有效；完成与否仍由掌握度规则核销。')
