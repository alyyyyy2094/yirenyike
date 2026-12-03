"""显式共享仓库教材切片；逐字核对正文后才允许改共享标记，不修改内容。"""
import argparse
import asyncio
import hashlib
from pathlib import Path
import re
import subprocess
import sys
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


async def run(args):
    from app.core.config import settings
    root = Path(__file__).resolve().parents[3]
    corpus = Path(args.corpus).resolve()
    if not corpus.is_relative_to(root / 'corpus') or corpus.suffix != '.md':
        raise RuntimeError('仅允许仓库corpus内明确指定的Markdown教材')
    subprocess.run(['git', 'ls-files', '--error-unmatch', '--', str(corpus)], cwd=root, check=True, capture_output=True)
    subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--', str(corpus)], cwd=root, check=True, capture_output=True)
    raw = corpus.read_bytes()
    normalized = re.sub(r'\s+', '', raw.decode('utf-8'))
    url = make_url(settings.DATABASE_URL)
    if (url.host, url.port, url.database) != (args.host, args.port, args.database):
        raise RuntimeError('数据库配置与显式目标不符')
    engine = create_async_engine(settings.DATABASE_URL)
    try:
        async with engine.begin() as conn:
            if tuple((await conn.execute(text('SELECT current_database(),inet_server_port()'))).one()) != (args.database, args.port):
                raise RuntimeError('实际数据库身份不符')
            if not (await conn.execute(text('SELECT is_public FROM kg_graphs WHERE id=:gid'), {'gid': args.graph_id})).scalar_one_or_none():
                raise RuntimeError('只能为明确共享的基准图核准公共教材')
            rows = (await conn.execute(text("SELECT id,chunk_text FROM document_chunks WHERE kg_graph_id=:gid "
                "AND metadata->>'source'=:source AND COALESCE(metadata->>'source_type','') <> 'exam' FOR UPDATE"),
                {'gid': args.graph_id, 'source': args.source})).all()
            if not rows or any(not re.sub(r'\s+', '', r.chunk_text) or re.sub(r'\s+', '', r.chunk_text) not in normalized for r in rows):
                raise RuntimeError('存在无法逐字锚定教材的片段，停止共享')
            if args.apply:
                await conn.execute(text('UPDATE document_chunks SET owner_id=NULL,is_public=true WHERE id=ANY(:ids)'), {'ids': [r.id for r in rows]})
            import json
            print(json.dumps({'applied': args.apply, 'verified_chunks': len(rows), 'corpus_sha256': hashlib.sha256(raw).hexdigest()}))
    finally:
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('host', 'database', 'corpus', 'source'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--graph-id', required=True, type=int)
    parser.add_argument('--apply', action='store_true')
    asyncio.run(run(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
