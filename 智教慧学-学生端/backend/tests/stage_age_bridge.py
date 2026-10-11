"""持久暂存AGE子服务：真实KG写入/读取；不加载模型或任务工作器。"""
import argparse
import json
import os
import sys
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['seed','serve'])
    parser.add_argument('--confirm-stage-database',action='store_true',required=True)
    parser.add_argument('--graphs',nargs=2)
    args=parser.parse_args()
    if (os.environ.get('AGE_HOST'),os.environ.get('AGE_PORT'),os.environ.get('AGE_DB')) != (
        '127.0.0.1','55433','chuma_b_stage_44f6c371'):
        raise RuntimeError('仅允许已核对的独立持久暂存库')
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'ai'))
    if args.mode=='seed':
        import networkx as nx
        from app.kg_pipeline.pruning import normalize_name,RELATION_VOCABULARY
        from app.kg_pipeline.storage import AgeStorage
        from app.kg_pipeline.queries import get_full_graph
        assert args.graphs and '包含' in RELATION_VOCABULARY
        output=[]
        for name in args.graphs:
            if not name.startswith('b_stage_'):
                raise RuntimeError('图名须为本次暂存前缀')
            graph=nx.DiGraph()
            graph.add_node('root',name=normalize_name('数据结构'),type='Chapter',description='原创暂存课程章')
            graph.add_node('stack',name=normalize_name('栈'),type='Concept',description='栈只在栈顶入栈和出栈，后进先出。')
            graph.add_edge('root','stack',relationship_name='包含',description='原创暂存关系')
            storage=AgeStorage(graph_name=name)
            storage.initialize_graph()
            storage.write_graph(graph)
            output.append(get_full_graph(name))
        print(json.dumps(output,ensure_ascii=False))
    else:
        from fastapi import FastAPI,Depends
        from app.api.kg import router
        from app.dependencies import verify_service_token
        import uvicorn
        app=FastAPI()
        app.include_router(router,prefix='/kg',dependencies=[Depends(verify_service_token)])
        uvicorn.run(app,host='127.0.0.1',port=8019,log_level='warning')


if __name__=='__main__':
    main()
