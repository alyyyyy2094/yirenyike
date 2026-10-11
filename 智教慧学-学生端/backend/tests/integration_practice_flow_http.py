"""显式独立库验收：临时schema、临时HTTP服务，结束清理；不测试迁移/AGE/模型。"""
import argparse
import asyncio
import os
from pathlib import Path
import sys
from uuid import uuid4

import httpx
from sqlalchemy import text
from sqlalchemy.engine import make_url
import uvicorn


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


async def check(port):
    # 先核对显式环境变量，再加载项目配置；禁止意外读.env连接原库。
    url = make_url(os.environ.get("DATABASE_URL", ""))
    require(url.database == "chuma_b_integration" and url.host == "127.0.0.1",
            "仅允许显式指定127.0.0.1的chuma_b_integration库")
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
    from app.models import Course, Question

    require(make_url(settings.DATABASE_URL) == url, "实际配置与显式独立库不一致")
    schema = "b_flow_" + uuid4().hex
    engine.update_execution_options(schema_translate_map={None: schema})
    server = None
    task = None
    created = False
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        created = True
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with async_session() as db:
            course = Course(course_name="数据结构")
            db.add(course)
            await db.flush()
            # 无真实AGE：名字/UID均不伪造挂接，题目只用于判分闭环。
            fill = Question(course_id=course.course_id, question_type="Fill_blanks",
                question_difficulty=1, question_description="原创：栈和队列的英文简称（两个空）",
                question_answer="stack,queue")
            choice = Question(course_id=course.course_id, question_type="single_choice",
                question_difficulty=1, question_description="原创：栈遵循哪种顺序？",
                question_options={"A": "后进先出", "B": "先进先出"}, question_answer="A")
            qa = Question(course_id=course.course_id, question_type="Q_A", question_difficulty=1,
                question_description="原创：解释栈的后进先出", question_answer="后进先出")
            db.add_all([fill, choice])
            await db.commit()
            cid, fid, qid = course.course_id, fill.question_id, choice.question_id
            db.add(qa)
            await db.commit()
            qa_id = qa.question_id

        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        task = asyncio.create_task(server.serve())
        for _ in range(100):
            if server.started or task.done():
                break
            await asyncio.sleep(.05)
        require(server.started, "临时HTTP服务未启动，请检查端口是否被占用")
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=15) as client:
            tokens = []
            for _ in range(2):
                email, password = uuid4().hex + "@chuma.local", "Vv-" + uuid4().hex + "!0"
                response = await client.post("/api/auth/register/student", json={
                    "stu_name": "临时schema刷题验收", "stu_email": email, "stu_pwd": password})
                response.raise_for_status()
                response = await client.post("/api/auth/login", json={
                    "email": email, "password": password, "user_type": "student"})
                response.raise_for_status()
                tokens.append(response.json()["access_token"])

            async def request(path, auth=0, method="GET", **kwargs):
                headers = {"Authorization": "Bearer " + tokens[auth]}
                response = await client.request(method, path, headers=headers, **kwargs)
                response.raise_for_status()
                return response.json()

            for path in ("/api/practice/next-question", "/api/practice/question-status"):
                response = await client.get(path, params={"course_id": cid})
                require(response.status_code in (401, 403), "未登录不能访问学习状态")
                response = await client.get(path, params={"course_id": cid},
                    headers={"Authorization": "Bearer invalid"})
                require(response.status_code == 401, "失效JWT不能回退用户1")

            async def submit(q, answer, kind):
                return await request("/api/practice/submit", method="POST", json={
                    "question_id": q, "course_id": cid, "question_type": kind,
                    "question_difficulty": 1, "do_stu_answer": answer})

            payload = {"question_id": qa_id, "course_id": cid, "question_type": "Q_A",
                       "question_difficulty": 1, "do_stu_answer": "保留这份回答"}
            response = await client.post("/api/practice/submit", json=payload)
            require(response.status_code in (401, 403), "提交接口不得回退demo身份")
            response = await client.post("/api/practice/submit", json=payload,
                headers={"Authorization": "Bearer " + tokens[0]})
            require(response.status_code == 503, "禁用AI时简答评分必须失败且不记零分")
            status = await request("/api/practice/question-status", params={"course_id": cid})
            require(status == {"status": {}}, "评分失败不得记为错题")
            async with async_session() as db:
                from app.models import ExerciseRecord, StudentKnowledgeMastery, ReviewItem
                from sqlalchemy import select, func
                for model in (ExerciseRecord, StudentKnowledgeMastery, ReviewItem):
                    require(await db.scalar(select(func.count()).select_from(model)) == 0,
                            "评分失败不得写学习账本")
                # 故障题验收后删除，保持下方原有两题刷题统计契约。
                item = await db.get(Question, qa_id)
                await db.delete(item)
                await db.commit()

            await submit(qid, "A", "single_choice")
            partial = await submit(fid, "stack,wrong", "Fill_blanks")
            require(partial["do_score"] == 5 and partial["do_isTrue"] is None, "填空应按空计5分")
            status = await request("/api/practice/question-status", params={"course_id": cid})
            require(status["status"] == {str(qid): "right", str(fid): "wrong"}, "填空错题三态错误")
            next_item = await request("/api/practice/next-question", params={"course_id": cid})
            require(next_item["question"]["question_id"] == fid, "无新题时必须推荐分数型错题重做")
            require(next_item["stats"] == {"total": 2, "untouched": 0, "wrong": 1, "done_right": 1},
                    "抽题三态统计错误")
            cold = await request("/api/practice/question-status", auth=1, params={"course_id": cid})
            require(cold == {"status": {}}, "另一账号不应读取本人状态")
            cold = await request("/api/practice/next-question", auth=1, params={"course_id": cid})
            require(cold["stats"]["untouched"] == 2, "另一账号应保持冷启动")
            corrected = await submit(fid, "stack,queue", "Fill_blanks")
            require(corrected["do_id"] == partial["do_id"] and corrected["do_score"] == 10,
                    "重做应更新原记录并改对")
            result = await request("/api/practice/next-question", params={"course_id": cid})
            require(result["question"] is None and result["stats"]["done_right"] == 2,
                    "改对后应退出错题池并耗尽")
            print("通过：真实JWT双账号、简答上游不可用503且账本零写入、填空5→10分、三态/重做/耗尽；未调用模型/AGE。")
    finally:
        if server is not None:
            server.should_exit = True
        try:
            if task is not None:
                await task
        finally:
            try:
                if created:
                    # schema仅由固定前缀和uuid生成，删除范围不含public或任何已有schema。
                    async with engine.begin() as conn:
                        await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
                    print("临时schema已清理，独立库原有表与账号保留。")
            finally:
                await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm-isolated-database", action="store_true", required=True)
    parser.add_argument("--port", type=int, choices=[8009], default=8009)
    args = parser.parse_args()
    asyncio.run(check(args.port))
