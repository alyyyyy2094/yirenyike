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


async def exercise(url):
    from tools.visual_postgres_probe import migrate
    from app.api import auth, consolidation, insights, knowledge, materials, operation, practice, visual_apps
    from app.models.study_time import StudyTimeLog
    from app.models.course import Course
    from app.models.kg_graph import KgGraph
    from app.models.operation import OperationQuestion, OperationRecord
    from app.models.consolidation import UserPreference
    from app.core.account_scope import account_scope, install_account_filters
    from app.models.personal_attachment import PersonalKgAttachment
    from app.models.learning_run import LearningRun, LearningDiagnosis
    from app.models.source_document import SourceDocument
    from app.models.user import Student
    from app.models.exercise_record import ExerciseRecord
    from app.models.question import Question
    from app.models.teaching_runtime import LearningTurn
    from app.services import visual_store, visual_pipeline
    from app.services.auth_service import AuthService
    from app.schemas.auth import StudentRegisterRequest

    engine = create_async_engine(url)
    session = async_sessionmaker(engine, expire_on_commit=False)
    visual_store.async_session = session
    knowledge.async_session = session
    async with engine.begin() as conn:
        await conn.run_sync(migrate, "upgrade")
        for model in (Student, LearningRun, UserPreference, StudyTimeLog, Course, KgGraph, OperationQuestion,
                      OperationRecord, PersonalKgAttachment, SourceDocument, LearningDiagnosis, ExerciseRecord, Question, LearningTurn):
            await conn.execute(CreateTable(model.__table__, include_foreign_key_constraints=[]))

    password = secrets.token_hex(16)
    async with session() as db:
        student = await AuthService().register_student(StudentRegisterRequest(
            stu_email="lab@example.org", stu_name="联调学生", stu_pwd=password), db)
        uid = student.stu_id
        text = "队列先进先出。依次入队7、8，再出队一次，剩余8。"
        db.add_all([
            Course(course_id=1, owner_id=uid, course_name="数据结构"),
            SourceDocument(id=1, owner_id=uid, kg_graph_id=1, filename="队列笔记", content=text),
            LearningTurn(id="turn-1", stu_id=uid, conversation_id="probe", request_id="ask-1",
                         payload_hash="a"*64, status="finished", input={"message": "演示队列的先进先出操作。"}),
            Question(question_id=1, owner_id=uid, course_id=1, question_type="填空题",
                     question_difficulty=1, kg_node_name="队列", question_answer="8",
                     question_description="空队列依次入队7、8，再出队一次，剩余哪个元素？",
                     question_explanation=text),
            ExerciseRecord(do_id=1, stu_id=uid, question_id=1, course_id=1, question_type="填空题",
                           question_difficulty=1, kg_node_name="队列", do_score=0, do_isTrue=False, do_stu_answer="7"),
            LearningRun(id="run-1", stu_id=uid, course_id=1, kg_id=1, node_uid="00000000-0000-4000-8000-000000000001", node_name="队列",
                        status="completed", scope="node", minutes=10, goal="理解先进先出"),
            LearningDiagnosis(id="diag-1", run_id="run-1", attempt_id="attempt-1", stu_id=uid,
                              status="completed", evidence_digest="b"*64, started_at=datetime.now(),
                              result={"summary": "混淆出队方向", "observations": [
                                  "空队列依次入队7、8，出队一次后，学生认为剩余7。"]}),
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
                         mismatch_audit=report.get("mismatch_audit"))
            with (Path(os.environ["VISUAL_EVIDENCE"]) / "checks.jsonl").open("a", encoding="utf8") as out:
                print(json.dumps(entry), file=out)

        payload["on_discovery"] = discovery
        payload["on_evidence"] = evidence
        try:
            return await generate(payload, progress)
        except Exception as exc:
            causes = []
            error = exc
            while error is not None and len(causes) < 6:
                frames = traceback.extract_tb(error.__traceback__)
                causes.append([type(error).__name__, [
                    [Path(f.filename).name, f.lineno] for f in frames[-3:]]])
                error = error.__cause__
            with (Path(os.environ["VISUAL_EVIDENCE"]) / "failures.jsonl").open("a", encoding="utf8") as out:
                print(json.dumps(dict(source=payload["source"]["kind"], causes=causes)), file=out)
            raise

    visual_pipeline.generate = traced
    app = FastAPI()
    install_account_filters()
    # 只暴露宿主初始化和定位所需的只读接口，图谱列表绑定本次临时库。
    for router, prefix, paths in (
        (consolidation.router, "/api", {"/preferences"}),
        (practice.router, "/api/practice", {"/courses", "/wrong-records/grouped", "/question-status"}),
        (operation.router, "/api/operation", {"/status"}),
        (knowledge.router, "/api/knowledge", {"/graphs"}),
    ):
        selected = APIRouter()
        selected.routes.extend(r for r in router.routes if r.path in paths and r.methods == {"GET"})
        assert len(selected.routes) == len(paths)
        app.include_router(selected, prefix=prefix, dependencies=[Depends(account_scope)])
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
        from tools.visual_postgres_probe import main
        main(exercise)
