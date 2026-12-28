"""双端队列公开重复值与隐藏历史验证。无网络，真实传输由独立实验进程控制。"""
import asyncio
import hashlib
import json

import httpx
import pytest
from pydantic import ValidationError

from app.services import visual_pipeline as pipeline
from tools.visual_w14_open_capture import provider_failure
import test_visual_w14_history_facts as history
from test_visual_w14_action_buttons import DEQUE, click, fill, source_page
from test_visual_w14_compact_tree import SYSTEM
from test_visual_w14_fragment_feedback import tag_hint
from test_visual_w14_generated_repair import save
from test_visual_w14_product_recovery import agent, request_for, sample
from test_visual_w14_tree_loop import answer


TASK = """我想用手机练习双端队列。我常把删除一个元素和删光同值元素弄混。
请画四个位置，左为队首，右为队尾，初始从左到右 B、C。允许重复。四个按钮可从两端插入和删除。
每次显示最近成功删除的字母和它现在还有几份，操作后即时更新。用简短中文解释删掉一份的含义，
队满或空删都给原因，拒绝不改变队列和最近删除记录。回退一步撤销一次操作（含拒绝），可复位。
首行 @playTrace:read。输入 #arg 接受单个大写字母。操作 push_front、push_rear、pop_front、pop_rear，
按钮 id 为 do_ 加操作名，data-trace 为操作名，另有 #back #reset。插入记录操作名加空格和字母，
删除只记录操作名。快照 items 是从首到尾的字符串数组，size 是长度，last_result 是最近成功删除字母，
初始 null，reason 成功及初始为空串，满拒绝 capacity_full，空拒绝 empty_removal_rejected。"""


def messages():
    return [dict(role="system", content=SYSTEM + """
宿主提供文档和视口，仅输出局部片段。用普通容器、输入框和按钮，不用表单、链接、元数据或嵌入页面。
唯一 script 开闭标签各独占一行。运行时重放每次操作，包括拒绝。不要访问宿主全局对象。"""),
            dict(role="user", content=TASK)]


def cases():
    put_back, duplicate, different = history.examples()
    duplicate["steps"][1]["expected"] = dict(items=list("BCB"), index=1, size=3)
    duplicate["restoreAfter"] = 2
    for case in (duplicate, put_back, different):
        case["expected"].update(size=2, reason="")
    return [duplicate, put_back, different,
            dict(name="撤销删除恢复重复", steps=duplicate["steps"] + [click("back")],
                 restoreAfter=3, expected=dict(items=list("BCB"), size=3, last_result=None, index=1)),
            dict(name="尾删同值", steps=[fill("C"), click("do_push_front"), click("do_pop_rear")],
                 expected=dict(items=list("CB"), size=2, last_result="C", reason="", index=2)),
            dict(name="空删保留历史", steps=[click("do_pop_rear"), click("do_pop_front"),
                 click("do_pop_rear")], expected=dict(items=[], size=0, last_result="B",
                 reason="empty_removal_rejected", index=3)),
            dict(name="满队拒绝", steps=[fill("Y"), click("do_push_front"), fill("Z"),
                 click("do_push_rear"), fill("A"), click("do_push_front")],
                 expected=dict(items=list("YBCZ"), size=4, last_result=None, reason="capacity_full", index=3)),
            dict(name="复位清历史", steps=[click("do_pop_rear"), click("reset")],
                 expected=dict(items=list("BC"), size=2, index=0, last_result=None, reason=""))]


def failure(record, *, response=None, error=None):
    if not record["calls"] or "failure" in record or record.get("http") == 200 and not record["pending"]:
        return
    info = provider_failure(response, error)
    record.update(failure=info["failure"], category=info["category"], parameter=info["parameter"],
                  timeout_stage=info["timeout_stage"], pending=info["pending"],
                  unknown_calls=info["unknown_calls"], prompt=info["usage"]["prompt_tokens"],
                  output=info["usage"]["completion_tokens"])


async def evaluate(agent, directory, completion):
    req = request_for(agent, {"title": "双端队列"})
    req.instruction = TASK
    req.slot.update(state_schema="lesson.deque.v1", acceptance=[dict(id="a", check="双端删除与同值数量")])
    return await evaluate_suite(agent, directory, completion, req, cases(), deque_facts)


def deque_facts(suite, rows):
    return history.public_facts(suite[0], rows, removed_step=3, result_key="last_result", members_key="items")


async def evaluate_suite(agent, directory, completion, req, suite, public_facts=None):
    report = dict(stage="parse", response=hashlib.sha256(completion.content.encode()).hexdigest())
    try:
        product = agent._parse_completion("compose", req, agent.Slot.model_validate(req.slot), completion)
        report["stage"] = "static"
        html = pipeline.bundle_trace(product["html"])
        pipeline.check_html(html)
        report.update(stage="browser", original=save(directory, "source.json",
                      agent.parse_json_object(completion.content)), bundle=pipeline.digest(html))
        rows = await pipeline.inspect_browser(html, suite)
        if len(rows) != 4 * len(suite) or any(type(r.get("matched")) is not bool or
                                               not isinstance(r.get("mismatches"), list) for r in rows):
            raise ValueError("不完整报告")
        passed = sum(r["ok"] and r["matched"] and not r["mismatches"] for r in rows)
        facts = public_facts(suite, rows) if public_facts else None
        report.update(total=len(rows), passed=passed, public=facts,
                      reason="behavior_verified" if passed == len(rows) else "behavior_mismatch")
        return rows
    except agent._ProductViolation as exc:
        report.update(stage="contract", reason=exc.rule)
    except ValidationError as exc:
        report.update(stage="contract", reason="schema", errors=[e["type"] for e in exc.errors()[:6]])
    except pipeline.FragmentRejected as exc:
        report.update(stage="static", reason=exc.code, diagnostic=tag_hint(exc))
    except (ValueError, pipeline.ActionFailure, pipeline.VerificationUnavailable) as exc:
        report["reason"] = type(exc).__name__
    finally:
        save(directory, "check.json", report)


def test_deque(agent, tmp_path):
    page, _ = sample()
    del page["snapshot_fields"]["reason"]["text_data"]
    page["html"] = source_page(DEQUE, dict(push_front="首插", push_rear="尾插", pop_front="首删", pop_rear="尾删"))
    rows = asyncio.run(evaluate(agent, tmp_path, answer(page)))
    report = json.loads((tmp_path / "check.json").read_bytes())
    assert rows and report["passed"] == 32, report
    assert report["public"] == dict(removed="B", present=True, steps_to_before=1)
    assert all(c["name"] not in str(messages()) for c in cases()[1:])


@pytest.mark.parametrize("status", [400, 429, None])
def test_hook(agent, status):
    from learning_agent.llm_planning import DeepSeekTransport, ModelSettings, RoleRejected
    record = dict(calls=0, pending=0)

    def send(req):
        record.update(calls=record["calls"] + 1, pending=1)
        if status is None:
            raise httpx.ReadTimeout("私密", request=req)
        return httpx.Response(status, json=dict(error=dict(code="invalid_parameter", message="私密"),
                                               usage=dict(prompt_tokens=13)))

    async def receipt(response):
        record["http"] = response.status_code
        await response.aread()
        failure(record, response=response)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(send), trust_env=False,
                                     event_hooks={"response": [receipt]}) as client:
            with pytest.raises(RoleRejected) as exc:
                await DeepSeekTransport(ModelSettings(api_key="offline"), client).complete(
                    messages(), max_tokens=49152, thinking=True, retries=0)
            failure(record, error=exc.value)

    asyncio.run(run())
    assert record["calls"] == record["unknown_calls"] == 1 and "私密" not in str(record)
    if status is None:
        assert record["pending"] == 1 and record["timeout_stage"] == "read"
    else:
        assert record["pending"] == 0 and record["timeout_stage"] is None
        assert record["category"] == "invalid_parameter" and record["prompt"] == 13
