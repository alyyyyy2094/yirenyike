"""复习/计划来源隔离浏览器：随机AGE/PG、完整后端/真实Agent、回环模型替身，零真实模型。"""
import argparse
import asyncio
import json
from pathlib import Path
import shutil
import subprocess

from check_learning_personal_source import PersonalLab
from check_learning_stuck_source import JWT_SECRET, save
from _learning_http_fixture import TOKEN
from app.core.config import settings
from app.core.security import hash_password
from app.models import Student
from sqlalchemy import text


class PersonalUiLab(PersonalLab):
    async def start(self, role, port, marker=None):
        if role == 'backend':
            config = json.loads(self.config.read_text(encoding='utf-8'))
            config['skill_ui'] = True
            save(self.config, config)
        return await super().start(role, port, marker)


async def snapshot(lab):
    async with lab.factory() as db:
        tasks = [dict(r) for r in (await db.execute(text(
            'SELECT id,stu_id,status,version FROM learning_runs ORDER BY created_at'))).mappings()]
        reviews = [dict(r) for r in (await db.execute(text(
            'SELECT id,stu_id,target_type,kg_node_name,due_date FROM review_items ORDER BY id'))).mappings()]
        plans = [dict(r) for r in (await db.execute(text(
            'SELECT i.id,i.plan_id,i.kg_node_name,i.status,p.status AS plan_status FROM plan_items i '
            'JOIN learning_plans p ON p.id=i.plan_id ORDER BY i.id'))).mappings()]
        commands = [dict(r) for r in (await db.execute(text(
            "SELECT kind,count(*) AS count FROM learning_commands GROUP BY kind"))).mappings()]
    return dict(tasks=tasks, reviews=reviews, plans=plans, commands=commands, ledger=await lab.ledger(),
                model_stub_http_calls=dict(lab.gate.model_calls),
                backend_agent_http_calls=dict(lab.gate.proxy_calls), real_model_requests=0)


async def main(args):
    if args.evidence.exists():
        raise ValueError('使用新的证据目录，不覆盖或复用旧场景')
    args.evidence.mkdir(parents=True)
    settings.JWT_SECRET_KEY, settings.AI_SERVICE_TOKEN = JWT_SECRET, TOKEN
    lab = PersonalUiLab(args.evidence)
    try:
        await lab.setup()
        password = 'Fixture-Only-20261107!'
        async with lab.factory() as db:
            for student_id, email, label in [(101, 'personal-a@example.invalid', '甲'), (102, 'personal-b@example.invalid', '乙')]:
                student = await db.get(Student, student_id)
                student.stu_name, student.stu_email, student.stu_pwd = f'隔离来源{label}（模型替身）', email, hash_password(password)
            await db.commit()
        frontend = Path(__file__).resolve().parents[2] / 'frontend'
        entry = lab.path / 'frontend.mjs'
        vite = (frontend / 'node_modules/vite/dist/node/index.js').as_uri()
        config = dict(configFile=str(frontend / 'vite.config.ts'), root=str(frontend),
            server=dict(host='127.0.0.1', port=args.frontend_port, strictPort=True,
                        proxy={'/api': dict(target=f'http://127.0.0.1:{lab.a_port}', changeOrigin=True)}))
        entry.write_text(f'import {{createServer}} from {json.dumps(vite)};\n'
                         f'const server = await createServer({json.dumps(config)});\nawait server.listen();\n', encoding='utf-8')
        out, err = (lab.path / 'frontend.out.log').open('wb'), (lab.path / 'frontend.err.log').open('wb')
        lab.streams.extend([out, err])
        node = shutil.which('node')
        if not node:
            raise RuntimeError('缺少已有Node运行时')
        process = subprocess.Popen([node, str(entry)], cwd=frontend, stdout=out, stderr=err,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        lab.children.append(process)
        lab.process_meta.append(dict(pid=process.pid, role='frontend', port=args.frontend_port,
            executable=node, entry=str(entry)))
        base = f'http://127.0.0.1:{args.frontend_port}'
        # 快照查询也通过后才发布ready，避免端口就绪但证据循环已失败。
        save(args.evidence / 'snapshot.json', await snapshot(lab))
        save(args.evidence / 'ready.json', dict(frontend_url=base,
            review_url=base + '/student/review', plan_url=base + '/student/plan?view=plans',
            accounts=['personal-a@example.invalid', 'personal-b@example.invalid'], password=password,
            review_ids=dict(node=lab.ids['review_node'], question=lab.ids['review_question']),
            plan_item_id=lab.ids['plan_item'], plan_done_id=lab.ids['plan_done'], real_model_requests=0))
        print(f'复习/计划隔离页面就绪：{base}；真实模型0次。结束创建证据目录stop文件。', flush=True)
        while not (args.evidence / 'stop').exists():
            if any(child.poll() is not None for child in lab.children):
                raise RuntimeError('自有验收服务已停止，请核对日志')
            save(args.evidence / 'snapshot.json', await snapshot(lab))
            checkpoint = args.evidence / 'checkpoint'
            if checkpoint.exists():
                label = checkpoint.read_text(encoding='utf-8').strip()
                if not label.replace('-', '').isalnum():
                    raise ValueError('快照名称仅允许字母数字与连字符')
                path = args.evidence / f'{label}.json'
                if not path.exists():
                    save(path, await snapshot(lab))
            await asyncio.sleep(2)
        lab.report['final'] = await snapshot(lab)
    finally:
        lab.report.update(model_stub_http_calls=dict(lab.gate.model_calls),
            backend_agent_http_calls=dict(lab.gate.proxy_calls), processes=lab.process_meta)
        save(lab.path / 'report.json', lab.report)
        await lab.cleanup()
        print('自有进程、随机AGE图/schema已清理，业务public摘要不变。', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--frontend-port', type=int, default=8010)
    asyncio.run(main(parser.parse_args()))
