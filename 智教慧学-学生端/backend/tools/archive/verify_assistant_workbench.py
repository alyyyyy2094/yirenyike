"""Linux 无头浏览器验收：临时 PostgreSQL、合成账号、真实页面与业务路由。

默认替身仅用于稳定复现预算耗尽；--env-file 才使用真实远程工具选择模型。
不连接业务库、不启动日常服务；凭据、浏览器与证据均位于工程外或忽略目录。
"""
import argparse
import asyncio
import inspect
import json
import os
import re
from pathlib import Path
import socket
import sys
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "agents/learning_agent")]

import httpx
import uvicorn
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import SecretStr
from playwright.async_api import async_playwright
import test_learning_assistant as fixture
from app.main import app
from app.models.document_chunk import DocumentChunkRow
from app.models.question import Question
from app.services.mastery_service import MasteryService
from app.services.planning_client import PlanningClient


async def verify(args):
    if "host=/var/tmp/yirenyike-budget-" not in os.getenv("TEST_LEARNING_RELIABILITY_POSTGRES_URL", ""):
        raise RuntimeError("请使用验收说明中的独立临时 PostgreSQL，不能连接业务库或并发复用内存 SQLite")
    args.output.mkdir(parents=True, exist_ok=True)
    test = fixture.LearningAssistantTests("test_second_tool_parameters_depend_on_real_owned_evidence")
    await test.asyncSetUp()
    await test.setup_scope()
    graph = json.loads(json.dumps(fixture.GRAPH))
    graph["nodes"] += [dict(id="ch5", uid="ch5", name="第5章 树", type="Chapter"),
                       dict(id="s53", uid="s53", name="5.3 二叉树的遍历", type="Chapter"),
                       dict(id="in", uid="fixture:node", name="中序遍历", type="Algorithm")]
    graph["edges"] += [dict(source="ch5", target="s53", relationship_name="包含"),
                       dict(source="s53", target="in", relationship_name="包含")]
    book = (ROOT.parent / "corpus/数据结构教材.md").read_text(encoding="utf-8")
    content = book.split("### 6.3 图的遍历", 1)[1].split("\n### ", 1)[0].strip()
    async with test.sessions() as db:
        db.add(DocumentChunkRow(id=9900, kg_graph_id=20, is_public=True, chunk_text=content,
            chunk_metadata=dict(source="数据结构教材.md", chapter_path="6.3 图的遍历")))
        db.add(Question(question_id=91, course_id=10, kg_id=20, kg_node_name="广度优先搜索", kg_node_uid="bfs", is_public=True,
            question_type="single_choice", question_description="合成 BFS 练习：广度优先搜索使用何种结构保存待访问结点？",
            question_options=["A. 先进先出队列", "B. 后进先出栈"], question_answer="A", question_difficulty=1))
        await db.commit()
    choices, requests, page_errors = [], [], []
    client = None
    if args.env_file:
        from learning_agent.service import create_app
        from learning_agent.settings import ModelSettings
        config = ModelSettings.from_environment(args.env_file).model_copy(update={"timeout_seconds": 20., "max_output_tokens": 1024})
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(config, SecretStr("isolated-service"))), base_url="http://agent")

    async def selector(payload):
        if client:
            response = await client.post("/choose-learning-tool", json=payload, headers={
                "X-Service-Token": "isolated-service", "X-Student-ID": payload["context"]["student_id"]})
            response.raise_for_status()
            value = response.json()
        else:
            obs = payload["observations"]
            if not any(o["tool"] == "read_learning_evidence" for o in obs):
                value = dict(success=True, decision=dict(kind="tool", tool="read_learning_evidence", arguments=dict(course_id=10, section_uid="s63")))
            elif any(o["tool"] == "submitted_probe" for o in obs) and not any(o["tool"] == "resolve_learning_target" for o in obs):
                value = dict(success=True, decision=dict(kind="tool", tool="resolve_learning_target", arguments=dict(course_id=10, node_uid="s63")))
            elif len(obs) == 1:
                value = dict(success=True, decision=dict(kind="tool", tool="simulate_example", arguments=dict(
                    algorithm="bfs", mode="practice", challenge="discovery", edges=[["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]], start="A")))
            elif not any(o["tool"] == "submitted_probe" for o in obs):
                # 第三轮继续查资源；第四轮故意违约，验证后端保住前面的小测。
                value = dict(success=True, decision=dict(kind="tool", tool="resolve_learning_target", arguments=dict(course_id=10, node_uid="s63")))
            else:
                value = dict(success=True, decision=dict(kind="finish", action_id=payload["actions"][-1]["id"], summary="本次检查已核对，继续正式学习。"))
        choices.append(value.get("decision") or value.get("error"))
        return value

    dist = ROOT.parent / "frontend/dist"
    if not (dist / "index.html").is_file():
        raise RuntimeError("先构建当前前端，再进行浏览器验收")
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="isolated-assets")
    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        return FileResponse(dist / "index.html")

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, lifespan="off", log_level="error"))
    model_kind = "真实远程模型" if client else "显式替身，强制预算耗尽"
    evidence = dict(model=model_kind, database="隔离临时PostgreSQL16", auth="合成账号，认证入口替身", checks={})
    understanding = dict(success=True, inventory=[], inventory_ok=True, summary=dict(status="intent", object="BFS", action="手推"),
        call_record=dict(model="目标理解替身", trace_id="fixture", model_requests=0, inventory_ok=True, summary_ok=True))
    try:
        with patch.object(MasteryService, "_fetch_graph_data", AsyncMock(return_value=graph)), \
             patch.object(PlanningClient, "choose_learning_tool", side_effect=selector), \
             patch.object(PlanningClient, "understand_goal", AsyncMock(return_value=understanding)):
            task = asyncio.create_task(server.serve())
            for _ in range(100):
                if server.started: break
                await asyncio.sleep(.05)
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True, args=["--no-sandbox"])
                page = await browser.new_page(viewport=dict(width=1440, height=1000))
                page.set_default_timeout(20000)
                page.on("pageerror", lambda error: page_errors.append(str(error)))
                page.on("request", lambda request: requests.append(dict(method=request.method, url=request.url.split("/api/")[-1])) if "/api/" in request.url else None)
                # 仅临时测试应用接受合成身份；不使用真实账号、不绕过日常服务认证。
                await page.add_init_script("localStorage.setItem('token','fixture.'+btoa(JSON.stringify({sub:'101'}))+'.fixture')")
                base = f"http://127.0.0.1:{port}"
                async with page.expect_response(lambda response: response.url.endswith('/api/learning/catalogs')):
                    await page.goto(base + "/student/plan?course_id=10")
                await page.wait_for_timeout(300)
                await page.screenshot(path=str(args.output / "00-start.png"), full_page=True)
                textbox = page.locator("textarea").last
                await textbox.fill("我总错 BFS，带我补一下")
                await page.get_by_role("button", name="发送消息", exact=True).click()
                print("已从工作台发送本人补练请求", flush=True)
                # “BFS”也可能指无权最短路；不能为追求单击流程猜小节。
                scope_select = page.get_by_label("本次补练范围")
                await scope_select.wait_for()
                await scope_select.select_option("s63")
                await page.get_by_role("button", name="按此范围查询补练", exact=True).click()
                await page.wait_for_timeout(1500)
                evidence["initial_page"] = (await page.locator("body").inner_text())[-16000:]
                (args.output / "initial.json").write_text(json.dumps(dict(page=evidence["initial_page"], requests=requests,
                    errors=page_errors), ensure_ascii=False, indent=2), encoding="utf-8")
                await page.get_by_role("button", name="做一道不计分检查", exact=True).wait_for(timeout=115000 if client else 20000)
                evidence["checks"]["workbench_probe_reached"] = True
                calls = len(choices)
                await page.reload()
                await page.get_by_role("button", name="做一道不计分检查", exact=True).wait_for()
                assert len(choices) == calls, "刷新不能再次调用模型"
                evidence["checks"]["refresh_without_model"] = True
                await page.get_by_role("button", name="做一道不计分检查", exact=True).click()
                await page.get_by_label("你的预测").fill("否")
                await page.get_by_role("button", name="核对预测", exact=True).click()
                await page.get_by_text("这次预测正确。", exact=True).wait_for()
                evidence["checks"]["probe_rule_feedback"] = True
                await page.screenshot(path=str(args.output / "01-workbench-probe.png"), full_page=True)
                await page.reload()
                await page.get_by_text("这次预测正确。", exact=True).wait_for()
                assert len(choices) == calls
                evidence["checks"]["probe_feedback_restored"] = True
                await page.get_by_role("button", name="根据本次检查安排下一步", exact=True).click()
                formal_button = page.get_by_role("button", name=re.compile("^(安排学习与练习|查看可学内容与缺口)$"))
                await formal_button.wait_for(timeout=115000 if client else 20000)
                evidence["checks"]["submitted_probe_followup"] = True
                await formal_button.click()
                await page.wait_for_timeout(500)
                await page.screenshot(path=str(args.output / "02-formal-entry.png"), full_page=True)
                # 后续具体活动由原工作台确认流程完成；记录页面便于复核，不假定跳转就是学习完成。
                evidence["formal_entry_text"] = (await page.locator("main").inner_text())[-10000:]
                await page.get_by_role("checkbox", name=re.compile("确认按.*安排")).check()
                await page.get_by_role("button", name="生成学习安排", exact=True).click()
                await page.get_by_role("button", name="确认并开始", exact=True).click()
                # 原任务打开阅读，再由学生明确完成阅读后进入新题。
                reading = page.locator('.reading-pane button').last
                await reading.wait_for()
                await reading.click()
                await page.locator('input[name="learning-answer"]').first.wait_for()
                await page.locator('label.option').filter(has=page.locator('input[name="learning-answer"][value="A"]')).click()
                async with page.expect_response(lambda response: '/attempts/' in response.url and response.url.endswith('/submit')) as submission:
                    await page.get_by_role("button", name="提交答案", exact=True).click()
                scored = await (await submission.value).json()
                assert scored['receipt']['correct'] is True, scored
                evidence['checks']['formal_new_question_graded'] = True
                evidence['formal_receipt'] = scored['receipt']
                await page.screenshot(path=str(args.output / '03-formal-grade.png'), full_page=True)
                before = len(choices)
                await page.reload()
                await page.get_by_text("本次作答正确", exact=True).wait_for()
                assert len(choices) == before
                evidence['checks']['formal_grade_refresh'] = True
                course = await page.request.post(base + '/api/learning/courses/status', data=dict(course_id=10, window_days=30))
                assert course.ok, await course.text()
                evidence['course_status'] = await course.json()
                section_status = next(section for chapter in evidence['course_status']['chapters']
                                      for section in chapter['sections'] if section['section_uid'] == 's63')
                assert section_status['evidence']['answered'] == section_status['evidence']['correct'] == 1
                assert section_status['progress']['independent_passed'] == 0
                assert section_status['progress']['verification_status'] != 'verified'
                assert scored['receipt']['effects']['mastery'] == 'success'
                evidence['checks']['course_status_readback'] = True
                evidence["requests"] = requests
                evidence["page_errors"] = page_errors
                assert not page_errors, page_errors
                await browser.close()
            server.should_exit = True
            await task
            evidence["passed"] = True
    except Exception as error:
        evidence["failure"] = str(error)
        try:
            if 'page' in locals() and browser.is_connected() and not page.is_closed():
                await page.screenshot(path=str(args.output / "failure.png"), full_page=True)
                evidence["failure_page"] = (await page.locator("body").inner_text())[-16000:]
        except Exception:
            pass  # 浏览器上下文退出后仍保留原异常、网络和模型证据。
        evidence["requests"] = requests
        evidence["page_errors"] = page_errors
        raise
    finally:
        server.should_exit = True
        if client: await client.aclose()
        evidence["model_choices"] = choices
        (args.output / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        while test._cleanups:
            function, positional, keyword = test._cleanups.pop()
            value = function(*positional, **keyword)
            if inspect.isawaitable(value): await value
    print(json.dumps(dict(passed=evidence.get("passed", False), checks=evidence["checks"]), ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--env-file", type=Path)
    asyncio.run(verify(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
