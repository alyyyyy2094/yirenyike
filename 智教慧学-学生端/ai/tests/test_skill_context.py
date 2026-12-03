"""技能树来源结构事实、重复原始行与内部认证；不调用模型或业务库。"""
from copy import deepcopy
from unittest.mock import AsyncMock, patch
import httpx
import pytest
from app.kg_pipeline.skill_context import build_skill_context, SkillContextError


def nodes():
    return [('base', '基础', 'Concept', 'uid:base'), ('target', '目标', 'Algorithm', 'uid:target'),
            ('other', '其他', 'Concept', 'uid:other')]


def context(rows=None, edges=None, target='uid:target', current='uid:base'):
    return build_skill_context(rows if rows is not None else nodes(), edges if edges is not None else [('base', 'target', '依赖')], target, current)


def test_same_target_and_prerequisite_preserve_distinct_identities():
    value = context()
    assert value['target']['uid'] == 'uid:target' and value['node']['uid'] == 'uid:base'
    assert context(current='uid:target')['node'] == value['target']
    assert value['path_version'] == context(list(reversed(nodes())))['path_version']


@pytest.mark.parametrize('field,value', [(0, 'base'), (1, '基础'), (3, 'uid:base')])
def test_duplicate_raw_id_name_or_uid_cannot_hide_behind_dedup(field, value):
    rows = nodes()
    duplicate = ['copy', '副本', 'Concept', 'uid:copy']
    duplicate[field] = value
    with pytest.raises(SkillContextError):
        context(rows + [duplicate])


def test_normalization_collision_uses_existing_normalizer():
    with pytest.raises(SkillContextError):
        context(nodes() + [('copy', ' 基础 ', 'Concept', 'uid:copy')])


@pytest.mark.parametrize('target,current', [('missing', 'uid:base'), ('uid:target', 'missing'), ('uid:other', 'uid:base')])
def test_missing_or_unrelated_identity_is_rejected(target, current):
    with pytest.raises(SkillContextError):
        context(target=target, current=current)


def test_chapter_is_not_task_station_and_missing_prereq_uid_is_not_guessed():
    rows = nodes(); rows[0] = ('base', '基础', 'Chapter', 'uid:base')
    with pytest.raises(SkillContextError):
        context(rows)
    rows[0] = ('base', '基础', 'Concept', '')
    with pytest.raises(SkillContextError):
        context(rows, current='uid:target')


def test_parallel_relation_ambiguity_is_rejected_and_identical_duplicates_are_stable():
    edge = ('base', 'target', '依赖')
    assert context(edges=[edge, edge]) == context()
    with pytest.raises(SkillContextError):
        context(edges=[edge, ('base', 'target', '使用')])


def test_relevant_path_changes_version_but_description_and_unrelated_edges_do_not_exist_in_identity():
    original = context()['path_version']
    assert context(edges=[('base', 'target', '依赖'), ('other', 'base', '前提')])['path_version'] != original
    assert context(edges=[('base', 'target', '依赖'), ('target', 'other', '使用')])['path_version'] == original


def test_cycle_long_path_self_loop_and_direction_follow_existing_relation_vocabulary():
    rows = [(f'n{i}', f'知识{i}', 'Concept', f'uid:{i}') for i in range(51)]
    edges = [(f'n{i}', f'n{i+1}', '前提') for i in range(50)]
    value = context(rows, edges + [('n0', 'n0', '依赖'), ('n1', 'n0', '依赖')], target='uid:50', current='uid:0')
    assert value['node']['id'] == 'n0'
    with pytest.raises(SkillContextError):
        context(rows, edges, target='uid:0', current='uid:50')


@pytest.mark.asyncio
async def test_real_ai_route_requires_service_token_and_student_and_validates_parameters():
    from app.main import app
    from app.config import settings
    params = dict(graph_name='fixture_graph', target_uid='uid:target', node_uid='uid:base')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        assert (await client.get('/kg/graph/skill-context', params=params)).status_code == 403
        headers = {'X-Service-Token': settings.SERVICE_TOKEN}
        assert (await client.get('/kg/graph/skill-context', params=params, headers=headers)).status_code == 403
        headers['X-Student-ID'] = '101'
        with patch('app.api.kg.require_graph_access', AsyncMock(return_value='fixture_graph')), \
             patch('app.kg_pipeline.skill_context.get_skill_context', return_value=context()) as read:
            result = await client.get('/kg/graph/skill-context', params=params, headers=headers)
            assert result.status_code == 200 and result.json()['node']['uid'] == 'uid:base'
            read.assert_called_once_with('fixture_graph', 'uid:target', 'uid:base')
            assert (await client.get('/kg/graph/skill-context', params={**params, 'graph_name': "bad';"}, headers=headers)).status_code == 422
        with patch('app.api.kg.require_graph_access', AsyncMock(return_value='fixture_graph')), \
             patch('app.kg_pipeline.skill_context.get_skill_context', side_effect=SkillContextError('身份歧义')):
            assert (await client.get('/kg/graph/skill-context', params=params, headers=headers)).status_code == 409
