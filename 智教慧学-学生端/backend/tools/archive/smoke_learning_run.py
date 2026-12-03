"""显式创建验收账号，通过真实 HTTP/模型/数据库验证首链；不借用现有账号。"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import sys
from uuid import uuid4

os.environ["DEBUG"] = "false"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import httpx
from sqlalchemy import delete, select, func
from app.core.database import async_session, Base, engine
from app.models import Student, Question, ExerciseRecord, StudentKnowledgeMastery
from app.models.learning_run import LearningRun, LearningExposure, LearningAttempt

PASSWORD = "Only-Local-Verification-20261103!"


def command(run, **extra):
    return dict(request_id=str(uuid4()), expected_version=run["version"], **extra)


def solve(content):
    description = content["question_description"]
    if "初始栈为空" in description:
        stack, output = [], []
        for value, pop in re.findall(r"入栈 (\d+)|(出栈)", description.split("依次执行：",1)[1].split("。请选择",1)[0]):
            if value: stack.append(int(value))
            else: output.append(stack.pop())
        answer=" ".join(map(str,output))
        return next(option[0] for option in content["question_options"] if option.split(". ",1)[1]==answer)
    if "不可能" in description:
        def possible(output):
            stack, cursor = [], 0
            for n in range(1,len(output)+1):
                stack.append(n)
                while stack and cursor<len(output) and stack[-1]==output[cursor]:
                    stack.pop();cursor+=1
            return cursor==len(output)
        return next(option[0] for option in content["question_options"] if not possible([int(v) for v in re.findall(r"\d+",option.split(". ",1)[1])]))
    root = re.search(r"根节点为 (\w+)", description)[1]
    edges = {name: (left, right) for name, left, right in re.findall(r"(\w+)：左孩子 (\w+)，右孩子 (\w+)", description)}
    def visit(node):
        return [] if node == "空" else visit(edges[node][0]) + [node] + visit(edges[node][1])
    answer = " ".join(visit(root))
    return next(option[0] for option in content["question_options"] if option.split(". ", 1)[1] == answer)


async def cleanup(ids):
    async with async_session() as db:
        students = (await db.execute(select(Student).where(Student.stu_id.in_(ids)))).scalars().all()
        assert len(students) == len(ids) and all(s.stu_name.startswith("Codex首链验收-") and s.stu_email.endswith("@example.invalid") for s in students)
        # 仅本次新建账号的个人记录；共享课程、图谱、资源均不匹配这些所有者。
        for table in reversed(Base.metadata.sorted_tables):
            if "stu_id" in table.c:
                await db.execute(delete(table).where(table.c.stu_id.in_(ids)))
            elif "owner_id" in table.c:
                await db.execute(delete(table).where(table.c.owner_id.in_(ids)))
        await db.commit()
    print("验收账号与本人测试记录已清理；共享资源保留")


async def main(keep, scope="binary_tree.inorder"):
    stack_topic = scope == "stack.lifo"
    goal = "独立推演栈的入栈出栈顺序" if stack_topic else "独立完成二叉树中序遍历"
    checks = 3 if stack_topic else 2
    node_name = "栈" if stack_topic else "中序遍历"
    ids = []
    passed = False
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8006/api", trust_env=False, timeout=65) as client:
        async def call(method, path, *, headers=None, data=None):
            response = await client.request(method, path, headers=headers, json=data)
            assert response.status_code == 200, f"{method} {path}: HTTP {response.status_code}"
            assert "no-store" in response.headers.get("cache-control", "")
            return response.json()
        try:
            accounts = []
            for _ in range(2):
                suffix = uuid4().hex[:12]
                email = f"codex-learning-{suffix}@example.invalid"
                row = await call("POST", "/auth/register/student", data=dict(stu_name="Codex首链验收-"+suffix, stu_email=email, stu_pwd=PASSWORD))
                ids.append(row["stu_id"])
                login = await call("POST", "/auth/login", data=dict(email=email, password=PASSWORD))
                accounts.append((email, {"Authorization": "Bearer " + login["access_token"]}))
            email, headers = accounts[0]
            assert (await call("GET", "/learning/catalogs", headers=headers))[0]["course_id"] == 1
            resolved = await call("POST", "/learning/goals/resolve", headers=headers, data=dict(goal=goal,course_id=1))
            assert resolved["status"] == "resolved" and resolved["choices"][0]["scope"] == scope
            create = dict(request_id=str(uuid4()), course_id=1, goal=goal, scope=scope, scope_confirmed=True, minutes=20)
            # 相同命令并发只能预留一次模型请求；后到者可以先读到 planning。
            created = await asyncio.gather(*(call("POST", "/learning/runs", headers=headers, data=create) for _ in range(2)))
            assert created[0]["id"] == created[1]["id"]
            run = await call("GET", "/learning/runs/" + created[0]["id"], headers=headers)
            assert run["status"] == "awaiting_confirmation", run["gaps"]
            assert run["planning_requests"] == 1
            assert run["explanation"] and any("冷启动" in text for text in run["explanation"]["analysis"])
            denied = await client.get("/learning/runs/"+run["id"], headers=accounts[1][1])
            assert denied.status_code == 404
            run = await call("POST", f'/learning/runs/{run["id"]}/commands', headers=headers,
                data=command(run, action="confirm", decision_id=run["proposal"]["decision_id"]))
            for _ in range(2+checks):
                activity_id = run["current_activity_id"]
                body = command(run)
                entries = await asyncio.gather(*(call("POST", f"/learning/activities/{activity_id}/enter", headers=headers, data=body) for _ in range(2)))
                assert entries[0]["run"]["version"] == entries[1]["run"]["version"]
                entered = entries[0]
                run = entered["run"]
                assert "question_answer" not in json.dumps(entered)
                activity = next(a for a in run["activities"] if a["id"] == activity_id)
                if activity["mode"] == "learn":
                    run = await call("POST", f"/learning/activities/{activity_id}/acknowledge", headers=headers, data=command(run))
                else:
                    attempt = activity["attempt"]["id"]
                    body = command(run, answer=solve(entered["content"]))
                    results = await asyncio.gather(*(call("POST", f"/learning/attempts/{attempt}/submit", headers=headers, data=body) for _ in range(2)))
                    result = await call("GET", f"/learning/attempts/{attempt}/result", headers=headers)
                    assert result["receipt"]["correct"] and result["receipt"]["status"] == "synced", result["receipt"]
                    assert all(value == "success" for value in result["receipt"]["effects"].values())
                    run = result["run"]
            assert (run["status"], run["independent_passed"]) == ("completed", checks)
            async with async_session() as db:
                assert await db.scalar(select(func.count()).select_from(ExerciseRecord).where(ExerciseRecord.stu_id == ids[0])) == 1+checks
                mastery = (await db.execute(select(StudentKnowledgeMastery).where(StudentKnowledgeMastery.stu_id == ids[0]))).scalars().all()
                assert sum(m.answered_count for m in mastery if m.kg_node_name == node_name) == 1+checks
                persisted = await db.get(LearningRun, run["id"])
                assert persisted.call_record["model"] == "deepseek-flash"
            print(json.dumps(dict(result="passed", real_model="deepseek-flash", topic=scope, model_requests=1, independent_passed=checks,
                                  graded_records=1+checks, duplicate_commands="no duplicate effects", cross_student="404"), ensure_ascii=False))
            passed = True
            if keep:
                output = Path(r"G:\数媒\_dbbackup\learning-smoke-state.json")
                output.write_text(json.dumps(dict(student_ids=ids, email=email, run_id=run["id"], scope=scope)), encoding="utf-8")
                print("界面验收临时邮箱：", email)
                print("临时账号定位信息：", str(output))
        finally:
            if ids and (not keep or not passed):
                await cleanup(ids)
            await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep-for-ui", action="store_true", help="暂留验收账号，界面验收后用状态文件中的 ID 调用 cleanup")
    parser.add_argument("--topic", choices=["binary_tree.inorder","stack.lifo"],default="binary_tree.inorder")
    args = parser.parse_args()
    asyncio.run(main(args.keep_for_ui,args.topic))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
