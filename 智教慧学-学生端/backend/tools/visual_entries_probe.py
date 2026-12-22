"""四来源隔离联调。只在显式指定本机 Agent 和证据目录后执行。"""
import asyncio
import json
import traceback
import os
import secrets
import socket
from datetime import datetime
from pathlib import Path

import uvicorn
from dotenv import dotenv_values
from fastapi import APIRouter, Depends, FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateTable

BUDGET_NUMBER_FIELDS = (
    "calls_used", "tokens_used", "uncertain_tokens", "reserved_tokens",
    "estimate_tokens", "reserve_tokens", "calls_left", "tokens_left", "seconds_left",
)


def budget_record(source, edit, event):
    """只保留固定阶段、限制原因和有界数值，不写原文、路径或标识。"""
    if not isinstance(event, dict):
        return None
    entry = {"source": source, "edit": bool(edit)}
    for key in ("phase", "reason"):
        value = event.get(key)
        if isinstance(value, str) and len(value) <= 48:
            entry[key] = value
    for key in BUDGET_NUMBER_FIELDS:
        value = event.get(key)
        if type(value) is int and 0 <= value <= 100_000_000:
            entry[key] = value
    return entry


async def exercise(url):
    # 所有应用模块必须在临时库地址写入环境后再导入，避免默认业务库连接或会话残留。
    os.environ["DATABASE_URL"] = url
    from tools.visual_postgres_probe import migrate
    from app.api import (
        auth, consolidation, insights, knowledge, learning_evidence, learning_personalization,
        learning_runs, materials, ocr_gateway, operation, practice, study_plan,
        teaching_runtime, visual_apps,
    )
    from app.core import database as database_module
    from app.core.account_scope import account_scope, install_account_filters
    from app.core.config import settings
    from app.core.database import Base
    import app.models  # noqa: F401  注册业务表到临时库
    import app.models.document_chunk  # noqa: F401
    import app.models.operation  # noqa: F401
    import app.models.visual_apps  # noqa: F401
    from app.models.consolidation import UserPreference
    from app.models.course import Course
    from app.models.exercise_record import ExerciseRecord
    from app.models.kg_graph import KgGraph
    from app.models.learning_run import (
        LearningActivity, LearningAttempt, LearningCatalog, LearningDiagnosis,
        LearningResource, LearningRun, LearningTopic,
    )
    from app.models.operation import OperationQuestion, OperationRecord
    from app.models.personal_attachment import PersonalKgAttachment
    from app.models.question import Question
    from app.models.source_document import SourceDocument
    from app.models.study_time import StudyTimeLog
    from app.models.teaching_runtime import LearningConversation, LearningTurn
    from app.models.user import Student
    from app.models.visual_apps import Preference
    from app.schemas.auth import StudentRegisterRequest
    from app.services import visual_pipeline, visual_store
    from app.services.auth_service import AuthService
    from app.services.learning_catalog import resource_version

    if str(settings.DATABASE_URL) != url:
        raise RuntimeError("应用数据库未绑定本次临时实例，已停止")
    engine = create_async_engine(url)
    session = async_sessionmaker(engine, expire_on_commit=False)
    visual_store.async_session = session
    knowledge.async_session = session
    database_module.async_session = session
    if hasattr(teaching_runtime, "async_session"):
        teaching_runtime.async_session = session
    async with engine.begin() as conn:
        await conn.run_sync(migrate, "upgrade")
        await conn.run_sync(Base.metadata.create_all)

    password = secrets.token_hex(16)
    node_uid = "00000000-0000-4000-8000-000000000001"
    now = datetime.now()
    async with session() as db:
        student = await AuthService().register_student(StudentRegisterRequest(
            stu_email="lab@example.org", stu_name="联调学生", stu_pwd=password), db)
        uid = student.stu_id
        text = "队列先进先出。依次入队7、8，再出队一次，剩余8。"
        resource = LearningResource(
            id="res-1", course_id=1, code="probe-q1", title="队列出队练习", kind="question",
            scope="stack.lifo",
            content={"question_description": "空队列依次入队7、8，再出队一次，剩余哪个元素？",
                     "question_options": ["A. 7", "B. 8"], "question_answer": "B",
                     "question_type": "single_choice", "question_explanation": text},
            modes=["practice"], difficulty=1, estimated_minutes=3, reviewed=True,
            review_source="联调合成审核", version="pending",
        )
        resource.version = resource_version(resource)
        db.add(KgGraph(id=1, owner_id=uid, is_public=True, graph_name="probe", original_filename="probe.md",
                       status="completed", scope="base"))
        await db.flush()
        db.add(Course(course_id=1, owner_id=uid, is_public=True, course_name="数据结构", kg_id=1))
        await db.flush()
        db.add_all([
            LearningCatalog(course_id=1, kg_id=1, node_name="队列", node_uid=node_uid, revision=1),
            LearningTopic(course_id=1, scope="stack.lifo", kg_id=1, node_name="队列",
                          node_uid=node_uid, revision=1),
            LearningConversation(id="chat-probe-1", stu_id=uid, course_id=1,
                                 title="队列对话", revision=1),
            SourceDocument(id=1, owner_id=uid, kg_graph_id=1, filename="队列笔记", content=text),
            LearningTurn(id="turn-1", stu_id=uid, conversation_id="chat-probe-1", request_id="ask-1",
                         payload_hash="a"*64, status="finished", revision=1,
                         input={"message": "演示队列的先进先出操作。", "course_id": 1},
                         result={"response_text": "队列先进先出互动实验。"}),
            Question(question_id=1, owner_id=uid, course_id=1, question_type="填空题",
                     question_difficulty=1, kg_node_name="队列", question_answer="8",
                     question_description="空队列依次入队7、8，再出队一次，剩余哪个元素？",
                     question_explanation=text),
            LearningRun(id="run-1", stu_id=uid, course_id=1, kg_id=1, node_uid=node_uid, node_name="队列",
                        status="active", phase="practice", scope="stack.lifo", minutes=10, goal="理解先进先出",
                        planning_requests=0, gaps=[], planning_input={}),
        ])
        await db.flush()
        db.add(ExerciseRecord(do_id=1, stu_id=uid, question_id=1, course_id=1, question_type="填空题",
                              question_difficulty=1, kg_node_name="队列", do_score=0, do_isTrue=False, do_stu_answer="7"))
        await db.flush()
        db.add(resource)
        await db.flush()
        db.add(LearningActivity(id="act-1", stu_id=uid, run_id="run-1", position=1,
                                resource_id="res-1", resource_version=resource.version,
                                mode="practice", status="in_progress"))
        await db.flush()
        db.add(LearningAttempt(id="attempt-1", stu_id=uid, run_id="run-1", activity_id="act-1",
                               resource_id="res-1", resource_version=resource.version,
                               answer="7", correct=False, score=0, assisted=False, status="synced",
                               effects={"answer_saved": "success", "mastery": "success"},
                               submitted_at=now))
        await db.flush()
        db.add_all([
            LearningDiagnosis(id="diag-1", run_id="run-1", attempt_id="attempt-1", stu_id=uid,
                              status="completed", evidence_digest="b"*64,
                              started_at=now, finished_at=now,
                              result={"summary": "混淆出队方向",
                                      "observations": [{
                                          "evidence_id": "e1", "answer": "7",
                                          "reference_answer": "8", "correct": False, "assisted": False,
                                      }],
                                      "hypotheses": [], "verification_needs": ["核对出队方向"],
                                      "suggestion": "先核对队首出队规则", "model": "synthetic"}),
            # 真实诊断页面默认智能触发；本批显式生成，避免进入页面自动提交与显式新建重复。
            Preference(stu_id=uid, settings={
                "trigger": "explicit", "complexity": "standard",
                "motion": "normal", "layout": "auto", "code": "auto",
            }),
        ])
        await db.commit()
        from app.services.visual_sources import resolve
        for kind, key in (("workspace", "turn-1"), ("wrong", "1"), ("diagnosis", "diag-1"), ("material", "1")):
            item = await resolve(db, uid, {"kind": kind, "id": key})
            assert item["context"] and not item["pending"]
            print(kind, "来源就绪", flush=True)

    if os.environ["VISUAL_ENTRIES"] == "preflight":
        await engine.dispose()
        return

    async def database():
        async with session() as db:
            yield db

    # 在真实流水线外只记录失败类别和代码位置，绝不输出模型原文或凭据。
    generate = visual_pipeline.generate

    async def traced(payload, progress):
        async def discovery(slot, report):
            status = report.get("status")
            if status not in ("ready", "missing_initial", "verification_unavailable", "browser_error"):
                status = "unknown"
            entry = dict(source=payload["source"]["kind"], edit=bool(payload.get("previous")),
                         stage="discovery", status=status)
            with (Path(os.environ["VISUAL_EVIDENCE"]) / "discovery.jsonl").open("a", encoding="utf8") as out:
                print(json.dumps(entry), file=out)

        async def evidence(slot, report):
            rows = report.get("runs") or []
            review = report.get("review") or {}
            entry = dict(source=payload["source"]["kind"], edit=bool(payload.get("previous")),
                         restore_cases=sum("restoreAfter" in c for c in report.get("cases", [])),
                         runs=len(rows), matched=sum(r.get("matched") is True for r in rows if isinstance(r, dict)),
                         checks=[c["status"] for c in review.get("checks", [])],
                         verdict=review.get("verdict"),
                         passed=sum(r.get("ok") is True for r in rows if isinstance(r, dict)),
                         summary=report.get("summary"),
                         mismatch_audit=report.get("mismatch_audit"),
                         reference_coverage=report.get("reference_coverage"),
                         reference_coverage_diagnostics=report.get("reference_coverage_diagnostics"))
            with (Path(os.environ["VISUAL_EVIDENCE"]) / "checks.jsonl").open("a", encoding="utf8") as out:
                print(json.dumps(entry), file=out)

        async def budget(event):
            entry = budget_record(payload["source"]["kind"], bool(payload.get("previous")), event)
            if entry is None:
                return
            with (Path(os.environ["VISUAL_EVIDENCE"]) / "budget.jsonl").open("a", encoding="utf8") as out:
                print(json.dumps(entry), file=out)

        payload["on_discovery"] = discovery
        payload["on_evidence"] = evidence
        payload["on_budget"] = budget
        try:
            return await generate(payload, progress)
        except Exception as exc:
            causes = []
            reasons = []
            error = exc
            while error is not None and len(causes) < 6:
                frames = traceback.extract_tb(error.__traceback__)
                causes.append([type(error).__name__, [
                    [Path(f.filename).name, f.lineno] for f in frames[-3:]]])
                reason = getattr(error, "reason", None)
                if (isinstance(reason, str) and len(reason) <= 48
                        and reason.replace("_", "").isalnum() and reason.isascii()):
                    reasons.append(reason)
                else:
                    reasons.append(None)
                error = error.__cause__
            entry = dict(source=payload["source"]["kind"], causes=causes)
            if any(reasons):
                entry["reasons"] = reasons
            with (Path(os.environ["VISUAL_EVIDENCE"]) / "failures.jsonl").open("a", encoding="utf8") as out:
                print(json.dumps(entry), file=out)
            raise

    visual_pipeline.generate = traced
    app = FastAPI()
    install_account_filters()

    def pick(router, spec):
        selected = APIRouter()
        for route in router.routes:
            if route.path in spec and route.methods == spec[route.path]:
                selected.routes.append(route)
        if len(selected.routes) != len(spec):
            raise RuntimeError("必要只读路由未全部找到")
        return selected

    # 只暴露真实学生页面定位和生成所需的只读接口；所有会话已绑定本次临时库。
    read_only = [
        (consolidation.router, "/api", {"/preferences": {"GET"}}),
        (practice.router, "/api/practice", {
            "/courses": {"GET"}, "/wrong-records/grouped": {"GET"}, "/question-status": {"GET"},
        }),
        (operation.router, "/api/operation", {"/status": {"GET"}}),
        (knowledge.router, "/api/knowledge", {"/graphs": {"GET"}}),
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
        (ocr_gateway.router, "/api/ocr", {"/limits": {"GET"}}),
    ]
    for router, prefix, spec in read_only:
        app.include_router(pick(router, spec), prefix=prefix, dependencies=[Depends(account_scope)])
    app.add_api_route("/api/learning/time-log", insights.submit_time_log, methods=["POST"],
                      dependencies=[Depends(account_scope)])
    app.include_router(materials.router, prefix="/api/materials", dependencies=[Depends(account_scope)])
    app.include_router(auth.router, prefix="/api/auth")
    app.include_router(visual_apps.router, prefix="/api/visual-apps")
    app.dependency_overrides[visual_apps.get_db] = database
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.setblocking(False)
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))
        service = asyncio.create_task(server.serve(sockets=[sock]))
        consumer = asyncio.create_task(visual_store.consume())
        try:
            while not server.started:
                if service.done():
                    raise RuntimeError("独立后端启动失败")
                await asyncio.sleep(.05)
            print("联调后端", port, flush=True)
            env = {k: v for k, v in os.environ.items() if k.upper() in {
                "PATH", "SYSTEMROOT", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP",
                "COMSPEC", "PATHEXT", "PROGRAMFILES", "PROGRAMFILES(X86)", "WINDIR", "HOMEDRIVE", "HOMEPATH"}}
            proc = await asyncio.create_subprocess_exec(
                "node", "src/features/visual-apps/__tests__/liveEntries.browser.mjs",
                str(port), os.environ["VISUAL_EVIDENCE"], *os.environ["VISUAL_ENTRIES"].split(","),
                env=env, cwd=Path(__file__).resolve().parents[2] / "frontend",
                stdin=asyncio.subprocess.PIPE)
            await proc.communicate(password.encode())
            from sqlalchemy import select
            from app.models.visual_apps import Job, Version
            steps = Path(os.environ["VISUAL_EVIDENCE"]) / "steps.jsonl"
            receipts = {}
            if steps.exists():
                for line in steps.read_text(encoding="utf8").splitlines():
                    item = json.loads(line)
                    if item["stage"] == "保存回执":
                        receipts[item["app"], item["version"]] = item
            verified = 0
            async with session() as db:
                for version in (await db.scalars(select(Version))).all():
                    summary = dict(app=version.app_id, version=version.version, digest=version.digest,
                                   state_revision=(version.state or {}).get("revision"))
                    receipt = receipts.get((str(version.app_id), version.version))
                    if receipt:
                        state = version.state or {}
                        summary["receipt_match"] = (
                            state.get("revision") == receipt["revision"]
                            and state.get("last_seq") == receipt["seq"]
                            and state.get("snapshot", {}).get("queue") == [17 if version.version == 1 else 28]
                        )
                        verified += int(summary["receipt_match"])
                    with (Path(os.environ["VISUAL_EVIDENCE"]) / "versions.jsonl").open("a", encoding="utf8") as out:
                        print(json.dumps(summary), file=out)
                for job in (await db.scalars(select(Job).order_by(Job.created))).all():
                    usage, pending = visual_store.budget(job)
                    row = dict(kind=job.payload["source"]["kind"], mode=job.payload["mode"],
                               status=job.status, pending=pending, usage=usage, job=job.id, slots=job.slots)
                    with (Path(os.environ["VISUAL_EVIDENCE"]) / "usage.jsonl").open("a", encoding="utf8") as out:
                        print(json.dumps(row), file=out)
            if proc.returncode:
                raise RuntimeError("浏览器联调未全部通过")
            if os.environ["VISUAL_ENTRIES"] in ("material-host", "wrong-host"):
                return
            if verified != 2 * len(os.environ["VISUAL_ENTRIES"].split(",")) or verified != len(receipts):
                raise RuntimeError("数据库快照与浏览器保存回执未逐版对应")
        finally:
            server.should_exit = True
            consumer.cancel()
            await asyncio.gather(consumer, return_exceptions=True)
            await service
            await engine.dispose()


HOST_KINDS = {"workspace-host", "diagnosis-host", "wrong-host", "material-host"}
REAL_KINDS = {"workspace", "material", "wrong", "diagnosis"}


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("请启用断言")
    kinds = os.environ["VISUAL_ENTRIES"].split(",")
    if not kinds or len(kinds) != len(set(kinds)) or set(kinds) - ({"preflight"} | REAL_KINDS | HOST_KINDS):
        raise ValueError("请指定不重复的入口")
    if set(kinds) & HOST_KINDS and not set(kinds) <= HOST_KINDS:
        raise ValueError("宿主模式不能与真实来源或预检混用")
    if kinds != ["preflight"]:
        directory = Path(os.environ["VISUAL_EVIDENCE"]).resolve(strict=True)
        if not directory.is_dir() or any(directory.glob("*.jsonl")) or any(directory.glob("*.png")):
            raise ValueError("请为本批指定新的证据目录")
    if set(kinds) <= HOST_KINDS:
        # 无模型宿主模式：不读取外部配置、不启动 Agent、不消费任务，全部会话绑定临时库。
        from tools.visual_runtime_host_probe import main as host_main
        host_main(kinds)
    else:
        cfg = dotenv_values(os.environ["VISUAL_TEST_ENV"], interpolate=False)
        os.environ.update(DEBUG="true", AI_SERVICE_URL="http://127.0.0.1:1",
                          AI_SERVICE_TOKEN=cfg["PLANNING_SERVICE_TOKEN"], SERVICE_TOKEN=secrets.token_hex(32),
                          JWT_SECRET_KEY=secrets.token_hex(32), TEACHING_RUNTIME_GENERATED_VISUALS="on",
                          PLANNING_AGENT_URL=f"http://127.0.0.1:{int(os.environ['VISUAL_TEST_PORT'])}")
        from tools.visual_runtime_host_probe import start_postgres, stop_postgres, write_batch_manifest
        source_kinds = [kind for kind in kinds if kind != "preflight"]
        if source_kinds:
            write_batch_manifest(
                directory,
                source_kinds,
                level_by_kind={kind: "route" for kind in ("workspace", "wrong", "diagnosis", "material")},
                params={
                    "browser": "chrome", "width": 1366, "height": 950,
                    "isolation": "docker-visual-check-v2", "agent_mode": "real",
                },
                versions={"runtime_version": "2"},
            )
        cid, url = start_postgres()
        try:
            # 临时库地址必须在导入任何应用模块前写入，避免触碰默认业务连接。
            os.environ["DATABASE_URL"] = url
            asyncio.run(exercise(url))
        finally:
            stop_postgres(cid)
