"""Phase 3 目标环境预检与多实例演练工具。

默认只读：检查 `/health`、`/ready`、`/rollout`、数据库迁移版本、未决回合和
未决效果。加 `--exercise N` 才会向指定测试账号发送 N 个只读 `note` 回合，
用于验证多实例受理、租约、事件序号和跨实例读取；不创建任务、不判分、不写
掌握度/复习，也不调用真实模型。

用法（在 backend 目录）：
  python -B tools/check_phase3_target.py \
    --base-url http://127.0.0.1:8007 --base-url http://127.0.0.1:8009 \
    --database-url postgresql://chuma:chuma@localhost:5432/chuma_p4_verify \
    --student-id 903 --course-id 1 --expect-head 051 --exercise 6

目标环境没有本地 JWT 密钥时，用 `--email/--password` 或 `P3_PREFLIGHT_TOKEN`
登录；不要把密码写进命令历史或文档。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import asyncpg
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def asyncpg_url(value: str) -> str:
    return value.replace("postgresql+asyncpg://", "postgresql://")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def auth_headers(args, base_url: str) -> tuple[dict, dict]:
    if args.token or os.environ.get("P3_PREFLIGHT_TOKEN"):
        token = args.token or os.environ["P3_PREFLIGHT_TOKEN"]
        return {"Authorization": f"Bearer {token}"}, {"source": "token"}
    password = args.password or os.environ.get("P3_PREFLIGHT_PASSWORD")
    email = args.email or os.environ.get("P3_PREFLIGHT_EMAIL")
    if email and password:
        async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
            response = await client.post(
                f"{base_url}/api/auth/login",
                json={"email": email, "password": password, "user_type": "student"},
            )
        if response.status_code != 200:
            raise RuntimeError(f"预检账号登录失败：{response.status_code} {response.text[:200]}")
        return ({"Authorization": f"Bearer {response.json()['access_token']}"},
                {"source": "login", "student_id": response.json().get("user_id")})
    if args.student_id:
        # 仅本机预检使用；目标环境应改用登录或显式 token，避免要求预检机持有 JWT 密钥。
        from app.core.security import create_access_token
        token = create_access_token({"sub": str(args.student_id), "user_type": "student"})
        return {"Authorization": f"Bearer {token}"}, {"source": "local-jwt", "student_id": args.student_id}
    raise RuntimeError("需要 --token、--email/--password 或 --student-id 进行鉴权")


async def database_report(database_url: str | None, *, expect_head: str | None,
                          student_id: int | None) -> dict:
    if not database_url:
        return {"checked": False, "reason": "未提供 --database-url"}
    conn = await asyncpg.connect(asyncpg_url(database_url))
    try:
        head = await conn.fetchval("select version_num from alembic_version limit 1")
        tables = {}
        for table in ("learning_turns", "learning_turn_effects", "learning_preview_exposures",
                      "learning_commands", "learning_runs"):
            try:
                await conn.execute(f"select 1 from {table} limit 1")
                tables[table] = True
            except asyncpg.UndefinedTableError:
                tables[table] = False
        turns = {
            row["status"]: int(row["count"])
            for row in await conn.fetch("select status, count(*) from learning_turns group by 1")
        }
        effects = {
            row["status"]: int(row["count"])
            for row in await conn.fetch("select status, count(*) from learning_turn_effects group by 1")
        }
        in_flight = int(await conn.fetchval(
            "select count(*) from learning_turns where status in ('accepted','running')"
        ) or 0)
        duplicate_seq = []
        events = None
        if student_id:
            duplicate_seq = [dict(row) for row in await conn.fetch(
                "select conversation_id, seq, count(*) as count from learning_events "
                "where stu_id=$1 group by conversation_id, seq having count(*) > 1 limit 5",
                student_id,
            )]
            row = await conn.fetchrow(
                "select count(*) as count, min(seq) as min_seq, max(seq) as max_seq, "
                "count(distinct seq) as distinct_seq from learning_events where stu_id=$1",
                student_id,
            )
            events = dict(row) if row else None
        return {
            "checked": True,
            "alembic_version": head,
            "expected_head": expect_head,
            "head_match": None if not expect_head else head == expect_head,
            "tables": tables,
            "turns": turns,
            "effects": effects,
            "in_flight": in_flight,
            "unknown_effects": int(effects.get("unknown", 0)),
            "duplicate_event_seq": duplicate_seq,
            "student_events": events,
        }
    finally:
        await conn.close()


async def probe_instance(client: httpx.AsyncClient, base_url: str, headers: dict,
                         course_id: int) -> dict:
    health = await client.get(f"{base_url}/health")
    ready = await client.get(f"{base_url}/ready")
    rollout = await client.get(
        f"{base_url}/api/learning/workspace/runtime/rollout",
        headers=headers, params={"course_id": course_id},
    )
    return {
        "base_url": base_url,
        "health": {"status": health.status_code, "body": health.text[:200]},
        "ready": {
            "status": ready.status_code,
            "body": ready.json() if ready.status_code == 200 else ready.text[:300],
        },
        "rollout": {
            "status": rollout.status_code,
            "body": rollout.json() if rollout.status_code == 200 else rollout.text[:300],
        },
    }


def consistency(instances: list[dict]) -> tuple[dict, list[str], list[str]]:
    payloads = [item["rollout"]["body"] for item in instances
                if item["rollout"]["status"] == 200 and isinstance(item["rollout"]["body"], dict)]
    result: dict = {"instances": len(payloads)}
    blockers: list[str] = []
    warnings: list[str] = []
    if len(payloads) != len(instances):
        blockers.append("存在 rollout 读取失败的实例")
    for key in ("target_version", "control_version", "canary_percent", "salt"):
        values = sorted({str(item.get(key)) for item in payloads})
        result[key] = values
        if len(values) > 1:
            blockers.append(f"实例间 {key} 不一致：{values}")
    for key in ("drain_enabled", "formal_command_version"):
        values = sorted({str(item.get(key)) for item in payloads})
        result[key] = values
        if len(values) > 1:
            warnings.append(f"实例间 {key} 不一致（滚动发布中可能短暂出现）：{values}")
    assignments = sorted({(item.get("bucket"), item.get("assigned_version")) for item in payloads})
    result["assignments"] = assignments
    if len(assignments) > 1:
        blockers.append(f"同一会话的 bucket/assigned_version 不一致：{assignments}")
    result["same_bucket"] = len(assignments) == 1
    return result, blockers, warnings


async def wait_snapshot(client: httpx.AsyncClient, base_url: str, headers: dict,
                        turn_id: str, timeout: float) -> dict:
    deadline = asyncio.get_event_loop().time() + timeout
    last: dict = {}
    while asyncio.get_event_loop().time() < deadline:
        response = await client.get(
            f"{base_url}/api/learning/workspace/runtime/turns/{turn_id}", headers=headers,
        )
        if response.status_code == 200:
            last = response.json()
            if last.get("status") in ("finished", "failed", "cancelled", "waiting"):
                return last
        await asyncio.sleep(0.25)
    return last


async def exercise(client: httpx.AsyncClient, instances: list[dict], headers: dict,
                   *, course_id: int, count: int, timeout: float) -> dict:
    active = [item["base_url"] for item in instances
              if not (item.get("rollout", {}).get("body") or {}).get("drain_enabled")]
    drained = [item["base_url"] for item in instances
               if (item.get("rollout", {}).get("body") or {}).get("drain_enabled")]
    if not active:
        return {"skipped": True, "reason": "全部实例处于排空状态"}

    errors: list[str] = []
    accepted: list[dict] = []
    drain_rejections: list[dict] = []

    for base_url in drained:
        request_id = f"p3-drain-{uuid4().hex[:16]}"
        response = await client.post(
            f"{base_url}/api/learning/workspace/runtime/turns", headers=headers,
            json={"course_id": course_id, "request_id": request_id,
                  "message": "phase3 drain check",
                  "command": {"kind": "note", "arguments": {"text": "phase3 drain check"}}},
        )
        drain_rejections.append({"base_url": base_url, "status": response.status_code,
                                 "body": response.text[:200]})

    async def one(index: int) -> None:
        base_url = active[index % len(active)]
        request_id = f"p3-preflight-{uuid4().hex[:16]}-{index}"
        try:
            response = await client.post(
                f"{base_url}/api/learning/workspace/runtime/turns", headers=headers,
                json={"course_id": course_id, "request_id": request_id,
                      "message": f"phase3 preflight {index}",
                      "command": {"kind": "note", "arguments": {"text": f"phase3 preflight {index}"}}},
            )
            if response.status_code != 200:
                errors.append(f"accept {base_url}: {response.status_code} {response.text[:180]}")
                return
            body = response.json()
            accepted.append({"base_url": base_url, "turn_id": body["turn_id"],
                             "idempotent": bool(body.get("idempotent"))})
        except Exception as exc:
            errors.append(f"accept {base_url}: {type(exc).__name__}: {exc}")

    await asyncio.gather(*(one(index) for index in range(count)))

    snapshots = []
    for index, item in enumerate(accepted):
        read_url = active[index % len(active)]
        snapshot = await wait_snapshot(client, read_url, headers, item["turn_id"], timeout)
        snapshots.append({"turn_id": item["turn_id"], "accept_base_url": item["base_url"],
                          "read_base_url": read_url, "status": snapshot.get("status"),
                          "error": snapshot.get("error")})
    finished = sum(1 for item in snapshots if item["status"] == "finished")

    idempotency = None
    if len(active) >= 2 and count > 0:
        request_id = f"p3-idem-{uuid4().hex[:16]}"
        body = {"course_id": course_id, "request_id": request_id,
                "message": "phase3 idempotency",
                "command": {"kind": "note", "arguments": {"text": "phase3 idempotency"}}}
        first, second = await asyncio.gather(
            client.post(f"{active[0]}/api/learning/workspace/runtime/turns", headers=headers, json=body),
            client.post(f"{active[1]}/api/learning/workspace/runtime/turns", headers=headers, json=body),
        )
        first_body = first.json() if first.status_code == 200 else {}
        second_body = second.json() if second.status_code == 200 else {}
        idempotency_turn = first_body.get("turn_id") or second_body.get("turn_id")
        idempotency_snapshot = await wait_snapshot(
            client, active[0], headers, idempotency_turn, timeout,
        ) if idempotency_turn else {}
        idempotency = {
            "statuses": [first.status_code, second.status_code],
            "turn_ids": [first_body.get("turn_id"), second_body.get("turn_id")],
            "idempotent": [first_body.get("idempotent"), second_body.get("idempotent")],
            "same_turn": bool(first_body.get("turn_id")) and first_body.get("turn_id") == second_body.get("turn_id"),
            "turn_status": idempotency_snapshot.get("status"),
        }
        if idempotency["statuses"] != [200, 200] or not idempotency["same_turn"]:
            errors.append(f"跨实例幂等失败：{idempotency}")
        elif idempotency["turn_status"] != "finished":
            errors.append(f"幂等回合未完成：{idempotency['turn_status']}")

    return {
        "active_instances": active,
        "drained_instances": drained,
        "requested": count,
        "accepted": len(accepted),
        "finished": finished,
        "errors": errors[:20],
        "error_count": len(errors),
        "drain_rejections": drain_rejections,
        "snapshots": snapshots[:10],
        "idempotency": idempotency,
    }


async def formal_disabled_check(client: httpx.AsyncClient, instances: list[dict],
                                headers: dict, course_id: int) -> dict:
    base_url = instances[0]["base_url"]
    response = await client.post(
        f"{base_url}/api/learning/workspace/runtime/turns", headers=headers,
        json={"course_id": course_id, "request_id": f"p3-formal-{uuid4().hex[:16]}",
              "message": "phase3 formal disabled check",
              "command": {"kind": "formal", "arguments": {
                  "action": "end", "run_id": "phase3-preflight-run", "expected_version": 1}}},
    )
    body = response.json() if response.content else {}
    code = (body.get("detail") or {}).get("code") if isinstance(body.get("detail"), dict) else None
    return {"base_url": base_url, "status": response.status_code, "code": code,
            "passed": response.status_code == 403 and code == "WRITE_NOT_ENABLED"}


async def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 3 目标环境预检与多实例演练")
    parser.add_argument("--base-url", action="append", default=[])
    parser.add_argument("--database-url")
    parser.add_argument("--course-id", type=int, default=1)
    parser.add_argument("--student-id", type=int)
    parser.add_argument("--email")
    parser.add_argument("--password")
    parser.add_argument("--token")
    parser.add_argument("--exercise", type=int, default=0)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--expect-head")
    parser.add_argument("--expect-formal-disabled", action="store_true")
    parser.add_argument("--json-out")
    args = parser.parse_args()
    args.base_url = args.base_url or ["http://127.0.0.1:8006"]

    blockers: list[str] = []
    warnings: list[str] = []
    report: dict = {"generated_at": now(), "base_urls": args.base_url}
    try:
        headers, auth = await auth_headers(args, args.base_url[0])
        report["auth"] = auth
        async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
            instances = await asyncio.gather(
                *(probe_instance(client, base_url, headers, args.course_id)
                  for base_url in args.base_url)
            )
            report["instances"] = instances
            for item in instances:
                if item["health"]["status"] != 200:
                    blockers.append(f"{item['base_url']} /health 非 200")
                if item["ready"]["status"] != 200:
                    blockers.append(f"{item['base_url']} /ready 非 200")
                if item["rollout"]["status"] != 200:
                    blockers.append(f"{item['base_url']} rollout 非 200")
            consistency_report, consistency_blockers, consistency_warnings = consistency(instances)
            report["consistency"] = consistency_report
            blockers.extend(consistency_blockers)
            warnings.extend(consistency_warnings)

            report["database"] = await database_report(
                args.database_url, expect_head=args.expect_head,
                student_id=args.student_id or auth.get("student_id"),
            )
            if report["database"].get("checked"):
                db = report["database"]
                if db.get("head_match") is False:
                    blockers.append(f"迁移 head {db['alembic_version']} 与期望 {db['expected_head']} 不一致")
                missing = [name for name, ok in db["tables"].items() if not ok]
                if missing:
                    blockers.append(f"缺少运行时表：{missing}")
                if db.get("unknown_effects"):
                    blockers.append(f"存在 {db['unknown_effects']} 条 unknown 效果，需人工核对")
                if db.get("duplicate_event_seq"):
                    blockers.append("存在重复事件 seq")
                if db.get("in_flight"):
                    warnings.append(f"预检时仍有 {db['in_flight']} 个 accepted/running 回合")

            if args.exercise > 0:
                exercise_report = await exercise(
                    client, instances, headers, course_id=args.course_id,
                    count=args.exercise, timeout=args.timeout,
                )
                report["exercise"] = exercise_report
                if exercise_report.get("errors"):
                    blockers.append("多实例演练存在错误")
                if exercise_report.get("finished") != exercise_report.get("accepted"):
                    blockers.append("多实例演练有回合未完成")
                for item in exercise_report.get("drain_rejections", []):
                    if item["status"] != 503:
                        blockers.append(f"排空实例未拒绝新回合：{item['base_url']} -> {item['status']}")
                # 演练后重新读事件序号；只查演练前会得到 0 条，无法证明并发事件连续。
                report["database_after_exercise"] = await database_report(
                    args.database_url, expect_head=args.expect_head,
                    student_id=args.student_id or auth.get("student_id"),
                )
                after = report["database_after_exercise"]
                if after.get("checked"):
                    if after.get("duplicate_event_seq"):
                        blockers.append("多实例演练后出现重复事件 seq")
                    events = after.get("student_events") or {}
                    count = int(events.get("count") or 0)
                    min_seq = events.get("min_seq")
                    max_seq = events.get("max_seq")
                    if count and (min_seq is None or max_seq is None):
                        blockers.append("事件序号统计不完整")
                    elif count and int(max_seq) - int(min_seq) + 1 != count:
                        warnings.append(
                            f"事件 seq 存在缺口或历史删除：count={count}, min={min_seq}, max={max_seq}"
                        )
                    if after.get("in_flight"):
                        warnings.append(f"演练结束后仍有 {after['in_flight']} 个 accepted/running 回合")

            if args.expect_formal_disabled:
                formal = await formal_disabled_check(client, instances, headers, args.course_id)
                report["formal_disabled_check"] = formal
                if not formal["passed"]:
                    blockers.append("正式命令关闭检查未返回 403 WRITE_NOT_ENABLED")
    except Exception as exc:
        blockers.append(f"预检执行失败：{type(exc).__name__}: {exc}")

    report["blockers"] = blockers
    report["warnings"] = warnings
    report["ready"] = not blockers
    output = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    print(output)
    if args.json_out:
        Path(args.json_out).write_text(output + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
