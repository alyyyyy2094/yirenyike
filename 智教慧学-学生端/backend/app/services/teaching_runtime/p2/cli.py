"""P2 候选实验 CLI：每个命令一个进程，用于真实跨进程恢复验证。

用法（在 backend 目录）：
    python -m app.services.teaching_runtime.p2.cli --candidate langgraph --dir <目录> accept --message ...
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from app.services.teaching_runtime.p2.langgraph_candidate import LangGraphCandidate
from app.services.teaching_runtime.p2.pydantic_ai_candidate import PydanticAICandidate
from app.services.teaching_runtime.p2.store import CursorExpired, ExperimentStore


def build(candidate: str, directory: str) -> Any:
    path = Path(directory)
    if candidate == "langgraph":
        return LangGraphCandidate(path)
    if candidate == "pydantic_ai":
        return PydanticAICandidate(path)
    raise SystemExit(f"未知候选：{candidate}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", choices=("langgraph", "pydantic_ai"), required=True)
    parser.add_argument("--dir", required=True)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init")

    accept = sub.add_parser("accept")
    accept.add_argument("--message", required=True)
    accept.add_argument("--request-id")
    accept.add_argument("--conversation-id", default="course:1:1")

    run = sub.add_parser("run")
    run.add_argument("--turn-id", required=True)

    snap = sub.add_parser("snapshot")
    snap.add_argument("--turn-id", required=True)

    resume = sub.add_parser("resume")
    resume.add_argument("--wait-id", required=True)
    resume.add_argument("--answer", default="继续")

    cancel = sub.add_parser("cancel")
    cancel.add_argument("--turn-id", required=True)

    events = sub.add_parser("events")
    events.add_argument("--turn-id", required=True)
    events.add_argument("--after-seq", type=int, default=0)

    metrics = sub.add_parser("metrics")
    metrics.add_argument("--turn-id", required=True)

    retention = sub.add_parser("set-retention")
    retention.add_argument("--turn-id", required=True)
    retention.add_argument("--floor", type=int, required=True)

    args = parser.parse_args(argv)
    directory = Path(args.dir)
    if args.command == "init":
        store = ExperimentStore(directory / "app.sqlite")
        print(json.dumps({"ok": True, "db": str(store.path)}, ensure_ascii=False))
        return 0

    candidate = build(args.candidate, str(directory))
    if args.command == "accept":
        result = asyncio.run(candidate.accept({
            "message": args.message,
            "request_id": args.request_id,
            "conversation_id": args.conversation_id,
        }))
    elif args.command == "run":
        result = asyncio.run(candidate.run(args.turn_id))
    elif args.command == "snapshot":
        result = asyncio.run(candidate.snapshot(args.turn_id))
    elif args.command == "resume":
        result = asyncio.run(candidate.resume_wait(args.wait_id, {"answer": args.answer}))
    elif args.command == "cancel":
        result = asyncio.run(candidate.cancel(args.turn_id))
    elif args.command == "events":
        try:
            result = asyncio.run(candidate.events(args.turn_id, args.after_seq))
        except CursorExpired as exc:
            result = {"error": "CURSOR_EXPIRED", "message": str(exc)}
    elif args.command == "set-retention":
        store = ExperimentStore(directory / "app.sqlite")
        store.set_retention_floor(args.turn_id, args.floor)
        result = {"ok": True, "floor": args.floor}
    else:
        store = ExperimentStore(directory / "app.sqlite")
        result = {"metrics": store.metrics(args.turn_id), "turn": store.get_turn(args.turn_id)}
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
