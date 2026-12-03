"""学习记忆保留策略清理：计划 → 审批 → 执行。

示例（backend 目录）：
  # 1. 生成计划（只读），复核 JSON
  .venv/Scripts/python.exe tools/runbook/cleanup_learning_memory.py --all-students \
      --plan-out ../_dbbackup/learning-memory-maintenance/plan.json
  # 2. 维护者复核后签发审批令牌（30 分钟有效）
  .venv/Scripts/python.exe tools/runbook/cleanup_learning_memory.py \
      --approve-plan ../_dbbackup/learning-memory-maintenance/plan.json \
      --approval-out ../_dbbackup/learning-memory-maintenance/approval.json
  # 3. 执行；计划候选变化会拒绝并要求重新生成
  .venv/Scripts/python.exe tools/runbook/cleanup_learning_memory.py \
      --apply-plan ../_dbbackup/learning-memory-maintenance/plan.json \
      --approval-token <token>

只处理 active evidence 的保留期/超量软删除，以及已删除 evidence 的物理清理。
fact/abstract、掌握度、复习、弱点画像和原始学习账本都不受影响。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.core.database import async_session, engine
from app.services.learning_memory_maintenance import (
    ApprovalInvalid,
    LearningMemoryMaintenanceService,
    PlanChanged,
    public_plan,
    sign_plan,
)
from app.services.learning_memory_quality import (
    DELETED_RETENTION_DAYS,
    EVIDENCE_RETENTION_DAYS,
    MAX_EVIDENCE_PER_ANCHOR,
)

for _logger in ("sqlalchemy.engine", "sqlalchemy.engine.Engine"):
    logging.getLogger(_logger).setLevel(logging.WARNING)
engine.echo = False


def _load_plan(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


async def main() -> int:
    parser = argparse.ArgumentParser(description="学习记忆保留策略清理：计划/审批/执行")
    parser.add_argument("--student-id", type=int)
    parser.add_argument("--course-id", type=int)
    parser.add_argument("--all-students", action="store_true", help="为全部学生生成计划")
    parser.add_argument("--evidence-retention-days", type=int, default=EVIDENCE_RETENTION_DAYS)
    parser.add_argument("--max-evidence-per-anchor", type=int, default=MAX_EVIDENCE_PER_ANCHOR)
    parser.add_argument("--deleted-retention-days", type=int, default=DELETED_RETENTION_DAYS)
    parser.add_argument("--plan-out", type=Path, help="把清理计划写到 JSON")
    parser.add_argument("--approve-plan", type=Path, help="读取计划并打印审批令牌")
    parser.add_argument("--approval-out", type=Path, help="把审批信息写到 JSON")
    parser.add_argument("--apply-plan", type=Path, help="执行已审批的计划")
    parser.add_argument("--approval-token", default="", help="审批令牌；与 --apply-plan 一起使用")
    parser.add_argument("--json-out", type=Path, help="把本次结果写到 JSON")
    args = parser.parse_args()

    if args.approve_plan:
        plan = _load_plan(args.approve_plan)
        token = sign_plan(plan)
        approval = {
            "plan_id": plan.get("plan_id"),
            "expires_at": plan.get("expires_at"),
            "approval_token": token,
            "boundary": "令牌只对当前 plan_id 和 expires_at 有效；计划变化后必须重新审批。",
        }
        if args.approval_out:
            _write_json(args.approval_out, approval)
        print(json.dumps({**approval, "plan": public_plan(plan)}, ensure_ascii=False, indent=2))
        return 0

    if args.apply_plan:
        if not args.approval_token:
            parser.error("--apply-plan 必须同时传入 --approval-token")
        plan = _load_plan(args.apply_plan)
        async with async_session() as db:
            try:
                result = await LearningMemoryMaintenanceService().apply_plan(
                    db, plan, args.approval_token,
                )
            except ApprovalInvalid as exc:
                print(json.dumps({"status": "approval_invalid", "message": str(exc)},
                                 ensure_ascii=False, indent=2))
                return 2
            except PlanChanged as exc:
                print(json.dumps({
                    "status": "plan_changed",
                    "message": str(exc),
                    "current_plan": public_plan(exc.current_plan),
                }, ensure_ascii=False, indent=2))
                return 3
        if args.json_out:
            _write_json(args.json_out, result)
        print(json.dumps({"status": "applied", **result}, ensure_ascii=False, indent=2))
        return 0

    if not args.all_students and args.student_id is None:
        parser.error("必须指定 --student-id、--course-id 或 --all-students")

    async with async_session() as db:
        plan = await LearningMemoryMaintenanceService().build_plan(
            db,
            student_id=None if args.all_students else args.student_id,
            course_id=args.course_id,
            evidence_retention_days=args.evidence_retention_days,
            max_evidence_per_anchor=args.max_evidence_per_anchor,
            deleted_retention_days=args.deleted_retention_days,
        )
    public = public_plan(plan)
    if args.plan_out:
        _write_json(args.plan_out, public)
    if args.json_out:
        _write_json(args.json_out, public)
    print(json.dumps({
        "status": "planned",
        "plan_id": public["plan_id"],
        "expires_at": public["expires_at"],
        "summary": public["summary"],
        "approval": public["approval"],
        "plan_out": str(args.plan_out) if args.plan_out else None,
        "boundary": public["boundary"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
