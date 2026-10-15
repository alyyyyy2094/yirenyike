"""用题干、节点描述与所属章节复核候选；不写图、不生成答案。"""
import asyncio
import json
import logging
from pathlib import Path

from app.engines.llm.client import LLMClient
from app.kg_pipeline.extraction import _kg_extraction_profile, _parse_llm_json_response
from app.kg_pipeline.pruning import RELATION_VOCABULARY, is_valid_node_name, normalize_name
from app.kg_pipeline.queries import get_full_graph
from app.exam_pipeline.models import LinkedQuestion

logger = logging.getLogger(__name__)
_BATCH_SIZE = 8
_MAX_CATALOG_CHARS = 100000


def _unlinked(question: LinkedQuestion) -> LinkedQuestion:
    return question.model_copy(update=dict(kg_node_name=None, kg_node_uid=None,
                                           match_type=None, confidence=None))


class LinkContextReviewer:
    def __init__(self, llm_client=None):
        self.llm = llm_client or LLMClient()

    async def review(self, questions: list[LinkedQuestion], graph_name: str | None) -> list[LinkedQuestion]:
        results = [_unlinked(q) for q in questions]
        pending = [i for i, q in enumerate(questions) if q.kg_node_name]
        if not pending:
            return results
        try:
            graph = await asyncio.to_thread(get_full_graph, graph_name)
            # 重名/重复UID不能成为可裁决目标，禁止模型自造图外名字或身份。
            nodes = graph['nodes']
            name_counts, uid_counts = {}, {}
            for n in nodes:
                name = normalize_name(n.get('name') or '')
                uid = n.get('uid')
                name_counts[name] = name_counts.get(name, 0) + 1
                uid_counts[uid] = uid_counts.get(uid, 0) + 1
            nodes = [n for n in nodes if n.get('uid') and uid_counts[n['uid']] == 1
                     and name_counts[normalize_name(n.get('name') or '')] == 1
                     and is_valid_node_name(normalize_name(n.get('name') or ''))]
            by_id = {n['id']: n for n in graph['nodes']}
            parents = {}
            for edge in graph['edges']:
                if edge.get('relationship_name') in RELATION_VOCABULARY & {'包含'}:
                    parent = by_id.get(edge['source'])
                    if parent:
                        parents.setdefault(edge['target'], set()).add(parent['name'])
            catalog = [dict(node_index=i, name=normalize_name(n['name']),
                            description=n.get('description') or '',
                            parents=sorted(parents.get(n['id'], []))) for i, n in enumerate(nodes)]
            if not nodes or len(json.dumps(catalog, ensure_ascii=False)) > _MAX_CATALOG_CHARS:
                raise ValueError('图谱候选为空或语境目录过长，转人工核验')
            by_name = {normalize_name(n['name']): i for i, n in enumerate(nodes)}
            system = (Path(__file__).parent / 'prompts/link_context.txt').read_text(encoding='utf-8')
            replacement_prompt = (Path(__file__).parent / 'prompts/link_replacement.txt').read_text(encoding='utf-8')
        except Exception as exc:
            logger.warning('[Exam] 挂接语境目录不可用，保留未挂接: %s', type(exc).__name__)
            return results

        conflicts = []
        for start in range(0, len(pending), _BATCH_SIZE):
            indices = pending[start:start + _BATCH_SIZE]
            batch = [dict(question_index=i, content=questions[i].content,
                          knowledge_hint=questions[i].knowledge_hint,
                          initial_node=catalog[by_name[normalize_name(questions[i].kg_node_name)]]
                          if normalize_name(questions[i].kg_node_name) in by_name else None) for i in indices]
            try:
                response = await self.llm.chat(
                    [{'role': 'system', 'content': system},
                     {'role': 'user', 'content': json.dumps(dict(questions=batch), ensure_ascii=False)}],
                    temperature=0, profile=_kg_extraction_profile(), response_format={'type': 'json_object'},
                )
                try:
                    data = json.loads(response.content or '')
                except ValueError:
                    data = _parse_llm_json_response(response.content or '')
                decisions = data.get('links')
                if not isinstance(decisions, list):
                    raise ValueError('缺少语境裁决列表')
                grouped = {}
                for item in decisions:
                    if isinstance(item, dict) and type(item.get('question_index')) is int and item['question_index'] in indices:
                        grouped.setdefault(item['question_index'], []).append(item)
                for index in indices:
                    items = grouped.get(index, [])
                    if len(items) != 1:
                        continue
                    item = items[0]
                    original = by_name.get(normalize_name(questions[index].kg_node_name or ''))
                    if item.get('verdict') == 'keep':
                        choice = original
                    elif item.get('verdict') == 'conflict' and original is not None:
                        # 改挂必须有可回查的题干与原节点语境证据；“更具体”不是冲突。
                        q_evidence = item.get('question_evidence')
                        n_evidence = item.get('node_evidence')
                        context = '\n'.join([catalog[original]['description'], *catalog[original]['parents']])
                        if (not isinstance(q_evidence, str) or not q_evidence.strip()
                                or q_evidence not in questions[index].content
                                or not isinstance(n_evidence, str) or not n_evidence.strip()
                                or n_evidence not in context):
                            continue
                        conflicts.append(dict(question_index=index, content=questions[index].content,
                                              initial_node=catalog[original],
                                              question_evidence=q_evidence, node_evidence=n_evidence))
                        continue
                    else:
                        continue
                    if type(choice) is not int or not 0 <= choice < len(nodes):
                        continue
                    node = nodes[choice]
                    results[index] = questions[index].model_copy(update=dict(
                        kg_node_name=normalize_name(node['name']), kg_node_uid=node['uid'],
                        match_type='context', confidence=None,
                    ))
            except Exception as exc:
                logger.warning('[Exam] 挂接语境复核失败，本批转人工: %s', type(exc).__name__)

        # 先独立判断旧挂接是否相容，再为真实冲突召回替代，避免“最相似”偏好冒充冲突。
        for start in range(0, len(conflicts), _BATCH_SIZE):
            batch = conflicts[start:start + _BATCH_SIZE]
            indices = {item['question_index'] for item in batch}
            try:
                response = await self.llm.chat(
                    [{'role': 'system', 'content': replacement_prompt},
                     {'role': 'user', 'content': json.dumps(dict(nodes=catalog, questions=batch), ensure_ascii=False)}],
                    temperature=0, profile=_kg_extraction_profile(), response_format={'type': 'json_object'},
                )
                try:
                    data = json.loads(response.content or '')
                except ValueError:
                    data = _parse_llm_json_response(response.content or '')
                decisions = data.get('links')
                if not isinstance(decisions, list):
                    raise ValueError('缺少替代裁决列表')
                grouped = {}
                for item in decisions:
                    if isinstance(item, dict) and type(item.get('question_index')) is int and item['question_index'] in indices:
                        grouped.setdefault(item['question_index'], []).append(item)
                for index in indices:
                    items = grouped.get(index, [])
                    if len(items) != 1:
                        continue
                    choice = items[0].get('node_index')
                    original = by_name.get(normalize_name(questions[index].kg_node_name or ''))
                    if type(choice) is not int or not 0 <= choice < len(nodes) or choice == original:
                        continue
                    node = nodes[choice]
                    results[index] = questions[index].model_copy(update=dict(
                        kg_node_name=normalize_name(node['name']), kg_node_uid=node['uid'],
                        match_type='context', confidence=None,
                    ))
            except Exception as exc:
                logger.warning('[Exam] 冲突节点替代失败，保留未挂接: %s', type(exc).__name__)
        return results
