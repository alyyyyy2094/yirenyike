"""按2026-10-15已审计清单修复独立预览；默认只预检，显式--apply才写入。"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from psycopg import sql
from app.config import settings
from app.kg_pipeline.age_client import connect_age
from app.kg_pipeline.pruning import normalize_name, RELATION_VOCABULARY
from app.kg_pipeline.storage import AgeStorage
from app.kg_pipeline.storage_append import snapshot_existing


# 仅撤销已核实的比较/可选实现/反向归属前置，不按章节批删。
REMOVE = [
    ('栈', '队列'), ('递归调用栈', '单链表'),
    ('折半查找', '二叉排序树'), ('判定树', '二叉排序树'),
    ('折半查找', '平衡二叉树'), ('折半查找', 'AVL树'),
    ('双链表', '链表'), ('静态链表', '链表'),
    ('双链表插入', '链表'), ('双链表删除', '链表'),
    ('存储结构', '逻辑结构'),
    ('根节点', '二叉树节点'), ('叶节点', '二叉树节点'),
    ('二叉树的高度', '二叉树节点'),
    ('二叉树节点插入', '指针'), ('二叉树节点删除', '指针'),
]
REVERSE = [('Kruskal算法', '排序'), ('外部排序', '哈夫曼树')]
ADD = [('二叉树', '二叉排序树'), ('完全二叉树', '堆'), ('堆', '堆排序')]


class BorrowedConnection:
    """让既有CRUD共用外层事务，close由事务所有者负责。"""
    def __init__(self, connection):
        self.connection = connection

    def cursor(self):
        return self.connection.cursor()

    def close(self):
        pass


def repair(snapshot_path, apply=False):
    if (settings.AGE_HOST, int(settings.AGE_PORT), settings.AGE_DB) != (
            '127.0.0.1', 55433, 'chuma_full_preview_ff2ba538'):
        raise ValueError('拒绝操作：仅允许既有55433独立预览库')
    baseline = json.loads(Path(snapshot_path).read_text(encoding='utf-8'))
    if (baseline['course_id'], baseline['graph_id']) != (1, 6):
        raise ValueError('审计快照课程/图身份不匹配')
    old_nodes = {n['id']: n for n in baseline['graph_data']['nodes']}
    old_edges = {(e['source'], e['target']): e for e in baseline['graph_data']['edges']}
    by_name = {}
    for node in old_nodes.values():
        by_name.setdefault(normalize_name(node['name']), []).append(node['id'])

    def node_id(name):
        matches = by_name.get(normalize_name(name), [])
        if len(matches) != 1:
            raise ValueError('节点不存在或名字歧义：' + name)
        return matches[0]

    removals = [(node_id(a), node_id(b)) for a, b in REMOVE + REVERSE]
    additions = [(node_id(b), node_id(a)) for a, b in REVERSE]
    additions += [(node_id(a), node_id(b)) for a, b in ADD]
    assert '依赖' in RELATION_VOCABULARY
    with connect_age() as connection:
        with connection.transaction():
            with connection.cursor() as cur:
                cur.execute('SELECT current_database(), inet_server_port()')
                if cur.fetchone() != ('chuma_full_preview_ff2ba538', 55433):
                    raise ValueError('实际数据库身份不匹配，拒绝操作')
                cur.execute('SELECT graph_name FROM kg_graphs WHERE id=6 AND status=%s FOR UPDATE', ('completed',))
                graph_name = cur.fetchone()[0]
                cur.execute('SELECT kg_id FROM courses WHERE course_id=1 FOR UPDATE')
                if cur.fetchone()[0] != 6:
                    raise ValueError('课程已经换绑，拒绝写入')
                # 同时锁图节点/边，阻止预检与写入之间插入同端点边。
                for label in ('Entity', 'RELATION'):
                    cur.execute(sql.SQL('LOCK TABLE {}.{} IN SHARE ROW EXCLUSIVE MODE').format(
                        sql.Identifier(graph_name), sql.Identifier(label)))
            storage = AgeStorage(graph_name=graph_name)
            storage._get_conn = lambda: BorrowedConnection(connection)
            live = snapshot_existing(storage)
            touched = {n for pair in removals + additions for n in pair}
            target = node_id('开放定址法')
            touched.add(target)
            for nid in touched:
                if live['node_info'].get(nid, {}).get('uid') != old_nodes[nid]['uid']:
                    raise ValueError('节点UID变化，拒绝写入：' + nid)
            for a, b in removals:
                old = old_edges[(a, b)]
                keys = [key for key in live['edge_keys'] if key[:2] == (a, b)]
                if keys != [(a, b, old['relationship_name'])] or old['relationship_name'] != '依赖':
                    raise ValueError('旧边缺失或存在其它关系，拒绝删除：' + a + '→' + b)
                current = storage._get_edge(a, b)
                if current['description'] != old.get('description', ''):
                    raise ValueError('旧边说明已经变化：' + a + '→' + b)
            for a, b in additions:
                if any(key[:2] == (a, b) for key in live['edge_keys']):
                    raise ValueError('目标方向已有边，拒绝覆盖：' + a + '→' + b)
            with connection.cursor() as cur:
                cur.execute('SELECT kg_node_name,kg_node_uid,question_description FROM questions '
                            'WHERE question_id=96 AND course_id=1 AND kg_id=6 FOR UPDATE')
                question = cur.fetchone()
                expected = next(q for q in baseline['questions'] if q['question_id'] == 96)
                if not question or question[0] != '分块查找' or question[2] != expected['question_description']:
                    raise ValueError('Q96题面或旧挂接变化，拒绝改挂')
                if question[1] != old_nodes[node_id('分块查找')]['uid']:
                    raise ValueError('Q96旧UID不匹配')
                cur.execute('SELECT count(*) FROM exercise_records WHERE question_id=96')
                if cur.fetchone()[0]:
                    raise ValueError('Q96已有学习历史，须先制定历史映射，不自动改挂')
            if apply:
                for a, b in removals:
                    storage.delete_edge(a, b)
                for a, b in additions:
                    storage.create_edge(a, b, '依赖',
                                        '依据基准教材先修语义复核：先理解' + a + '，再学习' + b)
                with connection.cursor() as cur:
                    cur.execute('UPDATE questions SET kg_node_name=%s,kg_node_uid=%s WHERE question_id=96',
                                (live['node_info'][target]['name'], live['node_info'][target]['uid']))
                final = snapshot_existing(storage)
                expected_keys = live['edge_keys'] - {(a, b, '依赖') for a, b in removals}
                expected_keys |= {(a, b, '依赖') for a, b in additions}
                if final['edge_keys'] != expected_keys or final['node_info'] != live['node_info']:
                    raise ValueError('修复后图差异超出清单，事务回滚')
            return {'applied': apply, 'removed': removals, 'added': additions,
                    'question_relinked': 96 if apply else None,
                    'planned_question': 96, 'new_question_node': '开放定址法'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    print(json.dumps(repair(args.snapshot, args.apply), ensure_ascii=False))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
