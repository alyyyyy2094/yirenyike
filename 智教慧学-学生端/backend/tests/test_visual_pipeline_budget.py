import asyncio
import copy
import inspect
import json

import pytest

from app.services import visual_pipeline as pipeline


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.ticks = 0

    def time(self):
        return self.now

    def monotonic_ns(self):
        value = self.ticks * 1_000_000
        self.ticks += 1
        return value


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    fake = FakeClock()

    async def forbidden(*args, **kwargs):
        pytest.fail("预算与取消回归不得调用容器或浏览器子进程")

    monkeypatch.setattr(pipeline, "time", fake.time)
    monkeypatch.setattr(pipeline, "monotonic_ns", fake.monotonic_ns)
    monkeypatch.setattr(pipeline, "isolated_report", forbidden)
    monkeypatch.setattr(pipeline, "_run_browser", forbidden)
    monkeypatch.setattr(
        pipeline.subprocess,
        "Popen",
        lambda *args, **kwargs: pytest.fail("预算与取消回归不得启动子进程"),
    )
    return fake


class UsageRecorder:
    def __init__(self):
        self.events = []

    async def __call__(self, usage, delta):
        self.events.append((copy.deepcopy(usage), delta))


class FakeModel:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def install(self, monkeypatch):
        async def post(client, path, payload, *, student, timeout, max_bytes, label):
            phase = path.rsplit("/", 1)[-1]
            record = {
                "phase": phase,
                "payload": payload,
                "timeout": timeout,
                "slot_id": (payload.get("slot") or {}).get("id"),
                "outcome": "ok",
                "cost": None,
            }
            self.calls.append(record)
            try:
                result = self.handler(phase, payload, timeout)
                if inspect.isawaitable(result):
                    result = await result
            except asyncio.CancelledError:
                record["outcome"] = "cancelled"
                raise
            except Exception:
                record["outcome"] = "error"
                raise
            if isinstance(result, dict):
                record["cost"] = copy.deepcopy(result.get("usage"))
            return result

        monkeypatch.setattr(pipeline.PlanningClient, "_post", post)
        return self


def payload_for(recorder=None, usage=None, deadline=None, **extra):
    data = dict(stu_id=1, instruction="静态演示", context={})
    if recorder is not None:
        data["record_usage"] = recorder
    if usage is not None:
        data["usage"] = dict(usage)
    if deadline is not None:
        data["deadline"] = deadline
    data.update(extra)
    return data


def slot_def(slot_id, **extra):
    slot = {
        "id": slot_id,
        "delivery": "static",
        "required_actions": [],
        "state_schema": "v1",
        "acceptance": [{"id": "c", "check": "一致"}],
    }
    slot.update(extra)
    return slot


def plan_result(slots, usage, intent=None):
    return dict(
        intent={"data_policy": "exact", **(intent or {})},
        plan={"slots": slots},
        usage=dict(usage),
    )


def product_result(payload, usage, html="<div>示例</div>"):
    slot = payload["slot"]
    return dict(
        html=html,
        runtime_version="2",
        title="实验",
        slot_id=slot["id"],
        state_schema=slot["state_schema"],
        plan_hash=payload["plan_hash"],
        usage=dict(usage),
    )


def review_result(verdict, check_id, usage, reason="证据一致"):
    return dict(
        verdict=verdict,
        checks=[dict(id=check_id, status=verdict, reason=reason)],
        usage=dict(usage),
    )


def install_static_browser(monkeypatch, rows=None):
    calls = []

    async def inspect(html, cases):
        calls.append((html, cases))
        if rows is not None:
            return rows(len(calls), html, cases)
        return [dict(ok=True, after="hash", layout={})]

    monkeypatch.setattr(pipeline, "inspect_browser", inspect)
    return calls


def request_estimate(payload, phase):
    size = len(json.dumps(payload, ensure_ascii=False).encode())
    return size // 3 + (6000 if phase in {"compose", "repair"} else 3000)


def known_cost(cost):
    known = {}
    if isinstance(cost, dict):
        for key in ("prompt_tokens", "completion_tokens"):
            value = cost.get(key)
            if type(value) is int and value >= 0:
                known[key] = value
    return known


def expected_usage(initial, calls, repairs_added=0):
    expected = {
        "calls": initial.get("calls", 0) + len(calls),
        "tokens": initial.get("tokens", 0),
        "repairs": initial.get("repairs", 0) + repairs_added,
        "prompt_tokens": initial.get("prompt_tokens", 0),
        "completion_tokens": initial.get("completion_tokens", 0),
        "unknown_calls": initial.get("unknown_calls", 0),
    }
    for record in calls:
        phase = record["phase"]
        expected[f"{phase}_calls"] = expected.get(f"{phase}_calls", 0) + 1
        known = known_cost(record.get("cost"))
        for key in ("prompt_tokens", "completion_tokens"):
            value = known.get(key, 0)
            expected[key] += value
            expected[f"{phase}_{key}"] = expected.get(f"{phase}_{key}", 0) + value
        total = sum(known.values())
        expected["tokens"] += total
        if len(known) < 2 or not total:
            expected["unknown_calls"] += 1
            expected[f"{phase}_unknown_calls"] = expected.get(f"{phase}_unknown_calls", 0) + 1
    return expected


def assert_ledger(model, recorder, initial, repairs_added=0, final_usage=None):
    calls = model.calls
    expected = expected_usage(initial, calls, repairs_added)
    events = recorder.events
    assert len(events) == len(calls) * 2
    cancelled = sum(record["outcome"] == "cancelled" for record in calls)
    deltas = [delta for _, delta in events]
    assert deltas.count(1) == len(calls)
    assert deltas.count(-1) == len(calls) - cancelled
    assert deltas.count(0) == cancelled
    assert sum(deltas) == cancelled

    remaining = []
    for record in calls:
        remaining.append(sum(known_cost(record.get("cost")).values()))
    base_calls = initial.get("calls", 0)
    starts = 0
    previous_tokens = initial.get("tokens", 0)
    for snapshot, delta in events:
        if delta == 1:
            starts += 1
            assert snapshot["calls"] == base_calls + starts
            assert snapshot["tokens"] == previous_tokens
        elif delta in (-1, 0):
            assert snapshot["calls"] == base_calls + starts
            increment = snapshot["tokens"] - previous_tokens
            assert increment in remaining
            remaining.remove(increment)
            previous_tokens = snapshot["tokens"]
        else:
            pytest.fail(f"非法账本增量 {delta}")
    assert starts == len(calls)
    assert not remaining

    final = events[-1][0]
    for key, value in expected.items():
        if key == "unknown_calls" or key.endswith("_unknown_calls"):
            assert final.get(key, 0) == value, f"账本字段 {key} 不一致"
        else:
            assert final.get(key) == value, f"账本字段 {key} 不一致"
    if final_usage is not None:
        assert final_usage == final
    return expected, final


def test_plan_check_initial_and_revised_rounds_are_billed(monkeypatch, clock):
    """高风险槽首轮规划复核与修订后的复核均发起请求并计费，修订单可作为计划变更溯源。"""
    original = [{"id": "criterion", "check": "原验收"}]
    checks = []
    plan_check_requests = []

    async def handler(phase, payload, timeout):
        if phase == "plan":
            slot = slot_def("a", risk="high", acceptance=copy.deepcopy(original))
            return plan_result([slot], {"prompt_tokens": 10, "completion_tokens": 2})
        if phase == "plan_check":
            plan_check_requests.append(copy.deepcopy(payload))
            checks.append(payload)
            if len(checks) == 1:
                findings = [
                    dict(id="criterion", status="fail", correction="复算后的验收", reason="独立演算"),
                ]
                return dict(findings=findings, usage={"prompt_tokens": 11, "completion_tokens": 3})
            findings = [dict(id="criterion", status="pass", reason="复验一致")]
            return dict(findings=findings, usage={"prompt_tokens": 13, "completion_tokens": 5})
        if phase == "compose":
            return product_result(payload, {"prompt_tokens": 7, "completion_tokens": 1})
        if phase == "review":
            return review_result("pass", "criterion", {"prompt_tokens": 9, "completion_tokens": 2})
        pytest.fail(f"未预期阶段 {phase}")

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    model = FakeModel(handler).install(monkeypatch)
    result = asyncio.run(pipeline.generate(payload_for(recorder)))

    assert [call["phase"] for call in model.calls] == [
        "plan", "plan_check", "plan_check", "compose", "review",
    ]
    assert "observations" not in plan_check_requests[0]
    assert plan_check_requests[1]["observations"]["original"] == original
    assert plan_check_requests[1]["slot"]["acceptance"][0]["check"] == "复算后的验收"
    verification = result[0]["verification"]
    assert verification["plan_changes"] == [
        dict(id="criterion", original="原验收", revised="复算后的验收", reason="独立演算"),
    ]
    expected, final = assert_ledger(
        model,
        recorder,
        dict(calls=0, tokens=0, repairs=0),
        final_usage=verification["usage"],
    )
    assert expected["calls"] == 5
    assert expected["plan_check_calls"] == 2
    assert expected["plan_check_prompt_tokens"] == 24
    assert expected["plan_check_completion_tokens"] == 8
    assert final["tokens"] == 12 + 14 + 18 + 8 + 11 == 63
    assert final.get("unknown_calls", 0) == 0


def test_budget_exhausted_after_plan_review_blocks_compose_before_send(monkeypatch, clock):
    """计划与两轮复核占满调用额度后，compose 必须在发送前被拒绝，账本不得出现 compose 增量。"""
    checks = []

    async def handler(phase, payload, timeout):
        if phase == "plan":
            slot = slot_def("a", risk="high", acceptance=[{"id": "criterion", "check": "原验收"}])
            return plan_result([slot], {"prompt_tokens": 10, "completion_tokens": 2})
        if phase == "plan_check":
            checks.append(payload)
            if len(checks) == 1:
                findings = [
                    dict(id="criterion", status="fail", correction="复算后的验收", reason="独立演算"),
                ]
                return dict(findings=findings, usage={"prompt_tokens": 11, "completion_tokens": 3})
            findings = [dict(id="criterion", status="pass", reason="复验一致")]
            return dict(findings=findings, usage={"prompt_tokens": 13, "completion_tokens": 5})
        pytest.fail(f"预算耗尽后不得发送 {phase}")

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    model = FakeModel(handler).install(monkeypatch)
    initial = dict(calls=13, tokens=0, repairs=0)
    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate(payload_for(recorder, usage=initial)))
    assert isinstance(caught.value.__cause__, pipeline.BudgetExceeded)
    assert "调用预算耗尽" in str(caught.value.__cause__)
    assert [call["phase"] for call in model.calls] == ["plan", "plan_check", "plan_check"]
    expected, final = assert_ledger(model, recorder, initial)
    assert expected["calls"] == 16
    assert final.get("compose_calls", 0) == 0
    assert expected["plan_check_calls"] == 2
    assert final["tokens"] == 12 + 14 + 18


def test_preflight_estimate_boundary_blocks_before_send_and_keeps_actual_usage(monkeypatch, clock):
    """预检用请求估算与复验预留判断上限；恰好等于上限可发送，超出一分即拒绝且不发送，账本只累计真实用量。"""

    def handler_factory():
        async def handler(phase, payload, timeout):
            if phase == "plan":
                return plan_result([slot_def("a")], {"prompt_tokens": 10, "completion_tokens": 2})
            if phase == "compose":
                return product_result(payload, {"prompt_tokens": 12, "completion_tokens": 8})
            if phase == "review":
                return review_result("pass", "c", {"prompt_tokens": 10, "completion_tokens": 5})
            pytest.fail(f"未预期阶段 {phase}")

        return handler

    install_static_browser(monkeypatch)
    probe_recorder = UsageRecorder()
    probe_model = FakeModel(handler_factory()).install(monkeypatch)
    asyncio.run(pipeline.generate(payload_for(probe_recorder)))
    compose_lookup = {
        call["slot_id"]: call["payload"] for call in probe_model.calls if call["phase"] == "compose"
    }
    compose_estimate = request_estimate(compose_lookup["a"], "compose")
    plan_tokens = 12
    threshold_tokens = 100000 - plan_tokens - compose_estimate - 9000

    for extra, succeeds in ((0, True), (1, False)):
        recorder = UsageRecorder()
        model = FakeModel(handler_factory()).install(monkeypatch)
        initial = dict(calls=0, tokens=threshold_tokens + extra, repairs=0)
        payload = payload_for(recorder, usage=initial)
        if succeeds:
            result = asyncio.run(pipeline.generate(payload))
            assert [call["phase"] for call in model.calls] == ["plan", "compose", "review"]
            _, final = assert_ledger(
                model,
                recorder,
                initial,
                final_usage=result[0]["verification"]["usage"],
            )
            assert initial["tokens"] + plan_tokens + compose_estimate + 9000 == 100000
            assert final["tokens"] == threshold_tokens + plan_tokens + 20 + 15
            assert final["tokens"] != threshold_tokens + plan_tokens + compose_estimate + 9000
        else:
            with pytest.raises(ValueError, match="无可安全发布") as caught:
                asyncio.run(pipeline.generate(payload))
            assert isinstance(caught.value.__cause__, pipeline.BudgetExceeded)
            assert [call["phase"] for call in model.calls] == ["plan"]
            _, final = assert_ledger(model, recorder, initial)
            assert initial["tokens"] + plan_tokens + compose_estimate + 9000 == 100001
            assert final.get("compose_calls", 0) == 0
            assert final["tokens"] == threshold_tokens + 1 + plan_tokens


def test_actual_usage_overrun_is_rejected_after_request(monkeypatch, clock):
    """预检估算通过后仍须请求；真实返回用量超过总上限时，请求已发送、按实际超额拒绝并释放预占。"""
    async def handler(phase, payload, timeout):
        if phase == "plan":
            return plan_result([slot_def("a")], {"prompt_tokens": 10, "completion_tokens": 2})
        if phase == "compose":
            return product_result(payload, {"prompt_tokens": 60000, "completion_tokens": 50000})
        pytest.fail(f"实际超额后不得发送 {phase}")

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    model = FakeModel(handler).install(monkeypatch)
    initial = dict(calls=0, tokens=0, repairs=0)
    with pytest.raises(pipeline.BudgetExceeded, match="用量超过预算"):
        asyncio.run(pipeline.generate(payload_for(recorder, usage=initial)))
    assert [call["phase"] for call in model.calls] == ["plan", "compose"]
    compose_record = model.calls[1]
    compose_estimate = request_estimate(compose_record["payload"], "compose")
    assert 12 + compose_estimate + 9000 <= 100000
    assert 110000 > compose_estimate
    expected, final = assert_ledger(model, recorder, initial)
    assert expected["tokens"] == 12 + 110000 == 110012
    assert final["tokens"] > 100000
    assert final.get("unknown_calls", 0) == 0


def test_two_slot_interleaving_preserves_budget_with_reverse_completion(monkeypatch, clock):
    """两槽并发先发后返时，账本按实际完成顺序累计且独立可复算；结果仍按槽顺序排列。"""
    finished_compose = []

    async def run():
        gate = asyncio.Event()
        b_done = asyncio.Event()

        async def handler(phase, payload, timeout):
            if phase == "plan":
                return plan_result(
                    [slot_def("a"), slot_def("b")],
                    {"prompt_tokens": 10, "completion_tokens": 2},
                )
            if phase == "compose":
                slot_id = payload["slot"]["id"]
                if slot_id == "a":
                    await gate.wait()
                    finished_compose.append("a")
                    return product_result(
                        payload,
                        {"prompt_tokens": 20, "completion_tokens": 4},
                        html="<div>A</div>",
                    )
                finished_compose.append("b")
                return product_result(
                    payload,
                    {"prompt_tokens": 30, "completion_tokens": 6},
                    html="<div>B</div>",
                )
            if phase == "review":
                slot_id = payload["slot"]["id"]
                if slot_id == "b":
                    b_done.set()
                cost = (
                    {"prompt_tokens": 40, "completion_tokens": 8}
                    if slot_id == "a"
                    else {"prompt_tokens": 50, "completion_tokens": 10}
                )
                return review_result("pass", "c", cost)
            pytest.fail(f"未预期阶段 {phase}")

        recorder = UsageRecorder()
        model = FakeModel(handler).install(monkeypatch)
        task = asyncio.create_task(pipeline.generate(payload_for(recorder)))
        await b_done.wait()
        gate.set()
        result = await task
        return model, recorder, result

    install_static_browser(monkeypatch)
    model, recorder, result = asyncio.run(run())
    compose_slots = [call["slot_id"] for call in model.calls if call["phase"] == "compose"]
    assert compose_slots == ["a", "b"]
    assert finished_compose == ["b", "a"]
    assert [item["slot_id"] for item in result] == ["a", "b"]
    assert all(item.get("status", "ready") == "ready" for item in result)
    assert result[0]["artifact"]["html"] == "<div>A</div>"
    assert result[1]["artifact"]["html"] == "<div>B</div>"
    expected, final = assert_ledger(
        model,
        recorder,
        dict(calls=0, tokens=0, repairs=0),
        final_usage=result[0]["verification"]["usage"],
    )
    assert expected["calls"] == 5
    assert final["calls"] == 5
    assert final["compose_calls"] == 2
    assert final["review_calls"] == 2
    assert final["tokens"] == 12 + 24 + 36 + 48 + 60 == 180
    assert final["compose_prompt_tokens"] == 50
    assert final["compose_completion_tokens"] == 10
    assert final["review_prompt_tokens"] == 90
    assert final["review_completion_tokens"] == 18
    assert final.get("unknown_calls", 0) == 0


def test_two_slot_interleaving_reserves_review_call_slot(monkeypatch, clock):
    """首槽在途时第二槽 compose 还必须为首槽与自身的复核各留一次调用；额度只够单次复核时第二槽拒发。"""
    async def run():
        entered = asyncio.Event()
        release = asyncio.Event()

        async def handler(phase, payload, timeout):
            if phase == "plan":
                return plan_result(
                    [slot_def("a"), slot_def("b")],
                    {"prompt_tokens": 10, "completion_tokens": 2},
                )
            if phase == "compose":
                slot_id = payload["slot"]["id"]
                if slot_id == "a":
                    entered.set()
                    await release.wait()
                return product_result(payload, {"prompt_tokens": 8, "completion_tokens": 2})
            if phase == "review":
                return review_result("pass", "c", {"prompt_tokens": 6, "completion_tokens": 1})
            pytest.fail(f"未预期阶段 {phase}")

        recorder = UsageRecorder()
        model = FakeModel(handler).install(monkeypatch)
        task = asyncio.create_task(pipeline.generate(payload_for(recorder, usage=initial)))
        await entered.wait()
        for _ in range(3):
            await asyncio.sleep(0)
        release.set()
        result = await task
        return model, recorder, result

    install_static_browser(monkeypatch)
    initial = dict(calls=12, tokens=0, repairs=0)
    model, recorder, result = asyncio.run(run())
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "review"]
    assert [call["slot_id"] for call in model.calls if call["phase"] == "compose"] == ["a"]
    assert len(result) == 1
    assert result[0]["slot_id"] == "a"
    assert result[0]["status"] == "degraded"
    assert 12 + 1 + 1 + 2 == 16
    assert 12 + 1 + 1 + 1 == 15
    expected, final = assert_ledger(model, recorder, initial, final_usage=result[0]["verification"]["usage"])
    assert expected["calls"] == 15
    assert final["compose_calls"] == 1
    assert final["review_calls"] == 1
    assert final.get("unknown_calls", 0) == 0


def test_two_slot_interleaving_reserves_review_token_budget(monkeypatch, clock):
    """首槽在途时为两槽复核预留两份 9000 额度；少留一份会放行的边界值必须拒发第二槽 compose。"""
    def handler_factory(events):
        async def handler(phase, payload, timeout):
            if phase == "plan":
                return plan_result(
                    [slot_def("a"), slot_def("b")],
                    {"prompt_tokens": 10, "completion_tokens": 2},
                )
            if phase == "compose":
                if payload["slot"]["id"] == "a":
                    if events is not None:
                        events["entered"].set()
                        await events["release"].wait()
                    return product_result(payload, {"prompt_tokens": 60, "completion_tokens": 40})
                return product_result(payload, {"prompt_tokens": 70, "completion_tokens": 50})
            if phase == "review":
                return review_result("pass", "c", {"prompt_tokens": 50, "completion_tokens": 30})
            pytest.fail(f"未预期阶段 {phase}")

        return handler

    install_static_browser(monkeypatch)
    probe_model = FakeModel(handler_factory(None)).install(monkeypatch)
    asyncio.run(pipeline.generate(payload_for()))
    compose_lookup = {
        call["slot_id"]: call["payload"] for call in probe_model.calls if call["phase"] == "compose"
    }
    estimate_a = request_estimate(compose_lookup["a"], "compose")
    estimate_b = request_estimate(compose_lookup["b"], "compose")
    plan_tokens = 12
    initial_tokens = 100000 - plan_tokens - estimate_a - estimate_b - 2 * 9000 + 1

    async def run():
        events = {"entered": asyncio.Event(), "release": asyncio.Event()}

        async def driver():
            task = asyncio.create_task(
                pipeline.generate(payload_for(recorder, usage=dict(calls=0, tokens=initial_tokens, repairs=0)))
            )
            await events["entered"].wait()
            for _ in range(3):
                await asyncio.sleep(0)
            events["release"].set()
            return await task

        recorder = UsageRecorder()
        model = FakeModel(handler_factory(events)).install(monkeypatch)
        result = await driver()
        return model, recorder, result

    model, recorder, result = asyncio.run(run())
    initial = dict(calls=0, tokens=initial_tokens, repairs=0)
    assert initial_tokens + plan_tokens + estimate_a + estimate_b + 2 * 9000 > 100000
    assert initial_tokens + plan_tokens + estimate_a + estimate_b + 9000 <= 100000
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "review"]
    assert [call["slot_id"] for call in model.calls if call["phase"] == "compose"] == ["a"]
    assert len(result) == 1 and result[0]["slot_id"] == "a" and result[0]["status"] == "degraded"
    expected, final = assert_ledger(model, recorder, initial, final_usage=result[0]["verification"]["usage"])
    assert expected["calls"] == 3
    assert final["tokens"] == initial_tokens + 12 + 100 + 80
    assert final["compose_calls"] == 1
    assert final.get("unknown_calls", 0) == 0


def test_repair_rechecks_browser_and_review_and_bills_repair(monkeypatch, clock):
    """审查失败触发修复后必须重新执行浏览器与审查；修复调用同样预占复验额度并计入账本。"""
    reviews = []
    repaired_html = "<div>修复版</div>"

    async def handler(phase, payload, timeout):
        if phase == "plan":
            return plan_result([slot_def("a")], {"prompt_tokens": 10, "completion_tokens": 2})
        if phase == "compose":
            return product_result(
                payload,
                {"prompt_tokens": 12, "completion_tokens": 4},
                html="<div>初版</div>",
            )
        if phase == "review":
            reviews.append(payload)
            if len(reviews) == 1:
                return review_result(
                    "fail",
                    "c",
                    {"prompt_tokens": 15, "completion_tokens": 5},
                    reason="布局越界",
                )
            return review_result("pass", "c", {"prompt_tokens": 16, "completion_tokens": 4})
        if phase == "repair":
            assert payload["artifact"]["html"] == "<div>初版</div>"
            assert payload["issues"]["review"]["verdict"] == "fail"
            return product_result(
                payload,
                {"prompt_tokens": 18, "completion_tokens": 6},
                html=repaired_html,
            )
        pytest.fail(f"未预期阶段 {phase}")

    browser_calls = install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    model = FakeModel(handler).install(monkeypatch)
    result = asyncio.run(pipeline.generate(payload_for(recorder)))
    assert [call["phase"] for call in model.calls] == [
        "plan", "compose", "review", "repair", "review",
    ]
    assert [html for html, _ in browser_calls] == ["<div>初版</div>", repaired_html]
    assert browser_calls[0][1] == browser_calls[1][1]
    assert reviews[1]["artifact"]["html"] == repaired_html
    assert result[0]["artifact"]["html"] == repaired_html
    expected, final = assert_ledger(
        model,
        recorder,
        dict(calls=0, tokens=0, repairs=0),
        repairs_added=1,
        final_usage=result[0]["verification"]["usage"],
    )
    assert expected["calls"] == 5
    assert final["repairs"] == 1
    assert final["repair_calls"] == 1
    assert final["review_calls"] == 2
    assert final["tokens"] == 12 + 16 + 20 + 24 + 20 == 92
    assert final.get("unknown_calls", 0) == 0


def test_service_exception_bills_unknown_call_and_releases_reservation(monkeypatch, clock):
    """服务异常按失败调用计量：记录未知用量、保留调用计数，同时释放该调用的在途预占。"""
    async def handler(phase, payload, timeout):
        if phase == "plan":
            return plan_result([slot_def("a")], {"prompt_tokens": 6, "completion_tokens": 2})
        if phase == "compose":
            raise pipeline.HTTPException(503, "上游异常")
        pytest.fail(f"服务异常后不得发送 {phase}")

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    model = FakeModel(handler).install(monkeypatch)
    initial = dict(calls=0, tokens=0, repairs=0)
    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate(payload_for(recorder, usage=initial)))
    assert isinstance(caught.value.__cause__, pipeline.HTTPException)
    assert [call["phase"] for call in model.calls] == ["plan", "compose"]
    assert model.calls[1]["outcome"] == "error"
    expected, final = assert_ledger(model, recorder, initial)
    assert expected["calls"] == 2
    assert final["tokens"] == 8
    assert final["unknown_calls"] == 1
    assert final["compose_unknown_calls"] == 1
    assert final.get("plan_unknown_calls", 0) == 0


def test_partial_usage_records_known_tokens_and_marks_single_unknown(monkeypatch, clock):
    """部分用量已知时，已知 token 仍纳入预算，缺失字段只让该调用记为一次未知。"""
    async def handler(phase, payload, timeout):
        if phase == "plan":
            return plan_result([slot_def("a")], {"prompt_tokens": 6, "completion_tokens": 2})
        if phase == "compose":
            return product_result(payload, {"prompt_tokens": 17})
        if phase == "review":
            return review_result("pass", "c", {"prompt_tokens": 9, "completion_tokens": 3})
        pytest.fail(f"未预期阶段 {phase}")

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    model = FakeModel(handler).install(monkeypatch)
    result = asyncio.run(pipeline.generate(payload_for(recorder)))
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "review"]
    expected, final = assert_ledger(
        model,
        recorder,
        dict(calls=0, tokens=0, repairs=0),
        final_usage=result[0]["verification"]["usage"],
    )
    assert expected["calls"] == 3
    assert final["tokens"] == 6 + 2 + 17 + 9 + 3 == 37
    assert final["compose_prompt_tokens"] == 17
    assert final["compose_completion_tokens"] == 0
    assert final["unknown_calls"] == 1
    assert final["compose_unknown_calls"] == 1
    assert final.get("plan_unknown_calls", 0) == 0
    assert final.get("review_unknown_calls", 0) == 0


def test_cancel_inflight_retains_placeholder_and_completed_releases(monkeypatch, clock):
    """取消传播到在途请求；已完成请求正常释放预占，被取消的请求增量为 0 并保留一个在途占位。"""
    async def run():
        entered = asyncio.Event()
        blocker = asyncio.Event()

        async def handler(phase, payload, timeout):
            if phase == "plan":
                return plan_result([slot_def("a")], {"prompt_tokens": 5, "completion_tokens": 1})
            if phase == "compose":
                entered.set()
                await blocker.wait()
                return product_result(payload, {"prompt_tokens": 5, "completion_tokens": 1})
            pytest.fail(f"取消后不得发送 {phase}")

        recorder = UsageRecorder()
        model = FakeModel(handler).install(monkeypatch)
        task = asyncio.create_task(pipeline.generate(payload_for(recorder)))
        await entered.wait()
        assert len(model.calls) == 2
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled()
        return model, recorder

    install_static_browser(monkeypatch)
    model, recorder = asyncio.run(run())
    assert [call["phase"] for call in model.calls] == ["plan", "compose"]
    assert [call["outcome"] for call in model.calls] == ["ok", "cancelled"]
    deltas = [delta for _, delta in recorder.events]
    assert deltas == [1, -1, 1, 0]
    assert sum(deltas[:2]) == 0
    assert sum(deltas) == 1
    assert recorder.events[1][0]["calls"] == 1
    assert recorder.events[1][0]["tokens"] == 6
    assert recorder.events[3][0]["calls"] == 2
    assert recorder.events[3][0]["tokens"] == 6
    expected, final = assert_ledger(
        model,
        recorder,
        dict(calls=0, tokens=0, repairs=0),
    )
    assert expected["calls"] == 2
    assert final["tokens"] == 6
    assert final["unknown_calls"] == 1
    assert final["compose_unknown_calls"] == 1
    assert final.get("review_calls", 0) == 0


@pytest.mark.parametrize("remaining_seconds, outcome", [
    (0.0, "reject_plan"),
    (10.0, "reject_compose"),
    (10.0 + 1e-6, "complete"),
])
def test_deadline_tight_boundary(monkeypatch, clock, remaining_seconds, outcome):
    """截止时间严格按剩余秒数判断：非复验槽剩 0 秒拒绝，复验预留场景须大于 10 秒才可 compose。"""
    async def handler(phase, payload, timeout):
        if phase == "plan":
            return plan_result([slot_def("a")], {"prompt_tokens": 10, "completion_tokens": 2})
        if phase == "compose":
            return product_result(payload, {"prompt_tokens": 6, "completion_tokens": 2})
        if phase == "review":
            return review_result("pass", "c", {"prompt_tokens": 5, "completion_tokens": 1})
        pytest.fail(f"未预期阶段 {phase}")

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    model = FakeModel(handler).install(monkeypatch)
    initial = dict(calls=0, tokens=0, repairs=0)
    deadline = clock.now + remaining_seconds
    payload = payload_for(recorder, usage=initial, deadline=deadline)

    if outcome == "reject_plan":
        with pytest.raises(pipeline.BudgetExceeded, match="剩余时间不足以完成复验"):
            asyncio.run(pipeline.generate(payload))
        assert model.calls == []
        assert recorder.events == []
        return

    if outcome == "reject_compose":
        with pytest.raises(ValueError, match="无可安全发布") as caught:
            asyncio.run(pipeline.generate(payload))
        assert isinstance(caught.value.__cause__, pipeline.BudgetExceeded)
        assert "剩余时间不足以完成复验" in str(caught.value.__cause__)
        assert [call["phase"] for call in model.calls] == ["plan"]
        assert model.calls[0]["timeout"] == pytest.approx(remaining_seconds)
        expected, final = assert_ledger(model, recorder, initial)
        assert expected["calls"] == 1
        assert final.get("compose_calls", 0) == 0
        assert final["tokens"] == 12
        return

    result = asyncio.run(pipeline.generate(payload))
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "review"]
    assert all(call["timeout"] == pytest.approx(remaining_seconds) for call in model.calls)
    assert all(1 <= call["timeout"] <= 150 for call in model.calls)
    expected, final = assert_ledger(
        model,
        recorder,
        initial,
        final_usage=result[0]["verification"]["usage"],
    )
    assert expected["calls"] == 3
    assert final["tokens"] == 12 + 8 + 6 == 26


@pytest.mark.parametrize("extended,spent,accepted", [
    (False, 110000, False),
    (True, 110000, True),
    (True, 180000, False),
])
def test_extended_workspace_budget_is_per_call(monkeypatch, clock, extended, spent, accepted):
    monkeypatch.setattr(pipeline.experiment_routes.settings, "VISUAL_EXPERIMENT_ROUTE", "c")
    install_static_browser(monkeypatch)
    cost = dict(prompt_tokens=7, completion_tokens=3)

    def handler(phase, payload, timeout):
        if phase == "plan":
            return plan_result([slot_def("s")], cost)
        if phase == "compose":
            return product_result(payload, cost)
        assert phase == "review"
        return review_result("pass", "c", cost)

    model = FakeModel(handler).install(monkeypatch)
    request = payload_for(mode="explicit", source={"kind": "workspace", "id": "synthetic"},
                          usage=dict(calls=3, tokens=spent, repairs=0), extended_workspace_budget=True)
    run = pipeline.generate(request, strict_experiment=True, extended_workspace_budget=extended)
    if accepted:
        result = asyncio.run(run)
        assert result[0]["verification"]["usage"]["tokens"] == spent + 30
    else:
        with pytest.raises(pipeline.BudgetExceeded):
            asyncio.run(run)
        assert not model.calls
    assert pipeline.review_budget.TOKEN_LIMIT == 100000


@pytest.mark.parametrize("route,strict,source", [
    ("a", True, "workspace"), ("c", False, "workspace"), ("c", True, "wrong"),
])
def test_extended_budget_rejects_other_routes(monkeypatch, route, strict, source):
    monkeypatch.setattr(pipeline.experiment_routes.settings, "VISUAL_EXPERIMENT_ROUTE", route)
    request = payload_for(mode="explicit", source={"kind": source, "id": "synthetic"})
    with pytest.raises(ValueError, match="扩展预算"):
        asyncio.run(pipeline.generate(request, strict_experiment=strict, extended_workspace_budget=True))
