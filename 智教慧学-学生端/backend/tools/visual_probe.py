"""在专门的本地 Agent 实例上测试合成题，无学生凭据与数据库写入。"""
import argparse
import asyncio
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import dotenv_values

port = int(os.getenv("VISUAL_TEST_PORT", "18081"))
token = dotenv_values(Path(os.environ["VISUAL_TEST_ENV"]), interpolate=False)["PLANNING_SERVICE_TOKEN"]
os.environ.update(DEBUG="true", AI_SERVICE_URL="http://127.0.0.1:8001", AI_SERVICE_TOKEN=token,
                  SERVICE_TOKEN="local-probe", PLANNING_AGENT_URL=f"http://127.0.0.1:{port}")

from app.services.planning_client import VISUAL_CONTRACT_DETAILS
from app.services.visual_pipeline import PlanConflict, ReferenceConflict, generate
from tools.visual_w14_evidence import write_open_matrix_manifest


CASES = (
    "我要双向栈的演示流程图，两个栈共用一个空间，然后画流程图",
    "空栈按 push:A push:B push:C pop pop 顺序演示，并允许我操作",
    "做个共享栈动态竞争实验，让一侧占满所有空位",
    "做一个用两个栈实现队列的交互实验",
    "双端队列两端都能操作，演示一下",
    "能实验循环队列的空、满和回绕吗",
    "用交互反例说明快速排序为什么不稳定",
    "可视化递归调用和逐层返回，让我单步看",
    "哈希冲突与删除标记如何影响查询？做个交互实验",
    "同一张图上同步对比 BFS 和 DFS 的推进",
    "可编辑二叉树与遍历序列联动",
    "请让我探索锦标赛树中一路回溯更新的过程",
)


async def probe(index, log, samples_dir):
    start = time.monotonic()
    usage = {}

    def record(event, **fields):
        line = json.dumps(dict(at=datetime.now(timezone.utc).isoformat(), index=index, event=event, seconds=round(time.monotonic()-start, 2),
                               usage=usage, **fields), ensure_ascii=False)
        if log:
            with log.open("a", encoding="utf-8") as stream:
                print(line, file=stream)
        print(line, flush=True)

    async def stage(name):
        record(name)

    async def account(current, delta):
        usage.update(current)

    async def evidence(slot_id, report):
        rows = report.get("runs", [])
        record("evidence", slot_id=slot_id, error=report.get("error"), rule=report.get("rule"), total=len(rows),
               failed=[{k: r.get(k) for k in ("name", "width", "matched", "after", "mismatches", "unchanged_viewport")}
                       for r in rows if not r.get("ok")],
               review=report.get("review", {}).get("verdict"),
               issues=[item for item in report.get("review", {}).get("checks", [])
                       if item["status"] != "pass"])

    def plan_conflict(round_number, position, summary):
        record("sequence_result", review_round=round_number, criterion_position=position, **summary)

    def capture_reference(record):
        # 仅合成试测保存复现材料，永不写入产品事件和通用日志。
        if samples_dir:
            import uuid
            directory = samples_dir / "reference"
            directory.mkdir(parents=True, exist_ok=True)
            with (directory / f"{index:02d}-{uuid.uuid4().hex}.json").open("x", encoding="utf-8") as out:
                json.dump(record, out, ensure_ascii=False)

    async def discovery(slot_id, report):
        status = report.get("status") if isinstance(report, dict) else None
        if status in ("ready", "missing_initial", "verification_unavailable", "browser_error"):
            record("discovery", slot_id=slot_id, status=status)

    original = CASES[index]
    record("start", instruction=original)
    try:
        result = await asyncio.wait_for(generate(dict(
            instruction=original, stu_id=index+1, source={"kind": "workspace"},
            context={"original": original}, mode="explicit", record_usage=account, on_evidence=evidence,
            on_discovery=discovery, capture_reference=capture_reference,
            on_plan_conflict=plan_conflict,
        ), stage), 600)
        for row in result:
            v = row["verification"]
            if samples_dir:
                samples_dir.mkdir(parents=True, exist_ok=True)
                sample = dict(index=index, instruction=original, artifact=row["artifact"], verification=v,
                              status=row.get("status", "ready"))
                target = samples_dir / f"{index:02d}-{v['digest']}.json"
                if not target.exists():
                    target.write_text(json.dumps(sample, ensure_ascii=False, indent=2), encoding="utf-8")
            record("slot", status=row.get("status", "ready"), title=row["title"], digest=v["digest"],
                   tested=v["tested"], screenshots=v["screenshots"], checks=v["checks"])
        status = ("needs_input" if not result else "ready" if all(
            r.get("status", "ready") == "ready" for r in result) else "degraded")
        record("finished", status=status)
        return status == "ready"
    except Exception as exc:
        if isinstance(exc, PlanConflict):
            record("finished", status="failed", error="PlanConflict", detail=exc.category,
                   review_round=exc.round, criterion_position=exc.position)
            return False
        if isinstance(exc, ReferenceConflict):
            extra = dict(detail=exc.category, case_position=exc.index)
            diagnostics = [dict(item) for item in getattr(exc, "field_diagnostics", ())]
            if diagnostics:
                extra["field_diagnostics"] = diagnostics
            record("finished", status="failed", error=type(exc).__name__, **extra)
            return False
        root = exc.__cause__ or exc
        detail = str(root) if type(root) is ValueError else getattr(root, "status_code", None)
        extra = {}
        reason = getattr(root, "reason", None)
        if isinstance(reason, str) and reason in ("json_object", "schema", "sequence_schema",
                                                   "undeclared_text", "contract"):
            extra["reason"] = reason
        contract = getattr(root, "contract_detail", None)
        if isinstance(contract, str) and contract in VISUAL_CONTRACT_DETAILS:
            extra["contract_detail"] = contract
        record("finished", status="failed", error=type(root).__name__, detail=detail, **extra)
        return False


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--log", type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--samples-dir", type=Path, help="归档合成题已通过验证的制品和检查摘要，仅保存为 JSON")
    parser.add_argument("--case", type=int, choices=range(len(CASES)), action="append")
    args = parser.parse_args()
    indices = list(range(len(CASES))) if args.all else (args.case or [0])
    if args.log and not (args.resume and args.log.exists()):
        # 新批次写入与四入口同构的脱敏清单；候选 SHA 缺失时不伪造。
        write_open_matrix_manifest(args.log, indices)
    done = {}
    if args.resume and args.log and args.log.exists():
        for line in args.log.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("event") == "start":
                done.pop(row["index"], None)
            if row.get("event") == "finished":
                done[row["index"]] = row["status"] == "ready"
    outcomes = [done[i] if i in done else await probe(i, args.log, args.samples_dir) for i in indices]
    print("完整返回", sum(outcomes), "/", len(outcomes))
    if not all(outcomes):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
