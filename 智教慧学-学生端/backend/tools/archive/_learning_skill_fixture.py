"""技能树隔离验收AI进程与专属随机AGE图；仅允许本次状态文件记录的图。"""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'ai'))


def main(args):
    if args.action == 'ai':
        from app.config import settings
        settings.SERVICE_TOKEN = 'fixture:http-recovery-service'
        from app.main import app
        import uvicorn
        # 完整AI路由/服务认证，关闭lifespan，避免启动Redis清缓存、调度器或重任务。
        uvicorn.run(app, host='127.0.0.1', port=args.port, lifespan='off', access_log=False, log_level='warning')
        return
    from app.kg_pipeline.storage import AgeStorage
    if not args.state or not re.fullmatch(r'verify_skill_[a-f0-9]{32}', args.graph or ''):
        raise ValueError('仅允许准确记录的随机验收图')
    storage = AgeStorage(graph_name=args.graph)
    if args.action == 'seed':
        if args.state.exists():
            raise ValueError('不复用旧图状态')
        conn = storage._get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute('SELECT count(*) FROM ag_catalog.ag_graph WHERE name=%s', (args.graph,))
                if cur.fetchone()[0]:
                    raise ValueError('随机图名已存在，拒绝认领或覆盖')
        finally:
            conn.close()
        storage.initialize_graph()
        args.state.write_text(json.dumps(dict(graph=args.graph, created=True, dropped=False)), encoding='utf-8')
        import networkx as nx
        graph = nx.DiGraph()
        for name, uid in [('基础', 'fixture:base'), ('中序遍历', 'fixture:node'), ('原中序目标', 'fixture:goal'), ('栈', 'fixture:stack'), ('原栈目标', 'fixture:stackgoal')]:
            graph.add_node(name, name=name, type='Algorithm', description='隔离结构事实，非正式教学资源', uid=uid)
        for source, target in [('基础', '中序遍历'), ('中序遍历', '原中序目标'), ('栈', '原栈目标')]:
            graph.add_edge(source, target, relationship_name='依赖', description='隔离路径夹具')
        storage.write_graph(graph)
        return
    state = json.loads(args.state.read_text(encoding='utf-8'))
    if state != dict(graph=args.graph, created=True, dropped=False):
        raise ValueError('状态文件不匹配，拒绝操作图')
    if args.action == 'extend':
        from app.kg_pipeline.age_client import execute_cypher
        conn = storage._get_conn()
        try:
            with conn.cursor() as cur:
                execute_cypher(cur, args.graph, 'MATCH (a:Entity {uid: $source}), (b:Entity {uid: $target}) CREATE (a)-[:RELATION {relationship_name: $relation}]->(b)',
                    'v agtype', dict(source='fixture:base', target='fixture:goal', relation='前提'))
        finally:
            conn.close()
        return
    conn = storage._get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT ag_catalog.drop_graph(%s, true)', (args.graph,))
            cur.execute('SELECT count(*) FROM ag_catalog.ag_graph WHERE name=%s', (args.graph,))
            assert cur.fetchone()[0] == 0
    finally:
        conn.close()
    args.state.write_text(json.dumps(dict(graph=args.graph, created=True, dropped=True)), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['ai', 'seed', 'extend', 'drop'])
    parser.add_argument('--port', type=int)
    parser.add_argument('--graph')
    parser.add_argument('--state', type=Path)
    main(parser.parse_args())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
