"""生成式 UI 宿主无模型联调：workspace-host / diagnosis-host / wrong-host / material-host。

只在一个一次性 PostgreSQL 16 容器和本机回环端口中运行。所有数据库会话在导入
应用模块前绑定到临时库；不启动 Agent、不消费任务队列、不读取外部配置，也不发起
任何模型或外部服务调用。真实页面、真实路由和真实登录仍由前端浏览器执行。
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import socket
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

HOST_KINDS = ("workspace-host", "diagnosis-host", "wrong-host", "material-host")
_ENTRY_ORDER = ("workspace", "wrong", "diagnosis", "material")
_SHA = re.compile(r"^[0-9a-f]{7,64}$")


def candidate_sha() -> str | None:
    """只读取候选提交号，不读取分支名、远端或工作区内容。"""
    env = os.environ.get("VISUAL_CANDIDATE_SHA", "").strip().lower()
    if _SHA.match(env):
        return env
    try:
        root = Path(__file__).resolve().parents[3]
        value = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL, text=True, timeout=10,
        ).strip().lower()
    except (OSError, subprocess.SubprocessError):
        return None
    return value if _SHA.match(value) else None


def write_batch_manifest(evidence: Path, kinds, *, level_by_kind, params, versions=None):
    """写出脱敏批次清单：候选 SHA、入口层级、版本与运行参数白名单。"""
    sha = candidate_sha()
    if sha is None:
        return None
    entries = []
    for kind in _ENTRY_ORDER:
        if kind not in kinds:
            continue
        level = level_by_kind.get(kind, "route")
        if level not in ("route", "component"):
            raise ValueError("入口层级非法")
        entries.append({"kind": kind, "level": level})
    manifest = {
        "schema": "visual_batch_manifest.v1",
        "candidate_sha": sha,
        "entries": entries,
        "versions": versions or {"runtime_version": "2"},
        "params": params,
    }
    (evidence / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False) + "\n", encoding="utf8",
    )
    return manifest
SOURCE_OF = {
    "workspace-host": "workspace",
    "diagnosis-host": "diagnosis",
    "wrong-host": "wrong",
    "material-host": "material",
}
EMAIL_PRIMARY = "lab@example.org"
EMAIL_SECONDARY = "lab2@example.org"

# 与 frontend ledger 证据目录中的合成文本保持一致；不含真实学生内容。
SYNTHETIC = {
    "course_id": 1,
    "graph_id": 1,
    "node_uid": "00000000-0000-4000-8000-000000000001",
    "node_name": "栈",
    "conversation_id": "chat-nav-1",
    "conversation_title": "共享栈导航对话",
    "turn_id": "turn-nav-1",
    "turn_message": "给我演示一下双向栈。",
    "turn_reply": "这是双向栈实验。",
    "run_goal": "共享栈导航任务",
    "diagnosis_summary": "入栈边界错误",
    "wrong_stem": "空队列依次入队7、8",
    "material_filename": "队列笔记",
    "material_text": "队列先进先出。依次入队7、8，再出队一次，剩余8。",
    "state_schema": "runtime.host.v1",
    "artifact_html": (
        "<div><p>实验计数：<span id=\"label\">0</span></p>"
        "<button id=\"inc\" type=\"button\">加一</button>"
        "<output id=\"ack\" role=\"status\"></output></div>"
        "<script>let count=0;const label=document.getElementById('label');"
        "const ack=document.getElementById('ack');const render=()=>{label.textContent=String(count)};"
        "document.getElementById('inc').onclick=()=>{count+=1;render();LearningUI.stateChanged({count})};"
        "LearningUI.on('restore',snapshot=>{count=Number(snapshot&&snapshot.count)||0;render()});"
        "LearningUI.on('saveAck',payload=>{ack.textContent='saved:r'+payload.revision});"
        "render();ack.dataset.ready='1';</script>"
    ),
}


def normalize_kinds(kinds):
    """校验宿主模式参数：非空、不重复、只允许登记的四种宿主模式。"""
    values = list(kinds)
    if not values:
        raise ValueError("请指定至少一个宿主模式")
    if len(values) != len(set(values)):
        raise ValueError("宿主模式不能重复")
    unknown = set(values) - set(HOST_KINDS)
    if unknown:
        raise ValueError("未知宿主模式: " + ",".join(sorted(unknown)))
    return values


def model_free_environment(url: str) -> dict[str, str]:
    """无模型运行配置：数据库只指向传入的临时库，模型和 AI 地址全部落在回环不可达端口。"""
    parsed = urlparse(url)
    if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("临时数据库必须位于回环地址")
    return {
        "DEBUG": "false",
        "DATABASE_URL": url,
        "TEACHING_RUNTIME_GENERATED_VISUALS": "on",
        "TEACHING_RUNTIME_GENERATED_VISUAL_AUTO_ENABLED": "true",
        "AGENTARTS_WORKSPACE_RUNTIME": "false",
        "AI_SERVICE_URL": "http://127.0.0.1:1",
        "AI_SERVICE_TOKEN": secrets.token_hex(32),
        "PLANNING_AGENT_URL": "http://127.0.0.1:1",
        "PLANNING_SERVICE_TOKEN": secrets.token_hex(32),
        "SERVICE_TOKEN": secrets.token_hex(32),
        "JWT_SECRET_KEY": secrets.token_hex(32),
    }


def summarize_jobs(rows) -> list[dict]:
    """只输出任务来源、模式、状态和槽位数量，不输出模型原文或凭据。"""
    result = []
    for job in rows:
        payload = job.payload or {}
        source = payload.get("source") or {}
        result.append({
            "job": job.id,
            "status": job.status,
            "mode": payload.get("mode"),
            "request_id": job.request_id,
            "source_kind": source.get("kind"),
            "source_id": source.get("id"),
            "slot_count": len(job.slots or []),
        })
    return result


def host_invariants(kinds, jobs, apps, versions, primary_id, secondary_id) -> list[str]:
    """返回宿主联调不变量失败项；空列表表示通过。"""
    failures = []
    job_rows = summarize_jobs(jobs)
    by_kind = {}
    for row in job_rows:
        by_kind.setdefault(row["source_kind"], []).append(row)

    if "workspace-host" in kinds and by_kind.get("workspace"):
        failures.append("工作台宿主不应产生生成任务")
    if "wrong-host" in kinds and by_kind.get("wrong"):
        failures.append("错题宿主不应产生生成任务")
    if "material-host" in kinds and by_kind.get("material"):
        failures.append("资料宿主不应产生生成任务")

    diagnosis_jobs = by_kind.get("diagnosis", [])
    if len(diagnosis_jobs) > 1:
        failures.append("诊断宿主重复提交主动实验")
    for row in diagnosis_jobs:
        if row["status"] != "accepted" or row["slot_count"] != 0:
            failures.append("诊断主动实验在无模型预检中被消费或发布")

    for row in job_rows:
        if row["source_kind"] == "diagnosis" and row["status"] in ("ready", "failed", "degraded"):
            failures.append("诊断任务未经模型却进入终态")

    for app in apps:
        if int(app.stu_id) != int(primary_id):
            failures.append("主账号之外存在实验应用")
            break
    for version in versions:
        if int(version.stu_id) != int(primary_id):
            failures.append("主账号之外存在实验版本")
            break

    if secondary_id is not None:
        if any(int(app.stu_id) == int(secondary_id) for app in apps):
            failures.append("第二账号读取到主账号实验")
        if any(int(version.stu_id) == int(secondary_id) for version in versions):
            failures.append("第二账号读取到主账号版本")

    return failures


def _docker(*args, check=True):
    return subprocess.run(["docker", *args], check=check, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True)


def start_postgres():
    """启动只用于本批的一次性 PostgreSQL 16.2 容器，返回容器 id 与回环连接串。"""
    password = secrets.token_hex(24)
    cid = subprocess.check_output([
        "docker", "run", "--pull=never", "--rm", "-d", "--tmpfs", "/var/lib/postgresql/data",
        "-p", "127.0.0.1::5432", "-e", "POSTGRES_PASSWORD", "postgres:16.2",
    ], env=dict(os.environ, POSTGRES_PASSWORD=password), text=True).strip()
    try:
        address = subprocess.check_output(["docker", "port", cid, "5432/tcp"], text=True).strip()
        if not address.startswith("127.0.0.1:") or not address.split(":")[1].isdigit():
            raise RuntimeError("临时数据库端口绑定异常")
        for _ in range(60):
            if _docker("exec", cid, "pg_isready", "-h", "127.0.0.1", "-U", "postgres",
                       check=False).returncode == 0:
                break
            time.sleep(1)
        else:
            raise TimeoutError("临时数据库未就绪")
        return cid, f"postgresql+asyncpg://postgres:{password}@{address}/postgres"
    except Exception:
        subprocess.run(["docker", "stop", "-t", "3", cid], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        raise


def stop_postgres(cid):
    subprocess.run(["docker", "stop", "-t", "3", cid], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


async def _register(session):
    from app.schemas.auth import StudentRegisterRequest
    from app.services.auth_service import AuthService

    password = secrets.token_hex(18)
    async with session() as db:
        primary = await AuthService().register_student(StudentRegisterRequest(
            stu_email=EMAIL_PRIMARY, stu_name="宿主联调一", stu_pwd=password), db)
    async with session() as db:
        secondary = await AuthService().register_student(StudentRegisterRequest(
            stu_email=EMAIL_SECONDARY, stu_name="宿主联调二", stu_pwd=password), db)
    return primary.stu_id, secondary.stu_id, password


def _artifact():
    return {"runtime_version": "2", "state_schema": SYNTHETIC["state_schema"],
            "html": SYNTHETIC["artifact_html"]}


async def _seed(session, kinds, uid):
    from app.models.consolidation import UserPreference
    from app.models.course import Course
    from app.models.exercise_record import ExerciseRecord
    from app.models.kg_graph import KgGraph
    from app.models.learning_run import (
        LearningActivity, LearningAttempt, LearningCatalog, LearningDiagnosis, LearningResource,
        LearningRun, LearningTopic,
    )
    from app.models.question import Question
    from app.models.source_document import SourceDocument
    from app.models.teaching_runtime import LearningConversation, LearningTurn
    from app.models.visual_apps import App, Version
    from app.services import visual_store

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    node_uid = SYNTHETIC["node_uid"]
    async with session.begin() as db:
        # 显式按外键顺序落库：图 → 课程 → 专题容器 → 其余业务行。
        db.add(KgGraph(id=SYNTHETIC["graph_id"], owner_id=uid, is_public=True,
                       graph_name="probe_nav", original_filename="probe.md", status="completed", scope="base"))
        await db.flush()
        db.add(Course(course_id=SYNTHETIC["course_id"], owner_id=uid, is_public=True,
                      course_name="数据结构", kg_id=SYNTHETIC["graph_id"]))
        await db.flush()
        db.add(LearningCatalog(course_id=SYNTHETIC["course_id"], kg_id=SYNTHETIC["graph_id"],
                               node_name=SYNTHETIC["node_name"], node_uid=node_uid, revision=1))
        await db.flush()
        db.add(LearningTopic(course_id=SYNTHETIC["course_id"], scope="stack.lifo",
                             kg_id=SYNTHETIC["graph_id"], node_name=SYNTHETIC["node_name"],
                             node_uid=node_uid, revision=1))
        db.add(UserPreference(stu_id=uid, process_recording_enabled=True))

        if "workspace-host" in kinds:
            db.add(LearningConversation(id=SYNTHETIC["conversation_id"], stu_id=uid,
                                        course_id=SYNTHETIC["course_id"],
                                        title=SYNTHETIC["conversation_title"], revision=10))
            db.add(LearningTurn(
                id=SYNTHETIC["turn_id"], stu_id=uid, conversation_id=SYNTHETIC["conversation_id"],
                request_id="ask-1", payload_hash="a" * 64, status="finished", revision=1,
                input={"message": SYNTHETIC["turn_message"], "course_id": SYNTHETIC["course_id"]},
                result={"response_text": SYNTHETIC["turn_reply"]},
            ))

        if "wrong-host" in kinds:
            db.add(Question(question_id=1, owner_id=uid, is_public=False, course_id=SYNTHETIC["course_id"],
                            question_type="填空题", question_difficulty=1, kg_node_name="队列",
                            kg_node_uid=node_uid, question_answer="8",
                            question_description="空队列依次入队7、8，再出队一次，剩余哪个元素？",
                            question_explanation=SYNTHETIC["material_text"]))
            await db.flush()
            db.add(ExerciseRecord(do_id=1, stu_id=uid, question_id=1, course_id=SYNTHETIC["course_id"],
                                  question_type="填空题", question_difficulty=1, kg_node_name="队列",
                                  kg_node_uid=node_uid, do_score=0, do_isTrue=False, do_stu_answer="7"))

        if "material-host" in kinds:
            db.add(SourceDocument(id=1, owner_id=uid, kg_graph_id=SYNTHETIC["graph_id"],
                                  filename=SYNTHETIC["material_filename"], content=SYNTHETIC["material_text"]))

        if "diagnosis-host" in kinds:
            resource = LearningResource(
                id="res-host-1", course_id=SYNTHETIC["course_id"], code="host-q1",
                title="栈的次序练习", kind="question", scope="stack.lifo",
                content={"question_description": "共享栈先入后出练习", "question_options": ["A. 1", "B. 2"],
                         "question_answer": "A", "question_type": "single_choice",
                         "question_explanation": "先核对入栈边界。"},
                modes=["practice"], difficulty=1, estimated_minutes=3, reviewed=True,
                review_source="宿主合成审核", version="pending",
            )
            resource.version = visual_store_regression_version(resource)
            db.add(resource)
            await db.flush()
            db.add(LearningRun(
                id="run-host-1", stu_id=uid, course_id=SYNTHETIC["course_id"],
                goal=SYNTHETIC["run_goal"], scope="stack.lifo", minutes=10,
                status="active", phase="practice", kg_id=SYNTHETIC["graph_id"],
                node_name=SYNTHETIC["node_name"], node_uid=node_uid,
                planning_requests=0, gaps=[], planning_input={},
            ))
            await db.flush()
            db.add(LearningActivity(
                id="act-host-1", stu_id=uid, run_id="run-host-1", position=1,
                resource_id="res-host-1", resource_version=resource.version,
                mode="practice", status="in_progress",
            ))
            await db.flush()
            db.add(LearningAttempt(
                id="attempt-host-1", stu_id=uid, run_id="run-host-1", activity_id="act-host-1",
                resource_id="res-host-1", resource_version=resource.version,
                answer="B", correct=False, score=0, assisted=False, status="synced",
                effects={"answer_saved": "success", "mastery": "success"},
                submitted_at=now,
            ))
            await db.flush()
            db.add(LearningDiagnosis(
                id="diag-host-1", stu_id=uid, run_id="run-host-1", attempt_id="attempt-host-1",
                status="completed", evidence_digest="b" * 64, started_at=now, finished_at=now,
                result={"summary": SYNTHETIC["diagnosis_summary"],
                        "observations": [{"evidence_id": "e1", "answer": "B", "reference_answer": "A",
                                          "correct": False, "assisted": False}],
                        "hypotheses": [], "verification_needs": [],
                        "suggestion": "先核对入栈边界", "model": "synthetic"},
            ))

        for kind, source_id, title in (
            ("workspace", SYNTHETIC["turn_id"], "双向栈实验"),
            ("wrong", "1", "错题对照实验"),
            ("material", "1", "资料交互实验"),
        ):
            if f"{kind}-host" not in kinds:
                continue
            app = App(id=f"app-{kind}-host", stu_id=uid, source={"kind": kind, "id": source_id},
                      head=1, updated=time.time())
            artifact = _artifact()
            db.add(app)
            db.add(Version(
                app_id=app.id, version=1, stu_id=uid, title=title, instruction="宿主联调合成版本",
                artifact=artifact, digest=visual_store.digest(artifact),
                verification={"tested": ["计数与恢复"], "checks": [], "data_policy": "illustrative"},
                created=time.time(),
                state={"schema": SYNTHETIC["state_schema"], "revision": 0, "last_seq": 0,
                       "snapshot": {"count": 0}},
            ))


def visual_store_regression_version(resource):
    from app.services.learning_catalog import resource_version
    return resource_version(resource)


async def _collect(session):
    from sqlalchemy import select
    from app.models.learning_run import LearningDiagnosis, LearningRun
    from app.models.visual_apps import App, Job, Version

    async with session() as db:
        jobs = (await db.scalars(select(Job).order_by(Job.created))).all()
        apps = (await db.scalars(select(App))).all()
        versions = (await db.scalars(select(Version))).all()
        runs = (await db.scalars(select(LearningRun))).all()
        diagnoses = (await db.scalars(select(LearningDiagnosis))).all()
    return jobs, apps, versions, runs, diagnoses


def _pick_routes(router, spec):
    from fastapi import APIRouter

    selected = APIRouter()
    for route in router.routes:
        if route.path in spec and route.methods == spec[route.path]:
            selected.routes.append(route)
    if len(selected.routes) != len(spec):
        raise RuntimeError("必要路由未全部找到")
    return selected


def build_app(session):
    from fastapi import Depends, FastAPI
    from app.api import (
        auth, consolidation, insights, knowledge, learning_evidence, learning_personalization,
        learning_runs, materials, ocr_gateway, operation, practice, study_plan, teaching_runtime,
        visual_apps,
    )
    from app.core.account_scope import account_scope, install_account_filters

    install_account_filters()
    app = FastAPI()
    app.include_router(_pick_routes(auth.router, {"/login": {"POST"}, "/me": {"GET"}}), prefix="/api/auth")

    read_only = [
        (consolidation.router, "/api", {"/preferences": {"GET"}}),
        (practice.router, "/api/practice", {
            "/courses": {"GET"}, "/question-status": {"GET"}, "/wrong-records/grouped": {"GET"},
        }),
        (operation.router, "/api/operation", {"/status": {"GET"}}),
        (knowledge.router, "/api/knowledge", {"/graphs": {"GET"}}),
        (materials.router, "/api/materials", {
            "": {"GET"}, "/attachments": {"GET"}, "/{material_id}": {"GET"},
        }),
        (insights.router, "/api", {"/learning/calendar": {"GET"}, "/learning/weekly": {"GET"}}),
        (learning_personalization.router, "/api", {
            "/learning/learning-spine": {"GET"}, "/learning/reflections": {"GET"},
        }),
        (learning_evidence.router, "/api", {"/learning/evidence/snapshot": {"GET"}}),
        (study_plan.router, "/api/learning", {
            "/courses/status": {"POST"}, "/study-plans/current": {"GET"},
        }),
        (learning_runs.router, "/api/learning", {
            "/catalogs": {"GET"}, "/runs": {"GET"}, "/runs/{run_id}": {"GET"},
        }),
        (teaching_runtime.router, "/api/learning", {
            "/workspace/runtime/conversations": {"GET"},
            "/workspace/runtime/conversations/{conversation_id}": {"GET"},
            "/workspace/runtime/turns": {"GET"},
            "/workspace/runtime/turns/{turn_id}": {"GET"},
            "/workspace/runtime/rollout": {"GET"},
            "/workspace/runtime/capabilities": {"GET"},
        }),
    ]
    for router, prefix, spec in read_only:
        app.include_router(_pick_routes(router, spec), prefix=prefix,
                           dependencies=[Depends(account_scope)])
    app.include_router(_pick_routes(ocr_gateway.router, {"/limits": {"GET"}}), prefix="/api/ocr",
                       dependencies=[Depends(account_scope)])

    # 实验接口只开放宿主定位和“诊断主动触发观察”所需的方法；不启动消费者。
    from fastapi import APIRouter
    selected = APIRouter(dependencies=[Depends(visual_apps.enabled)])
    visual_routes = {
        "/preferences": {"GET"}, "/jobs": {"POST"}, "/jobs/{jid}": {"GET"},
        "": {"GET"}, "/{aid}/versions": {"GET"}, "/{aid}/versions/{n}": {"GET"},
    }
    for route in visual_apps.router.routes:
        if route.path in visual_routes and route.methods == visual_routes[route.path]:
            selected.routes.append(route)
    if len(selected.routes) != len(visual_routes):
        raise RuntimeError("实验必要路由未全部找到")
    app.include_router(selected, prefix="/api/visual-apps", dependencies=[Depends(account_scope)])
    return app


async def _serve(app):
    import uvicorn

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.setblocking(False)
    port = sock.getsockname()[1]
    config = uvicorn.Config(app, access_log=False, log_level="warning")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve(sockets=[sock]))
    while not server.started:
        if task.done():
            exc = task.exception()
            raise RuntimeError("独立后端启动失败") from exc
        await asyncio.sleep(0.05)
    return server, task, port, sock


async def _run_browser(port, evidence, kinds, password):
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "PATH", "SYSTEMROOT", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP",
        "COMSPEC", "PATHEXT", "PROGRAMFILES", "PROGRAMFILES(X86)", "WINDIR", "HOMEDRIVE", "HOMEPATH",
    }}
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    proc = await asyncio.create_subprocess_exec(
        "node", "src/features/visual-apps/__tests__/liveEntries.browser.mjs",
        str(port), str(evidence), *kinds,
        env=env, cwd=frontend, stdin=asyncio.subprocess.PIPE,
    )
    await proc.communicate(password.encode())
    return proc.returncode


def _append(path: Path, row: dict):
    with path.open("a", encoding="utf8") as out:
        print(json.dumps(row, ensure_ascii=False), file=out)


async def exercise(url, kinds, evidence):
    os.environ["DATABASE_URL"] = url
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import settings
    from app.core.database import Base
    import app.models  # noqa: F401  注册业务 ORM 表到临时库
    import app.models.document_chunk  # noqa: F401
    import app.models.operation  # noqa: F401
    import app.models.visual_apps  # noqa: F401

    if str(settings.DATABASE_URL) != url:
        raise RuntimeError("应用数据库未绑定本次临时实例，已停止")
    engine = create_async_engine(url)
    session = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        uid, secondary_id, password = await _register(session)
        from app.services import visual_store
        visual_store.async_session = session
        await _seed(session, kinds, uid)

        app = build_app(session)
        server, task, port, sock = await _serve(app)
        try:
            print("宿主联调后端", port, flush=True)
            code = await _run_browser(port, evidence, kinds, password)
            jobs, apps, versions, runs, diagnoses = await _collect(session)
            failures = host_invariants(kinds, jobs, apps, versions, uid, secondary_id)
            if any(int(run.stu_id) == int(secondary_id) for run in runs):
                failures.append("第二账号读取到主账号任务")
            if any(int(row.stu_id) == int(secondary_id) for row in diagnoses):
                failures.append("第二账号读取到主账号诊断")
            _append(evidence / "host.jsonl", {
                "kinds": kinds,
                "primary": int(uid),
                "secondary": int(secondary_id),
                "jobs": summarize_jobs(jobs),
                "apps": [{"id": a.id, "stu_id": int(a.stu_id), "source": a.source, "head": a.head} for a in apps],
                "versions": [{"app_id": v.app_id, "version": v.version, "stu_id": int(v.stu_id)} for v in versions],
                "runs": [{"id": r.id, "stu_id": int(r.stu_id), "status": r.status} for r in runs],
                "diagnoses": [{"id": d.id, "stu_id": int(d.stu_id), "status": d.status} for d in diagnoses],
                "failures": failures,
            })
            if code:
                raise RuntimeError("宿主浏览器联调未全部通过")
            if failures:
                raise RuntimeError("宿主数据不变量失败: " + "; ".join(failures))
        finally:
            server.should_exit = True
            await task
            sock.close()
    finally:
        await engine.dispose()


def main(kinds=None):
    if not __debug__:
        raise RuntimeError("宿主联调需要启用断言")
    values = normalize_kinds(kinds if kinds is not None else os.environ.get("VISUAL_ENTRIES", "").split(","))
    evidence = Path(os.environ["VISUAL_EVIDENCE"]).resolve(strict=True)
    if not evidence.is_dir() or any(evidence.glob("*.jsonl")) or any(evidence.glob("*.png")):
        raise ValueError("请为本批指定新的空证据目录")
    write_batch_manifest(
        evidence,
        [SOURCE_OF[kind] for kind in values],
        level_by_kind={kind: "route" for kind in _ENTRY_ORDER},
        params={
            "browser": "chrome", "viewport": "1366x900,390x900",
            "isolation": "temp-postgres-tmpfs", "agent_mode": "model_free",
        },
        versions={"runtime_version": "2"},
    )
    cid, url = start_postgres()
    try:
        os.environ.update(model_free_environment(url))
        asyncio.run(exercise(url, values, evidence))
    finally:
        stop_postgres(cid)
