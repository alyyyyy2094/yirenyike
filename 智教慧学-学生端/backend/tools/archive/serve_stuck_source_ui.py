"""卡点来源隔离浏览器验收：完整后端/真实Agent/回环模型替身，自有进程与随机库准确清理。"""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from check_learning_stuck_source import SourceLab, JWT_SECRET, save
from app.core.config import settings
from app.core.security import hash_password
from app.models import Student
from app.models.stuck_point import StuckPoint
from sqlalchemy import text

PUBLIC_DIGEST_TABLES = ('learning_runs', 'learning_commands', 'learning_activities', 'learning_attempts',
    'learning_agent_calls', 'learning_agent_decisions', 'learning_resources', 'learning_topics', 'stuck_points',
    'exercise_records', 'student_knowledge_mastery', 'student_course_mastery', 'review_items',
    'review_grade_log', 'daily_profiles')


async def business_digest(lab):
    async with lab.factory() as db:
        result = {}
        for table in PUBLIC_DIGEST_TABLES:
            rows = (await db.execute(text(f'SELECT row_to_json(t) FROM public.{table} t'))).scalars().all()
            raw = '\n'.join(sorted(json.dumps(row, sort_keys=True, default=str) for row in rows))
            result[table] = dict(count=len(rows), sha256=hashlib.sha256(raw.encode()).hexdigest())
        return result


async def snapshot(lab, point):
    async with lab.factory() as db:
        tasks = (await db.execute(text('SELECT id,stu_id,status,version FROM learning_runs ORDER BY created_at'))).mappings().all()
        cards = (await db.execute(text('SELECT id,stu_id,status,resolved_at FROM stuck_points WHERE id=:id'), dict(id=point))).mappings().all()
        commands = (await db.execute(text("SELECT kind,count(*) AS count FROM learning_commands GROUP BY kind"))).mappings().all()
    return dict(tasks=[dict(row) for row in tasks], source=[dict(row) for row in cards], commands=[dict(row) for row in commands],
                ledger=await lab.ledger(), model_stub_http_calls=dict(lab.gate.model_calls),
                backend_agent_http_calls=dict(lab.gate.proxy_calls), real_model_requests=0)


async def main(args):
    if args.evidence.exists():
        raise ValueError('使用新的证据目录，不复用已清理场景')
    args.evidence.mkdir(parents=True)
    settings.JWT_SECRET_KEY = JWT_SECRET
    lab = SourceLab(args.evidence, 'browser', fresh_catalog=True)
    ready = False
    try:
        await lab.setup()
        before = await business_digest(lab)
        save(lab.path / 'business-before.json', before)
        password = 'Fixture-Only-20261106!'
        async with lab.factory() as db:
            student = await db.get(Student, 101)
            student.stu_name, student.stu_email, student.stu_pwd = '隔离卡点甲（模型替身）', 'source-a@example.invalid', hash_password(password)
            db.add(Student(stu_id=102, stu_name='隔离卡点乙（模型替身）', stu_email='source-b@example.invalid', stu_pwd=hash_password(password)))
            await db.commit()
        point = await lab.add_point()
        async with lab.factory() as db:
            db.add_all([StuckPoint(stu_id=101, description=f'隔离分页卡点{i}（未挂知识点）', source='manual', status='open') for i in range(101)])
            db.add(StuckPoint(stu_id=102, description='乙账号独有卡点，不应出现在甲页面', source='manual', status='open'))
            await db.commit()
        frontend = Path(__file__).resolve().parents[3] / 'frontend'
        entry = lab.path / 'frontend.mjs'
        vite = (frontend / 'node_modules/vite/dist/node/index.js').as_uri()
        config = dict(configFile=str(frontend / 'vite.config.ts'), root=str(frontend),
                      server=dict(host='127.0.0.1', port=args.frontend_port, strictPort=True,
                                  proxy={'/api':dict(target=f'http://127.0.0.1:{lab.a_port}', changeOrigin=True)}))
        entry.write_text(f'import {{createServer}} from {json.dumps(vite)};\n'
                         f'const server = await createServer({json.dumps(config)});\nawait server.listen();\n', encoding='utf-8')
        output, error = (lab.path / 'frontend.out.log').open('wb'), (lab.path / 'frontend.err.log').open('wb')
        lab.streams.extend([output, error])
        node = shutil.which('node')
        if not node:
            raise RuntimeError('缺少已有Node运行时')
        process = subprocess.Popen([node, str(entry)], cwd=frontend, stdout=output, stderr=error,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        lab.children.append(process)
        lab.process_meta.append(dict(pid=process.pid, role='frontend', port=args.frontend_port, executable=node, entry=str(entry)))
        save(args.evidence / 'ready.json', dict(schema=lab.schema, source_id=point, backend_port=lab.a_port,
            frontend_url=f'http://127.0.0.1:{args.frontend_port}',
            source_url=f'http://127.0.0.1:{args.frontend_port}/student/stuck?focus_stuck={point}',
            accounts=['source-a@example.invalid','source-b@example.invalid'], password=password, real_model_requests=0))
        ready = True
        print(f'隔离页面就绪：http://127.0.0.1:{args.frontend_port}；真实模型0次。结束时创建证据目录stop文件。', flush=True)
        while not (args.evidence / 'stop').exists():
            if any(child.poll() is not None for child in lab.children):
                raise RuntimeError('自有验收服务意外停止，请核对日志')
            save(args.evidence / 'snapshot.json', await snapshot(lab, point))
            await asyncio.sleep(2)
        lab.report.update(final=await snapshot(lab, point))
    finally:
        if ready:
            after = await business_digest(lab)
            save(lab.path / 'business-after.json', after)
            lab.report['business_digest_unchanged'] = after == before
        lab.report.update(model_stub_http_calls=dict(lab.gate.model_calls), backend_agent_http_calls=dict(lab.gate.proxy_calls), processes=lab.process_meta)
        save(lab.path / 'report.json', lab.report)
        await lab.cleanup()
        if ready:
            assert after == before, '业务public摘要变化，请核对而非覆盖数据'
        print('隔离页面自有进程及随机schema已清理，业务public计数/摘要不变。', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--frontend-port', type=int, default=8010)
    asyncio.run(main(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
