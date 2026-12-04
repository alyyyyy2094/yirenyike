"""双完整后端与真实Agent的隔离HTTP并发/中断验收；真实模型调用为0。"""
import argparse
import asyncio
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from _learning_http_fixture import ROOT, JWT_SECRET, Gate, server
from check_learning_concurrency import database, seed, GRAPH
import httpx
from sqlalchemy import text, select
from app.core.config import settings
from app.core.database import Base
from app.core.security import create_access_token
from app.models import Student, Course, KgGraph
from app.models.learning_run import LearningAgentDecision, LearningRun, LearningAttempt, LearningResource
from app.services.learning_catalog import install_catalog
from app.services.learning_run_service import now

SCENARIOS = ('competing_workers_and_manual', 'concurrent_create_and_submit', 'diagnose_before_forward',
             'diagnose_after_response', 'local_after_response', 'agent_during_model', 'graded_before_effects')
LEDGER_TABLES = ('exercise_records', 'student_knowledge_mastery', 'student_course_mastery', 'review_items',
                 'review_grade_log', 'daily_profiles')
PUBLIC_TABLES = ('students', 'learning_runs', 'learning_agent_calls', 'learning_resources', *LEDGER_TABLES)


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding='utf-8')


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


async def until(predicate, seconds=22):
    for _ in range(seconds * 10):
        value = predicate()
        if asyncio.iscoroutine(value):
            value = await value
        if value:
            return value
        await asyncio.sleep(.1)
    raise AssertionError('隔离HTTP验收未到达预期屏障/状态')


class Lab:
    def __init__(self, evidence, scenario, fresh_catalog=False):
        self.path = evidence / scenario
        self.path.mkdir()
        self.scenario = scenario
        self.fresh_catalog = fresh_catalog
        self.schema = 'verify_agent_' + uuid4().hex
        self.engine, self.factory = database(self.schema)
        role, phase = {'concurrent_create_and_submit':('v2/plan', 'after_response'),
            'competing_workers_and_manual':('diagnose', 'after_response'),
            'diagnose_before_forward':('diagnose', 'before_forward'),
            'diagnose_after_response':('diagnose', 'after_response'),
            'local_after_response':('replan-local', 'after_response'),
            'agent_during_model':('diagnose', 'model_received')}.get(scenario, (None, None))
        self.gate = Gate(role, phase)
        self.children, self.streams, self.http_events, self.process_meta = [], [], [], []
        self.model_server = self.proxy_server = None
        self.created = False
        self.report = dict(scenario=scenario, schema=self.schema, real_model_requests=0)

    async def public_counts(self):
        async with self.factory() as db:
            counts = {name:await db.scalar(text(f'SELECT count(*) FROM public.{name}')) for name in PUBLIC_TABLES}
            counts['head'] = await db.scalar(text('SELECT version_num FROM public.alembic_version'))
            return counts

    async def setup(self):
        self.before = await self.public_counts()
        save(self.path / 'public-before.json', self.before)
        save(self.path / 'state.json', dict(schema=self.schema, scenario=self.scenario, cleaned=False))
        async with self.engine.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{self.schema}"'))
            self.created = True
            await connection.execute(text(f'SET LOCAL search_path TO "{self.schema}", public'))
            await connection.run_sync(lambda c:Base.metadata.create_all(c, checkfirst=False))
        async with self.factory() as db:
            assert await db.scalar(text('SELECT current_schema()')) == self.schema
        if self.fresh_catalog or self.scenario in ('concurrent_create_and_submit', 'graded_before_effects'):
            async with self.factory() as db:
                db.add_all([Student(stu_id=101, stu_name='隔离HTTP合成学生'),
                    KgGraph(id=20, graph_name='fixture:graph', original_filename='fixture.txt', status='completed', is_public=True)])
                await db.flush()
                db.add(Course(course_id=10, course_name='数据结构', kg_id=20, is_public=True))
                await db.commit()
                with patch('app.services.mastery_service.MasteryService._fetch_graph_data', new=AsyncMock(return_value=GRAPH)):
                    await install_catalog(db, 10, 'fixture:node')
            self.state = {}
        else:
            with patch('app.services.mastery_service.MasteryService._fetch_graph_data', new=AsyncMock(return_value=GRAPH)):
                self.state = await seed(self.factory)
        self.model_server = server('model', self.gate)
        self.agent_port = free_port()
        self.proxy_server = server('proxy', self.gate, self.agent_port)
        self.config = self.path / 'config.json'
        config = dict(schema=self.schema, model_port=self.model_server.server_port, proxy_port=self.proxy_server.server_port)
        if self.scenario == 'competing_workers_and_manual':
            config['worker_release'] = str(self.path / 'workers.release')
        save(self.config, config)
        self.agent = await self.start('agent', self.agent_port)
        self.a_port, self.b_port = free_port(), free_port()
        self.a = await self.start('backend', self.a_port, self.path / 'graded.marker' if self.scenario == 'graded_before_effects' else None)
        if self.scenario == 'competing_workers_and_manual':
            self.b = await self.start('backend', self.b_port)
            await until(lambda:all((self.path / f'workers.release.{port}.ready').exists() for port in (self.a_port, self.b_port)))
            (self.path / 'workers.release').write_text('同时释放两个完整后端的原消费者', encoding='utf-8')
            self.report['both_consumers_ready_before_release'] = True

    async def start(self, role, port, marker=None):
        label = f'{len(self.children)}-{role}-{port}'
        output, error = (self.path / (label + '.out.log')).open('wb'), (self.path / (label + '.err.log')).open('wb')
        # 单独日志不包含令牌、模型输入或数据库连接串。
        self.streams.extend([output, error])
        command = [sys.executable, '-B', str(Path(__file__).with_name('_learning_http_fixture.py')), role,
                   '--config', str(self.config), '--port', str(port)]
        if marker:
            command.extend(['--graded-marker', str(marker)])
        process = subprocess.Popen(command, cwd=ROOT, stdout=output, stderr=error,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.children.append(process)
        self.process_meta.append(dict(pid=process.pid, role=role, port=port, executable=sys.executable,
                                      entry=str(Path(__file__).with_name('_learning_http_fixture.py'))))
        async def healthy():
            assert process.poll() is None, f'本工具子进程启动失败，见{label}.err.log'
            try:
                async with httpx.AsyncClient(trust_env=False, timeout=.5) as client:
                    return (await client.get(f'http://127.0.0.1:{port}/health')).status_code == 200
            except httpx.HTTPError:
                return False
        await until(healthy)
        return process

    async def stop(self, process):
        if process.poll() is None:
            process.kill()  # 只终止本工具持有的子进程句柄，没有按端口/PID查杀。
            await asyncio.to_thread(process.wait, 8)

    async def request(self, port, method, path, body=None):
        async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
            response = await client.request(method, f'http://127.0.0.1:{port}/api/learning{path}', json=body,
                headers={'Authorization':'Bearer ' + create_access_token(dict(sub='101', user_type='student'))})
        self.http_events.append(dict(method=method, path=path, port=port, status=response.status_code))
        assert response.status_code == 200, (method, path, response.status_code, response.text[:300])
        return response.json()

    async def read(self, port=None):
        return await self.request(port or self.b_port, 'GET', '/runs/' + self.state['run_id'])

    async def decision(self):
        async with self.factory() as db:
            row = await db.get(LearningAgentDecision, self.state['decision_id'])
            return dict(status=row.status, error=row.error_code)

    async def terminal(self, status):
        async def matched():
            state = await self.decision()
            return state if state['status'] == status else False
        return await until(matched)

    async def ledger(self):
        async with self.factory() as db:
            result = {}
            for table in LEDGER_TABLES:
                rows = (await db.execute(text(f'SELECT row_to_json(t) FROM "{table}" t'))).scalars().all()
                values = sorted(json.dumps(row, sort_keys=True, default=str) for row in rows)
                result[table] = dict(count=len(values), sha256=hashlib.sha256('\n'.join(values).encode()).hexdigest())
            result['answered_count'] = await db.scalar(text('SELECT coalesce(sum(answered_count),0) FROM student_knowledge_mastery'))
            return result

    async def refresh_unchanged(self):
        before = dict(self.gate.model_calls)
        first = await self.read()
        assert await self.read(self.a_port if self.a.poll() is None else self.b_port) == first
        assert self.gate.model_calls == before
        return first

    async def automated(self):
        await until(self.gate.entered.is_set)
        if self.scenario != 'competing_workers_and_manual':
            self.b = await self.start('backend', self.b_port)
        baseline = await self.ledger()
        if self.scenario == 'competing_workers_and_manual':
            response = await self.request(self.b_port, 'POST', '/attempts/' + self.state['attempt_id'] + '/diagnose',
                dict(request_id=str(uuid4()), expected_version=self.state['version']))
            assert response['run']['id'] == self.state['run_id']
            assert self.gate.model_calls == {'diagnose':1}
            await self.refresh_unchanged()
            self.gate.release.set()
            await self.terminal('awaiting_confirmation')
            assert self.gate.model_calls == {'diagnose':1, 'replan-local':1}
        elif self.scenario == 'agent_during_model':
            await self.stop(self.agent)
            self.gate.release.set()
            await self.terminal('deferred')
            self.agent = await self.start('agent', self.agent_port)
            assert self.gate.model_calls == {'diagnose':1}
        else:
            await self.stop(self.a)
            self.gate.release.set()
            # 重启同一后端及另一消费者：未过期时保持原状态和调用次数。
            self.a = await self.start('backend', self.a_port)
            before = dict(self.gate.model_calls)
            await self.refresh_unchanged()
            assert (await self.decision())['status'] in ('diagnosing', 'awaiting_patch')
            async with self.factory() as db:
                row = await db.get(LearningAgentDecision, self.state['decision_id'])
                row.started_at = now() - timedelta(seconds=91)
                await db.commit()
            self.report['isolated_started_at_advanced_seconds'] = 91
            assert (await self.terminal('failed'))['error'] == 'DISPATCH_UNKNOWN'
            assert self.gate.model_calls == before
        final = await self.refresh_unchanged()
        before = dict(self.gate.model_calls)
        replay = await self.request(self.b_port, 'POST', '/attempts/' + self.state['attempt_id'] + '/diagnose',
            dict(request_id='auto:' + self.state['decision_id'], expected_version=self.state['version']))
        assert replay['run'] == final and self.gate.model_calls == before
        assert await self.ledger() == baseline
        async with self.factory() as db:
            calls = (await db.execute(text('SELECT role,status,usage FROM learning_agent_calls ORDER BY started_at'))).mappings().all()
        self.report.update(decision=await self.decision(), calls=[dict(c) for c in calls], ledger=baseline,
                           budget=final['agent_budget'])
        if self.scenario not in ('competing_workers_and_manual', 'agent_during_model'):
            unknown = [c for c in calls if c['status'] == 'unknown']
            assert len(unknown) == 1 and unknown[0]['usage'] is None
        assert len(calls) == (3 if self.scenario in ('competing_workers_and_manual', 'local_after_response') else 2)
        assert final['agent_budget']['reserved'] == len(calls)
        expected = {} if self.scenario == 'diagnose_before_forward' else {'diagnose':1}
        if self.scenario in ('competing_workers_and_manual', 'local_after_response'):
            expected['replan-local'] = 1
        assert self.gate.model_calls == expected

    async def practice(self):
        create = dict(request_id=str(uuid4()), course_id=10, goal='独立完成中序遍历', scope='binary_tree.inorder', scope_confirmed=True, minutes=120)
        task = asyncio.create_task(self.request(self.a_port, 'POST', '/runs', create))
        if self.scenario == 'concurrent_create_and_submit':
            await until(self.gate.entered.is_set)
            self.b = await self.start('backend', self.b_port)
            duplicate = await self.request(self.b_port, 'POST', '/runs', create)
            assert duplicate['status'] == 'planning'
            assert self.gate.model_calls == {'v2/plan':1}
            self.gate.release.set()
        else:
            self.b = await self.start('backend', self.b_port)
        run = await task
        self.state['run_id'] = run['id']
        assert run['status'] == 'awaiting_confirmation'
        assert await self.request(self.b_port, 'POST', '/runs', create) == run
        def command(**extra):
            return dict(request_id=str(uuid4()), expected_version=run['version'], **extra)
        run = await self.request(self.a_port, 'POST', '/runs/' + run['id'] + '/commands',
            command(action='confirm', decision_id=run['proposal']['decision_id']))
        run = (await self.request(self.a_port, 'POST', '/activities/' + run['current_activity_id'] + '/enter', command()))['run']
        run = await self.request(self.a_port, 'POST', '/activities/' + run['current_activity_id'] + '/acknowledge', command())
        run = (await self.request(self.a_port, 'POST', '/activities/' + run['current_activity_id'] + '/enter', command()))['run']
        activity = next(a for a in run['activities'] if a['id'] == run['current_activity_id'])
        attempt_id = activity['attempt']['id']
        async with self.factory() as db:
            attempt = await db.get(LearningAttempt, attempt_id)
            resource = await db.get(LearningResource, attempt.resource_id)
            wrong = next(c for c in 'ABCD' if c != resource.content['question_answer'])
        body = command(answer=wrong)
        path = '/attempts/' + attempt_id
        if self.scenario == 'graded_before_effects':
            task = asyncio.create_task(self.request(self.a_port, 'POST', path + '/submit', body))
            await until((self.path / 'graded.marker').exists)
            before = await self.ledger()
            assert before['exercise_records']['count'] == 1 and before['answered_count'] == 0 and before['review_items']['count'] == 0
            await self.stop(self.a)
            await asyncio.gather(task, return_exceptions=True)
            pending = await self.request(self.b_port, 'GET', path + '/result')
            assert pending['receipt']['status'] == 'graded'
            assert await self.ledger() == before  # GET不回补效果。
            results = await asyncio.gather(*(self.request(self.b_port, 'POST', path + '/recover', {}) for _ in range(2)))
            self.a = await self.start('backend', self.a_port)
            self.report['committed_before_crash'] = before
        else:
            results = await asyncio.gather(self.request(self.a_port, 'POST', path + '/submit', body),
                                            self.request(self.b_port, 'POST', path + '/submit', body))
        assert results[0]['receipt'] == results[1]['receipt']
        receipt = results[0]['receipt']
        assert receipt['status'] == 'synced' and all(v == 'success' for v in receipt['effects'].values())
        baseline = await self.ledger()
        assert baseline['exercise_records']['count'] == 1 and baseline['answered_count'] == 1 and baseline['review_items']['count'] == 1
        for port in (self.a_port, self.b_port):
            assert (await self.request(port, 'POST', path + '/submit', body))['receipt'] == receipt
            assert (await self.request(port, 'POST', path + '/recover', {}))['receipt'] == receipt
            assert (await self.request(port, 'GET', path + '/result'))['receipt'] == receipt
        assert await self.ledger() == baseline
        final = await self.refresh_unchanged()
        assert self.gate.model_calls == {'v2/plan':1}
        assert final['planning_requests'] == 1 and final['agent_budget']['reserved'] == 1
        async with self.factory() as db:
            assert await db.scalar(text('SELECT count(*) FROM learning_agent_calls')) == 1
        self.report.update(receipt=receipt, ledger=baseline, budget=final['agent_budget'])

    async def cleanup(self):
        self.gate.release.set()
        for process in self.children:
            await self.stop(process)
        for stream in self.streams:
            stream.close()
        for instance in (self.proxy_server, self.model_server):
            if instance:
                await asyncio.to_thread(instance.shutdown)
                instance.server_close()
        if self.created:
            async with self.engine.begin() as connection:
                assert await connection.scalar(text('SELECT current_schema()')) == self.schema
                await connection.execute(text(f'DROP SCHEMA "{self.schema}" CASCADE'))
        after = await self.public_counts()
        async with self.factory() as db:
            remaining = await db.scalar(text('SELECT count(*) FROM pg_namespace WHERE nspname=:name'), dict(name=self.schema))
        cleanup = dict(schema_remaining=remaining, children_stopped=all(p.poll() is not None for p in self.children),
                       public_unchanged=after == self.before, public_after=after)
        save(self.path / 'cleanup.json', cleanup)
        save(self.path / 'state.json', dict(schema=self.schema, scenario=self.scenario, cleaned=remaining == 0))
        await self.engine.dispose()
        assert remaining == 0 and cleanup['children_stopped'] and cleanup['public_unchanged']


async def main(args):
    if args.evidence.exists():
        raise ValueError('使用新的证据目录，不覆盖或复用旧场景')
    args.evidence.mkdir(parents=True)
    settings.JWT_SECRET_KEY = JWT_SECRET
    reports = []
    for scenario in args.scenario or SCENARIOS:
        lab = Lab(args.evidence, scenario)
        try:
            await lab.setup()
            if scenario in ('concurrent_create_and_submit', 'graded_before_effects'):
                await lab.practice()
            else:
                await lab.automated()
            lab.report['passed'] = True
        except Exception as error:
            lab.report.update(passed=False, error_type=type(error).__name__)
            raise
        finally:
            lab.report.update(model_stub_http_calls=lab.gate.model_calls, backend_agent_http_calls=lab.gate.proxy_calls,
                barriers=lab.gate.events, http=lab.http_events, processes=lab.process_meta)
            save(lab.path / 'report.json', lab.report)
            await lab.cleanup()
        reports.append(lab.report)
        save(args.evidence / 'summary.json', reports)
        print(json.dumps(dict(scenario=scenario, passed=True, model_stub_http_calls=lab.gate.model_calls, real_model_requests=0), ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--scenario', choices=SCENARIOS, action='append')
    asyncio.run(main(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
