"""按明确课程与已核验 UID 安装首链资源；不自动选择课程或改写旧题库。"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.core.database import async_session
from app.services.learning_catalog import install_catalog


async def main():
    parser = argparse.ArgumentParser(description="安装已审核中序遍历资源")
    parser.add_argument("--course-id", type=int, required=True)
    parser.add_argument("--node-uid", required=True)
    args = parser.parse_args()
    async with async_session() as db:
        result = await install_catalog(db, args.course_id, args.node_uid)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
