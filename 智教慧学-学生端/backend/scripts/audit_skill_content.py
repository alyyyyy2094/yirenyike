"""只读核对课程图前置闭包与实际抽题覆盖；不提交答案或生成题目。"""
import argparse
import json
import runpy
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--account', required=True, type=Path)
    parser.add_argument('--base-url', default='http://127.0.0.1:8008/api/')
    parser.add_argument('--course-id', required=True, type=int)
    parser.add_argument('--output', type=Path, help='可选报告绝对路径，不含凭据')
    args = parser.parse_args()
    if args.output and (not args.output.is_absolute() or '..' in args.output.parts):
        parser.error('报告必须使用不含..的绝对路径')
    with httpx.Client(base_url=args.base_url, trust_env=False, timeout=45) as client:
        account = json.loads(args.account.read_text(encoding='utf-8'))
        response = client.post('auth/login', json={**account, 'user_type': 'student'})
        response.raise_for_status()
        client.headers['Authorization'] = 'Bearer ' + response.json()['access_token']

        def get(path, **params):
            response = client.get(path, params=params)
            response.raise_for_status()
            return response.json()

        user = get('auth/me')
        course = next(c for c in get('practice/courses') if c['course_id'] == args.course_id)
        graph = next(g for g in get('knowledge/graphs') if g['id'] == course['kg_id'])
        if course['course_name'] != '数据结构' or graph['status'] != 'completed':
            raise ValueError('仅审计已完成图绑定的数据结构课程')
        data = get('kg/graph/data', graph_name=graph['graph_name'], with_mastery=True)
        nodes = {n['id']: n for n in data['nodes']}
        questions = get('practice/questions', course_id=args.course_id)
        coverage = get('practice/coverage', course_id=args.course_id)
        # 复用既有体检常量，只读规范名字，不创建第二套名字挂接规则。
        audit_module = Path(__file__).resolve().parents[2] / 'ai/app/kg_pipeline/dependency_audit.py'
        audit = runpy.run_path(str(audit_module))
        relations = audit['PREREQ_RELATIONS']
        edges = [e for e in data['edges'] if e.get('relationship_name', '').strip() in relations
                 and e['source'] != e['target']
                 and e['source'] in nodes and e['target'] in nodes
                 and nodes[e['source']]['type'] != 'Chapter' and nodes[e['target']]['type'] != 'Chapter']
        paths, pools = [], {}
        for target in ['二叉排序树', '平衡二叉树', '堆排序', '红黑树', 'Dijkstra算法', '哈希冲突']:
            found = next((n for n in nodes.values() if n['name'] == target), None)
            if not found:
                continue
            closure, stack = set(), [found['id']]
            while stack:
                current = stack.pop()
                if current in closure:
                    continue
                closure.add(current)
                stack.extend(e['source'] for e in edges if e['target'] == current)
            members = []
            for node_id in sorted(closure, key=lambda i: nodes[i]['name']):
                node = nodes[node_id]
                if node_id not in pools:
                    pools[node_id] = get('practice/next-question', course_id=args.course_id, kg_node_names=node['name'])
                pool = pools[node_id]
                members.append({'name': node['name'], 'description': node.get('description'),
                                'mastery': node.get('mastery'), 'stats': pool.get('stats'),
                                'reason_code': pool.get('reason_code'),
                                'question_ids_by_name': [q['question_id'] for q in questions if q.get('kg_node_name') == node['name']]})
            paths.append({'target': target, 'members': members,
                          'edges': [[nodes[e['source']]['name'], e['relationship_name'], nodes[e['target']]['name']]
                                    for e in edges if e['source'] in closure and e['target'] in closure]})
        report = {'collected_at_utc': datetime.now(timezone.utc).isoformat(),
                          'user_id': user['id'], 'course_id': args.course_id, 'graph_id': graph['id'],
                          'nodes': len(nodes), 'edges': len(data['edges']),
                          'prereq_edges': sum(e.get('relationship_name', '').strip() in relations for e in data['edges']),
                          'path_prereq_edges': len(edges),
                          'coverage_summary': coverage.get('summary'), 'paths': paths,
                          'all_prereq_edges': [[nodes[e['source']]['name'], e['relationship_name'], nodes[e['target']]['name']] for e in edges],
                          'question_counts': dict(Counter(q.get('kg_node_name') for q in questions)),
                          'dependency_audit': audit['audit_dependency_graph'](nodes, [(e['source'], e['target'], e['relationship_name']) for e in data['edges']]),
                          'coverage': coverage, 'graph_data': data, 'questions': questions}
        if args.output:
            args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({key: report[key] for key in ['user_id', 'course_id', 'graph_id', 'nodes', 'edges', 'prereq_edges', 'coverage_summary']}, ensure_ascii=False))
        for path in paths:
            print(json.dumps({'target': path['target'], 'members': [(n['name'], n['stats']['total']) for n in path['members']], 'edges': path['edges']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
