r"""教学运行时灰度观察：完成率、错误率、等待、效果与回退前置条件。

只读查询数据库，不改账本、不发送模型请求。用于发布后的观察窗口：

  python -B tools/observe_runtime_rollout.py \
    --database-url postgresql://readonly@db.example/chuma \
    --since 2026-11-22T00:00:00Z --until 2026-12-02T23:59:59Z \
    --min-turns 100 --min-completion-rate 0.90 --max-error-rate 0.05 \
    --json-out ..\_dbbackup\runtime-observation.json --strict

`--strict` 在样本不足或阈值未达标时返回非 0，适合发布门禁；默认只输出报告。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import asyncpg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TERMINAL = ("finished", "failed", "cancelled")
RUN_TERMINAL = ("completed", "ended", "blocked")


def dsn(value: str) -> str:
    return value.replace("postgresql+asyncpg://", "postgresql://")


def parse_time(value: str | None, default: datetime) -> datetime:
    if not value:
        return default
    text = value.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(tzinfo=None)


def rate(part: int, total: int) -> float | None:
    return None if total <= 0 else round(part / total, 4)


def summarize(turns: list[dict], effects: list[dict], runs: list[dict], waiting: dict,
              events: dict, *, min_turns: int, min_completion_rate: float,
              max_error_rate: float, max_open_waiting: int,
              max_in_flight_minutes: int) -> dict:
    versions: dict[str, dict] = {}
    for row in turns:
        version = str(row["version"] or "p3")
        bucket = versions.setdefault(version, {status: 0 for status in (*TERMINAL, "waiting", "accepted", "running")})
        bucket[str(row["status"])] = int(row["count"])
    total = sum(bucket.get("finished", 0) + bucket.get("failed", 0) + bucket.get("cancelled", 0)
                for bucket in versions.values())
    finished = sum(bucket.get("finished", 0) for bucket in versions.values())
    failed = sum(bucket.get("failed", 0) for bucket in versions.values())
    cancelled = sum(bucket.get("cancelled", 0) for bucket in versions.values())
    open_waiting = int(waiting.get("open") or 0)
    expired_waiting = int(waiting.get("expired") or 0)
    in_flight = int(waiting.get("in_flight") or 0)
    oldest_in_flight_minutes = waiting.get("oldest_in_flight_minutes")
    effect_counts: dict[str, dict[str, int]] = {}
    for row in effects:
        effect_counts.setdefault(str(row["action"]), {})[str(row["status"])] = int(row["count"])
    unknown = sum(item.get("unknown", 0) for item in effect_counts.values())
    run_counts: dict[str, int] = {}
    for row in runs:
        run_counts[str(row["status"])] = int(row["count"])
    run_terminal = sum(run_counts.get(status, 0) for status in RUN_TERMINAL)
    run_completed = run_counts.get("completed", 0)

    metrics = {
        "turns": {
            "total": sum(sum(bucket.values()) for bucket in versions.values()),
            "terminal": total,
            "finished": finished,
            "failed": failed,
            "cancelled": cancelled,
            "completion_rate": rate(finished, total),
            "error_rate": rate(failed, total),
            "cancel_rate": rate(cancelled, total),
            "by_version": versions,
            "sample_sufficient": total >= min_turns,
        },
        "waiting": {
            "open": open_waiting,
            "expired": expired_waiting,
            "in_flight": in_flight,
            "oldest_in_flight_minutes": oldest_in_flight_minutes,
        },
        "effects": {"by_action": effect_counts, "unknown": unknown},
        "runs": {
            "by_status": run_counts,
            "terminal": run_terminal,
            "completed": run_completed,
            "completion_rate": rate(run_completed, run_terminal),
        },
        "events": events,
    }

    blockers: list[str] = []
    warnings: list[str] = []
    if total < min_turns:
        warnings.append(f"观察窗口只有 {total} 个终态回合，低于样本下限 {min_turns}")
    if metrics["turns"]["completion_rate"] is not None and metrics["turns"]["completion_rate"] < min_completion_rate:
        blockers.append(
            f"回合完成率 {metrics['turns']['completion_rate']:.2%} 低于阈值 {min_completion_rate:.2%}"
        )
    if metrics["turns"]["error_rate"] is not None and metrics["turns"]["error_rate"] > max_error_rate:
        blockers.append(
            f"回合错误率 {metrics['turns']['error_rate']:.2%} 高于阈值 {max_error_rate:.2%}"
        )
    if open_waiting > max_open_waiting:
        blockers.append(f"仍有 {open_waiting} 个未过期等待回合，高于阈值 {max_open_waiting}")
    if expired_waiting:
        warnings.append(f"存在 {expired_waiting} 个已过期但仍标记 waiting 的回合；恢复时会按过期处理")
    if unknown:
        blockers.append(f"效果账本存在 {unknown} 条 unknown，需逐条人工核对")
    if events.get("duplicate_seq"):
        blockers.append(f"存在 {events['duplicate_seq']} 组重复事件 seq")
    if oldest_in_flight_minutes is not None and oldest_in_flight_minutes > max_in_flight_minutes:
        blockers.append(
            f"最老在途回合已 {oldest_in_flight_minutes:.1f} 分钟，超过阈值 {max_in_flight_minutes} 分钟"
        )
    if not metrics["turns"]["sample_sufficient"]:
        warnings.append("样本不足，本窗口不能作为发布观察通过证据")

    metrics["blockers"] = blockers
    metrics["warnings"] = warnings
    metrics["observation_passed"] = bool(metrics["turns"]["sample_sufficient"] and not blockers)
    return metrics


async def collect(database_url: str, since: datetime, until: datetime) -> tuple[list[dict], list[dict], list[dict], dict, dict]:
    conn = await asyncpg.connect(dsn(database_url))
    try:
        turns = [dict(row) for row in await conn.fetch(
            "select coalesce(input->>'_runtime_version','p3') as version, status, count(*)::int as count "
            "from learning_turns where created_at >= $1 and created_at < $2 group by 1,2",
            since, until,
        )]
        effects = [dict(row) for row in await conn.fetch(
            "select action, status, count(*)::int as count from learning_turn_effects "
            "where created_at >= $1 and created_at < $2 group by 1,2",
            since, until,
        )]
        runs = [dict(row) for row in await conn.fetch(
            "select status, count(*)::int as count from learning_runs "
            "where updated_at >= $1 and updated_at < $2 group by 1",
            since, until,
        )]
        waiting = dict(await conn.fetchrow(
            "select "
            "count(*) filter (where status='waiting' and wait_status='open' and wait_expires_at > now()) as open, "
            "count(*) filter (where status='waiting' and (wait_status<>'open' or wait_expires_at <= now())) as expired, "
            "count(*) filter (where status in ('accepted','running')) as in_flight, "
            "max(extract(epoch from (now()-created_at))/60) filter (where status in ('accepted','running')) as oldest_in_flight_minutes "
            "from learning_turns"
        ) or {})
        duplicate = await conn.fetchval(
            "select count(*)::int from (select conversation_id, seq from learning_events "
            "where created_at >= $1 and created_at < $2 group by 1,2 having count(*) > 1) rows",
            since, until,
        )
        events = {"duplicate_seq": int(duplicate or 0)}
        return turns, effects, runs, waiting, events
    finally:
        await conn.close()


async def main() -> None:
    parser = argparse.ArgumentParser(description="教学运行时灰度观察")
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--since")
    parser.add_argument("--until")
    parser.add_argument("--min-turns", type=int, default=100)
    parser.add_argument("--min-completion-rate", type=float, default=0.90)
    parser.add_argument("--max-error-rate", type=float, default=0.05)
    parser.add_argument("--max-open-waiting", type=int, default=0)
    parser.add_argument("--max-in-flight-minutes", type=int, default=30)
    parser.add_argument("--json-out")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    until = parse_time(args.until, datetime.now(timezone.utc).replace(tzinfo=None))
    since = parse_time(args.since, until - timedelta(days=7))
    if since >= until:
        raise SystemExit("--since 必须早于 --until")

    turns, effects, runs, waiting, events = await collect(args.database_url, since, until)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window": {"since": since.isoformat() + "Z", "until": until.isoformat() + "Z",
                   "hours": round((until - since).total_seconds() / 3600, 2)},
        "thresholds": {
            "min_turns": args.min_turns, "min_completion_rate": args.min_completion_rate,
            "max_error_rate": args.max_error_rate, "max_open_waiting": args.max_open_waiting,
            "max_in_flight_minutes": args.max_in_flight_minutes,
        },
        "metrics": summarize(
            turns, effects, runs, waiting, events,
            min_turns=args.min_turns, min_completion_rate=args.min_completion_rate,
            max_error_rate=args.max_error_rate, max_open_waiting=args.max_open_waiting,
            max_in_flight_minutes=args.max_in_flight_minutes,
        ),
    }
    output = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    print(output)
    if args.json_out:
        Path(args.json_out).write_text(output + "\n", encoding="utf-8")
    if args.strict and not report["metrics"]["observation_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
