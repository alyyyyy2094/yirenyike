"""验收子进程：复用真实AI AGE写入/查询与KG路由，不启动模型/任务工作器。"""
import argparse
import json
import os
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['seed', 'serve', 'aggregate'])
    parser.add_argument('--graphs', nargs=3)
    parser.add_argument('--aggregate-graph')
    args = parser.parse_args()
    if (os.environ.get('AGE_HOST') != '127.0.0.1' or os.environ.get('AGE_PORT') != '55433'
            or not os.environ.get('AGE_DB', '').startswith('chuma_b_age_')):
        raise RuntimeError('仅允许本机本次随机AGE验收库')
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'ai'))
    if args.mode == 'aggregate':
        import networkx as nx
        from app.kg_pipeline.pruning import normalize_name, RELATION_VOCABULARY
        from app.kg_pipeline.storage import AgeStorage
        from app.kg_pipeline.queries import get_full_graph
        name=args.aggregate_graph
        if not name or not name.startswith('b_age_'):
            raise RuntimeError('汇总图须为本次随机验收前缀')
        assert '包含' in RELATION_VOCABULARY
        graph=nx.DiGraph()
        for nid,title,kind in (('a','第1章','Chapter'),('b','第2章','Chapter'),
                               ('stack','栈','Concept'),('queue','队列','Concept')):
            graph.add_node(nid,name=normalize_name(title),type=kind,description='原创多父聚合验收')
        for source,target in (('a','stack'),('b','stack'),('b','queue')):
            graph.add_edge(source,target,relationship_name='包含',description='原创验收关系')
        storage=AgeStorage(graph_name=name)
        storage.initialize_graph()
        storage.write_graph(graph)
        print(json.dumps(get_full_graph(name),ensure_ascii=False))
    elif args.mode == 'seed':
        if args.graphs is None:
            raise RuntimeError('写图必须显式指定本次三个验收图名')
        import networkx as nx
        from app.kg_pipeline.pruning import normalize_name, RELATION_VOCABULARY
        from app.kg_pipeline.storage import AgeStorage
        from app.kg_pipeline.queries import get_full_graph
        assert '包含' in RELATION_VOCABULARY
        output = []
        for i, name in enumerate(args.graphs):
            if not name.startswith('b_age_'):
                raise RuntimeError('图名必须为本次验收前缀')
            graph = nx.DiGraph()
            graph.add_node('root', name=normalize_name('数据结构'), type='Chapter', description='原创验收章')
            graph.add_node('stack', name=normalize_name('顺序栈' if i == 2 else '栈'), type='Concept', description='原创验收知识点')
            graph.add_edge('root', 'stack', relationship_name='包含', description='原创验收关系')
            storage = AgeStorage(graph_name=name)
            storage.initialize_graph()
            storage.write_graph(graph)  # 不传UID，使用既有AGE写入出口生成并实际读取。
            output.append(get_full_graph(name))
        print(json.dumps(output, ensure_ascii=False))
    else:
        from fastapi import FastAPI, Depends, Request
        from fastapi.responses import StreamingResponse
        import uvicorn
        from app.api.kg import router
        from app.dependencies import verify_service_token
        app = FastAPI()
        app.include_router(router, prefix='/kg', dependencies=[Depends(verify_service_token)])
        @app.post('/rag/chat/guided', dependencies=[Depends(verify_service_token)])
        async def guided_transport_fixture(request: Request):
            # 仅验收SSE网络契约的显式替身，不是模型生成或RAG效果证据。
            payload = await request.json()
            assert payload['retrieval_scope'] == 'graph' and len(payload['kg_graph_ids']) == 1
            async def events():
                content = json.dumps({'judge_status': payload['judge_status'],
                    'has_answer': 'reference_answer' in payload,
                    'kg_graph_ids': payload['kg_graph_ids']}, ensure_ascii=False)
                yield 'data: ' + json.dumps({'content': content, 'reasoning': '验收替身思考不应转发'}, ensure_ascii=False) + '\n\n'
                yield 'data: [DONE]\n\n'
            return StreamingResponse(events(), media_type='text/event-stream')
        uvicorn.run(app, host='127.0.0.1', port=8019, log_level='warning')


if __name__ == '__main__':
    main()
