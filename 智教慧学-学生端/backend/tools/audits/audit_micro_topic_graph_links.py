"""只读核对微知识点与图谱节点的关联，检测 UID/名字/小节漂移。

用法（backend/）：
    .venv/Scripts/python.exe -B -m tools.audits.audit_micro_topic_graph_links

只连接数据库读取 base 图，不新增/修改节点、边、掌握度或路线。退出码：
0=全部 ok，1=存在 stale/missing/unavailable。
"""
from __future__ import annotations

import argparse
import asyncio
import json

from app.core.database import async_session
from app.services.learning_micro_topic_graph_links import public_graph_links


async def audit(course_id: int | None) -> tuple[dict[str, list[dict]], str]:
    async with async_session() as db:
        return await public_graph_links(db, course_id)


def main() -> int:
    parser = argparse.ArgumentParser(description="只读审计微知识点图谱关联")
    parser.add_argument("--course-id", type=int, default=None)
    args = parser.parse_args()
    links, status = asyncio.run(audit(args.course_id))
    print(json.dumps({"status": status, "links": links}, ensure_ascii=False, indent=2))
    return 0 if status == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
