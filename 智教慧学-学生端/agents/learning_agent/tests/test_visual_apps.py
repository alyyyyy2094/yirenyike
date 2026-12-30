"""教学应用五阶段协议与负向审核。"""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx
from pydantic import SecretStr

from learning_agent.service import create_app
from learning_agent.settings import ModelSettings

SLOT = dict(id="s1", section_id="main", delivery="canvas", form="操作实验",
            required_actions=["入栈"], acceptance=[dict(id="limit", check="栈满时不写入")],
            evidence_refs=[], state_schema="demo.v1", risk="high")
INTENT = dict(goal="共享存储", required=["相向增长"], excluded=["固定分区"],
              data_policy="illustrative", givens=[], convention="下标从零开始", assumptions=[], supersedes=[])


class VisualApps(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        settings = ModelSettings(api_key=SecretStr("test"))
        app = create_app(settings, SecretStr("secret"))
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                        headers={"X-Service-Token": "secret", "X-Student-ID": "42"})
        self.addAsyncCleanup(self.client.aclose)
        self.body = dict(student_id="42", instruction="共享栈演示")

    async def call(self, phase, output, code=200):
        with patch("learning_agent.visual_apps.DeepSeekTransport.complete",
                   return_value=SimpleNamespace(content=json.dumps(output), prompt_tokens=10,
                                                completion_tokens=20)) as model:
            response = await self.client.post("/visual-apps/" + phase, json=self.body)
            if model.called:
                self.prompt = model.call_args.args[0][0]["content"]
                self.sent = json.loads(model.call_args.args[0][1]["content"])
            self.assertEqual(response.status_code, code, response.text)
            if code == 200:
                self.assertNotIn("student_id", model.call_args.args[0][1]["content"])
                self.assertEqual(model.call_args.kwargs["retries"], 0)
                self.assertEqual(model.call_args.kwargs["connect_seconds"], 15.0)
                self.assertEqual(response.json()["usage"]["completion_tokens"], 20)
            return response.json()

    async def test_visual_connection_window_does_not_change_other_calls(self):
        from learning_agent.llm_planning import DeepSeekTransport

        seen = []

        def respond(request):
            seen.append(request.extensions["timeout"])
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
            })

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            transport = DeepSeekTransport(ModelSettings(api_key=SecretStr("offline")), client)
            await transport.complete([], timeout_seconds=120, connect_seconds=15, retries=0)
            await transport.complete([], timeout_seconds=120, retries=0)
        self.assertEqual([(t["connect"], t["read"]) for t in seen], [(15, 120), (5, 120)])

    async def test_transport_error_is_not_a_model_format_error(self):
        with patch("learning_agent.visual_apps.DeepSeekTransport.complete", side_effect=ValueError("连接异常")):
            response = await self.client.post("/visual-apps/plan", json=self.body)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("X-Visual-Error", response.headers)
        with patch("learning_agent.visual_apps.DeepSeekTransport.complete",
                   return_value=SimpleNamespace(content="{}")):
            response = await self.client.post("/visual-apps/plan", json=self.body)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.headers.get("X-Visual-Error"), "invalid_output")

    async def test_plan_distinguishes_local_observations(self):
        self.body["context"] = {"evidence_index": {"diagnosis": "diagnosis"},
                                "diagnosis_context": {"local_observation_refs": ["obs1"]}}
        slot = dict(SLOT, evidence_refs=["diagnosis"])
        result = await self.call("plan", dict(intent=INTENT, plan=dict(needed=True, dominance="ui", slots=[slot])))
        self.assertIn("context.evidence_index", self.prompt)
        self.assertEqual(result["plan"]["slots"][0]["evidence_refs"], ["diagnosis"])

    async def test_no_external_evidence(self):
        slot = {k: v for k, v in SLOT.items() if k != "evidence_refs"}
        result = await self.call("plan", dict(intent=INTENT, plan=dict(needed=True, dominance="ui", slots=[slot])))
        self.assertEqual(result["plan"]["slots"][0]["evidence_refs"], [])

    async def test_missing_usage(self):
        output = dict(intent=INTENT, plan=dict(needed=True, dominance="ui", slots=[SLOT]))
        completion = SimpleNamespace(content=json.dumps(output), prompt_tokens=None, completion_tokens=20)
        with patch("learning_agent.visual_apps.DeepSeekTransport.complete", return_value=completion):
            response = await self.client.post("/visual-apps/plan", json=self.body)
        self.assertEqual(response.json()["usage"], {"prompt_tokens": None, "completion_tokens": 20})

    async def test_supplement_does_not_request_another_full_suite(self):
        self.body.update(slot=SLOT, plan_hash="abc", intent=INTENT)
        artifact = await self.call("compose", dict(title="栈", html='<button id="push">点击压入一个元素</button>'))
        self.body.update(artifact=artifact)
        suite = dict(cases=[dict(name="入栈", steps=[dict(action="click", selector="#push")],
                                 expected=dict(size=1))])
        await self.call("tests", suite)
        self.assertIn("设计3个精确用例", self.prompt)
        self.body.update(issues=dict(missing_checks=[dict(id="limit", status="unknown")], existing=[]))
        for mapping in (None, {"capacity": 4}):
            self.body.update(artifact=dict(artifact, shared_stack=mapping))
            await self.call("tests", suite)
            self.assertNotIn("设计3个", self.prompt)
            self.assertIn("只返回这一例", self.prompt)

    async def test_tests_format_retry_uses_fixed_hint_without_prereview(self):
        self.body.update(slot=SLOT, plan_hash="abc", intent=INTENT)
        product = await self.call(
            "compose", dict(title="栈", html='<button id="push">点击压入一个元素</button>'),
        )
        self.assertIn("LearningUI.stateChanged", self.prompt)
        self.assertIn("不得只重绘不上报", self.prompt)
        self.assertIn("不得出现横向滚动", self.prompt)
        self.assertIn("脚本加载并完成首次渲染后必须立即调用 LearningUI.stateChanged", self.prompt)
        self.body.update(artifact=product, issues=["固定分类格式提示"])
        suite = dict(cases=[dict(name="入栈", steps=[dict(action="click", selector="#push")],
                                 expected=dict(size=1))])
        await self.call("tests", suite)
        self.assertIn("本次是输出格式重试", self.prompt)
        self.assertIn("顶层只含 cases", self.prompt)
        self.assertNotIn("这是执行前的独立测试复核", self.prompt)
        self.assertEqual(self.sent["issues"], ["固定分类格式提示"])

    async def test_count_scope_is_consistent(self):
        self.body.update(slot=SLOT, plan_hash="abc", intent=INTENT)
        field = dict(kind="number", meaning="搬运次数", result_scope="last_operation")
        product = dict(title="栈", html='<button id="push">点击加入一个元素</button>',
                       snapshot_fields={"cost": field})
        single = await self.call("compose", product)
        self.assertEqual(single["snapshot_fields"]["cost"]["result_scope"], "last_operation")
        field["cumulative"] = True
        await self.call("compose", product, 503)
        field.pop("result_scope")
        total = await self.call("compose", product)
        self.assertTrue(total["snapshot_fields"]["cost"]["cumulative"])
        field["kind"] = "string"
        await self.call("compose", product, 503)

    async def test_stack_queue_return_contract(self):
        self.body.update(slot=SLOT, plan_hash="abc", intent=INTENT)
        artifact = await self.call("compose", dict(title="队列", html='<button id="push">点击加入一个元素</button>'))
        prompts = [self.prompt]
        self.body.update(artifact=artifact)
        await self.call("tests", dict(cases=[dict(name="入队", steps=[dict(action="click", selector="#push")],
                                                  expected=dict(size=1))]))
        prompts.append(self.prompt)
        self.body.pop("artifact")
        self.body.update(observations={"inputs": [{"keys": ["result"]}]})
        await self.call("reference", {"contract": "unclear"})
        prompts.append(self.prompt)
        for prompt in prompts:
            self.assertIn("入栈和入队均返回 null", prompt)
            self.assertIn("内部搬运不覆盖对外结果", prompt)
            self.assertIn("返回 null 且 ok=false", prompt)
            self.assertIn("成功插入返回 null 但 ok=true", prompt)
            self.assertIn("即使判空结果为 false 也有 ok=true", prompt)
            self.assertIn("不改变 state、history", prompt)
            self.assertIn("每次对外操作都重新计数", prompt)
            self.assertIn("本次未发生相应动作则为 0", prompt)
            self.assertIn("不与 last_operation 混用", prompt)

    async def test_reset_contract_applies_to_independent_roles(self):
        self.body.update(slot=SLOT, plan_hash="abc", intent=INTENT)
        product = dict(title="交互演示", html='<button id="reset">恢复整个实验初始输入</button>')
        artifact = await self.call("compose", product)
        self.assertIn("完整复位恢复原始输入", self.prompt)
        self.body.update(artifact=artifact)
        await self.call("tests", dict(cases=[dict(name="恢复", steps=[dict(action="click", selector="#reset")],
                                                  expected=dict(size=0))]))
        self.assertIn("拒绝操作与复位须分开取证", self.prompt)
        self.body.pop("artifact")
        self.body.update(observations={"inputs": [{"keys": ["size"]}]})
        await self.call("reference", {"contract": "unclear"})
        self.assertIn("完整复位恢复原始输入", self.prompt)
        self.assertIn("input.initial", self.prompt)

    async def test_reference_without_artifact(self):
        self.body.update(slot=SLOT, intent=INTENT, observations={"inputs": [{"keys": ["size"]}]})
        await self.call("reference", {"contract": "consistent", "program": "input => ({size:input.steps.length})"})
        await self.call("reference", {"contract": "consistent", "program": ""}, 503)

        await self.call("reference", {"contract": "conflict"})
        await self.call("reference", {"contract": "unclear", "program": "x=>x"}, 503)

    async def test_snapshot_representation_is_bound_before_tests(self):
        self.body.update(slot=SLOT, plan_hash="abc", intent=INTENT)
        fields = {"phase": dict(kind="string", meaning="当前阶段", labels={"advanceStep": "推进"})}
        source = dict(title="实验", snapshot_fields=fields,
                      html='<button id="go">推进实验中的下一个步骤</button>')
        artifact = await self.call("compose", source)
        self.assertEqual(artifact["snapshot_fields"], fields)
        self.body.update(artifact=artifact)
        patched = await self.call("repair", {"changes": [{"before": "推进", "after": "执行"}]})
        self.assertEqual(patched["snapshot_fields"], fields)
        changed = {"phase": dict(kind="string", meaning="当前阶段", labels={"go": "推进"})}
        await self.call("repair", dict(source, snapshot_fields=changed), 503)
        await self.call("compose", dict(source, snapshot_fields={"phase": {"kind": "raw"}}), 503)

    async def test_invalid_json_object_logs_only_category(self):
        self.body.update(slot=SLOT, intent=INTENT, artifact={"title": "实验"})
        with self.assertLogs("learning_agent.access", level="WARNING") as logs:
            await self.call("tests", ["不得记录原文"], 503)
        messages = " ".join(logs.output)
        self.assertIn("phase=tests category=json_object", messages)
        self.assertNotIn("不得记录原文", messages)

    async def test_mixed_literals_require_data_or_enum_contract(self):
        self.body.update(slot=SLOT, intent=INTENT, plan_hash="hash")
        field = dict(kind="mixed", meaning="操作返回值", nullable=True, result_scope="last_operation")
        product = dict(title="操作", html='<button id="op">执行一次完整操作</button>',
                       snapshot_fields={"result": field})
        async def check(value, status):
            await self.call("tests", dict(cases=[dict(name="检查返回值",
                            steps=[dict(action="click", selector="#op")], expected={"result": value})]), status)

        self.body["artifact"] = await self.call("compose", product)
        self.assertEqual(self.body["artifact"]["snapshot_fields"]["result"]["result_scope"], "last_operation")
        with self.assertLogs("learning_agent.access", level="WARNING") as logs:
            await check("操作失败：没有元素", 503)
        messages = " ".join(logs.output)
        self.assertIn("phase=tests category=undeclared_text", messages)
        self.assertNotIn("没有元素", messages)
        await check(0, 200)
        await check(None, 200)
        field["labels"] = {"empty": "空结构"}
        self.body["artifact"] = await self.call("compose", product)
        await check("empty", 200)
        await check("空结构", 503)
        field["text_data"] = True
        await self.call("compose", product, 503)
        del field["labels"]
        self.body["artifact"] = await self.call("compose", product)
        await check("真实输入", 200)

    async def test_plan_check_coverage(self):
        self.body.update(slot=SLOT, intent=INTENT)
        row = dict(id="limit", status="fail", reason="容量不一致", correction="核对容量边界")
        await self.call("plan_check", dict(findings=[row]))
        await self.call("plan_check", dict(findings=[row, row]), 503)
        await self.call("plan_check", dict(findings=[dict(row, status="pass")]), 503)
        await self.call("plan_check", dict(findings=[dict(row, id="missing")]), 503)

    async def test_plan_check_continuation(self):
        self.body.update(slot=dict(SLOT, acceptance=[dict(id=k, check=k) for k in ("a", "b")]), intent=INTENT)
        step = dict(op="remove", end="left")
        first = dict(id="a", status="pass", reason="先取", sequence=dict(
            initial=[1, 2], steps=[step], result=1, items=[2]))
        last = dict(id="b", status="pass", reason="再取", continues_from="a", sequence=dict(
            initial=[2], steps=[step], result=2, items=[]))
        out = await self.call("plan_check", dict(findings=[last, first]))
        self.assertEqual(out["findings"][0]["continues_from"], "a")
        self.body.update(observations={"continues_from": {"a": None, "b": "a"},
                                       "original": [dict(id="a", check="旧版要求"), dict(id="b", check="b")]})
        await self.call("plan_check", dict(findings=[first, last]))
        self.assertIn("不得新增关联", self.prompt)
        self.assertEqual(list(self.sent)[-1], "slot")
        self.assertEqual(self.sent["observations"]["original"][0]["check"], "旧版要求")
        self.assertEqual(self.sent["slot"]["acceptance"][0]["check"], "a")
        self.assertEqual(self.sent["observations"]["continues_from"], {"a": None, "b": "a"})
        for invalid in (dict(last, continues_from="b"), dict(last, sequence=None),
                        dict(last, sequence=dict(last["sequence"], steps=[dict(op="reset")]))):
            await self.call("plan_check", dict(findings=[first, invalid]), 503)

    async def test_repair_browser_mismatch_requires_logic_change(self):
        product = dict(title="实验", html='<button id="go">执行一次操作</button>')
        self.body.update(slot=SLOT, plan_hash="abc", intent=INTENT, artifact=product,
                         issues={"first_failure": {
                             "name": "顺序", "width": 960, "categories": ["snapshot_mismatch"],
                             "mismatches": [{"index": 1, "key": "result", "expected": ["1"],
                                             "actual": ["2"], "keys": ["result"]}],
                             "mismatch_count": 1},
                             "other_failures": [], "cases": [], "reference_count": 0})
        await self.call("repair", dict(
            product, html='<button id="go">执行下一步操作</button>'))
        self.assertIn("必须修改产生该字段的实际算法或数据结构计算逻辑", self.prompt)
        self.assertIn("不得返回与当前 artifact 等价的 HTML/snapshot_fields", self.prompt)

    async def test_repair_initialization_rewrite_prompt(self):
        product = dict(title="实验", html='<button id="go">执行一次操作</button>')
        self.body.update(slot=SLOT, plan_hash="abc", intent=INTENT, artifact=product,
                         issues=["初始化缺失兜底：请从头完整重写完整制品",
                                 {"error": "初始化异常", "observed": {"controls": [], "initial": None}}])
        await self.call("repair", dict(product, html='<button id="go">执行下一步操作</button>'))
        self.assertIn("本次是初始化缺失后的完整重写兜底", self.prompt)
        self.assertIn("不得返回旧 HTML 或仅做局部替换", self.prompt)

    async def test_tests_and_reference_do_not_guess_unspecified_algorithm_fields(self):
        self.body.update(slot=SLOT, plan_hash="abc", intent=INTENT,
                         artifact=dict(title="排序", html='<button id="go">执行一次操作</button>'))
        await self.call("tests", dict(cases=[dict(
            name="终态", steps=[dict(action="click", selector="#go")], expected={"size": 1})]))
        self.assertIn("只断言由题设与 convention 唯一确定的字段", self.prompt)
        self.assertIn("快速排序稳定性反例只断言按约定执行后的最终相对次序", self.prompt)
        self.assertIn("每例 expected 最多断言 1 至 2 个可由题设唯一推出的顶层键", self.prompt)
        self.assertIn("不要同时断言 pivot、pivotIndex、i、j、stepIndex、totalSteps、log、status", self.prompt)
        self.assertIn("稳定性/排序反例只断言 result", self.prompt)
        self.assertIn("禁止同时断言 stable、verdict、status", self.prompt)
        self.assertIn("稳定性以终态数组中带 tag 或身份标记的相等元素相对次序为准", self.prompt)
        self.assertIn("不得照抄未经验算的验收句", self.prompt)
        self.body.pop("artifact", None)
        self.body.update(observations={"inputs": [{"keys": ["size"]}]})
        await self.call("reference", {"contract": "unclear"})
        self.assertIn("字段值若依赖题设未固定的枢轴、比较符号、相等元素身份", self.prompt)
        self.assertIn("无法唯一确定时返回 contract=unclear 或 conflict", self.prompt)

    async def test_plan_check_sequence(self):
        self.body.update(slot=SLOT, intent=INTENT)
        trace = dict(initial=[1], steps=[dict(op="remove", end="left")], result=1, items=[])
        row = dict(id="limit", status="pass", reason="按顺序取出", sequence=trace)
        await self.call("plan_check", dict(findings=[row]))
        self.assertIn("initial 取本项操作前的完整逻辑序列", self.prompt)
        self.assertIn('"sequence":{"initial":', self.prompt)
        self.assertIn("不得因含多个内部容器而省略", self.prompt)
        self.assertIn("内部倒序搬运不改变逻辑顺序", self.prompt)
        self.assertIn("排序分趟、比较、交换、分区、稳定性反例", self.prompt)
        self.assertIn("不得把这些过程硬套为 remove/insert", self.prompt)
        self.assertIn("直接省略 sequence 字段", self.prompt)
        self.assertIn("每条 finding 仅限 id、continues_from、sequence、reason、status、correction 字段", self.prompt)
        self.assertIn("status 只能取 pass 或 fail，禁止返回 unknown", self.prompt)
        self.assertIn("仅 status=fail 时 correction 必须非空", self.prompt)
        self.assertIn('当前 slot.acceptance 的 id 依次为 ["limit"]', self.prompt)
        self.assertIn("status 只能是 pass 或 fail，禁止 unknown", self.prompt)
        self.assertIn("输出前必须自检四项", self.prompt)
        self.assertIn("非序列项不输出 sequence 与 continues_from", self.prompt)
        for invalid in (dict(result=True), dict(steps=[]), dict(initial=[False]),
                        dict(steps=[dict(op="remove", end="left", value=1)])):
            await self.call("plan_check", dict(findings=[dict(row, sequence={**trace, **invalid})]), 503)

    async def test_plan_check_retry_uses_fixed_contract_rule(self):
        cases = [
            ("plan_check_ids", "复核条目 id 与 slot.acceptance 不一致"),
            ("plan_check_continuation", "continues_from/sequence 接续非法"),
            ("plan_check_correction", "status 与 correction 矛盾"),
        ]
        for detail, phrase in cases:
            self.body.update(slot=SLOT, intent=INTENT, issues=["invalid_output"],
                             retry_contract=detail)
            await self.call("plan_check", dict(findings=[dict(id="limit", status="pass", reason="核对")]))
            self.assertIn(phrase, self.sent["format_retry"])
            self.assertIn(phrase, self.prompt)

    async def test_plan_check_retry_states_exact_fields_and_correction_rules(self):
        self.body.update(slot=SLOT, intent=INTENT, issues=["invalid_output"])
        await self.call("plan_check", dict(findings=[dict(id="limit", status="pass", reason="核对")]))
        self.assertIn("必须恰好覆盖 slot.acceptance 全部 id 且每项出现一次", self.sent["format_retry"])
        self.assertIn("status 只能是 pass 或 fail，禁止 unknown", self.sent["format_retry"])
        self.assertIn("status=pass 时 correction 必须为空字符串", self.sent["format_retry"])
        self.assertIn("不要输出额外字段", self.sent["format_retry"])

    async def test_traversal_graph_initial_and_reset_are_empty(self):
        graph_slot = dict(SLOT, state_schema="traversal.graph.v1",
                          acceptance=[dict(id="limit", check="同步展示 BFS 与 DFS")])
        self.body.update(instruction="同一张图上同步对比 BFS 和 DFS", context={}, slot=graph_slot, intent=INTENT)
        await self.call("plan", dict(intent=INTENT, plan=dict(
            needed=True, dominance="ui", slots=[graph_slot])))
        self.assertIn("第 1 次 #next 才访问起点", self.prompt)
        self.body.update(plan_hash="abc")
        await self.call("compose", dict(
            title="图遍历", html='<button id="next">下一步</button><button id="runAll">全部完成</button><button id="reset">复位</button>'))
        self.assertIn("不得在初态或复位时把起点预置入队列/栈", self.prompt)
        self.assertIn("复位后访问序列、队列、栈均为空", self.prompt)
        self.assertIn("done=true、待访问队列与栈为空", self.prompt)
        self.assertIn("DFS 待访问栈在入栈和展示时去重", self.prompt)
        self.assertIn("迭代式 DFS 必须按逆序压栈：先 push 最后一个邻居", self.prompt)
        self.assertIn("禁止按正向顺序逐个 push", self.prompt)
        self.assertIn("expected 仅允许 bfsOrder、dfsOrder 两个顶层数组", self.prompt)
        self.assertIn("不得编写与独立参考同路径不同预期的用例", self.prompt)

    async def test_independent_recount(self):
        self.body.update(slot=SLOT, intent=INTENT, observations={"input": {"keys": ["cost"]}})
        await self.call("recount", dict(additive=True, rule="逐次累计", program="input => ({deltas:input.steps.map(()=>1)})"))
        await self.call("recount", dict(additive=True, rule="逐次累计", deltas=[True]), 503)

    async def test_phases(self):
        result = await self.call("plan", dict(intent=INTENT, plan=dict(needed=True, dominance="ui", slots=[SLOT])))
        self.assertIn("快速排序稳定性等反例必须按约定分区实现逐步交换到终态", self.prompt)
        self.assertIn("中间曾换位但终态恢复原次序不算不稳定", self.prompt)
        self.assertIn("每个槽的 acceptance 控制在 1 至 2 条", self.prompt)
        self.assertIn("不要把 i/j 指针、stepIndex、totalSteps、日志等内部过程量列为验收条件", self.prompt)
        self.assertIn("稳定性/排序反例的预期应落在 `result`", self.prompt)
        self.assertIn("不要额外把 `stable`、`verdict`、`status`", self.prompt)
        self.assertEqual(result["intent"]["original"], self.body["instruction"])
        self.body.update(slot=SLOT, plan_hash="abc", intent=result["intent"])
        product = dict(title="实验", html='<button id="push">向左栈压入一个元素</button>')
        artifact = await self.call("compose", product)
        self.assertEqual(artifact["plan_hash"], "abc")
        self.body.update(artifact=artifact)
        await self.call("tests", dict(cases=[dict(name="入栈", steps=[dict(action="click", selector="#push")],
                                                  expected=dict(left=0))]))
        self.body.update(observations=[dict(left=-1)])
        failed = dict(id="limit", status="fail", reason="未变化")
        await self.call("review", dict(verdict="fail", checks=[failed]))
        self.body.update(issues=[failed])
        await self.call("repair", product)
        self.assertIn("若修复简报的 observed_summary 显示 has_initial=false", self.prompt)
        patched = await self.call("repair", {"changes": [{"before": "向左", "after": "向右"}]})
        self.assertIn("向右", patched["html"])
        await self.call("repair", {"changes": [{"before": "不存在", "after": "向右"}]}, 503)

    async def test_explanation(self):
        self.body.update(context={"snapshot": {"left": -1}})
        await self.call("explain", {"answer": "左栈为空。"})
        self.assertIn("不得用教学目标中的初始例题覆盖实际操作", self.prompt)
        self.assertIn("answer 只写该数值的字符串", self.prompt)
        await self.call("explain", {"answer": "说明", "score": 1}, 503)

    async def test_invalid(self):
        await self.call("plan", dict(intent=INTENT, plan=dict(needed=True, dominance="ui", slots=[SLOT, SLOT])), 503)
        self.body.update(slot=SLOT, plan_hash="abc", artifact={"title": "演示"})
        await self.call("compose", dict(title="实验", html="字" * 22000), 503)
        await self.call("tests", dict(cases=[dict(name="错误", steps=[dict(action="eval", selector="x")],
                                                  expected={"x": True})]), 503)
        for key in ("limit", "other"):
            await self.call("review", dict(verdict="pass", checks=[dict(id=key, status="pass", reason="自报")]), 503)

    async def test_identity(self):
        self.body.update(student_id="43")
        await self.call("plan", {}, 403)
        self.body.update(student_id="42", permissions={"write": True})
        await self.call("plan", {}, 422)

    async def test_slot_protocol_survives_repair(self):
        product = dict(title="模拟", html='<button id="step">执行下一步操作</button>')
        self.body.update(instruction="共享栈和队列分别演示", slot=SLOT, plan_hash="abc")
        await self.call("compose", product)
        self.assertNotIn("本次必须首先输出 shared_stack", self.prompt)
        self.body.update(instruction="容量改为12", slot=dict(SLOT, state_schema="shared.stack.v1"),
                         artifact=product, issues={"error": "容量不符"})
        await self.call("repair", product)
        self.assertIn("本次必须首先输出 shared_stack", self.prompt)

    async def test_replanning_keeps_contract(self):
        result = dict(intent=INTENT, plan=dict(needed=True, dominance="ui", slots=[SLOT]))
        await self.call("plan", result)
        self.assertNotIn("上次规划未通过", self.prompt)
        self.body.update(issues=["请核对计划字段"])
        await self.call("plan", result)
        self.assertIn("上次规划未通过", self.prompt)
        self.assertIn("不可删去目标", self.prompt)
        invalid = dict(SLOT, state_schema="非法标识")
        await self.call("plan", dict(intent=INTENT, plan=dict(needed=True, dominance="ui", slots=[invalid])), 503)

    async def test_additive_edit_keeps_previous_state_separate_and_checks_current_ids(self):
        previous = dict(artifact={"html": "<button>原操作</button>"}, state={"snapshot": {"size": 3}})
        self.body.update(mode="edit", instruction="加长度显示", slot=SLOT, plan_hash="abc",
                         intent=INTENT, previous=previous)
        artifact = await self.call("compose", dict(title="栈", html='<button id="push">点击压入一个元素</button>'))
        self.assertEqual(self.sent["previous"], previous)
        self.assertIn("不可把当前操作硬编码成复位初态", self.prompt)
        self.body.update(artifact=artifact, observations={"runs": [{"ok": True}]})
        check = dict(id="limit", status="unknown", reason="缺少满栈操作")
        await self.call("review", dict(verdict="unknown", checks=[check]))
        self.assertIn("本轮 slot.acceptance", self.prompt)
        await self.call("review", dict(verdict="pass", checks=[check]), 503)
        await self.call("review", dict(verdict="unknown", checks=[dict(check, id="old")]), 503)

    async def test_edit_plan_inheritance(self):
        previous = dict(required=["保留操作"], excluded=["自动播放"],
                        required_actions=["入栈"], convention="下标从零开始")
        self.body.update(mode="edit", instruction="增加代码视图，不要自动播放",
                         context={"previous_requirements": previous})
        plan = dict(needed=True, dominance="ui", slots=[SLOT])
        intent = dict(INTENT, required=previous["required"], excluded=previous["excluded"])
        await self.call("plan", dict(intent=intent, plan=plan))
        self.assertIn("context.previous_requirements", self.prompt)
        self.assertIn("多视图共享一份算法状态", self.prompt)
        self.assertIn("原样复制 previous_requirements.convention", self.prompt)
        await self.call("plan", dict(intent=dict(intent, supersedes=["不存在"]), plan=plan), 503)
        await self.call("plan", dict(intent=intent, plan=dict(plan, slots=[SLOT, dict(SLOT, id="s2")])), 503)
        changed = dict(intent, convention="下标从一开始")
        await self.call("plan", dict(intent=changed, plan=plan), 503)
        self.body["instruction"] = "改为下标从一开始"
        changed["supersedes"] = [previous["convention"]]
        await self.call("plan", dict(intent=changed, plan=plan))

    async def test_free_canvas_without_tools(self):
        self.body.update(instruction="双栈实现队列，联动展示转移和出队，不共享数组", context={})
        slot = dict(SLOT, required_actions=["转移", "出队"], state_schema="custom.queue.v1",
                    acceptance=[dict(id="order", check="转移后先入先出")])
        intent = dict(INTENT, goal="双栈队列", required=["先入先出"], excluded=["共享数组"])
        result = await self.call("plan", dict(intent=intent, plan=dict(needed=True, dominance="ui", slots=[slot])))
        self.assertIn("缺少专用工具时仍用 canvas", self.prompt)
        self.body.update(slot=result["plan"]["slots"][0], plan_hash="abc", intent=result["intent"])
        await self.call("compose", dict(title="转移", html="<button id='dequeue'>出队并联动展示转移</button>"))
        self.assertNotIn("本次必须首先输出 shared_stack", self.prompt)
