"""隔离HTTP验收的进程入口与回环替身；不引入正式故障配置。"""
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
from uuid import uuid4

os.environ['DEBUG'] = 'false'
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests'), str(ROOT.parent / 'agents/learning_agent')]
TOKEN = 'fixture:http-recovery-service'
JWT_SECRET = 'fixture:http-recovery-jwt-secret-only-local'


def model_draft(payload):
    """仅生成受控输入的确定性JSON；仍经真实Agent的所有契约校验。"""
    if 'diagnosis_choices' in payload:
        choice = next(c for c in payload['diagnosis_choices'] if c['next_action'] == 'review_rule')
        return 'diagnose', dict(choice_id=choice['choice_id'])
    if 'input' in payload:
        source = payload['input']
        selected, used = [], set()
        for mode in ('learn', 'practice'):
            candidate = next(c for c in source['candidates'] if mode in c['modes'] and c['candidate_id'] not in used)
            used.add(candidate['candidate_id'])
            selected.append({**{k:candidate[k] for k in ('candidate_id', 'resource_version')}, 'mode':mode})
        return 'replan-local', dict(status='proposed', reason='隔离替身：先回顾并练习，再返回原活动；错答原因仍待核验。', activities=selected)
    used, selected = set(), []
    for mode in payload['required_activity_modes']:
        candidate = next(c for c in payload['candidates'] if mode in c['allowed_modes'] and c['candidate_id'] not in used
                         and (mode != 'independent_check' or c['novelty'] == 'unseen'))
        used.add(candidate['candidate_id'])
        selected.append(dict(suggestion_id=str(uuid4()), mode=mode,
                             **{k:candidate[k] for k in ('candidate_id', 'resource_version')}))
    return 'v2/plan', dict(status='proposed', goal_summary='隔离HTTP替身规划', scope=payload['goal']['scope'],
        activities=selected, reasons=[], evidence_ids=[f['id'] for f in payload['facts']], strategy='follow_topic_policy')


class Gate:
    def __init__(self, role=None, phase=None):
        self.role, self.phase = role, phase
        self.entered, self.release = threading.Event(), threading.Event()
        self.guard = threading.Lock()
        self.proxy_calls, self.model_calls, self.events = {}, {}, []
        self.draft = model_draft

    def count(self, target, role):
        with self.guard:
            target[role] = target.get(role, 0) + 1

    def wait(self, role, phase):
        if role == self.role and phase == self.phase:
            with self.guard:
                self.events.append(dict(role=role, phase=phase))
            self.entered.set()
            if not self.release.wait(25):
                raise TimeoutError('隔离屏障等待超时')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data):
        raw = json.dumps(data, ensure_ascii=False).encode()
        try:
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # 被终止的本工具子进程可以已关闭响应连接。

    def do_POST(self):
        gate = self.server.gate
        try:
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if self.server.kind == 'model':
                assert self.path == '/chat/completions' and self.headers.get('Authorization') == 'Bearer fixture-local-key'
                role, draft = gate.draft(json.loads(payload['messages'][-1]['content']))
                gate.count(gate.model_calls, role)
                gate.wait(role, 'model_received')
                self.reply(200, dict(choices=[dict(finish_reason='stop', message=dict(content=json.dumps(draft, ensure_ascii=False)))],
                                     usage=dict(prompt_tokens=1, completion_tokens=1)))
            else:
                role = self.path.removeprefix('/')
                assert role in ('v2/plan', 'diagnose', 'replan-local')
                assert self.headers.get('X-Service-Token') == TOKEN and self.headers.get('X-Student-ID') == '101'
                gate.count(gate.proxy_calls, role)
                gate.wait(role, 'before_forward')
                if gate.role == role and gate.phase == 'before_forward':
                    self.reply(503, dict(detail='隔离屏障：本请求未转发Agent'))
                    return
                import httpx
                with httpx.Client(trust_env=False, timeout=20) as client:
                    response = client.post(f'http://127.0.0.1:{self.server.agent_port}/{role}', json=payload,
                        headers={'X-Service-Token':TOKEN, 'X-Student-ID':'101'})
                gate.wait(role, 'after_response')
                self.reply(response.status_code, response.json())
        except Exception as error:
            with gate.guard:
                gate.events.append(dict(error_type=type(error).__name__))
            self.reply(503, dict(detail='隔离替身请求中止'))


def server(kind, gate, agent_port=None):
    result = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    result.daemon_threads = True
    result.kind, result.gate, result.agent_port = kind, gate, agent_port
    threading.Thread(target=result.serve_forever, daemon=True).start()
    return result


def child(role, config_path, port, graded_marker=None):
    import uvicorn
    config = json.loads(Path(config_path).read_text(encoding='utf-8'))
    if role == 'agent':
        from pydantic import SecretStr
        from learning_agent.service import create_app
        from learning_agent.settings import ModelSettings
        app = create_app(ModelSettings(base_url=f'http://127.0.0.1:{config["model_port"]}', model='explicit-http-fixture',
            api_key=SecretStr('fixture-local-key'), timeout_seconds=15), SecretStr(TOKEN))
    else:
        from unittest.mock import AsyncMock, patch
        from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
        from check_learning_concurrency import database, GRAPH
        from app.core.config import settings
        from app.core import database as core_db
        settings.JWT_SECRET_KEY, settings.AI_SERVICE_TOKEN = JWT_SECRET, TOKEN
        settings.PLANNING_AGENT_URL = f'http://127.0.0.1:{config["proxy_port"]}'
        if config.get('skill_ai_url'):
            settings.AI_SERVICE_URL = config['skill_ai_url']
        engine, _ = database(config['schema'])

        class BarrierSession(AsyncSession):
            async def commit(self):
                from app.models.learning_run import LearningAttempt
                graded = any(isinstance(row, LearningAttempt) and row.status == 'graded' for row in self.identity_map.values())
                await super().commit()
                if graded_marker and graded:
                    Path(graded_marker).write_text('答案及判分已提交，效果事务尚未开始', encoding='utf-8')
                    await asyncio.Event().wait()

        core_db.engine = engine
        core_db.async_session = async_sessionmaker(engine, class_=BarrierSession, expire_on_commit=False)
        if config.get('worker_release'):
            from app.services import learning_agent_worker
            consume = learning_agent_worker.consume_forever
            async def gated_consumer():
                Path(config['worker_release'] + f'.{port}.ready').write_text('原消费者已就绪', encoding='utf-8')
                while not Path(config['worker_release']).exists():
                    await asyncio.sleep(.05)
                await consume()
            learning_agent_worker.consume_forever = gated_consumer
        # 完整main应用、原JWT/账号依赖、路由与消费者；只替换隔离图来源。
        from app.main import app
        if config.get('skill_ai_url'):
            if config.get('skill_ui'):
                # 旧测试导入过main，图谱路由的模块级会话也必须显式指向随机隔离库。
                from app.api import knowledge, kg_gateway
                knowledge.async_session = kg_gateway.async_session = core_db.async_session
            uvicorn.run(app, host='127.0.0.1', port=port, access_log=False, log_level='warning')
            return
        with patch('app.services.mastery_service.MasteryService._fetch_graph_data', new=AsyncMock(return_value=GRAPH)):
            uvicorn.run(app, host='127.0.0.1', port=port, access_log=False, log_level='warning')
        return
    uvicorn.run(app, host='127.0.0.1', port=port, access_log=False, log_level='warning')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('role', choices=['backend', 'agent'])
    parser.add_argument('--config', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--graded-marker')
    args = parser.parse_args()
    child(args.role, args.config, args.port, args.graded_marker)

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
