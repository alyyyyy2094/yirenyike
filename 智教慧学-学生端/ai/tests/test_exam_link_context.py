"""语境复核边界：模拟模型只用于协议守卫，不冒充真实语义准确率。"""
import asyncio
import json

import pytest

from app.engines.llm.client import ChatResponse
from app.exam_pipeline.link_context import LinkContextReviewer
from app.exam_pipeline.linker import NodeLinker
from app.exam_pipeline.models import LinkedQuestion, ParsedQuestion


def graph():
    return {'nodes': [
        {'id': 'tree', 'name': '二叉树', 'uid': 'tree', 'description': '二叉树'},
        {'id': 'a', 'name': '顺序存储', 'uid': 'a', 'description': '按完全二叉树编号的数组存储'},
        {'id': 'list', 'name': '线性表', 'uid': 'list'},
        {'id': 'b', 'name': '顺序存储结构', 'uid': 'b', 'description': '连续存储单元存储线性表'},
        {'id': 'c', 'name': '循环队列', 'uid': 'c', 'description': '数组取模，解决假溢出'},
        {'id': 'd', 'name': '循环单链表', 'uid': 'd', 'description': '指针首尾成环'},
    ], 'edges': [
        {'source': 'tree', 'target': 'a', 'relationship_name': '包含'},
        {'source': 'list', 'target': 'b', 'relationship_name': '包含'},
    ]}


def question(no='一10', name='顺序存储', content='线性表的顺序存储结构支持什么存取方式？'):
    return LinkedQuestion(no=no, type='single_choice', content=content, options=['二叉树', '图'],
                          answer='不应送入复核模型', knowledge_hint=name,
                          kg_node_name=name, kg_node_uid='old', match_type='exact', confidence=0.98)


def conflict(index=0, choice=3):
    return dict(question_index=index, verdict='conflict', node_index=choice,
                question_evidence='线性表', node_evidence='完全二叉树')


class FakeLLM:
    def __init__(self, data):
        self.data = data
        self.payloads = []

    async def chat(self, messages, **kwargs):
        self.payloads.append(json.loads(messages[1]['content']))
        if isinstance(self.data, Exception):
            raise self.data
        return ChatResponse(content=json.dumps(self.data))


@pytest.fixture
def catalog(monkeypatch):
    import app.exam_pipeline.link_context as mod
    data = graph()
    calls = []

    def load(name):
        calls.append(name)
        return data

    monkeypatch.setattr(mod, 'get_full_graph', load)
    return data, calls


def test_review_can_replace_wrong_exact_and_preserves_question(catalog):
    llm = FakeLLM({'links': [conflict(), dict(question_index=1, verdict='conflict', node_index=5,
                                            question_evidence='单循环链表', node_evidence='数组取模')]})
    inputs = [question(), question('四7', '循环队列', '单循环链表表示队列，仅队尾指针，编写入队和出队算法。')]
    result = asyncio.run(LinkContextReviewer(llm).review(inputs, 'bound-graph'))
    assert [q.kg_node_name for q in result] == ['顺序存储结构', '循环单链表']
    assert [q.kg_node_uid for q in result] == ['b', 'd']
    assert all(q.match_type == 'context' and q.confidence is None for q in result)
    for before, after in zip(inputs, result):
        for field in ('no', 'content', 'options', 'answer', 'type', 'knowledge_hint'):
            assert getattr(before, field) == getattr(after, field)
    assert catalog[1] == ['bound-graph']
    payload = llm.payloads[0]
    assert 'nodes' not in payload  # 判相容阶段不展示替代目录，避免“更好节点”诱导改挂
    assert payload['questions'][0]['initial_node']['parents'] == ['二叉树']
    assert llm.payloads[1]['nodes'][3]['parents'] == ['线性表']
    assert 'answer' not in payload['questions'][0] and 'options' not in payload['questions'][0]
    assert inputs[0].kg_node_name == '顺序存储'  # 不原位改用户对象


@pytest.mark.parametrize('choice', [None, -1, 100, True, '3', {'name': '图外节点'}])
def test_invalid_or_uncertain_choice_is_unlinked(catalog, choice):
    llm = FakeLLM({'links': [conflict(choice=choice)]})
    q = asyncio.run(LinkContextReviewer(llm).review([question()], 'g'))[0]
    assert q.kg_node_name is None and q.kg_node_uid is None and q.confidence is None


def test_duplicate_missing_and_extra_decisions_cannot_cross_questions(catalog):
    llm = FakeLLM({'links': [
        conflict(), conflict(choice=1),
        {'question_index': 999, 'node_index': 3}, {'question_index': True, 'node_index': 3},
        conflict(index=2),
    ]})
    qs = [question('同号'), question('同号'), question('同号')]
    result = asyncio.run(LinkContextReviewer(llm).review(qs, 'g'))
    assert [q.kg_node_name for q in result] == [None, None, '顺序存储结构']


@pytest.mark.parametrize('data', [RuntimeError('provider down'), {'invalid': []}, {'links': 'bad'}])
def test_failure_does_not_fall_back_to_unreviewed_exact(catalog, data):
    result = asyncio.run(LinkContextReviewer(FakeLLM(data)).review([question()], 'g'))
    assert result[0].kg_node_name is None


def test_graph_failure_and_ambiguous_identity_fail_closed(catalog, monkeypatch):
    import app.exam_pipeline.link_context as mod
    data, _ = catalog
    data['nodes'].append(dict(data['nodes'][3]))
    llm = FakeLLM({'links': []})
    asyncio.run(LinkContextReviewer(llm).review([question()], 'g'))
    llm = FakeLLM({'links': [conflict()]})
    asyncio.run(LinkContextReviewer(llm).review([question()], 'g'))
    assert not any(n['name'] == '顺序存储结构' for n in llm.payloads[1]['nodes'])

    def fail(name):
        raise RuntimeError('AGE unavailable')

    monkeypatch.setattr(mod, 'get_full_graph', fail)
    llm = FakeLLM({'links': []})
    result = asyncio.run(LinkContextReviewer(llm).review([question()], 'g'))
    assert result[0].kg_node_name is None and not llm.payloads


def test_empty_candidate_does_not_trigger_model_or_invent_link(catalog):
    llm = FakeLLM({'links': [conflict()]})
    result = asyncio.run(LinkContextReviewer(llm).review([LinkedQuestion(no='1', content='残缺')], 'g'))
    assert result[0].kg_node_name is None and not llm.payloads and not catalog[1]


def test_linker_production_path_must_call_context_review(monkeypatch, catalog):
    import app.exam_pipeline.link_context as mod
    import app.exam_pipeline.linker as linker_mod
    llm = FakeLLM({'links': [conflict()]})
    monkeypatch.setattr(mod, 'LLMClient', lambda: llm)
    monkeypatch.setattr(linker_mod, 'search_nodes', lambda *args: [dict(graph()['nodes'][1])])
    result = asyncio.run(NodeLinker(graph_name='g').link([ParsedQuestion(
        no='1', content='线性表顺序存储', knowledge_hint='顺序存储')]))
    assert result[0].kg_node_name == '顺序存储结构' and result[0].match_type == 'context'


def test_review_batches_keep_absolute_identity_and_partial_failure(catalog):
    class BatchLLM(FakeLLM):
        async def chat(self, messages, **kwargs):
            payload = json.loads(messages[1]['content'])
            self.payloads.append(payload)
            if len(self.payloads) == 1:
                raise RuntimeError('first batch failed')
            return ChatResponse(content=json.dumps({'links': [
                conflict(index=q['question_index']) for q in payload['questions']
            ]}))

    llm = BatchLLM(None)
    result = asyncio.run(LinkContextReviewer(llm).review([question(str(i)) for i in range(9)], 'g'))
    assert all(q.kg_node_name is None for q in result[:8])
    assert result[8].kg_node_name == '顺序存储结构'
    assert catalog[1] == ['g']


def test_keep_preserves_related_original_and_ignores_spurious_new_index(catalog):
    llm = FakeLLM({'links': [{'question_index': 0, 'verdict': 'keep', 'node_index': 5}]})
    q = asyncio.run(LinkContextReviewer(llm).review([question()], 'g'))[0]
    assert q.kg_node_name == '顺序存储' and q.kg_node_uid == 'a'


@pytest.mark.parametrize('changes', [
    {'question_evidence': ''}, {'question_evidence': '伪造题干证据'},
    {'node_evidence': ''}, {'node_evidence': '伪造节点证据'},
    {'verdict': 'refine'}, {'node_index': 1},
])
def test_untraceable_or_refinement_decisions_cannot_change_link(catalog, changes):
    item = {**conflict(), **changes}
    llm = FakeLLM({'links': [item]})
    q = asyncio.run(LinkContextReviewer(llm).review([question()], 'g'))[0]
    assert q.kg_node_name is None


def test_replacement_failure_does_not_restore_conflicting_original(catalog):
    class FailingReplacement(FakeLLM):
        async def chat(self, messages, **kwargs):
            if self.payloads:
                raise RuntimeError('replacement model down')
            return await super().chat(messages, **kwargs)

    llm = FailingReplacement({'links': [conflict()]})
    result = asyncio.run(LinkContextReviewer(llm).review([question()], 'g'))
    assert result[0].kg_node_name is None
