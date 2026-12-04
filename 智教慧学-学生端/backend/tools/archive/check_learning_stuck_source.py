"""卡点来源、完成后确认解决的完整HTTP验收；随机隔离库、真实Agent、回环模型替身。"""
import argparse
import asyncio
from pathlib import Path
from uuid import uuid4

from check_learning_http_recovery import Lab, JWT_SECRET, save
import httpx
from sqlalchemy import text
from app.core.config import settings
from app.core.security import create_access_token
from app.models import Student
from app.models.stuck_point import StuckPoint
from app.models.learning_run import LearningAttempt, LearningResource


class SourceLab(Lab):
    async def call(self, method, path, body=None, status=200, student=101):
        async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
            response = await client.request(method, f'http://127.0.0.1:{self.a_port}/api{path}', json=body,
                headers={'Authorization': 'Bearer ' + create_access_token(dict(sub=str(student), user_type='student'))})
        self.http_events.append(dict(method=method, path=path, status=response.status_code, student=student))
        assert response.status_code == status, (method, path, response.status_code, response.text[:300])
        return response.json() if response.content else None

    async def add_point(self, **changes):
        async with self.factory() as db:
            row = StuckPoint(stu_id=101, kg_id=20, kg_node_name='中序遍历', kg_node_uid='fixture:node',
                description='递归返回后访问谁', evidence='', source='manual', status='open', **changes)
            db.add(row)
            await db.commit()
            return row.id

    async def preview(self, source_id):
        return await self.call('GET', f'/learning/sources/stuck-points/{source_id}')

    def command(self, run, **extra):
        return dict(request_id=str(uuid4()), expected_version=run['version'], **extra)

    async def create(self, point):
        preview = await self.preview(point)
        body = dict(request_id=str(uuid4()), course_id=preview['course_id'], goal=preview['goal'],
                    scope=preview['scope'], scope_confirmed=True, minutes=120, source=preview['source'])
        run = await self.call('POST', '/learning/runs', body)
        assert run['status'] == 'awaiting_confirmation' and run['source']['id'] == point
        assert await self.call('POST', '/learning/runs', body) == run
        return run, body

    async def control(self, run, action):
        return await self.call('POST', f'/learning/runs/{run["id"]}/commands', self.command(run,
            action=action, decision_id=run['proposal']['decision_id'] if run['proposal'] else None))

    async def finish(self, run):
        for _ in range(8):
            if run['status'] == 'completed':
                return run
            activity_id = run['current_activity_id']
            entered = await self.call('POST', f'/learning/activities/{activity_id}/enter', self.command(run))
            run = entered['run']
            activity = next(a for a in run['activities'] if a['id'] == activity_id)
            if activity['mode'] == 'learn':
                run = await self.call('POST', f'/learning/activities/{activity_id}/acknowledge', self.command(run))
            else:
                attempt_id = activity['attempt']['id']
                async with self.factory() as db:
                    attempt = await db.get(LearningAttempt, attempt_id)
                    resource = await db.get(LearningResource, attempt.resource_id)
                    answer = resource.content['question_answer']
                result = await self.call('POST', f'/learning/attempts/{attempt_id}/submit', self.command(run, answer=answer))
                assert result['receipt']['status'] == 'synced'
                assert all(value == 'success' for value in result['receipt']['effects'].values())
                run = result['run']
        raise AssertionError('受控任务未按有限活动完成')

    async def checks(self):
        async with self.factory() as db:
            db.add(Student(stu_id=102, stu_name='隔离其他学生'))
            await db.commit()
        point = await self.add_point()
        initial_ledger = await self.ledger()
        preview = await self.preview(point)
        await self.call('GET', f'/learning/sources/stuck-points/{point}', status=404, student=102)
        await self.call('GET', '/learning/sources/stuck-points/0', status=422)
        stale = dict(request_id=str(uuid4()), course_id=10, goal='中序遍历', scope='binary_tree.inorder',
                     scope_confirmed=True, source={**preview['source'], 'version':'sha256:'+'0'*64})
        await self.call('POST', '/learning/runs', stale, status=409)
        assert self.gate.model_calls == {} and await self.ledger() == initial_ledger
        run, create = await self.create(point)
        assert await self.call('GET', f'/learning/runs/{run["id"]}') == run
        await self.call('GET', f'/learning/runs/{run["id"]}', status=404, student=102)
        resolve_path = f'/learning/runs/{run["id"]}/source/resolve'
        await self.call('POST', resolve_path, self.command(run, confirmed=True), status=409)
        await self.call('POST', resolve_path, self.command(run, confirmed=False), status=422)
        run = await self.control(run, 'confirm')
        run = await self.finish(run)
        assert run['independent_passed'] == 2 and run['source']['can_resolve']
        async with self.factory() as db:
            assert (await db.get(StuckPoint, point)).status == 'open'
        ledger = await self.ledger()
        assert ledger['answered_count'] == 3 and ledger['exercise_records']['count'] == 3
        await self.call('POST', resolve_path, self.command(run, confirmed=True), status=404, student=102)
        await self.call('POST', resolve_path, dict(request_id=str(uuid4()), expected_version=run['version']-1, confirmed=True), status=409)
        body = self.command(run, confirmed=True)
        resolved, replay = await asyncio.gather(self.call('POST', resolve_path, body), self.call('POST', resolve_path, body))
        assert resolved == replay and resolved['source']['state'] == 'resolved' and not resolved['source']['can_resolve']
        async with self.factory() as db:
            resolved_at = (await db.get(StuckPoint, point)).resolved_at
        assert await self.call('POST', resolve_path, body) == resolved
        assert await self.call('GET', f'/learning/runs/{run["id"]}') == resolved
        assert await self.call('POST', '/learning/runs', create) == resolved
        async with self.factory() as db:
            assert (await db.get(StuckPoint, point)).resolved_at == resolved_at
        assert await self.ledger() == ledger and self.gate.model_calls == {'v2/plan':1}

        # 返回原卡点不受默认100项第一页和只看未解决影响；精确过滤仍保持账号隔离。
        async with self.factory() as db:
            db.add_all([StuckPoint(stu_id=101, description='分页合成卡点', source='manual', status='open') for _ in range(101)])
            await db.commit()
        page = await self.call('GET', '/stuck-points')
        assert point not in [item['id'] for item in page['items']]
        focused = await self.call('GET', f'/stuck-points?item_id={point}')
        assert focused['total'] == 1 and focused['items'][0]['status'] == 'resolved'
        assert (await self.call('GET', f'/stuck-points?item_id={point}', student=102))['items'] == []

        edited = await self.add_point()
        changed, _ = await self.create(edited)
        await self.call('PATCH', f'/stuck-points/{edited}', dict(description='另一个需要重新核对的问题'))
        assert (await self.call('GET', f'/learning/runs/{changed["id"]}'))['source']['state'] == 'changed'
        for action in ('confirm', 'replan'):
            await self.call('POST', f'/learning/runs/{changed["id"]}/commands', self.command(changed,
                action=action, decision_id=changed['proposal']['decision_id']), status=409)
        await self.call('DELETE', f'/stuck-points/{edited}', status=204)
        read = await self.call('GET', f'/learning/runs/{changed["id"]}')
        assert read['source']['state'] == 'unavailable' and read['id'] == changed['id']
        assert await self.ledger() == ledger and self.gate.model_calls == {'v2/plan':2}
        async with self.factory() as db:
            assert await db.scalar(text("SELECT count(*) FROM learning_commands WHERE kind='source-resolve'")) == 1
        self.report.update(passed=True, completed_run=resolved, ledger=ledger,
            checks=['本人来源只读核验', '跨账号404与精确过滤隔离', '过期来源零调用拒绝', '创建重放保留来源',
                    '完整阅读练习与两题独立验证', '完成不自动解决', '未完成和未确认拒绝', '并发同请求只解决一次',
                    '刷新重放不改账本或调用次数', '第一页外已解决卡点精确返回', '来源编辑阻止确认与重规划', '删除后历史可读'])


async def main(args):
    if args.evidence.exists():
        raise ValueError('使用新证据目录，不复用历史隔离库')
    args.evidence.mkdir(parents=True)
    settings.JWT_SECRET_KEY = JWT_SECRET
    lab = SourceLab(args.evidence, 'stuck-source', fresh_catalog=True)
    try:
        await lab.setup()
        await lab.checks()
    except Exception as error:
        lab.report.update(passed=False, error_type=type(error).__name__)
        raise
    finally:
        lab.report.update(model_stub_http_calls=lab.gate.model_calls, backend_agent_http_calls=lab.gate.proxy_calls,
                          http=lab.http_events, processes=lab.process_meta)
        save(lab.path / 'report.json', lab.report)
        await lab.cleanup()
    save(args.evidence / 'summary.json', lab.report)
    print('卡点来源HTTP验收通过；真实模型0次，隔离schema及子进程已清理。', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True)
    asyncio.run(main(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
