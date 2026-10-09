"""独立库临时schema真实HTTP验收overview，不创建AGE图、不生成UID或调用模型。"""
import argparse
import asyncio
import os
from pathlib import Path
import sys
from uuid import uuid4
import httpx
import uvicorn
from sqlalchemy import select, text, func
from sqlalchemy.engine import make_url


def require(value, message):
    if not value:
        raise RuntimeError(message)


async def check(port):
    url = make_url(os.environ.get("DATABASE_URL", ""))
    require(url.database == "chuma_b_integration" and url.host == "127.0.0.1",
            "仅允许显式127.0.0.1/chuma_b_integration独立库")
    os.environ.update({
        "AI_SERVICE_URL": "http://127.0.0.1:1", "AI_SERVICE_TOKEN": "test-only",
        "LOCAL_MODEL_URL": "http://127.0.0.1:1", "LOCAL_MODEL_NAME": "disabled",
        "REMOTE_MODEL_API_KEY": "", "REMOTE_MODEL_BASE_URL": "http://127.0.0.1:1",
        "REMOTE_MODEL_NAME": "disabled", "AGE_HOST": "127.0.0.1", "AGE_PORT": "5432",
        "AGE_DB": "chuma_b_integration", "AGE_USER": "test", "AGE_PASSWORD": "test",
        "AGE_GRAPH_NAME": "", "SERVICE_TOKEN": "test-only", "DEBUG": "false",
        "JWT_SECRET_KEY": uuid4().hex + uuid4().hex,
    })
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.main import app
    from app.core.database import Base, engine, async_session
    from app.core.config import settings
    from app.models import KgGraph, Course, ExamPaper, ExamQuestion, StudentKnowledgeMastery, ExerciseRecord, ReviewItem
    require(make_url(settings.DATABASE_URL) == url, "实际库配置不一致")
    schema = "b_overview_" + uuid4().hex
    engine.update_execution_options(schema_translate_map={None: schema})
    server, task, created = None, None, False
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        created = True
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with async_session() as db:
            # 仅业务元数据夹具，图名明确标记no_age；所有UID留空，不能当真实图谱挂接验收。
            graphs = [KgGraph(graph_name=f"fixture_no_age_{i}", original_filename="测试元数据", status="completed") for i in range(3)]
            db.add_all(graphs)
            await db.flush()
            courses = [Course(course_name="数据结构", kg_id=graphs[0].id),
                       Course(course_name="隔离回归夹具", kg_id=graphs[1].id)]
            db.add_all(courses)
            await db.flush()
            for i in range(2):
                paper = ExamPaper(original_filename=f"原创隔离夹具{i}.md", file_path="unused", kg_graph_id=graphs[i].id, status="completed")
                db.add(paper)
                await db.flush()
                db.add(ExamQuestion(paper_id=paper.id, question_no="1", content="原创：栈的顺序", kg_node_name="栈", score=2 if i == 0 else 10))
            await db.commit()
            gids, cids = [g.id for g in graphs], [c.course_id for c in courses]

        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        task = asyncio.create_task(server.serve())
        for _ in range(100):
            if server.started or task.done():
                break
            await asyncio.sleep(.05)
        require(server.started, "临时HTTP服务未启动，请核对端口")
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=15) as client:
            tokens, students = [], []
            for _ in range(2):
                email, password = uuid4().hex + "@chuma.local", "Vv-" + uuid4().hex + "!0"
                resp = await client.post("/api/auth/register/student", json={"stu_name": "overview临时验收", "stu_email": email, "stu_pwd": password})
                resp.raise_for_status()
                resp = await client.post("/api/auth/login", json={"email": email, "password": password, "user_type": "student"})
                resp.raise_for_status()
                tokens.append(resp.json()["access_token"])
                resp = await client.get("/api/auth/me", headers={"Authorization": "Bearer " + tokens[-1]})
                resp.raise_for_status()
                students.append(resp.json()["id"])
            async def overview(student=0, graph=None):
                resp = await client.get("/api/exam/overview", params={} if graph is None else {"kg_graph_id": graph},
                    headers={"Authorization": "Bearer " + tokens[student]})
                resp.raise_for_status()
                return resp.json()
            require((await client.get("/api/exam/overview")).status_code in (401, 403), "匿名未拒绝")
            require((await client.get("/api/exam/overview", headers={"Authorization": "Bearer invalid"})).status_code == 401, "失效JWT未拒绝")
            require(all(not i["mastery_known"] for i in (await overview())["items"]), "冷启动错误")
            async with async_session() as db:
                db.add_all([
                    StudentKnowledgeMastery(stu_id=students[0], course_id=cids[0], kg_id=gids[1], kg_node_name="栈", kg_degree=5, answered_count=2),
                    StudentKnowledgeMastery(stu_id=students[0], course_id=cids[1], kg_id=gids[1], kg_node_name="栈", kg_degree=0, answered_count=1),
                    StudentKnowledgeMastery(stu_id=students[1], course_id=cids[0], kg_id=gids[0], kg_node_name="栈", kg_degree=5, answered_count=2),
                ])
                await db.commit()
            async def fingerprint():
                async with async_session() as db:
                    rows = (await db.execute(select(StudentKnowledgeMastery.stu_id, StudentKnowledgeMastery.course_id,
                        StudentKnowledgeMastery.kg_id, StudentKnowledgeMastery.kg_degree, StudentKnowledgeMastery.answered_count)
                        .order_by(StudentKnowledgeMastery.stu_id, StudentKnowledgeMastery.course_id))).all()
                    counts = [await db.scalar(select(func.count()).select_from(m)) for m in (ExerciseRecord, ReviewItem)]
                    return rows, counts
            before = await fingerprint()
            first = await overview()
            by_graph = {i["kg_id"]: i for i in first["items"]}
            require(first["node_count"] == 2 and first["paper_count"] == 2, "跨图同名统计被合并")
            require(not by_graph[gids[0]]["mastery_known"] and by_graph[gids[1]]["mastery_known"], "旧图掌握度未排除")
            require(by_graph[gids[0]]["total_score"] == 2 and by_graph[gids[1]]["total_score"] == 10, "跨图分值混用")
            other = {i["kg_id"]: i for i in (await overview(1))["items"]}
            require(other[gids[0]]["mastery"] == 1 and not other[gids[1]]["mastery_known"], "学生隔离失败")
            filtered = await overview(graph=gids[0])
            require(filtered["paper_count"] == 1 and filtered["items"][0]["freq_ratio"] == 1, "按图过滤分母错误")
            require((await overview(graph=gids[2]))["items"] == [], "空范围错误")
            require(await fingerprint() == before, "读取overview修改了账本")
            async with async_session() as db:
                row = await db.get(StudentKnowledgeMastery, (students[0], cids[0], "栈"))
                row.kg_id, row.kg_degree = gids[0], 3
                await db.commit()
            require((await overview(graph=gids[0]))["items"][0]["mastery"] == .6, "当前图有效掌握度未采用")
            async with async_session() as db:
                course = await db.get(Course, cids[0])
                course.kg_id = gids[2]
                await db.commit()
            require(not (await overview(graph=gids[0]))["items"][0]["mastery_known"], "换绑后误用历史账本")
            print("通过：真实JWT双账号、冷启动、跨图同名统计、旧图排除、图过滤分母、有效掌握度、课程换绑及读取零写入；无模型/AGE/UID生成。")
    finally:
        if server is not None:
            server.should_exit = True
        try:
            if task is not None:
                await task
        finally:
            try:
                if created:
                    async with engine.begin() as conn:
                        await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
                    print("临时schema已清理，原库与独立库已有表未改。")
            finally:
                await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm-isolated-database", action="store_true", required=True)
    parser.add_argument("--port", type=int, choices=[8009], default=8009)
    args = parser.parse_args()
    asyncio.run(check(args.port))
