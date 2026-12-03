"""P0 阶段 C/D 真实 HTTP 冒烟：目标范围、整门课路线、单节任务与账号隔离。

只使用本次显式创建的临时学生；真实模型仅用于两条目标会话，路线本身零模型。
--keep-for-ui 保留两个临时学生和状态文件，供页面验收后 --cleanup-state 清理。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import delete, select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke_learning_run import PASSWORD, cleanup  # noqa: E402

from app.core.database import async_session, engine  # noqa: E402
from app.models.learning_run import LearningResource  # noqa: E402

BASE_URL = "http://127.0.0.1:8006/api"
STATE_PATH = Path(r"G:\数媒\_dbbackup\p0-route-state.json")


async def snapshot_resources() -> list[str]:
    async with async_session() as db:
        return list((await db.execute(select(LearningResource.id))).scalars().all())


async def cleanup_state(state: dict) -> None:
    ids = [item["stu_id"] for item in state.get("students", [])]
    if ids:
        await cleanup(ids)
    before = set(state.get("resource_ids_before", []))
    if not before:
        return
    async with async_session() as db:
        after = set((await db.execute(select(LearningResource.id))).scalars().all())
        new_ids = sorted(after - before)
        if new_ids:
            await db.execute(delete(LearningResource).where(LearningResource.id.in_(new_ids)))
            await db.commit()
        remaining = await db.scalar(select(LearningResource.id).limit(1))
    print(json.dumps(dict(cleaned_students=len(ids), removed_resources=len(new_ids),
                          resources_remaining=bool(remaining)), ensure_ascii=False))


async def main(keep_for_ui: bool, cleanup_only: bool) -> None:
    if cleanup_only:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        await cleanup_state(state)
        await engine.dispose()
        return

    before_ids = await snapshot_resources()
    students: list[dict] = []
    headers_a = headers_b = None
    course_session = chapter_session = None
    run = None
    passed = False

    async with httpx.AsyncClient(base_url=BASE_URL, trust_env=False, timeout=120) as client:
        async def call(method: str, path: str, *, headers=None, data=None):
            response = await client.request(method, path, headers=headers, json=data)
            assert response.status_code == 200, f"{method} {path}: HTTP {response.status_code} {response.text[:300]}"
            assert "no-store" in response.headers.get("cache-control", ""), f"{method} {path}: missing no-store"
            return response.json()

        async def register(label: str):
            suffix = uuid4().hex[:12]
            email = f"codex-p0-{label}-{suffix}@example.invalid"
            name = "Codex首链验收-P0-" + suffix
            row = await call("POST", "/auth/register/student", data=dict(
                stu_name=name, stu_email=email, stu_pwd=PASSWORD,
            ))
            login = await call("POST", "/auth/login", data=dict(email=email, password=PASSWORD))
            students.append(dict(stu_id=row["stu_id"], email=email, name=name))
            return {"Authorization": "Bearer " + login["access_token"]}, email, row["stu_id"]

        async def goal_session(headers, goal: str):
            session = await call("POST", "/learning/goals/sessions", headers=headers,
                                 data=dict(request_id=str(uuid4()), course_id=1, goal=goal))
            if session["status"] == "clarify":
                session = await call(
                    "POST", f"/learning/goals/sessions/{session['id']}/messages",
                    headers=headers, data=dict(
                        request_id=str(uuid4()),
                        message="按整本书/整章从前往后安排，先看定义和基本操作，再练习。",
                    ),
                )
            assert session["status"] == "intent", session
            return session

        try:
            headers_a, email_a, id_a = await register("course")
            course_session = await goal_session(headers_a, "两周复习完整本数据结构")
            assert course_session["scope"]["kind"] == "course", course_session["scope"]
            assert course_session["scope"]["status"] == "resolved", course_session["scope"]

            route = await call("POST", "/learning/courses/route", headers=headers_a,
                               data=dict(course_id=1, minutes_per_session=20))
            assert route["status"] == "resolved", route
            assert len(route["chapters"]) == 8, [c["chapter_name"] for c in route["chapters"]]
            assert route["progress"]["total"] == 47, route["progress"]
            assert route["next_step"]["section_uid"], route["next_step"]
            assert route["estimated_sessions"] == (route["total_minutes"] + 19) // 20
            step = route["next_step"]
            create = dict(
                request_id=str(uuid4()), course_id=1,
                goal=f"{step['chapter_name']} · {step['section_name']}",
                scope=f"node:{step['section_uid']}", scope_confirmed=True, minutes=20,
            )
            run = await call("POST", "/learning/runs", headers=headers_a, data=create)
            assert run["scope"] == create["scope"], run["scope"]
            assert run["status"] == "awaiting_confirmation", run["status"]
            run = await call("POST", f"/learning/runs/{run['id']}/commands", headers=headers_a,
                             data=dict(request_id=str(uuid4()), expected_version=run["version"],
                                       action="confirm", decision_id=run["proposal"]["decision_id"]))
            assert run["status"] == "active", run["status"]

            headers_b, email_b, id_b = await register("chapter")
            denied = await client.get(f"/learning/goals/sessions/{course_session['id']}", headers=headers_b)
            assert denied.status_code == 404, denied.status_code
            missing_course = await client.post("/learning/courses/route", headers=headers_b,
                                               json=dict(course_id=999, minutes_per_session=20))
            assert missing_course.status_code == 404, missing_course.status_code

            chapter_session = await goal_session(headers_b, "复习第6章 图")
            assert chapter_session["scope"]["kind"] == "chapter", chapter_session["scope"]
            assert chapter_session["scope"]["chapter_name"] == "第6章 图", chapter_session["scope"]
            summary = await call("POST", "/learning/chapters/summary", headers=headers_b,
                                 data=dict(course_id=1, chapter="第6章 图", minutes_per_session=20))
            assert summary["status"] == "resolved", summary
            assert summary["route"] and summary["route"]["next_step"], summary.get("route")
            assert len(summary["sections"]) == 6, len(summary["sections"])

            result = dict(
                result="passed",
                course_scope=course_session["scope"],
                course_route=dict(chapters=len(route["chapters"]), sections=route["progress"]["total"],
                                  total_minutes=route["total_minutes"], next_step=step["section_name"]),
                task=dict(scope=run["scope"], status=run["status"]),
                chapter_scope=chapter_session["scope"],
                chapter_next=summary["route"]["next_step"]["section_name"],
                cross_student_session=denied.status_code,
                missing_course=missing_course.status_code,
            )
            print(json.dumps(result, ensure_ascii=False))
            passed = True
            if keep_for_ui:
                state = dict(
                    students=students,
                    resource_ids_before=before_ids,
                    course=dict(email=email_a, stu_id=id_a, session_id=course_session["id"],
                                goal="两周复习完整本数据结构", run_id=run["id"]),
                    chapter=dict(email=email_b, stu_id=id_b, session_id=chapter_session["id"],
                                 goal="复习第6章 图"),
                )
                STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
                STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
                print("页面验收状态：", STATE_PATH)
                print("课程账号：", email_a)
                print("章节账号：", email_b)
        finally:
            if students and (not keep_for_ui or not passed):
                await cleanup_state(dict(students=students, resource_ids_before=before_ids))
            await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep-for-ui", action="store_true")
    parser.add_argument("--cleanup-state", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.keep_for_ui, args.cleanup_state))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
