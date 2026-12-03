"""公开 3.1 两个已人工复核的未锚定教材片段。

默认 dry-run；`--apply` 才写库。写前备份当前可见性；正文哈希漂移、
不属于 3.1 或非共享所有者时拒绝。只改 `is_public`，不改正文/向量。

用法（backend 目录）：
  .venv/Scripts/python.exe tools/archive/share_reviewed_chunks.py
  .venv/Scripts/python.exe tools/archive/share_reviewed_chunks.py --apply
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import select  # noqa: E402

from app.core.database import async_session  # noqa: E402
from app.models.document_chunk import DocumentChunkRow  # noqa: E402
from app.services.chunk_sharing import (  # noqa: E402
    REVIEWED_SHARED_CHUNK_IDS,
    chunk_content_hash,
    chunk_share_decision,
)


def _default_backup_path() -> Path:
    return Path(__file__).resolve().parents[4] / "_dbbackup" / "chunk-visibility-before-20261108.json"


async def main() -> int:
    parser = argparse.ArgumentParser(description="公开已复核的 3.1 教材片段（默认 dry-run）")
    parser.add_argument("--apply", action="store_true", help="实际写库；缺省只报告")
    parser.add_argument("--out", type=Path, default=None, help="写前备份路径")
    args = parser.parse_args()

    async with async_session() as db:
        rows = (await db.execute(
            select(DocumentChunkRow).where(DocumentChunkRow.id.in_(sorted(REVIEWED_SHARED_CHUNK_IDS)))
            .order_by(DocumentChunkRow.id)
        )).scalars().all()
        found = {row.id for row in rows}
        missing = sorted(REVIEWED_SHARED_CHUNK_IDS - found)
        report = []
        for row in rows:
            eligible, reason = chunk_share_decision(row)
            report.append({
                "id": row.id,
                "owner_id": row.owner_id,
                "is_public": row.is_public,
                "chapter_path": (row.chunk_metadata or {}).get("chapter_path"),
                "content_hash": chunk_content_hash(row.chunk_text),
                "eligible": eligible,
                "reason": reason,
            })
        print(json.dumps({"ids": sorted(REVIEWED_SHARED_CHUNK_IDS), "missing": missing, "report": report},
                         ensure_ascii=False, indent=2))
        if missing:
            print(f"[error] 缺少片段：{missing}", file=sys.stderr)
            return 1
        blocked = [item for item in report if item["reason"] not in {"eligible", "already_public"}]
        if blocked:
            print(f"[error] 存在不可共享项，拒绝写库：{blocked}", file=sys.stderr)
            return 2
        if not args.apply:
            print("[dry-run] 未写库；加 --apply 执行。")
            return 0

        out = args.out or _default_backup_path()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({
            "created_at": "2026-11-08",
            "note": "document_chunks.is_public 写前备份；仅用于本机回滚，不入库",
            "rows": [{"id": row.id, "owner_id": row.owner_id, "is_public": row.is_public,
                      "content_hash": chunk_content_hash(row.chunk_text)} for row in rows],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[backup] {out}")

        changed = 0
        for row in rows:
            if not row.is_public:
                row.is_public = True
                changed += 1
        await db.commit()
        print(f"[apply] 公开 {changed} 个片段。")
        return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
