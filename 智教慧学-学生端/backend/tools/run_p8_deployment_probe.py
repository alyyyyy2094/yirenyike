"""P8/A802：隔离库上的部署探针。

在隔离 PostgreSQL 上启动独立 backend 进程，测量：
- 健康检查与只读接口延迟；
- 同一会话并发受理/完成、p50/p95/p99 与错误率；
- 事件全量/增量读取与 SSE 首事件延迟；
- 进程重启后的 accepted/running 回合恢复；
- 排空开关拒绝新回合；
- 进程 RSS 与数据库连接峰值。

不连接业务库 `chuma`，不调用真实模型，不写掌握度/作答/复习。结果写入
JSON 与 Markdown，供 A802 验收引用。默认使用 `chuma_p4_verify`，可用
`--database-url` 指定其他隔离库。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import asyncpg
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.security import create_access_token  # noqa: E402


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((pct / 100) * (len(ordered) - 1)))))
    return round(ordered[index], 2)


def summary(values: list[float]) -> dict:
    return {
        "count": len(values),
        "p50": percentile(values, 50),
        "p95": percentile(values, 95),
        "p99": percentile(values, 99),
        "max": round(max(values), 2) if values else 0.0,
        "mean": round(statistics.fmean(values), 2) if values else 0.0,
    }


def asyncpg_url(value: str) -> str:
    return value.replace("postgresql+asyncpg://", "postgresql://")


def database_name(value: str) -> str:
    return value.rsplit("/", 1)[-1].split("?", 1)[0]


def rss_mb(pid: int) -> float | None:
    try:
        script = f"(Get-Process -Id {pid} -ErrorAction Stop).WorkingSet64"
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", script],
            text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).strip()
        return round(int(out) / 1024 / 1024, 1)
    except Exception:
        return None


def listening_pid(port: int) -> int | None:
    """返回实际监听端口的 uvicorn 进程；venv launcher 的 RSS 不代表服务进程。"""
    try:
        script = (
            f"Get-NetTCPConnection -State Listen -LocalPort {port} -ErrorAction Stop | "
            "Select-Object -First 1 -ExpandProperty OwningProcess"
        )
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", script],
            text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).strip()
        return int(out) if out else None
    except Exception:
        return None


async def db_connections(dsn: str, name: str) -> int:
    conn = await asyncpg.connect(dsn)
    try:
        return int(await conn.fetchval(
            "select count(*) from pg_stat_activity where datname=$1", name,
        ))
    finally:
        await conn.close()


async def create_probe_student(dsn: str) -> int:
    conn = await asyncpg.connect(dsn)
    try:
        return int(await conn.fetchval(
            "insert into students (stu_name, stu_pwd) values ($1, $2) returning stu_id",
            f"p8_probe_{uuid4().hex[:8]}", "p8-probe-only",
        ))
    finally:
        await conn.close()


async def cleanup_probe_student(dsn: str, student_id: int) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        async with conn.transaction():
            await conn.execute("delete from learning_events where stu_id=$1", student_id)
            await conn.execute("delete from learning_executions where turn_id in (select id from learning_turns where stu_id=$1)", student_id)
            await conn.execute("delete from learning_turns where stu_id=$1", student_id)
            await conn.execute("delete from learning_workspace_contexts where stu_id=$1", student_id)
            await conn.execute("delete from students where stu_id=$1", student_id)
    finally:
        await conn.close()


def child_env(database_url: str, *, worker: bool, drain: bool, canary: int) -> dict:
    env = os.environ.copy()
    env.update({
        "DATABASE_URL": database_url,
        "DEBUG": "false",
        "TEACHING_RUNTIME_WORKER_ENABLED": "true" if worker else "false",
        "TEACHING_RUNTIME_WORKER_INTERVAL_SECONDS": "0.5",
        "TEACHING_RUNTIME_LEASE_SECONDS": "5",
        "TEACHING_RUNTIME_INLINE_RUN": "false",
        "TEACHING_RUNTIME_TEACHING_ENABLED": "true",
        "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED": "true",
        "TEACHING_RUNTIME_CANARY_PERCENT": str(canary),
        "TEACHING_RUNTIME_CANARY_SALT": "p8-probe",
        "TEACHING_RUNTIME_DRAIN_ENABLED": "true" if drain else "false",
        "PYTHONUNBUFFERED": "1",
    })
    return env


class Backend:
    def __init__(self, port: int, database_url: str, log_path: Path, *, worker: bool,
                 drain: bool = False, canary: int = 100):
        self.port = port
        self.database_url = database_url
        self.log_path = log_path
        self.worker = worker
        self.drain = drain
        self.canary = canary
        self.proc: subprocess.Popen | None = None
        self.started_at = 0.0
        self.rss_samples: list[float] = []

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    async def start(self) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        log = self.log_path.open("ab")
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=str(ROOT),
            env=child_env(self.database_url, worker=self.worker, drain=self.drain, canary=self.canary),
            stdout=log, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.started_at = time.perf_counter()
        deadline = time.monotonic() + 60
        async with httpx.AsyncClient(trust_env=False, timeout=2) as client:
            while time.monotonic() < deadline:
                if self.proc.poll() is not None:
                    raise RuntimeError(f"backend exited early, see {self.log_path}")
                try:
                    response = await client.get(f"{self.base_url}/health")
                    if response.status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.25)
        raise RuntimeError(f"backend did not become healthy, see {self.log_path}")

    async def sample(self) -> None:
        if self.proc is not None:
            pid = await asyncio.to_thread(listening_pid, self.port) or self.proc.pid
            value = await asyncio.to_thread(rss_mb, pid)
            if value is not None:
                self.rss_samples.append(value)

    def stop(self) -> None:
        if self.proc is None:
            return
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        self.proc = None


def headers(student_id: int) -> dict:
    token = create_access_token({"sub": str(student_id), "user_type": "student"})
    return {"Authorization": f"Bearer {token}"}


async def wait_turn(client: httpx.AsyncClient, student_id: int, turn_id: str, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    last = {}
    while time.monotonic() < deadline:
        response = await client.get(f"/api/learning/workspace/runtime/turns/{turn_id}", headers=headers(student_id))
        if response.status_code == 200:
            last = response.json()
            if last.get("status") in ("finished", "failed", "cancelled", "waiting"):
                return last
        await asyncio.sleep(0.2)
    return last


async def load_phase(backend: Backend, student_ids: list[int], requests: int,
                     concurrency: int, turn_timeout: float = 120) -> dict:
    semaphore = asyncio.Semaphore(concurrency)
    accept_latencies: list[float] = []
    completion_latencies: list[float] = []
    errors: list[str] = []
    turn_ids: list[str] = []
    turn_refs: list[dict] = []
    finished = 0
    peak_connections = 0

    async with httpx.AsyncClient(base_url=backend.base_url, trust_env=False, timeout=30) as client:
        async def one(index: int) -> None:
            nonlocal peak_connections, finished
            student_id = student_ids[index % len(student_ids)]
            request_id = f"p8-probe-{uuid4().hex[:16]}-{index}"
            async with semaphore:
                # 从真正获得并发槽开始计时，避免把客户端排队算进服务端受理/完成延迟。
                started = time.perf_counter()
                try:
                    response = await client.post(
                        "/api/learning/workspace/runtime/turns",
                        headers=headers(student_id),
                        json={
                            "request_id": request_id,
                            "course_id": 1,
                            "message": f"p8 probe {index}",
                            "command": {"kind": "note", "arguments": {"text": f"p8 probe {index}"}},
                        },
                    )
                    accept_latencies.append((time.perf_counter() - started) * 1000)
                    if response.status_code != 200:
                        errors.append(f"accept:{response.status_code}:{response.text[:160]}")
                        return
                    turn_id = response.json()["turn_id"]
                    turn_ids.append(turn_id)
                    turn_refs.append({"turn_id": turn_id, "student_id": student_id})
                except Exception as exc:
                    errors.append(f"accept:{type(exc).__name__}:{str(exc)[:160]}")
                    return
            try:
                snapshot = await wait_turn(client, student_id, turn_id, turn_timeout)
                completion_latencies.append((time.perf_counter() - started) * 1000)
                if snapshot.get("status") == "finished":
                    finished += 1
                else:
                    errors.append(f"turn:{turn_id}:{snapshot.get('status')}:{(snapshot.get('error') or {}).get('code')}")
            except Exception as exc:
                errors.append(f"poll:{type(exc).__name__}:{str(exc)[:160]}")

        tasks = [asyncio.create_task(one(i)) for i in range(requests)]
        while any(not task.done() for task in tasks):
            peak_connections = max(
                peak_connections,
                await db_connections(asyncpg_url(backend.database_url), database_name(backend.database_url)),
            )
            await backend.sample()
            await asyncio.sleep(0.5)
        await asyncio.gather(*tasks, return_exceptions=True)

    return {
        "requests": requests,
        "concurrency": concurrency,
        "accept_latency_ms": summary(accept_latencies),
        "completion_latency_ms": summary(completion_latencies),
        "errors": errors[:20],
        "error_count": len(errors),
        "error_rate": round(len(errors) / max(1, requests), 4),
        "finished": finished,
        "turn_ids": turn_ids[:5],
        "turn_refs": turn_refs[:5],
        "turn_timeout_s": turn_timeout,
        "db_connections_peak": peak_connections,
    }


async def event_phase(backend: Backend, turn_refs: list[dict]) -> dict:
    if not turn_refs:
        return {"error": "no turns"}
    turn_id = turn_refs[0]["turn_id"]
    student_id = int(turn_refs[0]["student_id"])
    async with httpx.AsyncClient(base_url=backend.base_url, trust_env=False, timeout=30) as client:
        started = time.perf_counter()
        full = await client.get(
            f"/api/learning/workspace/runtime/turns/{turn_id}/events",
            headers=headers(student_id), params={"follow": "false", "after_seq": 0},
        )
        full_ms = (time.perf_counter() - started) * 1000
        events = full.json().get("events", []) if full.status_code == 200 else []
        last_seq = max((int(e.get("seq", 0)) for e in events), default=0)
        started = time.perf_counter()
        incremental = await client.get(
            f"/api/learning/workspace/runtime/turns/{turn_id}/events",
            headers=headers(student_id), params={"follow": "false", "after_seq": max(0, last_seq - 2)},
        )
        incremental_ms = (time.perf_counter() - started) * 1000
        sse_started = time.perf_counter()
        first_event = None
        async with client.stream(
            "GET", f"/api/learning/workspace/runtime/turns/{turn_id}/events",
            headers=headers(student_id), params={"follow": "true", "after_seq": 0},
        ) as response:
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    first_event = json.loads(line[6:])
                    break
        sse_ms = (time.perf_counter() - sse_started) * 1000
    return {
        "turn_id": turn_id,
        "event_page_status": full.status_code,
        "event_count": len(events),
        "full_page_ms": round(full_ms, 2),
        "incremental_status": incremental.status_code,
        "incremental_count": len(incremental.json().get("events", [])) if incremental.status_code == 200 else 0,
        "incremental_ms": round(incremental_ms, 2),
        "sse_first_event_ms": round(sse_ms, 2),
        "sse_first_event_type": (first_event or {}).get("type"),
    }


async def restart_phase(port: int, database_url: str, log_dir: Path, student_id: int) -> dict:
    first = Backend(port, database_url, log_dir / "restart-before.log", worker=False)
    second = Backend(port, database_url, log_dir / "restart-after.log", worker=True)
    turn_id = None
    try:
        await first.start()
        async with httpx.AsyncClient(base_url=first.base_url, trust_env=False, timeout=30) as client:
            response = await client.post(
                "/api/learning/workspace/runtime/turns",
                headers=headers(student_id),
                json={
                    "request_id": f"p8-restart-{uuid4().hex[:16]}",
                    "course_id": 1,
                    "message": "p8 restart probe",
                    "command": {"kind": "note", "arguments": {"text": "p8 restart probe"}},
                },
            )
            response.raise_for_status()
            turn_id = response.json()["turn_id"]
            await asyncio.sleep(0.15)
            before = (await client.get(
                f"/api/learning/workspace/runtime/turns/{turn_id}", headers=headers(student_id),
            )).json()
        first.stop()
        started = time.perf_counter()
        await second.start()
        async with httpx.AsyncClient(base_url=second.base_url, trust_env=False, timeout=30) as client:
            after = await wait_turn(client, student_id, turn_id, 30)
        return {
            "turn_id": turn_id,
            "status_before_restart": before.get("status"),
            "status_after_restart": after.get("status"),
            "recovery_ms": round((time.perf_counter() - started) * 1000, 2),
        }
    finally:
        first.stop()
        second.stop()


async def drain_phase(port: int, database_url: str, log_dir: Path, student_id: int) -> dict:
    backend = Backend(port, database_url, log_dir / "drain.log", worker=True, drain=True)
    try:
        await backend.start()
        async with httpx.AsyncClient(base_url=backend.base_url, trust_env=False, timeout=10) as client:
            health = await client.get("/health")
            response = await client.post(
                "/api/learning/workspace/runtime/turns",
                headers=headers(student_id),
                json={
                    "request_id": f"p8-drain-{uuid4().hex[:16]}",
                    "course_id": 1,
                    "message": "p8 drain probe",
                    "command": {"kind": "note", "arguments": {"text": "p8 drain probe"}},
                },
            )
        body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
        detail = body.get("detail") if isinstance(body, dict) else None
        return {
            "health_status": health.status_code,
            "new_turn_status": response.status_code,
            "error_code": detail.get("code") if isinstance(detail, dict) else None,
        }
    finally:
        backend.stop()


async def main() -> None:
    parser = argparse.ArgumentParser(description="P8 隔离库部署探针")
    parser.add_argument("--database-url", default="postgresql+asyncpg://chuma:chuma@localhost:5432/chuma_p4_verify")
    parser.add_argument("--port", type=int, default=8017)
    parser.add_argument("--requests", type=int, default=30)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--students", type=int, default=3, help="并发探针使用的隔离学生数（每个独立会话）")
    parser.add_argument("--turn-timeout", type=float, default=120, help="单回合等待终态秒数；同会话串行时需覆盖排队")
    parser.add_argument("--output", type=Path, default=ROOT.parent / "docs/engineering/p8/deployment-probe-2026-11-22.json")
    parser.add_argument("--keep-student", action="store_true")
    args = parser.parse_args()

    name = database_name(args.database_url)
    if name in ("chuma", "postgres", "template0", "template1"):
        raise SystemExit("拒绝在业务库/系统库上运行 P8 探针；请使用隔离库")
    dsn = asyncpg_url(args.database_url)
    log_dir = ROOT.parent / "_dbbackup/p8"
    log_dir.mkdir(parents=True, exist_ok=True)
    student_ids = [await create_probe_student(dsn) for _ in range(max(1, args.students))]
    student_id = student_ids[0]
    result: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "database": name,
        "student_id": student_id,
        "student_ids": student_ids,
        "students": len(student_ids),
        "requests": args.requests,
        "concurrency": args.concurrency,
        "turn_timeout_s": args.turn_timeout,
        "model_calls": 0,
        "estimated_cost_usd": 0.0,
        "layers": {},
        "limits": [
            "隔离 PostgreSQL + 本机 backend 进程，不是目标生产部署",
            "测试替身/确定性 note 动作，不调用真实模型",
            f"负载使用 {len(student_ids)} 个隔离学生会话；受理延迟仍包含各自会话行锁排队，不代表目标部署总吞吐",
            "未覆盖真实手机、跨设备、长时间多实例和真实学生数据",
        ],
    }
    backend = Backend(args.port, args.database_url, log_dir / "probe-main.log", worker=True)
    try:
        await backend.start()
        result["startup_ms"] = round((time.perf_counter() - backend.started_at) * 1000, 2)
        server_pid = await asyncio.to_thread(listening_pid, args.port) or backend.proc.pid
        result["server_pid"] = server_pid
        result["rss_mb_start"] = (await asyncio.to_thread(rss_mb, server_pid))
        result["layers"]["load"] = await load_phase(
            backend, student_ids, args.requests, args.concurrency, args.turn_timeout,
        )
        result["layers"]["events"] = await event_phase(backend, result["layers"]["load"]["turn_refs"])
        result["rss_mb_end"] = (await asyncio.to_thread(rss_mb, server_pid))
        result["rss_mb_peak"] = max(backend.rss_samples) if backend.rss_samples else result["rss_mb_end"]
    finally:
        backend.stop()
    result["layers"]["restart"] = await restart_phase(args.port, args.database_url, log_dir, student_id)
    result["layers"]["drain"] = await drain_phase(args.port, args.database_url, log_dir, student_id)
    if not args.keep_student:
        for probe_id in student_ids:
            await cleanup_probe_student(dsn, probe_id)
        result["student_cleaned"] = True
    else:
        result["student_cleaned"] = False
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown = args.output.with_suffix(".md")
    load = result["layers"]["load"]
    lines = [
        "# P8/A802 部署探针结果",
        "",
        f"> 类型：验收 | 创建：2026-11-22 | 更新：2026-11-22 | 负责人：实施 AI Agent",
        f"> 生成：{result['generated_at']} | 隔离库：`{name}` | 请求：{args.requests} | 并发：{args.concurrency} | 学生：{len(student_ids)}",
        "",
        "## 负载",
        "",
        f"- 受理延迟：p50 {load['accept_latency_ms']['p50']} ms / p95 {load['accept_latency_ms']['p95']} ms；"
        f"完成延迟：p50 {load['completion_latency_ms']['p50']} ms / p95 {load['completion_latency_ms']['p95']} ms；"
        f"错误 {load['error_count']}（{load['error_rate']:.2%}）；DB 连接峰值 {load['db_connections_peak']}",
        f"- 真实模型调用 {result['model_calls']} 次，估算费用 {result['estimated_cost_usd']} USD",
        f"- 进程 RSS：启动 {result.get('rss_mb_start')} MB / 峰值 {result.get('rss_mb_peak')} MB / 结束 {result.get('rss_mb_end')} MB",
        "",
        "## 事件与恢复",
        "",
        f"- 事件页：{result['layers']['events'].get('event_count')} 条，{result['layers']['events'].get('full_page_ms')} ms；"
        f"增量 {result['layers']['events'].get('incremental_ms')} ms；SSE 首事件 {result['layers']['events'].get('sse_first_event_ms')} ms",
        f"- 重启恢复：{result['layers']['restart'].get('status_before_restart')} → "
        f"{result['layers']['restart'].get('status_after_restart')}，{result['layers']['restart'].get('recovery_ms')} ms",
        f"- 排空：健康检查 {result['layers']['drain'].get('health_status')}，新回合 "
        f"{result['layers']['drain'].get('new_turn_status')}（{result['layers']['drain'].get('error_code')}）",
        "",
        "## 未覆盖边界",
        "",
        *[f"- {item}" for item in result["limits"]],
        "",
    ]
    markdown.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "markdown": str(markdown),
        "load": load,
        "events": result["layers"]["events"],
        "restart": result["layers"]["restart"],
        "drain": result["layers"]["drain"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
