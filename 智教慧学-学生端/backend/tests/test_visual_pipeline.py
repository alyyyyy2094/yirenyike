import asyncio

import pytest
from app.services import visual_pipeline as pipeline


@pytest.mark.parametrize("code", ["<iframe>", "<script>fetch('/')</script>", "<meta http-equiv=refresh>",
                                  "<script>new Function('x')</script>", "<a href='/'>"])
def test_untrusted(code):
    with pytest.raises(ValueError):
        pipeline.check_html(code)


def test_fragment_boundaries():
    pipeline.check_html("<script>const parent = 3; for(let i=0;i<a.length;i++)run(i)</script>")
    for code in ("<A href='#x'>", "<script>parent.location='x'</script>",
                 "<img src=https://example.org>", "<svg><use href='//external'/></svg>"):
        with pytest.raises(ValueError):
            pipeline.check_html(code)


def test_repair_retains_original_oracle(monkeypatch):
    calls = []
    runs = []
    slot = {"id": "abc", "state_schema": "v1", "delivery": "canvas", "acceptance": [{"id": "c"}]}

    async def call(self, path, payload, **kwargs):
        phase = path.split("/")[-1]
        calls.append(phase)
        if phase == "plan":
            return dict(intent={"data_policy": "exact"}, plan={"slots": [slot]})
        if phase == "tests":
            return dict(cases=[dict(name="边界", steps=[dict(action="click", selector="#go")], expected={"x": 1})])
        if phase == "review":
            return dict(verdict="pass", checks=[dict(id="c", status="pass", reason="证据一致")])
        return dict(html="<script>function run(){}</script>"+phase, runtime_version="2",
                    title="测试", slot_id="abc", state_schema="v1", plan_hash=payload["plan_hash"])

    async def browser(html, cases):
        if cases is None:
            return {"controls": [{"id": "x"}], "initial": {"x": 0}}
        runs.append(cases)
        return [dict(ok=len(runs)>1, matched=len(runs)>1, after="hash")]

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    results = asyncio.run(pipeline.generate(dict(stu_id=1, instruction="实验", context={})))
    assert calls == ["plan", "compose", "tests", "repair", "review"]
    assert runs[0] == runs[1]
    assert results[0]["verification"]["oracle"]["basis"] == "observations_only"
    assert results[0]["verification"]["validator"] == "browser-v3"
    assert results[0]["verification"]["usage"]["repairs"] == 1


@pytest.mark.parametrize("failures", [1, 2, 3])
def test_incomplete_response_retry(monkeypatch, failures):
    events = []
    attempts = []
    slot = dict(id="a", state_schema="v1", delivery="static", required_actions=[],
                acceptance=[dict(id="c")])

    async def account(usage, delta):
        events.append((usage, delta))

    async def call(self, path, payload, **kwargs):
        if path.endswith("/plan"):
            return dict(intent={"data_policy": "exact"}, plan={"slots": [slot]})
        if path.endswith("/review"):
            return dict(verdict="pass", checks=[dict(id="c", status="pass", reason="证据一致")])
        attempts.append(payload)
        if len(attempts) <= failures:
            raise pipeline.InvalidVisualOutput()
        return dict(html="<div>测试</div>", runtime_version="2", title="测试", slot_id="a",
                    state_schema="v1", plan_hash=payload["plan_hash"])

    async def browser(html, cases):
        return [dict(ok=True, after="hash")]

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    task = pipeline.generate(dict(stu_id=1, instruction="实验", context={}, record_usage=account))
    if failures == 3:
        with pytest.raises(ValueError, match="无可安全发布"):
            asyncio.run(task)
    else:
        assert asyncio.run(task)[0]["slot_id"] == "a"
    assert len(attempts) == min(3, failures+1)
    assert sum(delta for _, delta in events) == 0
    assert events[-1][0]["repairs"] == min(2, failures)
    usage = events[-1][0]
    assert usage["unknown_calls"] == usage["calls"]
    assert usage["compose_unknown_calls"] == len(attempts)


@pytest.mark.parametrize("cost,expected,unknown", [
    ({"prompt_tokens": 12, "completion_tokens": 3}, 15, 0),
    ({"prompt_tokens": 0, "completion_tokens": 0}, 0, 1),
    ({"prompt_tokens": 12, "completion_tokens": -3}, 12, 1),
    (None, 0, 1),
])
def test_phase_usage(monkeypatch, cost, expected, unknown):
    events = []
    ticks = iter([0, 12_000_000])

    async def account(usage, delta):
        events.append((usage, delta))

    async def call(self, path, payload, **kwargs):
        return dict(plan={"slots": []}, usage=cost)

    monkeypatch.setattr(pipeline, "monotonic_ns", lambda: next(ticks))
    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    asyncio.run(pipeline.generate(dict(stu_id=1, instruction="实验", context={}, record_usage=account)))
    usage = events[-1][0]
    assert usage["plan_ms"] == 12
    assert usage["calls"] == usage["plan_calls"] == 1
    assert usage.get("unknown_calls", 0) == usage.get("plan_unknown_calls", 0) == unknown
    assert usage["tokens"] == usage["prompt_tokens"] + usage["completion_tokens"] == expected
    for key in ("prompt_tokens", "completion_tokens"):
        assert usage[key] == usage[f"plan_{key}"]


@pytest.mark.parametrize("fault", [
    "脚本初始化错误", "满栈越界", "共享栈变普通栈", "流程图变步骤卡", "复位错误",
    "动画与数据不同步", "验证器不可用", "两次修复无效",
])
def test_repair_faults(monkeypatch, fault):
    """仅模拟外部模型与浏览器边界，使用实际生成调度、验收门禁与修复预算。"""
    repairs, evidence = [], []
    slot = dict(id="s", state_schema="v1", delivery="canvas", acceptance=[dict(id="a")])
    instruction = "共享栈" if fault == "共享栈变普通栈" else "演示操作"

    async def call(self, path, payload, **kwargs):
        phase = path.split("/")[-1]
        if phase == "plan":
            return dict(intent={"data_policy": "exact"}, plan={"slots": [slot]})
        if phase == "tests":
            return dict(cases=[dict(name="验证", steps=[dict(action="click", selector="#go")], expected={"n": 1})])
        if phase == "review":
            reject = not repairs and fault in ("流程图变步骤卡", "动画与数据不同步")
            verdict = "fail" if reject else "pass"
            return dict(verdict=verdict, checks=[dict(id="a", status=verdict, reason=fault if reject else "")])
        if phase == "repair":
            repairs.append(payload["issues"])
        result = dict(html=f"<div>第{len(repairs)}轮</div>", runtime_version="2", title="实验",
                      slot_id="s", state_schema="v1", plan_hash=payload["plan_hash"])
        if repairs and fault == "共享栈变普通栈":
            result["shared_stack"] = dict(capacity=4, cells="cells", left="left", right="right",
                accepted="accepted", removed="removed", input="#input", push_left="#pl",
                push_right="#pr", pop_left="#ol", pop_right="#or", reset="#reset")
        return result

    async def browser(html, cases):
        if fault == "验证器不可用":
            raise FileNotFoundError
        if cases is None:
            if not repairs and fault == "脚本初始化错误":
                return dict(error="ReferenceError")
            return dict(controls=[dict(id="push")], initial={"n": 0})
        failed = fault == "两次修复无效" or (not repairs and fault in ("满栈越界", "复位错误"))
        return [dict(ok=not failed, matched=not failed, layout={}, after="hash", error=fault if failed else None)
                for _ in range(2 * len(cases))]

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    async def capture(_, event):
        evidence.append(event)

    task = pipeline.generate(dict(stu_id=1, instruction=instruction, context={},
                                  on_evidence=capture))
    if fault in ("验证器不可用", "两次修复无效"):
        with pytest.raises(ValueError, match="无可安全发布"):
            asyncio.run(task)
        assert len(repairs) == (0 if fault == "验证器不可用" else 2)
    else:
        result = asyncio.run(task)
        assert len(repairs) == 1
        assert result[0]["artifact"]["html"] == "<div>第1轮</div>"
        assert evidence[-1]["review"]["verdict"] == "pass"
        assert ("shared_stack" if fault == "共享栈变普通栈" else
                "ReferenceError" if fault == "脚本初始化错误" else fault) in str(repairs[0])


def test_feedback_keeps_full_evidence_outside_prompt():
    rows = [dict(name="越界", trace=["完整轨迹"], mismatches=[{"index": i} for i in range(20)])]
    feedback = pipeline.repair_feedback(rows, [], 1)
    assert "trace" not in feedback["first_failure"]
    assert feedback["first_failure"]["mismatch_count"] == 20
    assert feedback["first_failure"]["mismatches"] == rows[0]["mismatches"][:3]
    assert len(rows[0]["mismatches"]) == 20


def test_preflight_rejects_insufficient_budget(monkeypatch):
    async def forbidden(*args, **kwargs):
        pytest.fail("剩余额度不足不得发送请求")

    monkeypatch.setattr(pipeline.PlanningClient, "_post", forbidden)
    with pytest.raises(pipeline.BudgetExceeded):
        asyncio.run(pipeline.generate(dict(stu_id=1, instruction="演示", context={},
                                           usage=dict(calls=1, tokens=99000, repairs=0))))
def test_concurrent_slot_overrun_cannot_publish_partial(monkeypatch):
    async def call(self, path, payload, **kwargs):
        if path.endswith("/plan"):
            slots = [dict(id=k, delivery="static", required_actions=[], state_schema="v1",
                          acceptance=[{"id": "c"}]) for k in ("first", "second")]
            return dict(intent={"data_policy": "exact"}, plan={"slots": slots})
        if path.endswith("/review"):
            return dict(verdict="pass", checks=[dict(id="c", status="pass", reason="证据一致")])
        key = payload["slot"]["id"]
        await asyncio.sleep(0)
        return dict(slot_id=key, runtime_version="2", html="<div>示例</div>", title="示例",
                    state_schema="v1", plan_hash=payload["plan_hash"],
                    usage={"prompt_tokens": 100 if key == "first" else 99999})

    async def browser(html, cases):
        return [dict(ok=True, after="hash")]

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    with pytest.raises(pipeline.BudgetExceeded):
        asyncio.run(pipeline.generate(dict(stu_id=1, instruction="分组", context={})))


@pytest.mark.parametrize("raw", [b"", b"invalid", b"[]", b"{}", b'[{},{}]'])
def test_browser_report_incomplete(monkeypatch, raw):
    from types import SimpleNamespace

    proc = SimpleNamespace(returncode=0, communicate=lambda data: (raw, None), poll=lambda: 0)
    monkeypatch.setattr(pipeline.subprocess, "Popen", lambda *args, **kwargs: proc)
    with pytest.raises(pipeline.VerificationUnavailable):
        asyncio.run(pipeline.inspect_browser("<div>示例</div>", [{"name": "初始"}]))


def test_browser_unavailable_never_repairs(monkeypatch):
    phases = []

    async def call(self, path, payload, **kwargs):
        phases.append(path.split("/")[-1])
        if phases[-1] == "plan":
            slot = dict(id="a", delivery="static", state_schema="v1", required_actions=[],
                        acceptance=[dict(id="display")])
            return dict(intent={"data_policy": "exact"}, plan={"slots": [slot]})
        return dict(html="<div>示例</div>", runtime_version="2", title="示例", slot_id="a",
                    state_schema="v1", plan_hash=payload["plan_hash"])

    async def unavailable(*args):
        raise FileNotFoundError

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "_run_browser", unavailable)
    with pytest.raises(pipeline.VerificationUnavailable):
        asyncio.run(pipeline.generate(dict(stu_id=1, instruction="示例", context={})))
    assert phases == ["plan", "compose"]


def test_inherit_ten_edits():
    previous = {"version": 1, "verification": {"intent": {"excluded": ["固定分区"], "convention": "从零开始"},
                                 "slot": {"required_actions": ["复位"]}}}
    for index in range(10):
        intent = dict(required=[str(index)], convention="从零开始")
        slot = {}
        pipeline.inherit_requirements(pipeline.previous_requirements(previous), intent, slot)
        previous = {"version": index+2, "verification": {"intent": intent, "slot": slot}}
    assert intent["required"] == list(map(str, range(10)))
    assert intent["excluded"] == ["固定分区"]
    assert slot["required_actions"] == ["复位"]


def test_inherit_requires_explicit_replacement():
    previous = dict(required=["动画"], excluded=["声音"], convention="升序", required_actions=["暂停"])
    with pytest.raises(ValueError, match="约定"):
        pipeline.inherit_requirements(previous, dict(convention="降序"), {})
    with pytest.raises(ValueError, match="冲突"):
        pipeline.inherit_requirements(previous, dict(required=["声音"], convention="升序"), {})
    intent = dict(convention="降序", supersedes=["升序", "动画", "暂停"])
    slot = {}
    pipeline.inherit_requirements(previous, intent, slot)
    assert intent["required"] == slot["required_actions"] == []
    assert intent["excluded"] == ["声音"]


def test_review_reservation_and_deadline(monkeypatch):
    calls = []

    async def call(self, path, payload, **kwargs):
        calls.append(path)
        return dict(intent={}, plan={"slots": [{"id": "new"}]})

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    for limits in (dict(deadline=pipeline.time() + 5),
                   dict(usage=dict(tokens=86000, calls=1, repairs=0))):
        with pytest.raises(ValueError, match="无可安全发布") as caught:
            asyncio.run(pipeline.generate(dict(stu_id=1, instruction="演示", context={}, **limits)))
        assert isinstance(caught.value.__cause__, pipeline.BudgetExceeded)
    assert calls == ["/visual-apps/plan"] * 2


@pytest.mark.parametrize("computed", [1, 2, True, None, "conflict", "unclear", "retry"])
def test_reference_is_blind_and_blocks_conflicts(monkeypatch, computed):
    phases = []
    slot = dict(id="dynamic", risk="high", delivery="canvas", state_schema="custom",
                acceptance=[dict(id="criterion")])

    async def call(self, path, payload, **kwargs):
        phase = path.split("/")[-1]
        phases.append(phase)
        if phase == "plan":
            return dict(intent={"data_policy": "exact"}, plan={"slots": [slot]})
        if phase == "plan_check":
            return dict(findings=[dict(id="criterion", status="pass", reason="一致")])
        if phase == "compose":
            return dict(slot_id="dynamic", snapshot_fields={"n": {"kind": "number", "meaning": "步数"}}, html="<div>示例</div>", title="测试", runtime_version="2",
                        state_schema="custom", plan_hash=payload["plan_hash"])
        if phase == "tests":
            return dict(cases=[dict(name="单步", steps=[dict(action="click", selector="#go")],
                                    expected={"n": 1})])
        if phase == "reference":
            assert set(payload) == {"student_id", "instruction", "intent", "slot", "observations"}
            assert payload["observations"]["snapshot_fields"]["n"] == {"kind": "number"}
            assert set(payload["observations"]["inputs"][0]) == {"initial", "steps", "keys"}
            if computed == "retry":
                if phases.count("reference") == 2:
                    assert payload["observations"]["recheck"] == "reference_fields"
                return dict(contract="consistent", program="candidate" + str(phases.count("reference")))
            if isinstance(computed, str):
                return dict(contract=computed)
            return dict(contract="consistent", program="input => ({n:input.steps.length})")
        assert phase == "review"
        return dict(verdict="pass", checks=[dict(id="criterion", status="pass", reason="证据一致")])

    async def browser(html, cases):
        if cases is None:
            return dict(controls=[{"id": "go"}], initial={"n": 0})
        return [dict(ok=True, after="hash")]

    async def isolated(request, reference):
        assert reference
        if computed == "retry":
            return [{"wrong": 1}] if request["program"] == "candidate1" else [{"n": 1}]
        return [{"n": computed}] if computed is not None else {"failed": True}

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    task = pipeline.generate(dict(stu_id=1, instruction="单步", context={}))
    if computed == "retry":
        proof = asyncio.run(task)[0]["verification"]
        assert proof["oracle"]["recheck"]["reason"] == "reference_fields"
        assert [d["action"] for d in proof["decisions"]] == ["recheck_reference", "review", "accept"]
        assert phases == ["plan", "plan_check", "compose", "tests", "reference", "reference", "review"]
    elif type(computed) is int and computed == 1:
        assert asyncio.run(task)[0]["verification"]["oracle"]["basis"] == "dynamic_crosscheck"
    else:
        with pytest.raises(pipeline.OracleConflict):
            asyncio.run(task)
        expected = ["plan", "plan_check", "compose", "tests", "reference"]
        if computed is None:
            expected.append("reference")
        assert phases == expected


@pytest.mark.parametrize("outcome", ["pass", "unknown", "rate", "reference_repeat", "restore_path"])
def test_supplement_without_rewriting(monkeypatch, outcome):
    phases, suites = [], []
    slot = dict(id="s", delivery="canvas", state_schema="custom", acceptance=[dict(id="c")])

    async def call(self, path, payload, **kwargs):
        phase = path.split("/")[-1]
        phases.append(phase)
        if phase == "plan":
            return dict(intent={"data_policy": "exact"}, plan={"slots": [slot]})
        if phase == "compose":
            return dict(slot_id="s", html="<div>控件</div>", title="操作", runtime_version="2",
                        state_schema="custom", plan_hash=payload["plan_hash"])
        if phase == "tests":
            n = 2 if payload.get("issues") else 1
            return dict(cases=[dict(name=str(n), steps=[dict(action="click", selector="#go")] * n,
                                    expected={"n": n})])
        assert phase == "review"
        if outcome == "rate":
            raise pipeline.HTTPException(429)
        verdict = "unknown" if len(suites) == 1 else ("pass" if outcome in ("reference_repeat", "restore_path") else outcome)
        return dict(verdict=verdict, checks=[dict(id="c", status=verdict, reason="阶段复核")])

    async def browser(html, cases):
        if cases is None:
            return dict(controls=[{"id": "go"}], initial={"n": 0})
        suites.append(cases)
        return [dict(ok=True, after="hash", trace=[1]) for _ in cases]

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    if outcome in ("reference_repeat", "restore_path"):
        baseline = dict(name="独立两步", steps=[dict(action="click", selector="#go")] * 2,
                        expected={"n": 2})
        if outcome == "restore_path":
            baseline["restoreAfter"] = 1
            baseline["steps"] = [dict(action="click", selector="#go", expected={"n": 1}),
                                 dict(action="click", selector="#go")]
        monkeypatch.setattr(pipeline, "reference_cases", lambda *args, **kwargs: [baseline])
    task = pipeline.generate(dict(stu_id=1, instruction="操作", context={}))
    if outcome == "reference_repeat":
        with pytest.raises(pipeline.EvidenceIncomplete, match="补测未提供新动作"):
            asyncio.run(task)
        assert len(suites) == 1 and phases.count("review") == 1
        return
    if outcome in ("pass", "restore_path"):
        usage = asyncio.run(task)[0]["verification"]["usage"]
        assert usage["supplements"] == 1 and usage["repairs"] == 0
    elif outcome == "rate":
        with pytest.raises(pipeline.HTTPException) as exc:
            asyncio.run(task)
        assert exc.value.status_code == 429 and phases.count("review") == 1
    else:
        with pytest.raises(pipeline.EvidenceIncomplete):
            asyncio.run(task)
    assert phases.count("compose") == 1 and "repair" not in phases
    if outcome != "rate":
        assert len(suites) == 2 and suites[1][:-1] == suites[0]


@pytest.mark.parametrize("outputs,category,index", [
    ({"failed": True}, "reference_execution", None),
    ([], "reference_count", None),
    ([{"other": 0}], "reference_fields", 1),
    ([{"n": 0}], "reference_value", 1),
])
def test_reference_diagnostics(monkeypatch, outputs, category, index):
    async def isolated(request, reference):
        return outputs

    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    cases = [dict(name="合成", steps=[dict(action="click", selector="#go")], expected={"n": 1})]
    with pytest.raises(pipeline.ReferenceConflict) as exc:
        asyncio.run(pipeline.verify_program("敏感源码", [{}], cases))
    assert (exc.value.category, exc.value.index) == (category, index)
    assert "敏感" not in str(exc.value)


def test_reference_conflict_field_diagnostics_are_safe(monkeypatch):
    async def isolated(request, reference):
        return [{"items": [1, 2], "stable": "不是布尔", "secret": "REF_SECRET"}]

    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    cases = [dict(name="合成", steps=[dict(action="click", selector="#go")],
                  expected={"items": [1], "stable": False, "secret": "CASE_SECRET"})]
    with pytest.raises(pipeline.ReferenceConflict) as exc:
        asyncio.run(pipeline.verify_program("program", [{}], cases))
    error = exc.value
    assert (error.category, error.index) == ("reference_value", 1)
    assert error.fields == ("items", "secret", "stable")
    assert error.field_diagnostics == (
        {"field": "items", "kind": "shape"},
        {"field": "secret", "kind": "value"},
        {"field": "stable", "kind": "type"},
    )
    rendered = str(error) + repr(error.field_diagnostics)
    for secret in ("REF_SECRET", "CASE_SECRET", "不是布尔"):
        assert secret not in rendered


def test_recount_conflict_diagnostics_deduplicates_first_case_fields():
    steps = [dict(action="click", selector="#go")]
    inputs = [dict(initial={"cost": 0, "size": 0}, steps=steps, keys=["cost", "size"])]
    cases = [dict(name="累计", steps=steps, expected={"cost": 9, "size": 2})]
    outputs = [{"cost": 10, "size": 3}]

    async def ledger(item):
        raise AssertionError("多字段差异不应申请独立计数")

    with pytest.raises(pipeline.ReferenceConflict) as exc:
        asyncio.run(pipeline.recount_candidate("program", inputs, cases, outputs, {}, ledger))
    error = exc.value
    assert (error.category, error.index) == ("reference_value", 1)
    assert error.field_diagnostics == (
        {"field": "cost", "kind": "value"},
        {"field": "size", "kind": "value"},
    )


def test_previous_archive_boundary():
    old = dict(version=1, verification={}, artifact={"html": "私有代码"}, state={"x": 42})
    projection = pipeline.previous_requirements(old)
    assert projection == dict(required=[], excluded=[], convention="", required_actions=[])
    projection["excluded"].append("旧限制")
    intent = dict(required=["旧限制"], convention="从零开始")
    slot = dict(required_actions=["点击"])
    with pytest.raises(ValueError):
        pipeline.inherit_requirements(projection, intent, slot)
    assert intent == dict(required=["旧限制"], convention="从零开始")
    assert slot == dict(required_actions=["点击"])

def test_reference_does_not_normalize_operation_labels(monkeypatch):
    async def isolated(request, reference):
        return [dict(phase="advance", size=3)]

    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    cases = [dict(name="阶段", steps=[dict(action="click", selector="#go")],
                  expected=dict(phase="advanceStep", size=3))]
    with pytest.raises(pipeline.ReferenceConflict, match="reference_value"):
        asyncio.run(pipeline.verify_program("ignored", [{}], cases))


@pytest.mark.parametrize("sensitive,responds", [(True, False), (True, True), (False, False)])
def test_reference_input_sensitivity(monkeypatch, sensitive, responds):
    steps = [dict(action="fill", selector="#value", value=x) for x in ("a", "b")]
    inputs = [dict(initial={}, steps=steps, keys=["first"])]
    cases = [dict(name="次序", steps=steps, expected={"first": "a"})]
    seen = []

    async def isolated(request, reference):
        value = request["inputs"][0]["steps"][0]["value"]
        seen.append(value)
        return [{"first": value if responds else "a"}]

    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    task = pipeline.verify_program("ignored", inputs, cases, value_sensitive=sensitive)
    if sensitive and not responds:
        with pytest.raises(pipeline.ReferenceConflict, match="reference_insensitive"):
            asyncio.run(task)
    else:
        assert asyncio.run(task)["variation_count"] == int(sensitive)
    assert seen == (["a", "b"] if sensitive else ["a"])
    assert steps[0]["value"] == "a"


def test_only_permute_within_one_field():
    steps = [dict(action="fill", selector="#a", value="x"),
             dict(action="fill", selector="#b", value="y")]
    assert pipeline.permuted_inputs([{"steps": steps}]) == []

@pytest.mark.parametrize("value", [["1"], [True], None, [None]])
def test_no_numeric_coercion(value):
    fields = {"numbers": {"kind": "array", "item_kind": "number"}}
    pipeline.check_representation([{"numbers": [1, 2.5]}], fields, "test_type")
    with pytest.raises(pipeline.ReferenceConflict, match="test_type"):
        pipeline.check_representation([{"numbers": value}], fields, "test_type")
    fields["numbers"]["nullable"] = True
    pipeline.check_representation([{"numbers": None}], fields, "test_type")


@pytest.mark.parametrize("mode", ["valid", "wrong_sum", "wrong_prefix", "nonadditive", "multiple"])
def test_blind_recount_requires_every_prefix(monkeypatch, mode):
    steps = [dict(action="click", selector="#next") for _ in range(10)]
    inputs = [dict(initial={"cost": 0}, steps=steps, keys=["cost", "size"])]
    cases = [dict(name="累计", steps=steps, expected={"cost": 9, "size": 2})]
    outputs = [{"cost": 10, "size": 3 if mode == "multiple" else 2}]
    fields = {"cost": {"kind": "number", "cumulative": True}}
    calls = []

    async def ledger(item):
        calls.append("recount")
        assert set(item) == {"keys", "initial", "steps"} and item["keys"] == ["cost"]
        return dict(additive=mode != "nonadditive", rule="每次推进一次", program="counter")

    async def isolated(request, reference):
        if request["program"] == "counter":
            return [{"deltas": [1]*9+[int(mode!="wrong_sum")]}]
        assert reference and len(request["inputs"]) <= 8
        return [{"cost": len(item["steps"]) + int(mode == "wrong_prefix" and len(item["steps"]) == 4)}
                for item in request["inputs"]]

    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    task = pipeline.recount_candidate("program", inputs, cases, outputs, fields, ledger)
    if mode == "valid":
        updated, proof = asyncio.run(task)
        assert updated[0]["expected"] == {"cost": 10, "size": 2}
        assert proof["original"] == 9 and proof["revised"] == 10
        assert proof["original_digest"] == pipeline.digest(cases)
    else:
        with pytest.raises(pipeline.ReferenceConflict):
            asyncio.run(task)
    assert cases[0]["expected"]["cost"] == 9
    assert len(calls) == int(mode != "multiple")

def test_unclassified_outage_stops_before_regeneration(monkeypatch):
    calls = []

    async def call(self, path, payload, **kwargs):
        calls.append(path)
        if path.endswith("/plan"):
            return dict(intent={}, plan={"slots": [{"id": "a"}]})
        raise pipeline.HTTPException(503)

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    with pytest.raises(ValueError) as caught:
        asyncio.run(pipeline.generate(dict(stu_id=1, instruction="示例", context={})))
    assert caught.value.__cause__.status_code == 503
    assert calls == ["/visual-apps/plan", "/visual-apps/compose"]


@pytest.mark.parametrize("row", [dict(ok=True, matched=False), dict(ok=False), dict(ok=True, mismatches=[{}])])
def test_ambiguous_browser_signal_never_repairs_or_reviews(monkeypatch, row):
    phases = []

    async def call(self, path, payload, **kwargs):
        phase = path.split("/")[-1]
        phases.append(phase)
        if phase == "plan":
            slot = dict(id="a", state_schema="s", delivery="static", required_actions=[],
                        acceptance=[{"id":"c"}])
            return dict(intent={}, plan={"slots":[slot]})
        return dict(slot_id="a", state_schema="s", runtime_version="2",
                    plan_hash=payload["plan_hash"], html="<p>静态示例</p>")

    async def inspect(html, cases):
        return [row]

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", inspect)
    with pytest.raises(pipeline.EvidenceIncomplete):
        asyncio.run(pipeline.generate(dict(stu_id=1, instruction="示例", context={})))
    assert phases == ["plan", "compose"]


def test_only_host_lifecycle_is_shared():
    fields = pipeline.reference_fields({"snapshot_fields": {
        "done": {"kind": "boolean", "meaning": "终止时为真"},
        "result": {"kind": "boolean", "meaning": "禁止传递的结果解释"},
        "items": {"kind": "array", "meaning": "禁止传递的元素解释"},
    }})
    assert fields == {"done": {"kind": "boolean", "lifecycle": "终止时为真"},
                      "result": {"kind": "boolean"}, "items": {"kind": "array"}}

@pytest.mark.parametrize("second", ["pass", "unknown", "fail"])
def test_plan_revision_requires_new_review(second):
    original = dict(id="x", acceptance=[dict(id="one", check="原验收"), dict(id="two", check="保留")])
    calls = []

    async def call(phase, **kwargs):
        calls.append(kwargs)
        assert phase == "plan_check"
        status = "fail" if len(calls) == 1 else second
        return dict(findings=[dict(id="one", status=status, correction="复算后的验收" if status=="fail" else "",
                                   reason="独立演算"), dict(id="two", status="pass")])

    task = pipeline.check_plan(call, {}, original)
    if second == "pass":
        slot, changes = asyncio.run(task)
        assert slot["acceptance"][1] == original["acceptance"][1]
        assert slot["acceptance"][0]["check"] == changes[0]["revised"]
    else:
        with pytest.raises(pipeline.OracleConflict):
            asyncio.run(task)
    assert len(calls) == 2
    assert calls[1]["observations"]["original"] == original["acceptance"]
    assert original["acceptance"][0]["check"] == "原验收"


@pytest.mark.parametrize("mode", ["correct", "wrong", "lost", "swapped", "omitted"])
def test_review_sequence_replay(mode):
    slot = dict(acceptance=[dict(id="q", check="从空队列依次加入甲乙丙，取出丙")])
    steps = [dict(op="insert", end="right", value=v) for v in "甲乙丙"]
    trace = dict(initial=[], steps=steps + [dict(op="remove", end="left")],
                 result="甲", items=["乙", "丙"])
    calls = []

    async def call(phase, **kwargs):
        calls.append(phase)
        row = dict(id="q", status="pass", sequence=trace)
        if mode == "wrong":
            row["sequence"] = dict(trace, result="丙", items=["甲", "乙"])
        elif mode == "lost":
            row["sequence"] = dict(trace, items=["乙"])
        elif len(calls) == 1:
            row.update(status="fail", correction="从空队列依次加入甲乙丙，取出甲", reason="先进先出")
        elif mode == "swapped":
            row["sequence"] = dict(trace, steps=steps + [dict(op="remove", end="right")],
                                   result="丙", items=["甲", "乙"])
        elif mode == "omitted":
            row.pop("sequence")
        return dict(findings=[row])

    task = pipeline.check_plan(call, {}, slot)
    if mode == "correct":
        revised, changes = asyncio.run(task)
        assert revised["acceptance"][0]["check"] == changes[0]["revised"]
    else:
        with pytest.raises(pipeline.OracleConflict, match="序列"):
            asyncio.run(task)
    assert calls == ["plan_check"] * (1 if mode in {"wrong", "lost"} else 2)


@pytest.mark.parametrize("mode", ["linked", "independent", "wrong", "self", "forward", "reset", "drop"])
def test_sequence_continuation_uses_verified_terminal(mode):
    slot = dict(acceptance=[dict(id=k, check=k) for k in ("a", "other", "b")])
    rounds = []

    async def call(phase, **kwargs):
        rounds.append(phase)
        take = dict(op="remove", end="left")
        first = dict(id="a", status="pass", sequence=dict(
            initial=[9, 8], steps=[take], result=9, items=[8]))
        if mode == "forward":
            first["continues_from"] = "b"
        if mode == "drop" and len(rounds) == 1:
            first.update(status="fail", reason="顺序", correction="取出首元素")
        # 第二项以自身初态复算总能通过，只有接续校验能发现偷换。
        value = "8" if mode in ("wrong", "independent") else 8
        last = dict(id="b", status="pass", sequence=dict(
            initial=[value], steps=[take], result=value, items=[]))
        if mode != "independent" and not (mode == "drop" and len(rounds) == 2):
            last["continues_from"] = "b" if mode == "self" else "a"
        if mode == "reset":
            last["sequence"].update(steps=[dict(op="reset")], result=None, items=[value])
        return dict(findings=[last, dict(id="other", status="pass"), first])

    task = pipeline.check_plan(call, {}, slot)
    if mode in ("linked", "independent"):
        assert asyncio.run(task) == (slot, [])
    else:
        with pytest.raises(pipeline.PlanConflict) as caught:
            asyncio.run(task)
        assert caught.value.category == {"wrong": "sequence_continuity", "drop": "sequence_changed"}.get(
            mode, "sequence_link")


def test_chain_correction_rechecks_same_inputs_without_verdicts():
    slot = dict(acceptance=[dict(id="a", check="先移除右端"), dict(id="b", check="再移除右端")])
    specs = {key: dict(initial=values, steps=[dict(op="remove", end="right")])
             for key, values in (("a", [0, 5, 8]), ("b", [0, 5]))}
    calls = []

    async def call(phase, **kwargs):
        calls.append(phase)
        if len(calls) == 2:
            assert kwargs["observations"] == dict(original=slot["acceptance"], sequences=specs,
                                                   continues_from={"a": None, "b": "a"})
            assert [c["check"] for c in kwargs["slot"]["acceptance"]] == ["先移除右端8", "再移除右端5"]
        rows = []
        for key, spec in specs.items():
            row = dict(id=key, status="pass", sequence=dict(
                **spec, result=spec["initial"][-1], items=spec["initial"][:-1]))
            if key == "b":
                row["continues_from"] = "a"
            if len(calls) == 1:
                row.update(status="fail", reason="修正取值", correction="先移除右端8" if key == "a" else "再移除右端5")
            rows.append(row)
        return dict(findings=rows[::-1])

    revised, changes = asyncio.run(pipeline.check_plan(call, {}, slot))
    assert calls == ["plan_check", "plan_check"]
    assert [c["id"] for c in changes] == ["a", "b"]
    assert revised != slot and slot["acceptance"][1]["check"] == "再移除右端"


def test_corrected_removal_does_not_excuse_wrong_remainder():
    slot = dict(acceptance=[dict(id="a", check="首次移除"), dict(id="b", check="接着移除")])
    calls = []

    async def call(phase, **kwargs):
        calls.append(phase)
        step = dict(op="remove", end="left")
        return dict(findings=[
            dict(id="a", status="fail", correction="首次移除甲", reason="先进先出",
                 sequence=dict(initial=list("甲乙丙"), steps=[step], result="甲", items=list("乙丙"))),
            dict(id="b", status="pass",
                 sequence=dict(initial=list("乙丙"), steps=[step], result="乙", items=["甲"])),
        ])

    with pytest.raises(pipeline.PlanConflict) as caught:
        asyncio.run(pipeline.check_plan(call, {}, slot))
    assert (caught.value.category, caught.value.position) == ("sequence_items", 2)
    assert calls == ["plan_check"]


@pytest.mark.parametrize("second", ["correct", "repeat", "changed", "missing", "fail", "lost"])
def test_recheck_void_sequence_without_answer(second):
    slot = dict(acceptance=[dict(id="a", check="向空队列加入甲")])
    spec = dict(initial=[], steps=[dict(op="insert", end="right", value="甲")])
    calls = []

    async def call(phase, **kwargs):
        calls.append(kwargs)
        assert phase == "plan_check" and kwargs["slot"] == slot
        trace = dict(spec, result="甲", items=["甲"])
        row = dict(id="a", status="pass", sequence=trace)
        if len(calls) == 2:
            obs = kwargs["observations"]
            assert obs["continues_from"] == {"a": None}
            assert obs["criteria"] == ["a"] and obs["sequences"] == {"a": spec}
            if second != "repeat":
                trace["result"] = None
            if second == "changed":
                trace.update(initial=["乙"], items=["乙", "甲"])
            if second == "missing":
                row.pop("sequence")
            if second == "lost":
                trace["items"] = []
            if second == "fail":
                row["status"] = "fail"
        return dict(findings=[row])

    reports = []
    task = pipeline.check_plan(call, {}, slot, lambda *args: reports.append(args))
    if second == "correct":
        assert asyncio.run(task) == (slot, [])
    else:
        with pytest.raises(pipeline.PlanConflict):
            asyncio.run(task)
    assert len(calls) == 2
    summary = dict(operation="insert", expected_kind="null", reported_kind="string", items_match=True)
    assert reports == [(1, 1, summary)] + ([(2, 1, summary)] if second == "repeat" else [])


@pytest.mark.parametrize("value,items_match", [("7", True), (8, False), (None, False)])
def test_sequence_diagnostic_keeps_values_private(value, items_match):
    async def call(phase, **kwargs):
        trace = dict(initial=[7, "私有元素"], steps=[dict(op="remove", end="left")],
                     result=value, items=["私有元素"] if items_match else [])
        return dict(findings=[dict(id="secret", status="pass", sequence=trace)])

    reports = []
    slot = dict(acceptance=[dict(id="secret", check="原题")])
    with pytest.raises(pipeline.PlanConflict, match="独立复算"):
        asyncio.run(pipeline.check_plan(call, {}, slot, lambda *args: reports.append(args)))
    assert reports == [(1, 1, dict(operation="remove", expected_kind="integer",
                                  reported_kind={"7": "string", 8: "integer", None: "null"}[value],
                                  items_match=items_match))]


@pytest.mark.parametrize("detail", ["plan_check_ids", "plan_check_continuation",
                                    "plan_check_correction", "untrusted", None])
def test_plan_format_retry_passes_only_fixed_contract_detail(detail):
    slot = dict(acceptance=[dict(id="a", check="按序")])
    calls = []

    async def call(phase, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise pipeline.InvalidVisualOutput(reason="contract", contract_detail=detail)
        return dict(findings=[dict(id="a", status="pass", reason="核对")])

    assert asyncio.run(pipeline.check_plan(call, {}, slot)) == (slot, [])
    assert calls[1]["issues"] == ["invalid_output"]
    if detail in {"plan_check_ids", "plan_check_continuation", "plan_check_correction"}:
        assert calls[1]["retry_contract"] == detail
    else:
        assert "retry_contract" not in calls[1]


@pytest.mark.parametrize("second", ["pass", "fail", "invalid"])
def test_plan_format_retry_shares_review_limit(second):
    slot = dict(acceptance=[dict(id="a", check="按序")])
    calls = []

    async def call(phase, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1 or second == "invalid":
            raise pipeline.InvalidVisualOutput()
        return dict(findings=[dict(id="a", status=second, reason="复算", correction="改正")])

    task = pipeline.check_plan(call, {}, slot)
    if second == "pass":
        assert asyncio.run(task) == (slot, [])
    else:
        with pytest.raises(pipeline.InvalidVisualOutput if second == "invalid" else pipeline.OracleConflict):
            asyncio.run(task)
    assert len(calls) == 2
    assert calls[1]["issues"] == ["invalid_output"]
    assert "observations" not in calls[1]
    assert calls[1]["slot"] == slot


@pytest.mark.parametrize("html,schema,category", [
    ("<iframe></iframe>", "v1", "fragment_invalid"),
    ("<div>实验</div>", "shared.stack.v1", "reference_mapping_invalid"),
])
def test_preflight_repeated_product_stops_without_leaking_content(monkeypatch, html, schema, category):
    calls, reports = [], []

    async def call(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        calls.append(phase)
        if phase == "plan":
            return dict(intent={"data_policy": "exact"}, plan={"slots": [
                dict(id="s", state_schema=schema, delivery="canvas", acceptance=[dict(id="a")])]})
        return dict(title=phase, html=html, runtime_version="2", slot_id="s",
                    state_schema=schema, plan_hash=payload["plan_hash"])

    async def evidence(slot, report):
        reports.append((slot, report))

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    with pytest.raises(ValueError, match="无可安全发布的制品") as failure:
        asyncio.run(pipeline.generate(dict(stu_id=1, instruction="实验", context={}, on_evidence=evidence)))
    assert calls == ["plan", "compose", "repair"]
    assert isinstance(failure.value.__cause__, pipeline.RepeatedArtifact)
    assert str(failure.value.__cause__) == "修复未改变制品"
    expected = {"error": category}
    if category == "fragment_invalid":
        expected["rule"] = "tag"
    assert reports == [("s", expected)]


@pytest.mark.parametrize("html,code", [
    ("<!doctype html>", "document"), ("", "size"), ("<form>", "tag"),
    ('<img src="private">', "resource"), ("<script>alert(1)</script>", "api"),
    ("<style>@import 'private';</style>", "external"),
    ("<script>location.assign('private')</script>", "global"),
])
def test_fragment_reason_codes(html, code):
    with pytest.raises(pipeline.FragmentRejected) as error:
        pipeline.check_html(html)
    assert error.value.code == code


def test_mixed_data_and_status_are_distinct():
    fields = pipeline.reference_fields({"snapshot_fields": {
        "data": {"kind": "mixed", "text_data": True, "meaning": "不可发送的示例"},
        "code": {"kind": "mixed", "labels": {"empty": "空结构"}},
        "number": {"kind": "mixed", "nullable": True},
        "series": {"kind": "array", "result_scope": "last_operation", "meaning": "不共享"},
        "cost": {"kind": "number", "result_scope": "last_operation", "meaning": "不共享"},
        "total": {"kind": "number", "cumulative": True, "meaning": "不共享"},
    }})
    assert fields["cost"] == {"kind": "number", "result_scope": "last_operation"}
    assert fields["total"] == {"kind": "number", "cumulative": True}
    assert fields["series"] == {"kind": "array", "result_scope": "last_operation"}
    assert fields["data"] == {"kind": "mixed", "text_data": True}
    pipeline.check_representation([dict(data="原值", code="empty", number=None)], fields, "reference_type")
    for row in ({"number": "操作失败"}, {"code": "空结构"}):
        with pytest.raises(pipeline.ReferenceConflict):
            pipeline.check_representation([row], fields, "reference_type")


@pytest.mark.parametrize("kind,expected", [
    ("same", True), ("changed", False), ("intermediate", False), ("missing", False), ("static", False),
])
def test_viewport_repair_requires_complete_evidence(kind, expected):
    rows = [dict(name="拒绝", width=w, ok=False, matched=True, before="a"*64,
                 after=("b" if kind=="changed" else "a")*64,
                 intermediate="b"*64 if kind=="intermediate" else None)
            for w in (960, 360, 390, 768)]
    if kind == "missing":
        for row in rows:
            row.pop("intermediate")
    cases = [dict(name="拒绝", steps=[] if kind=="static" else [dict(action="click", selector="#pop")])]
    result = pipeline.browser_rows(rows, cases, False)
    assert all(not row["ok"] and row["unchanged_viewport"] is expected for row in result)
    feedback = pipeline.repair_feedback(result, cases, 0)
    assert ("instruction" in feedback["first_failure"]) is expected


@pytest.mark.parametrize("status,category", [("unknown", "plan_unknown"), ("pass", "sequence_result")])
def test_plan_conflict_reports_position_without_payload(status, category):
    criteria = [dict(id="first", check="起点"), dict(id="second", check="不可外传")]
    async def call(phase, **kwargs):
        return dict(findings=[
            dict(id="second", status=status, sequence=dict(initial=[1, 2],
                 steps=[dict(op="remove", end="left")], result=2, items=[1])),
            dict(id="first", status="pass")])
    with pytest.raises(pipeline.PlanConflict) as caught:
        asyncio.run(pipeline.check_plan(call, {}, dict(acceptance=criteria)))
    exc = caught.value
    assert (exc.category, exc.round, exc.position) == (category, 1, 2)
    assert "不可外传" not in str(exc)


@pytest.mark.parametrize("duplicate", [False, True])
def test_repair_keeps_unknown_checks_until_supplement(monkeypatch, duplicate):
    phases, suites = [], []
    slot = dict(id="s", delivery="canvas", state_schema="custom", acceptance=[dict(id="a"), dict(id="b")])

    async def call(self, path, payload, **kwargs):
        phase = path.split("/")[-1]
        phases.append(phase)
        if phase == "plan":
            return dict(intent={"data_policy": "exact"}, plan={"slots": [slot]})
        if phase in ("compose", "repair"):
            return dict(slot_id="s", html="<div>"+phase+"</div>", title="操作", runtime_version="2",
                        state_schema="custom", plan_hash=payload["plan_hash"])
        if phase == "tests":
            step = dict(action="click", selector="#go")
            steps = [step]
            if "issues" in payload:
                assert [c["id"] for c in payload["issues"]["missing_checks"]] == ["b"]
                steps = [dict(step, value="伪装新动作")] if duplicate else [step, step]
            return dict(cases=[dict(name="测试", steps=steps, expected={"n": len(steps)})])
        assert phase == "review"
        if phases.count("review") == 1:
            return dict(verdict="fail", checks=[dict(id="a", status="fail", reason="动画不符"),
                                                dict(id="b", status="unknown", reason="缺少清空证据")])
        assert len(suites[-1]) == 2
        return dict(verdict="pass", checks=[dict(id=i, status="pass", reason="已实测") for i in "ab"])

    async def browser(html, cases):
        if cases is None:
            return dict(controls=[{"id": "go"}], initial={"n": 0})
        suites.append(cases)
        return [dict(ok=True, after="hash", trace=[1], layout={}) for _ in cases]

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    task = pipeline.generate(dict(stu_id=1, instruction="操作", context={}))
    if duplicate:
        with pytest.raises(pipeline.EvidenceIncomplete, match="未提供新动作"):
            asyncio.run(task)
        assert phases.count("review") == 1
    else:
        result = asyncio.run(task)[0]
        assert result["verification"]["usage"]["supplements"] == 1
        assert phases[-3:] == ["repair", "tests", "review"]
        assert suites[0] == suites[1] == suites[2][:1]


def test_local_diagnosis_reference_cannot_replace_server_evidence(monkeypatch):
    async def call(self, path, payload, **kwargs):
        assert path.endswith("/plan")
        assert payload["context"]["evidence_index"] == {"diagnosis": "diagnosis"}
        return dict(intent={}, plan={"slots": [{"id": "s", "evidence_refs": ["obs1"]}]})

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    context = {"diagnosis": {"summary": "合成观察"}, "diagnosis_context": {"local_observation_refs": ["obs1"]}}
    with pytest.raises(pipeline.UnknownEvidenceReference):
        asyncio.run(pipeline.generate(dict(stu_id=1, instruction="补救", context=context)))


def test_review_projection_preserves_image_equality_and_exact_layouts():
    import copy
    import json

    runs = [dict(width=width, before="a" * 64, intermediate=None, after="b" * 64,
                 layout={"text": "实际布局" * 30, "overflow": width == 360},
                 trace=[{"step": 1}]) for width in (960, 360, 390, 768)]
    runs[1].update(intermediate="b" * 64, after="a" * 64)
    evidence = {"cases": [{"name": "原断言"}], "runs": runs}
    original = copy.deepcopy(evidence)
    projected = pipeline.review_evidence(evidence)
    assert evidence == original
    assert projected["cases"] == original["cases"]
    rows = projected["runs"]
    assert len(rows) == len(runs)
    assert rows[0]["before"] == rows[1]["after"] != rows[1]["intermediate"]
    assert rows[0]["intermediate"] is None and rows[0]["after"] == rows[1]["intermediate"]
    assert rows[1]["layout"]["overflow"] is True
    for index, row in enumerate(rows):
        assert row["width"] == runs[index]["width"]
        for key in ("layout", "trace"):
            source = row.get(f"same_{key}_as_run_index", index)
            assert source <= index
            assert rows[source][key] == runs[index][key]
    assert len(json.dumps(projected, ensure_ascii=False).encode()) < len(json.dumps(original, ensure_ascii=False).encode())
