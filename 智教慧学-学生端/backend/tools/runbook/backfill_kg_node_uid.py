"""知识点 UID 只读盘点与可回滚回填。

默认只读：按当前课程图盘点掌握度、题库、做题记录、卡点、错题共性、试卷题目
的 UID 状态；`--apply` 只给 UID 为空且名字唯一命中的记录补 UID，不改名字、
不改图身份、不覆盖已有 UID。`--rollback-report` 按上次报告把本轮补上的 UID
恢复为空，必须同时加 `--apply`。

示例（backend 目录）：
  .venv/Scripts/python.exe tools/runbook/backfill_kg_node_uid.py
  .venv/Scripts/python.exe tools/runbook/backfill_kg_node_uid.py --apply \
      --report ../_dbbackup/kg-uid-backfill/report.json
  .venv/Scripts/python.exe tools/runbook/backfill_kg_node_uid.py --apply \
      --rollback-report ../_dbbackup/kg-uid-backfill/report.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from sqlalchemy import and_, select, update

from app.core.account_scope import actor_id, service_headers
from app.core.config import settings
from app.core.database import async_session, engine
from app.models.consolidation import StuckPoint
from app.models.course import Course
from app.models.exam import ExamPaper, ExamQuestion
from app.models.exercise_record import ExerciseRecord
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.models.mistake_pattern import MistakePattern
from app.models.question import Question
from app.services.kg_identity import GraphIdentityIndex, plan_identity

engine.echo = False


@dataclass(frozen=True)
class TableSpec:
    name: str
    model: type
    key_fields: tuple[str, ...]
    graph_field: str | None = "kg_id"


TABLES = (
    TableSpec("student_knowledge_mastery", StudentKnowledgeMastery,
              ("stu_id", "course_id", "kg_node_name")),
    TableSpec("questions", Question, ("question_id",)),
    TableSpec("exercise_records", ExerciseRecord, ("do_id",)),
    TableSpec("stuck_points", StuckPoint, ("id",)),
    TableSpec("mistake_patterns", MistakePattern, ("id",)),
    TableSpec("exam_questions", ExamQuestion, ("id",), graph_field=None),
)


def _key(row, spec: TableSpec) -> dict[str, Any]:
    return {field: getattr(row, field) for field in spec.key_fields}


def _where_key(model, key: dict[str, Any]):
    return and_(*(getattr(model, field) == value for field, value in key.items()))


async def _graph_rows(db, spec: TableSpec, paper_graphs: dict[int, int]):
    rows = (await db.execute(select(spec.model))).scalars().all()
    result = []
    for row in rows:
        graph_id = getattr(row, spec.graph_field) if spec.graph_field else paper_graphs.get(
            getattr(row, "paper_id", None)
        )
        result.append((graph_id, row))
    return result


async def _fetch_graph(client: httpx.AsyncClient, graph: KgGraph) -> dict:
    token = actor_id.set(graph.owner_id) if graph.owner_id is not None else None
    try:
        response = await client.get(
            f"{settings.AI_SERVICE_URL}/kg/graph/data",
            params={"graph_name": graph.graph_name},
            headers=service_headers(),
        )
        response.raise_for_status()
        return response.json()
    finally:
        if token is not None:
            actor_id.reset(token)


def _item(spec: TableSpec, graph_id: int | None, row, decision) -> dict[str, Any]:
    return {
        "table": spec.name,
        "key": _key(row, spec),
        "graph_id": graph_id,
        "name": getattr(row, "kg_node_name", None),
        "uid": getattr(row, "kg_node_uid", None),
        "status": decision.status,
        "current_name": decision.node_name,
        "current_uid": decision.node_uid,
        "proposed_uid": decision.proposed_uid,
    }


async def _scan(db, graph_ids: list[int] | None) -> tuple[list[dict], Counter, dict[str, Counter]]:
    graphs = (await db.execute(
        select(KgGraph).where(KgGraph.id.in_(graph_ids)) if graph_ids else select(KgGraph)
    )).scalars().all()
    graph_by_id = {graph.id: graph for graph in graphs}
    paper_graphs = {
        paper_id: graph_id
        for paper_id, graph_id in (await db.execute(
            select(ExamPaper.id, ExamPaper.kg_graph_id)
        )).all()
    }
    rows_by_spec = {}
    for spec in TABLES:
        rows_by_spec[spec.name] = await _graph_rows(db, spec, paper_graphs)

    items: list[dict] = []
    summary: Counter = Counter()
    by_table: dict[str, Counter] = {spec.name: Counter() for spec in TABLES}
    async with httpx.AsyncClient(trust_env=False, timeout=120.0) as client:
        for graph_id, graph in graph_by_id.items():
            try:
                data = await _fetch_graph(client, graph)
            except Exception as exc:  # noqa: BLE001
                for spec in TABLES:
                    for row_graph_id, row in rows_by_spec[spec.name]:
                        if row_graph_id != graph_id:
                            continue
                        item = {
                            "table": spec.name,
                            "key": _key(row, spec),
                            "graph_id": graph_id,
                            "name": getattr(row, "kg_node_name", None),
                            "uid": getattr(row, "kg_node_uid", None),
                            "status": "graph_unavailable",
                            "error": str(exc)[:200],
                        }
                        items.append(item)
                        summary[item["status"]] += 1
                        by_table[spec.name][item["status"]] += 1
                continue
            index = GraphIdentityIndex.from_graph_data(data)
            for spec in TABLES:
                for row_graph_id, row in rows_by_spec[spec.name]:
                    if row_graph_id != graph_id:
                        continue
                    try:
                        decision = plan_identity(
                            getattr(row, "kg_node_name", None),
                            getattr(row, "kg_node_uid", None),
                            index,
                        )
                    except Exception as exc:  # noqa: BLE001
                        item = {
                            "table": spec.name,
                            "key": _key(row, spec),
                            "graph_id": graph_id,
                            "name": getattr(row, "kg_node_name", None),
                            "uid": getattr(row, "kg_node_uid", None),
                            "status": "invalid_uid",
                            "error": str(exc)[:200],
                        }
                    else:
                        item = _item(spec, graph_id, row, decision)
                    items.append(item)
                    summary[item["status"]] += 1
                    by_table[spec.name][item["status"]] += 1
    # 没有图身份或图记录缺失的记录单独报告，不能安全回填。
    for spec in TABLES:
        for graph_id, row in rows_by_spec[spec.name]:
            if graph_id is not None and graph_id in graph_by_id:
                continue
            item = {
                "table": spec.name,
                "key": _key(row, spec),
                "graph_id": graph_id,
                "name": getattr(row, "kg_node_name", None),
                "uid": getattr(row, "kg_node_uid", None),
                "status": "missing_graph",
            }
            items.append(item)
            summary[item["status"]] += 1
            by_table[spec.name][item["status"]] += 1
    return items, summary, by_table


async def _apply(db, items: list[dict]) -> int:
    specs = {spec.name: spec for spec in TABLES}
    applied = 0
    for item in items:
        if item.get("status") != "fillable" or not item.get("proposed_uid"):
            continue
        spec = specs[item["table"]]
        conditions = [_where_key(spec.model, item["key"]),
                      spec.model.kg_node_uid.is_(None)]
        if spec.graph_field:
            conditions.append(getattr(spec.model, spec.graph_field) == item["graph_id"])
        result = await db.execute(
            update(spec.model).where(*conditions).values(kg_node_uid=item["proposed_uid"])
        )
        if result.rowcount:
            item["status"] = "applied"
            applied += result.rowcount
    return applied


async def _rollback(db, items: list[dict]) -> int:
    specs = {spec.name: spec for spec in TABLES}
    rolled_back = 0
    for item in items:
        if item.get("status") != "applied" or not item.get("proposed_uid"):
            continue
        spec = specs[item["table"]]
        conditions = [_where_key(spec.model, item["key"]),
                      spec.model.kg_node_uid == item["proposed_uid"]]
        if spec.graph_field:
            conditions.append(getattr(spec.model, spec.graph_field) == item["graph_id"])
        result = await db.execute(
            update(spec.model).where(*conditions).values(kg_node_uid=None)
        )
        if result.rowcount:
            item["status"] = "rolled_back"
            rolled_back += result.rowcount
    return rolled_back


def _report_path(raw: str | None) -> Path:
    if raw:
        return Path(raw).expanduser().resolve()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return (Path(__file__).resolve().parents[2] / "_dbbackup" /
            "kg-uid-backfill" / f"report-{stamp}.json")


async def main() -> int:
    parser = argparse.ArgumentParser(description="知识点 UID 只读盘点与可回滚回填")
    parser.add_argument("--graph-id", type=int, action="append", default=None,
                        help="只盘点指定图谱，可重复")
    parser.add_argument("--apply", action="store_true", help="执行回填或回滚；默认只读")
    parser.add_argument("--report", help="报告 JSON 路径；默认 backend/_dbbackup/kg-uid-backfill/")
    parser.add_argument("--rollback-report", help="按上次报告回滚本轮补上的 UID，需同时 --apply")
    args = parser.parse_args()

    if args.rollback_report and not args.apply:
        print("拒绝执行：回滚必须同时加 --apply", file=sys.stderr)
        return 2
    if args.rollback_report:
        report_path = Path(args.rollback_report).expanduser().resolve()
        payload = json.loads(report_path.read_text(encoding="utf-8"))
        async with async_session() as db:
            rolled_back = await _rollback(db, payload.get("items", []))
            await db.commit()
        payload["rollback"] = {"count": rolled_back, "at": datetime.now(timezone.utc).isoformat()}
        report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"回滚完成：{rolled_back} 行；报告：{report_path}")
        return 0

    async with async_session() as db:
        items, summary, by_table = await _scan(db, args.graph_id)
        applied = await _apply(db, items) if args.apply else 0
        if args.apply:
            await db.commit()
        summary = Counter(item["status"] for item in items)
        by_table = {
            spec.name: Counter(item["status"] for item in items if item["table"] == spec.name)
            for spec in TABLES
        }
        report = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "mode": "apply" if args.apply else "dry-run",
            "graph_ids": args.graph_id,
            "summary": dict(summary),
            "by_table": {name: dict(counter) for name, counter in by_table.items()},
            "applied": applied,
            "items": items,
        }
        path = _report_path(args.report)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"模式：{'apply' if args.apply else 'dry-run'}")
    print(f"盘点：{len(items)} 行；补 UID：{applied} 行")
    for status, count in summary.most_common():
        print(f"  {status}: {count}")
    print(f"报告：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
