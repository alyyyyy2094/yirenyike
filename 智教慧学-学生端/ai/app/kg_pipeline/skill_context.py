"""持续任务来源的只读结构事实；原始行核验身份，沿既有前置词表计算完整闭包。"""
from collections import Counter, defaultdict
import hashlib
import json

from app.kg_pipeline.age_client import execute_cypher
from app.kg_pipeline.dependency_audit import PREREQ_RELATIONS
from app.kg_pipeline.edge_relations import relations_of
from app.kg_pipeline.pruning import normalize_name
from app.kg_pipeline.queries import GraphQueryError, _strip_agtype
from app.kg_pipeline.storage import AgeStorage


class SkillContextError(ValueError):
    pass


def build_skill_context(node_rows, edge_rows, target_uid, node_uid):
    """不消费全图读口的去重结果，避免重复身份或多关系被首行掩盖。"""
    nodes = [dict(zip(('id', 'name', 'type', 'uid'), map(_strip_agtype, row))) for row in node_rows]
    for node in nodes:
        node['name'] = normalize_name(node['name'] or node['id'])
    for field in ('id', 'uid', 'name'):
        counts = Counter(n[field] for n in nodes if n[field])
        if any(count > 1 for count in counts.values()):
            raise SkillContextError('图谱节点身份存在歧义，请返回技能树核对')
    by_id = {n['id']: n for n in nodes}
    if len(by_id) != len(nodes) or '' in by_id:
        raise SkillContextError('图谱节点缺少有效身份')
    by_uid = {n['uid']: n for n in nodes if n['uid']}
    target, current = by_uid.get(target_uid), by_uid.get(node_uid)
    if not target or not current or target['type'] == 'Chapter' or current['type'] == 'Chapter':
        raise SkillContextError('目标或当前站知识点已变化，请返回技能树重新选择')
    pairs, prereqs = defaultdict(set), defaultdict(set)
    for row in edge_rows:
        source, destination, relation = map(_strip_agtype, row)
        relation = relation.strip()
        if source not in by_id or destination not in by_id:
            raise SkillContextError('图谱关系端点无法核验')
        pairs[(source, destination)].add(relation)
        if source != destination and relation in PREREQ_RELATIONS and by_id[source]['type'] != 'Chapter' and by_id[destination]['type'] != 'Chapter':
            prereqs[destination].add(source)
    closure, pending = set(), [target['id']]
    while pending:
        member = pending.pop()
        if member not in closure:
            closure.add(member)
            pending.extend(prereqs[member])
    if current['id'] not in closure:
        raise SkillContextError('当前站不在原目标的前置路径中')
    if any(not by_id[i]['uid'] or not by_id[i]['name'] for i in closure):
        raise SkillContextError('目标路径缺少稳定知识点身份')
    if any(len(relations) > 1 for (source, destination), relations in pairs.items() if destination in closure and source != destination):
        raise SkillContextError('目标路径存在端点多关系歧义，请先核对图谱')
    identities = sorted((by_id[i] for i in closure), key=lambda n: n['uid'])
    edges = sorted((by_id[s]['uid'], by_id[d]['uid'], rel) for (s, d), relations in pairs.items()
                   if s in closure and d in closure and s != d for rel in relations if rel in PREREQ_RELATIONS)
    raw = json.dumps(dict(nodes=identities, edges=edges), ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return dict(target=target, node=current, path_version='sha256:' + hashlib.sha256(raw.encode()).hexdigest())


def get_skill_context(graph_name, target_uid, node_uid):
    storage = AgeStorage(graph_name=graph_name)
    try:
        conn = storage._get_conn()
        try:
            with conn.transaction(), conn.cursor() as cur:
                cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                execute_cypher(cur, graph_name, 'MATCH (n:Entity) RETURN n.id, n.name, n.type, n.uid',
                               'id agtype, name agtype, type agtype, uid agtype')
                nodes = cur.fetchall()
                execute_cypher(
                    cur, graph_name,
                    'MATCH (a:Entity)-[r:RELATION]->(b:Entity) '
                    'RETURN a.id, b.id, r.relationship_name, r.relations',
                    'source agtype, target agtype, rel agtype, relations agtype',
                )
                expanded = []
                for row in cur.fetchall():
                    source, destination, relation, raw_relations = map(_strip_agtype, row)
                    for item in relations_of({
                        "relationship_name": relation,
                        "relations": raw_relations,
                    }):
                        expanded.append((source, destination, item["relationship_name"]))
                return build_skill_context(nodes, expanded, target_uid, node_uid)
        finally:
            conn.close()
    except SkillContextError:
        raise
    except Exception as error:
        raise GraphQueryError('技能树结构事实暂不可读') from error
