"""持续任务来源分派与本人卡点核验；复用创建命令保存绑定，读口不写回。"""
from datetime import timezone
from fastapi import HTTPException
from sqlalchemy import select
from app.core.account_scope import visible
from app.core.unit_of_work import commit_or_flush
from app.models.course import Course
from app.models.stuck_point import StuckPoint
from app.models.learning_run import LearningCommand, LearningTopic
from app.services.learning_catalog import digest, verify_catalog


def source_version(item):
    updated = item.updated_at
    if updated:
        updated = updated.replace(tzinfo=timezone.utc) if updated.tzinfo is None else updated.astimezone(timezone.utc)
    return 'sha256:' + digest(dict(id=item.id, kg_id=item.kg_id, node_uid=item.kg_node_uid,
        node_name=item.kg_node_name, description=item.description, evidence=item.evidence,
        status=item.status, updated_at=updated.isoformat() if updated else None))


async def owned(db, student, source_id, lock=False):
    query = select(StuckPoint).where(StuckPoint.id == source_id, StuckPoint.stu_id == student).execution_options(populate_existing=True)
    item = (await db.execute(query.with_for_update() if lock else query)).scalars().first()
    if item is None:
        raise HTTPException(404, '卡点不存在或不可访问')
    return item


async def prepare(db, student, source_id, lock=False, verify=True):
    item = await owned(db, student, source_id, lock)
    if item.status != 'open' or item.kg_id is None or not item.kg_node_uid:
        raise HTTPException(409, '卡点已处理，或缺少当前图谱与稳定知识点身份，请返回卡点本核对')
    courses = (await db.execute(select(Course).where(Course.kg_id == item.kg_id,
        Course.course_name == '数据结构', visible(Course, student)))).scalars().all()
    if len(courses) != 1:
        raise HTTPException(409, '卡点尚未唯一关联当前数据结构课程，请核对课程图谱')
    course = courses[0]
    from app.services.learning_run_service import LearningRunService
    await LearningRunService()._course(db, student, course.course_id)
    topics = (await db.execute(select(LearningTopic).where(LearningTopic.course_id == course.course_id,
        LearningTopic.kg_id == item.kg_id, LearningTopic.node_uid == item.kg_node_uid,
        LearningTopic.node_name == item.kg_node_name))).scalars().all()
    if len(topics) != 1:
        raise HTTPException(409, '该卡点知识点尚未接入持续任务专题，请按普通学习方式处理')
    catalog = await verify_catalog(db, course.course_id, topics[0].scope) if verify else topics[0]
    binding = dict(kind='stuck_point', id=item.id, version=source_version(item), course_id=course.course_id,
                   kg_id=item.kg_id, node_uid=catalog.node_uid, node_name=catalog.node_name, scope=catalog.scope)
    return dict(source={k:binding[k] for k in ('kind', 'id', 'version')}, course_id=course.course_id,
                scope=catalog.scope, node_name=catalog.node_name,
                goal=f'我想学会{catalog.node_name}。我的困惑：{item.description}'[:400]), binding


async def binding_for(db, run):
    command = (await db.execute(select(LearningCommand).where(LearningCommand.stu_id == run.stu_id,
        LearningCommand.run_id == run.id, LearningCommand.kind == 'create'))).scalars().first()
    return (command.result or {}).get('source') if command else None


async def validate(db, run, binding=None):
    binding = binding or await binding_for(db, run)
    if not binding:
        return None
    _, current = await prepare_ref(db, run.stu_id, run.course_id, binding)
    if current != binding or (run.course_id, run.scope, run.kg_id, run.node_uid) != (
            current['course_id'], current['scope'], current['kg_id'], current['node_uid']):
        raise HTTPException(409, '任务来源已变化，请返回原入口重新核对并创建任务')
    return binding


async def prepare_ref(db, student, course_id, source):
    if source['kind'] == 'skill_tree':
        from app.services.learning_skill_source import prepare as skill_prepare
        return await skill_prepare(db, student, course_id, source['graph_id'], source['target_uid'], source['node_uid'])
    if source['kind'] == 'review_item':
        from app.services.learning_personal_source import review_prepare
        return await review_prepare(db, student, source['id'], course_id)
    if source["kind"] == "operation_record":
        from app.services.learning_personal_source import operation_prepare
        return await operation_prepare(db, student, source["id"], course_id)
    return await prepare(db, student, source['id'], lock=True)


async def public_source(db, run):
    binding = await binding_for(db, run)
    if not binding:
        return None
    if binding['kind'] == 'skill_tree':
        from app.services.learning_skill_source import public_source as skill_public
        return await skill_public(db, run, binding)
    if binding['kind'] == 'review_item':
        from app.services.learning_personal_source import review_public
        return await review_public(db, run, binding)
    if binding["kind"] == "operation_record":
        from app.services.learning_personal_source import operation_public
        return await operation_public(db, run, binding)
    state, reason = 'available', '来源仍有效；完成后可由你确认是否解决原卡点。'
    try:
        item = await owned(db, run.stu_id, binding['id'])
        if item.status == 'resolved':
            state, reason = 'resolved', '原卡点已标记解决；任务历史保留。'
        else:
            _, current = await prepare(db, run.stu_id, binding['id'], verify=False)
            if current != binding or (run.course_id, run.scope, run.kg_id, run.node_uid) != (
                    current['course_id'], current['scope'], current['kg_id'], current['node_uid']):
                state, reason = 'changed', '原卡点已编辑或归属变化；保留任务，回卡点本核对。'
    except HTTPException as error:
        state = 'unavailable'
        reason = '原卡点不存在或当前身份无法核验；保留任务历史，请返回卡点本核对。'
        if error.status_code not in (404, 409, 503):
            raise
    return dict(**binding, state=state, message=reason, can_resolve=state == 'available' and run.status == 'completed')


async def resolve_source(db, student, run_id, body):
    from datetime import datetime
    from app.models.learning_run import LearningAttempt
    from app.services.learning_run_service import LearningRunService
    from app.services.learning_topics import required_checks
    control = LearningRunService()
    await control._lock_student(db, student)
    run = await control._run(db, student, run_id, True)
    prior, fingerprint = await control._command(db, student, run.id, 'source-resolve', body)
    if prior:
        return await control.read(db, student, run.id)
    control._version(run, body.expected_version)
    if run.status != 'completed':
        raise HTTPException(409, '需先完成本次独立验证，再确认是否解决原卡点')
    binding = await binding_for(db, run)
    if not binding or binding['kind'] != 'stuck_point':
        raise HTTPException(409, '此任务没有绑定卡点来源')
    await validate(db, run, binding)
    await control._catalog(db, run)
    activities = [a for a in await control._activities(db, run) if a.mode == 'independent_check' and a.status == 'completed']
    if len(activities) < required_checks(run):
        raise HTTPException(409, '本次独立验证证据不完整')
    for activity in activities:
        attempt = (await db.execute(select(LearningAttempt).where(LearningAttempt.activity_id == activity.id,
            LearningAttempt.stu_id == student))).scalars().first()
        if not attempt or attempt.status != 'synced' or not attempt.correct or attempt.assisted:
            raise HTTPException(409, '本次独立验证证据不完整')
    item = await owned(db, student, binding['id'], lock=True)
    item.status, item.resolved_at = 'resolved', datetime.now(timezone.utc)
    run.version += 1
    control._save_command(db, student, run, 'source-resolve', body, fingerprint, source_id=item.id)
    await commit_or_flush(db)
    return await control.read(db, student, run.id)
