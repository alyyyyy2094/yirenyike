"""技能树来源业务核验；路径结构由AI确定性读口提供，不复制关系/归一化规则。"""
import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from app.core.account_scope import service_headers
from app.core.config import settings
from app.models.kg_graph import KgGraph
from app.models.learning_run import LearningTopic
from app.services.learning_catalog import digest, verify_catalog


class NodeFact(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    id: str = Field(min_length=1, max_length=256)
    uid: str = Field(min_length=1, max_length=160)
    name: str = Field(min_length=1, max_length=128)
    type: str = Field(min_length=1, max_length=80)


class SkillFacts(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    target: NodeFact
    node: NodeFact
    path_version: str = Field(pattern=r'^sha256:[a-f0-9]{64}$')


async def load_facts(student, graph_name, target_uid, node_uid):
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=5.0) as client:
            response = await client.get(f'{settings.AI_SERVICE_URL}/kg/graph/skill-context',
                params=dict(graph_name=graph_name, target_uid=target_uid, node_uid=node_uid),
                headers={**service_headers(), 'X-Student-ID': str(student)})
        if response.status_code == 409:
            raise HTTPException(409, '技能树目标或当前站身份/路径已变化，请返回重新选择')
        response.raise_for_status()
        facts = SkillFacts.model_validate(response.json())
        if facts.target.uid != target_uid or facts.node.uid != node_uid or any(n.type == 'Chapter' for n in (facts.target, facts.node)):
            raise ValueError('结构事实身份不符')
        return facts.model_dump()
    except (httpx.HTTPError, ValueError, ValidationError):
        raise HTTPException(503, '技能树结构事实暂不可读，请稍后重试') from None


async def prepare(db, student, course_id, graph_id, target_uid, node_uid, verify=True):
    from app.services.learning_run_service import LearningRunService
    course = await LearningRunService()._course(db, student, course_id)
    if course.kg_id != graph_id:
        raise HTTPException(409, '技能树课程绑定已变化，请重新选择目标')
    topics = (await db.execute(select(LearningTopic).where(LearningTopic.course_id == course_id,
        LearningTopic.kg_id == graph_id, LearningTopic.node_uid == node_uid))).scalars().all()
    if len(topics) != 1:
        raise HTTPException(409, '当前站尚未接入持续任务专题，请继续原练习')
    graph = await db.get(KgGraph, graph_id, populate_existing=True)
    facts = await load_facts(student, graph.graph_name, target_uid, node_uid)
    catalog = await verify_catalog(db, course_id, topics[0].scope) if verify else topics[0]
    if facts['node']['name'] != catalog.node_name or facts['node']['uid'] != catalog.node_uid:
        raise HTTPException(409, '当前站与审核专题身份不一致，请返回技能树核对')
    binding = dict(kind='skill_tree', graph_id=graph_id, kg_id=graph_id, course_id=course_id,
        scope=catalog.scope, node_uid=node_uid, node_name=catalog.node_name, node_id=facts['node']['id'],
        target_uid=target_uid, target_id=facts['target']['id'], target_name=facts['target']['name'], path_version=facts['path_version'])
    binding['version'] = 'sha256:' + digest(binding)
    return dict(source={key:binding[key] for key in ('kind', 'graph_id', 'target_uid', 'node_uid', 'version')},
        course_id=course_id, scope=catalog.scope, node_name=catalog.node_name, target_name=binding['target_name'],
        target_id=binding['target_id'], goal=f'我想学会{catalog.node_name}。'[:400]), binding


async def public_source(db, run, binding):
    state, message = 'available', '当前站任务保留原目标；返回技能树后按最新掌握度查看剩余路径。'
    try:
        _, current = await prepare(db, run.stu_id, binding['course_id'], binding['graph_id'],
                                   binding['target_uid'], binding['node_uid'], verify=False)
        if current != binding:
            state, message = 'changed', '技能树来源已变化；任务历史保留，请返回原目标核对。'
    except HTTPException as error:
        if error.status_code not in (404, 409, 503):
            raise
        state, message = 'unavailable', '原目标或当前站暂不可核验；任务历史保留，请核对技能树。'
    return dict(**binding, state=state, message=message, can_resolve=False)
