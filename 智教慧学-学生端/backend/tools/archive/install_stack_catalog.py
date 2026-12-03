"""显式审核并安装栈专题，不读取私人资料或更改原题。"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys

os.environ["DEBUG"] = "false"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.core.database import async_session, engine
from app.services.stack_resources import install_stack


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--course-id", type=int, required=True)
    parser.add_argument("--node-uid", required=True)
    parser.add_argument("--practice-question-id", type=int, required=True)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[3] / "corpus/数据结构教材.md"
    text = source.read_text(encoding="utf-8")
    lesson = text.split("### 3.1 栈的定义与实现", 1)[1].split("### 3.2", 1)[0].strip()
    async with async_session() as db:
        print(json.dumps(await install_stack(db, args.course_id, args.node_uid, lesson, args.practice_question_id), ensure_ascii=False))
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
