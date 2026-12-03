"""技能树来源完整HTTP：真实AI图路由/AGE、完整后端/真实Agent、回环规划替身。"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4
# 在旧单元夹具导入前保留真实进程环境，避免其AGE占位值传入AI子进程。
AI_ENV = dict(os.environ)
from check_learning_stuck_source import SourceLab, JWT_SECRET, save
from check_learning_http_recovery import free_port, until
from _learning_http_fixture import TOKEN
from serve_stuck_source_ui import business_digest
from app.core.config import settings
from app.models import Student, KgGraph, Question
from sqlalchemy import text
import httpx

ROOT = Path(__file__).resolve().parents[3]


class SkillLab(SourceLab):
    def __init__(self, evidence):
        super().__init__(evidence, 'skill', fresh_catalog=True)
        self.age_graph = 'verify_skill_' + uuid4().hex
        self.age_state = self.path / 'age-state.json'
        self.ai_port = free_port()
        self.ai_python = ROOT / 'ai/.venv/Scripts/python.exe'
        self.fixture = Path(__file__).with_name('_learning_skill_fixture.py')

    async def age(self, action):
        result = await asyncio.to_thread(subprocess.run, [str(self.ai_python), '-B', str(self.fixture), action,
            '--graph', self.age_graph, '--state', str(self.age_state)], cwd=ROOT / 'ai', capture_output=True, text=True,
            env=AI_ENV,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        save(self.path / f'age-{action}.json', dict(returncode=result.returncode, stdout=result.stdout, stderr=result.stderr))
        assert result.returncode == 0, f'隔离AGE {action}失败，见对应本机日志'

    async def start(self, role, port, marker=None):
        if role == 'backend':
            config = json.loads(self.config.read_text(encoding='utf-8'))
            config['skill_ai_url'] = f'http://127.0.0.1:{self.ai_port}'
            save(self.config, config)
            async with self.factory() as db:
                graph = await db.get(KgGraph, 20)
                graph.graph_name = self.age_graph
                await db.commit()
        return await super().start(role, port, marker)

    async def setup(self):
        self.before = await self.public_counts()
        self.business_before = await business_digest(self)
        save(self.path / 'business-before.json', self.business_before)
        await self.age('seed')
        out, err = (self.path / 'ai.out.log').open('wb'), (self.path / 'ai.err.log').open('wb')
        self.streams.extend([out, err])
        process = subprocess.Popen([str(self.ai_python), '-B', str(self.fixture), 'ai', '--port', str(self.ai_port)],
            cwd=ROOT / 'ai', env=AI_ENV, stdout=out, stderr=err, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.children.append(process)
        self.process_meta.append(dict(pid=process.pid, role='ai-lifespan-off', port=self.ai_port, executable=str(self.ai_python), entry=str(self.fixture)))
        async def healthy():
            assert process.poll() is None, '自有AI进程启动失败，见ai.err.log'
            try:
                async with httpx.AsyncClient(trust_env=False, timeout=.5) as client:
                    return (await client.get(f'http://127.0.0.1:{self.ai_port}/health')).status_code == 200
            except httpx.HTTPError:
                return False
        await until(healthy, seconds=60)
        await super().setup()
        from app.services.stack_resources import install_stack
        async with self.factory() as db:
            db.add(Student(stu_id=102, stu_name='隔离另一学生'))
            db.add(Question(question_id=500, course_id=10, kg_id=20, kg_node_name='栈', kg_node_uid='fixture:stack', is_public=True,
                question_type='single_choice', question_description='设元素1、2、3、4、5依次进栈，下列不可能的出栈序列？',
                question_options={'A':'4，3，5，2，1', 'B':'3，1，4，2，5', 'C':'2，3，4，5，1', 'D':'1，2，3，4，5'},
                question_answer='B', question_explanation='隔离题源，按栈顶复算', question_difficulty=4))
            await db.commit()
            settings.AI_SERVICE_URL = f'http://127.0.0.1:{self.ai_port}'
            lesson = (ROOT / 'corpus/数据结构教材.md').read_text(encoding='utf-8').split('### 3.1 栈的定义与实现', 1)[1].split('### 3.2', 1)[0]
            await install_stack(db, 10, 'fixture:stack', lesson, 500)

    async def preview_skill(self, target='fixture:goal', node='fixture:node', **extra):
        from urllib.parse import urlencode
        params = dict(course_id=10, graph_id=20, target_uid=target, node_uid=node)
        params.update(extra)
        return await self.call('GET', '/learning/sources/skill-tree?' + urlencode(params))

    async def create_skill(self, draft=None):
        draft = draft or await self.preview_skill()
        body = dict(request_id=str(uuid4()), course_id=draft['course_id'], goal=draft['goal'], scope=draft['scope'],
                    scope_confirmed=True, minutes=120, source=draft['source'])
        run = await self.call('POST', '/learning/runs', body)
        assert run['status'] == 'awaiting_confirmation' and run['source']['kind'] == 'skill_tree'
        assert await self.call('POST', '/learning/runs', body) == run
        return run, body

    async def checks(self):
        ledger = await self.ledger()
        draft = await self.preview_skill()
        assert (await self.preview_skill('fixture:node'))['target_name'] == '中序遍历'
        await self.call('GET', '/learning/sources/skill-tree?course_id=10&graph_id=99&target_uid=x&node_uid=x', status=409)
        await self.call('GET', '/learning/sources/skill-tree?course_id=10&graph_id=20&target_uid=fixture:goal&node_uid=fixture:base', status=409)
        await self.call('GET', '/learning/sources/skill-tree?course_id=10&graph_id=20&target_uid=fixture:stackgoal&node_uid=fixture:node', status=409)
        assert self.gate.model_calls == {} and ledger == await self.ledger()
        run, body = await self.create_skill(draft)
        await self.call('GET', f'/learning/runs/{run["id"]}', status=404, student=102)
        run = await self.control(run, 'confirm')
        run = await self.finish(run)
        assert run['status'] == 'completed' and not run['source']['can_resolve'] and run['source']['target_uid'] == 'fixture:goal'
        ledger = await self.ledger()
        await self.call('POST', f'/learning/runs/{run["id"]}/source/resolve', self.command(run, confirmed=True), status=409)
        assert await self.call('GET', f'/learning/runs/{run["id"]}') == run
        assert await self.ledger() == ledger
        self.report['inorder_completed'] = run
        stack, _ = await self.create_skill(await self.preview_skill('fixture:stackgoal', 'fixture:stack'))
        stack = await self.control(stack, 'confirm')
        stack = await self.finish(stack)
        assert stack['status'] == 'completed' and stack['scope'] == 'stack.lifo' and stack['source']['target_name'] == '原栈目标'
        self.report['stack_completed'] = stack
        pending, _ = await self.create_skill()
        await self.age('extend')
        changed = await self.call('GET', f'/learning/runs/{pending["id"]}')
        assert changed['source']['state'] == 'changed'
        calls = dict(self.gate.model_calls)
        for action in ('confirm', 'replan'):
            await self.call('POST', f'/learning/runs/{pending["id"]}/commands', self.command(changed, action=action, decision_id=changed['proposal']['decision_id']), status=409)
        assert self.gate.model_calls == calls
        self.report.update(changed_source=changed['source'], ledger=await self.ledger(), passed=True)

    async def cleanup(self):
        try:
            for process in self.children:
                await self.stop(process)
            if self.age_state.exists() and not json.loads(self.age_state.read_text())['dropped']:
                await self.age('drop')
        finally:
            await super().cleanup()
            if hasattr(self, 'business_before'):
                # 原factory的engine已释放，可为只读对账重新连接；无schema写入。
                after = await business_digest(self)
                save(self.path / 'business-after.json', after)
                await self.engine.dispose()
                assert after == self.business_before, '业务public摘要变化，请核对而非覆盖'


async def main(args):
    if args.evidence.exists():
        raise ValueError('使用新的证据目录，不覆盖旧场景')
    args.evidence.mkdir(parents=True)
    settings.JWT_SECRET_KEY, settings.AI_SERVICE_TOKEN = JWT_SECRET, TOKEN
    lab = SkillLab(args.evidence)
    try:
        await lab.setup()
        await lab.checks()
    finally:
        lab.report.update(model_stub_http_calls=lab.gate.model_calls, backend_agent_http_calls=lab.gate.proxy_calls, http=lab.http_events, processes=lab.process_meta)
        save(lab.path / 'report.json', lab.report)
        await lab.cleanup()
    print('技能树双专题完整HTTP及来源变化拒绝通过；随机AGE/schema和自有进程清理，业务摘要不变，真实模型0次。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', required=True, type=Path)
    asyncio.run(main(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
