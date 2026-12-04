"""旧私人资源显式认领；默认只预检，必须核对账号名和目标数据库才能apply。"""
import argparse
import asyncio
import json
import sys
from pathlib import Path
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


async def run(args):
    from app.core.config import settings
    url = make_url(settings.DATABASE_URL)
    expected = (args.host, args.port, args.database)
    if (url.host, url.port, url.database) != expected:
        raise RuntimeError('实际配置与显式目标数据库不符，停止认领')
    engine = create_async_engine(settings.DATABASE_URL)
    try:
        async with engine.begin() as conn:
            target = (await conn.execute(text('SELECT current_database(),inet_server_port()'))).one()
            if tuple(target) != (args.database, args.port):
                raise RuntimeError('连接的实际数据库身份不符')
            user = (await conn.execute(text('SELECT stu_name FROM students WHERE stu_id=:uid FOR UPDATE'), {'uid': args.owner_id})).scalar_one_or_none()
            if user != args.expected_name:
                raise RuntimeError('账号ID与用户明确指定的名字不符，停止认领')
            if (await conn.execute(text('SELECT count(*) FROM students WHERE stu_name=:name'), {'name': user})).scalar_one() != 1:
                raise RuntimeError('指定名字不唯一，停止认领')
            report = {}
            # 仅填空归属；公共资源及已经属于任一账号的资源原样保留。
            for table in ('kg_graphs', 'exam_papers', 'source_documents', 'questions', 'document_chunks'):
                count = (await conn.execute(text('SELECT count(*) FROM ' + table + ' WHERE owner_id IS NULL AND is_public=false'))).scalar_one()
                report[table] = count
                if args.apply:
                    await conn.execute(text('UPDATE ' + table + ' SET owner_id=:uid WHERE owner_id IS NULL AND is_public=false'), {'uid': args.owner_id})
            print(json.dumps({'applied': args.apply, 'owner_id': args.owner_id, 'resources': report}, ensure_ascii=True))
    finally:
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--database', required=True)
    parser.add_argument('--owner-id', required=True, type=int)
    parser.add_argument('--expected-name', required=True)
    parser.add_argument('--apply', action='store_true')
    asyncio.run(run(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
