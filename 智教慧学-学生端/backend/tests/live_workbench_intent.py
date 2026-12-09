"""显式真实模型验收，合成学生、内存数据库、本机 Agent HTTP。"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import time
from unittest.mock import AsyncMock, patch
from urllib.parse import urlparse

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import Base
from app.models import Course, KgGraph, Student
from app.models.teaching_runtime import LearningConversation, LearningTurn
from app.services.learning_online_search import _load_opendsa_index, discover
from app.schemas.teaching_runtime import AcceptRuntimeTurn, CreateRuntimeConversation, ResumeRuntimeWait, RuntimeCommand
from app.services.learning_skill_diagnostics import observations
from app.services.learning_tool_service import simulate_example
from app.services.teaching_runtime.p5.runtime import P5TeachingRuntime


def artifact(result, kind="simulate_example"):
    return next((item.data for item in result.artifacts if item.type == kind), None)


async def fixture_fact_card(_ctx, args):
    facts = {
        "堆排序": "先建大顶堆，交换堆顶和末尾，再在缩小后的堆里调整。总时间 O(n log n)。",
        "归并排序": "递归二分待排序列，再把相邻的有序子表两两合并。总时间 O(n log n)。",
    }
    summary = facts.get(args.concept)
    return {"found": bool(summary), "concept": args.concept, "cards": [{"summary": summary}] if summary else []}


async def main(agent_url, selected, *, live_search=False):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    failures = 0
    measurements = []
    try:
        async with sessions() as db:
            db.add_all([Student(stu_id=101, stu_name="合成验收学生"),
                        KgGraph(id=20, graph_name="workbench_intent_fixture", original_filename="fixture.txt",
                                status="completed", is_public=True),
                        Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True)])
            await db.commit()
            with (patch.object(settings, "PLANNING_AGENT_URL", agent_url),
                  patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True),
                  patch.object(settings, "TEACHING_RUNTIME_CAPABILITIES_ENABLED", True),
                  patch.object(settings, "TEACHING_RUNTIME_CHECKPOINT_PILOT", "fixed"),
                  patch("app.services.teaching_runtime.catalog.ExistingFactCardPort.read",
                        new=AsyncMock(side_effect=fixture_fact_card))):
                rt = P5TeachingRuntime(db)
                # 合成库没有真实教材图，不查询知识图谱。路由和协调者仍通过真实 Agent HTTP。
                rt._ensure_goal_scope = AsyncMock(side_effect=lambda turn, state: state)
                rt._personalization_context = AsyncMock(return_value=None)
                async def run_turn(turn_id, label):
                    started = time.monotonic()
                    result = await rt.run_turn(turn_id, owner="live-intent")
                    usage = (result.result or {}).get("usage", {})
                    artifact_kinds = [item.type for item in result.artifacts]
                    measurements.append(usage)
                    print(json.dumps({"回合": label, "状态": result.status.value, "能力": result.capability,
                                      "产物": artifact_kinds, "错误": (result.result or {}).get("error"),
                                      "路由": usage.get("route_calls", 0),
                                      "协调者": usage.get("model_calls", 0), "令牌": usage.get("tokens", 0),
                                      "耗时毫秒": round((time.monotonic() - started) * 1000)}, ensure_ascii=False), flush=True)
                    return result

                async def send(chat, label, message, *, command="auto", arguments=None, visual_spec=None, capability="auto"):
                    accepted = await rt.accept_turn(101, AcceptRuntimeTurn(
                        course_id=10, conversation_id=chat.id, request_id=label, message=message,
                        capability=capability, visual_spec=visual_spec,
                        command=RuntimeCommand(kind=command, arguments=arguments or {}),
                    ))
                    return await run_turn(accepted.turn_id, label)

                async def merge(chat):
                    await send(chat, "归并主题", "带我学习归并排序")
                    first = artifact(await send(chat, "流程演示", "来个流程演示图"))
                    second = artifact(await send(chat, "换长数组", "这个太短了，来个长点的数组"))
                    assert first and second and first["algorithm"] == second["algorithm"] == "merge_sort_full", (first and first["algorithm"], second and second["algorithm"])
                    assert len(second["parameters"]["values"]) > len(first["parameters"]["values"])
                    assert {"split", "merge"} <= {frame["phase"] for frame in second["process_steps"]}
                    assert second["process_steps"][-1]["array"] == sorted(second["parameters"]["values"])

                async def presentation(chat):
                    await send(chat, "展示续接主题", "带我学习归并排序")
                    original = await send(chat, "具体数组完整过程", "先看一个具体数组的完整归并过程")
                    old = next((item.data for item in original.artifacts if item.type == "demonstrate_method"), None)
                    assert old and old["parameters"]["values"] == [3, 1, 2, 5, 4], [item.type for item in original.artifacts]
                    change = await send(chat, "保留算例换展示", "换一种演示方法，这个不太好看")
                    assert change.wait is None and change.status.value == "finished", change.wait
                    new = artifact(change)
                    assert new and new["algorithm"] == "merge_sort_full" and new["presentation"] == "process"
                    assert new["parameters"]["values"] == old["parameters"]["values"]
                    assert {"split", "merge"} <= {frame["phase"] for frame in new["process_steps"]}
                    assert new["process_steps"][-1]["array"] == sorted(old["parameters"]["values"])
                    table = artifact(await send(chat, "换回逐趟表格", "还是换成表格看吧"))
                    assert table and table["presentation"] == "table"
                    assert table["parameters"]["values"] == old["parameters"]["values"]
                    assert table["steps"][-1]["values"] == sorted(old["parameters"]["values"])

                async def presentation_resume(chat):
                    original = await send(chat, "旧版固定演示", "用一个具体数组演示完整二路归并排序", capability="demo")
                    turn = await db.get(LearningTurn, original.turn_id)
                    assert any(item["type"] == "demonstrate_method" for item in turn.result["artifacts"])
                    turn.result = {**turn.result, "artifacts": [
                        {**item, "data": {key: value for key, value in item["data"].items() if key != "parameters"}}
                        for item in turn.result["artifacts"]
                    ]}
                    conversation = await db.get(LearningConversation, chat.id)
                    conversation.teaching_state = {**conversation.teaching_state, "example_arguments": {}}
                    await db.commit()

                    async def legacy_wait(turn, state, message):
                        return await rt._problem_data_wait(turn, state, message, "这段对话还没有可复用的例子")

                    with (patch("app.services.teaching_runtime.p4.demo.example_reference", return_value=({}, "")),
                          patch.object(rt, "_clarify_example_reference", side_effect=legacy_wait)):
                        waiting = await send(chat, "旧版澄清", "换一种演示方法，这个不太好看")
                    assert waiting.wait and waiting.wait.binding["input_mode"] == "problem_data"
                    accepted = await rt.resume_wait(101, waiting.wait.wait_id, ResumeRuntimeWait(
                        request_id="旧版澄清恢复", answer="完整二路归并排序",
                    ))
                    result = await run_turn(accepted.turn_id, "旧版澄清恢复")
                    assert not result.wait and result.status.value == "finished"
                    data = artifact(result)
                    assert data and data["algorithm"] == "merge_sort_full" and data["presentation"] == "process"
                    assert data["parameters"]["values"] == [3, 1, 2, 5, 4]

                async def graph(chat):
                    await send(chat, "BFS 原图", "用无向边 A-B、A-C、B-D、C-D，从 A 开始演示 BFS。", capability="demo")
                    reorder = artifact(await send(chat, "改邻接顺序", "用刚才那张图，把 A 的邻接顺序改成 C、B 后对照演示 BFS。"))
                    assert reorder and reorder["steps"][1]["queue"] == ["C", "B"]
                    delete = artifact(await send(chat, "删边留出表达", "沿用原图，移除 C-D，再给我演示 BFS。"))
                    assert delete and delete["parameters"]["edges"] == [["A", "B"], ["A", "C"], ["B", "D"]]
                    assert delete["parameters"]["neighbor_order"] == {"A": ["C", "B"]}
                    start = artifact(await send(chat, "同图换起点", "沿用上一步的图，把起点换成 B，再演示一遍 BFS。"))
                    assert start and start["parameters"]["edges"] == delete["parameters"]["edges"]
                    assert start["parameters"]["start"] == "B" and start["steps"][0]["queue"] == ["B"]

                async def floyd(chat):
                    await send(chat, "Dijkstra 原图", "用无向带权边 A-B(2)、A-C(5)、B-C(1)，从 A 开始用 Dijkstra 演示最短路径。", capability="demo")
                    switched = artifact(await send(chat, "改用 Floyd", "用刚才那张图，改用 Floyd 演示。"))
                    assert switched and switched["method"] == "floyd"
                    assert switched["parameters"]["weighted_edges"] == [["A", "B", 2], ["A", "C", 5], ["B", "C", 1]]

                async def switch(chat):
                    base = await send(chat, "队列原算例", "演示队列", capability="demo", visual_spec={
                        "kind": "linear", "structure": "circular_queue", "capacity": 3,
                        "operations": [3, 5, None, 8, 6],
                    })
                    question = await send(chat, "队列练习", "练习此例", command="practice_example",
                                          arguments={"base_turn_id": base.turn_id, "form": "state"})
                    assert question.wait
                    resume = await rt.resume_wait(101, question.wait.wait_id, ResumeRuntimeWait(
                        request_id="等待中换话题", answer="先不练了，给我讲一下堆排序"))
                    result = await run_turn(resume.turn_id, "换话题与诊断回读")
                    assert result.capability == "tutor" and "堆" in (result.result or {}).get("response_text", "")
                    assert artifact(result, "practice_feedback") is None
                    assert all(row.get("turn_id") != result.turn_id for row in await observations(db, 101, 10))

                async def repair(chat):
                    first = True

                    def inject_once(args):
                        nonlocal first
                        if first:
                            first = False
                            return {"algorithm": "multiway_merge", "description": "合成错误返回", "steps": []}
                        return simulate_example(args)

                    with patch("app.services.teaching_runtime.catalog.simulate_example", side_effect=inject_once):
                        result = await send(chat, "错误演算回环", "用 [7, 1, 6, 3] 画归并排序流程图", capability="demo")
                    data = artifact(result)
                    assert (result.result or {}).get("usage", {}).get("model_calls") == 1
                    assert data and data["algorithm"] == "merge_sort_full"
                    assert data["process_steps"][-1]["array"] == [1, 3, 6, 7]

                async def resume(result, label, message):
                    accepted = await rt.resume_wait(101, result.wait.wait_id, ResumeRuntimeWait(
                        request_id=label, answer=message,
                    ))
                    return await run_turn(accepted.turn_id, label)

                async def start_merge(chat, prefix):
                    await send(chat, f"{prefix}-主题", "带我学习归并排序")

                async def assert_compound(chat, text, order):
                    await start_merge(chat, "复合")
                    answer = await send(chat, "复合请求", text)
                    assert answer.status.value == "finished" and answer.wait is None, answer.result
                    assert [item.type for item in answer.artifacts].count("simulate_example") == 1
                    assert all(item.type != "demonstrate_method" for item in answer.artifacts)
                    visual = artifact(answer)
                    assert visual and visual["presentation"] == "process"
                    assert any(frame["phase"] == "split" for frame in visual["process_steps"])
                    reply = (answer.result or {}).get("response_text", "")
                    assert ("log" in reply.casefold() or "对数" in reply) and any(
                        word in reply for word in ("折半", "减半", "一半", "二分", "二等分", "对半", "n/2", "n / 2")
                    ), reply
                    page = await rt.event_page(101, answer.turn_id)
                    actual = [event["data"]["executed"] for event in page.events if event["type"] == "action_completed"]
                    assert actual == order, actual
                    usage = (answer.result or {})["usage"]
                    assert usage["route_calls"] == 1 and usage["model_calls"] > 0

                async def compound_forward(chat):
                    await assert_compound(chat, "；递归树共 log₂n 层？然后给我一个演示流程图", ["tutor", "demo"])

                async def compound_reverse(chat):
                    await assert_compound(chat, "先画归并排序的演示流程图，然后解释递归树为什么有 log₂n 层",
                                          ["demo", "tutor"])

                async def compound_ascii(chat):
                    await assert_compound(chat, "为什么递归树是 log2 n 层? 接着画归并排序流程图",
                                          ["tutor", "demo"])

                async def choice(chat, prefix):
                    question = await send(chat, f"{prefix}-单选", "来一道归并排序单选题")
                    assert question.wait.binding["question_type"] == "single_choice"
                    assert question.wait.options
                    return question

                def assert_fill(result):
                    assert result.wait and result.wait.binding.get("question_type") == "Fill_blanks", result.result
                    assert not result.wait.options
                    assert "填写" in result.wait.prompt

                async def typed_fill(chat):
                    question = await send(chat, "明确题型", "出一道归并排序填空题，不要选择题")
                    assert_fill(question)
                    row = await db.get(LearningTurn, question.turn_id)
                    frozen = rt._reviewed_question(row.wait_payload)
                    answered = await resume(question, "填空确定性判分", frozen.answer.replace(",", " "))
                    assert artifact(answered, "practice_feedback")["correct"] is True

                async def pending_format_switch(chat):
                    first = await choice(chat, "换题型")
                    second = await resume(first, "换掉单选", "不要这种题型，换一种")
                    assert_fill(second)
                    assert artifact(second, "practice_feedback") is None

                async def pending_choice_switch(chat):
                    first = await send(chat, "先给填空", "请出一道归并排序填空题")
                    assert_fill(first)
                    second = await resume(first, "改用单选", "换成单选题")
                    assert second.wait and second.wait.binding.get("question_type") == "single_choice", second.result
                    assert len(second.wait.options) == 4 and not artifact(second, "practice_feedback")

                async def pending_online(chat):
                    first = await choice(chat, "待答联网")
                    public_link = {
                        "title": "Mergesort", "original_title": "Mergesort", "language": "英文",
                        "publisher": "OpenDSA", "kind": "exercise", "guide": "外站练习索引",
                        "review_status": "discovered",
                        "url": "https://opendsa-server.cs.vt.edu/ODSA/Books/Catalog/html/Mergesort.html",
                    }
                    search = AsyncMock(wraps=discover) if live_search else AsyncMock(return_value=([public_link], "searched"))
                    request_index = AsyncMock(wraps=_load_opendsa_index)
                    with (patch("app.services.teaching_runtime.catalog.discover", new=search),
                          patch("app.services.learning_online_search._load_opendsa_index", new=request_index)):
                        result = await resume(first, "补充题源", "通过联网搜索")
                    search.assert_awaited_once_with("归并排序", "中文", "exercise", allow_other_language=True)
                    if live_search:
                        request_index.assert_awaited_once()
                    found = artifact(result, "find_reference")
                    assert found and found["online_status"] in {"searched", "empty", "unavailable"}, result.result
                    assert result.wait and result.wait.binding["question_type"] == "single_choice"
                    assert artifact(result, "practice_feedback") is None
                    if not live_search:
                        assert found["online_status"] == "searched" and any(
                            row["url"] == public_link["url"] and row.get("allowed_uses") == ["link"]
                            for row in found["sources"]
                        ), found
                    print(json.dumps({"检索模式": "真实外站" if live_search else "受控外站",
                                      "检索结果": found["online_status"],
                                      "来源卡数量": len(found["sources"])}, ensure_ascii=False), flush=True)

                async def pending_online_format(chat):
                    first = await choice(chat, "题型与题源")
                    with patch("app.services.teaching_runtime.catalog.discover",
                               new=AsyncMock(return_value=([], "empty"))) as search:
                        second = await resume(first, "外站无匹配", "联网找一道不同题型的归并排序题")
                    search.assert_awaited_once()
                    assert_fill(second)
                    assert artifact(second, "find_reference")["online_status"] == "empty"
                    assert "没有找到" in second.result["response_text"]

                async def unmatched_format(chat):
                    first = await choice(chat, "无候选")
                    result = await resume(first, "换证明题", "换成证明题")
                    assert not result.wait and artifact(result, "practice_feedback") is None
                    failure = artifact(result, "practice_constraint_unmet")
                    assert failure and failure["reason"] == "no_verified_candidate"
                    assert "没有符合" in result.result["response_text"]

                async def reference_explanation(chat):
                    demo = artifact(await send(chat, "固定输入过程图", "对 [3, 1, 2, 5, 4] 画一个归并排序演示流程图"))
                    frames = demo["process_steps"]
                    split = next(frame for frame in frames if frame["phase"] == "split")
                    assert split["left"] == [3, 1] and split["right"] == [2, 5, 4]
                    result = await send(chat, "解释刚才的分组", "沿用刚才的流程图，只解释原数组第一次拆出的左右两组各是什么。")
                    text = re.sub(r"\s", "", result.result["response_text"])
                    assert re.search(r"3[,，、]1", text) and re.search(r"2[,，、]5[,，、]4", text), text
                    assert not artifact(result), [item.type for item in result.artifacts]

                cases = (merge, presentation, presentation_resume, graph, floyd, switch, repair,
                         compound_forward, compound_reverse, compound_ascii, typed_fill,
                         pending_format_switch, pending_choice_switch, pending_online, pending_online_format,
                         unmatched_format, reference_explanation)
                for case in cases:
                    if selected and case.__name__ not in selected:
                        continue
                    chat = await rt.create_conversation(101, CreateRuntimeConversation(course_id=10))
                    start = len(measurements)
                    try:
                        await case(chat)
                        assert any(usage.get("tokens", 0) for usage in measurements[start:]), "该组没有收到真实模型用量"
                    except (AssertionError, AttributeError, KeyError, TypeError) as exc:
                        failures += 1
                        print(f"失败 {case.__name__} {exc}", flush=True)
                    else:
                        print(f"通过 {case.__name__}", flush=True)
    finally:
        await engine.dispose()
    print(f"共 {len(selected) or len(cases)} 组，失败 {failures} 组，记录 {len(measurements)} 个回合。", flush=True)
    return failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent-url", required=True, help="运行本轮 Agent 代码的本机地址")
    parser.add_argument("--case", action="append", choices=(
        "merge", "presentation", "presentation_resume", "graph", "floyd", "switch", "repair",
        "compound_forward", "compound_reverse", "compound_ascii", "typed_fill", "pending_format_switch",
        "pending_choice_switch", "pending_online", "pending_online_format", "unmatched_format", "reference_explanation",
    ), default=[])
    parser.add_argument("--live-search", action="store_true", help="让待答联网用例实际访问外站")
    args = parser.parse_args()
    endpoint = args.agent_url
    if urlparse(endpoint).hostname not in ("localhost", "127.0.0.1", "::1"):
        parser.error("请使用本机 Agent 地址")
    raise SystemExit(bool(asyncio.run(main(endpoint, set(args.case), live_search=args.live_search))))
