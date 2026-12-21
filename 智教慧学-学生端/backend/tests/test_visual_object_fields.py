"""嵌套快照字段：参考投影只共享键名/类型/可空性，结构冲突区别于算法值错误。"""
import asyncio
import copy
import json

import pytest

from app.services import visual_pipeline as pipeline
from app.services.planning_client import PlanningClient, set_shared_http_client

SENTINEL = "私有说明哨兵-do-not-leak"


def transfer_product(fields=None):
    spec = {
        "kind": "array", "item_kind": "object", "meaning": "搬运步骤",
        "fields": {
            "from": {"kind": "string"},
            "to": {"kind": "string"},
            "value": {"kind": "number", "nullable": True},
            "status": {"kind": "string"},
        },
    }
    if fields is not None:
        spec["fields"] = fields
    return {"snapshot_fields": {
        "transfer_log": spec,
        "front": {"kind": "array", "item_kind": "number", "meaning": "队首"},
        "back": {"kind": "array", "item_kind": "number", "meaning": "队尾"},
        "front_size": {"kind": "number", "meaning": "队首容量"},
        "back_size": {"kind": "number", "meaning": "队尾容量"},
    }}


def step():
    return dict(action="click", selector="#go")


def run_verify(monkeypatch, program, inputs, cases, outputs, fields):
    async def isolated(request, reference):
        return outputs

    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    return pipeline.verify_program(program, inputs, cases, fields=fields)


def test_reference_fields_projects_nested_shape_without_free_text():
    raw_nested = {
        "from": {"kind": "string", "meaning": SENTINEL, "example": SENTINEL,
                 "labels": {"in": SENTINEL}},
        "to": {"kind": "string", "nullable": True},
        "value": {"kind": "number", "nullable": True, "cumulative": True},
        "meta": {
            "kind": "object", "labels": {"x": SENTINEL},
            "fields": {"slot": {"kind": "string", "text_data": True,
                                "fields": {"bad": {"kind": "string"}}}},
        },
        "step": {"kind": "string", "result_scope": "last_operation"},
    }
    product = {"snapshot_fields": {
        "transfer_log": {
            "kind": "array", "item_kind": "object", "meaning": SENTINEL,
            "nullable": False, "fields": raw_nested,
        },
        "done": {"kind": "boolean", "meaning": "终态标记"},
    }}
    snapshot = copy.deepcopy(product)
    fields = pipeline.reference_fields(product)
    assert product == snapshot
    assert fields == {
        "transfer_log": {
            "kind": "array", "item_kind": "object", "nullable": False,
            "fields": {
                "from": {"kind": "string"},
                "to": {"kind": "string", "nullable": True},
                "value": {"kind": "number", "nullable": True},
                "meta": {"kind": "object", "fields": {"slot": {"kind": "string"}}},
                "step": {"kind": "string"},
            },
        },
        "done": {"kind": "boolean", "lifecycle": "终态标记"},
    }
    serialized = json.dumps(fields, ensure_ascii=False)
    assert SENTINEL not in serialized
    for nested in ("from", "to", "value", "step"):
        assert set(fields["transfer_log"]["fields"][nested]) <= {"kind", "nullable", "item_kind", "fields"}
    assert "meaning" not in json.dumps(fields, ensure_ascii=False)
    assert "example" not in serialized and "text_data" not in serialized


def test_two_stack_transfer_nested_shape_conflict_is_not_value_error(monkeypatch):
    fields = pipeline.reference_fields(transfer_product())
    valid = {"transfer_log": [dict(**{"from": "in", "to": "out"}, value=1, status="moved")],
             "front": [], "back": [], "front_size": 0, "back_size": 0}
    pipeline.check_representation([valid], fields, "test_type")

    conflicting = {"transfer_log": [dict(**{"from": "in", "to": "out"}, value=1, status="moved")],
                   "front": [], "back": [], "front_size": 0, "back_size": 0}
    conflicting["transfer_log"][0]["value"] = 2
    with pytest.raises(pipeline.ReferenceConflict) as caught:
        asyncio.run(run_verify(
            monkeypatch, "program", [{}],
            [dict(name="合成搬运", steps=[step()], expected=valid)],
            [conflicting], fields,
        ))
    assert caught.value.category == "reference_value"
    assert caught.value.index == 1

    tests_shape_error = {"transfer_log": [dict(value=1, step="move")]}
    with pytest.raises(pipeline.ReferenceConflict) as caught:
        pipeline.check_representation([tests_shape_error], fields, "test_type")
    assert (caught.value.category, caught.value.index) == ("test_type", 1)
    assert SENTINEL not in str(caught.value)

    ref_shape_error = copy.deepcopy(valid)
    ref_shape_error["transfer_log"] = [dict(value=1, step="move")]
    with pytest.raises(pipeline.ReferenceConflict) as caught:
        asyncio.run(run_verify(
            monkeypatch, "program", [{}],
            [dict(name="合成搬运", steps=[step()], expected=valid)],
            [ref_shape_error], fields,
        ))
    assert (caught.value.category, caught.value.index) == ("reference_type", 1)
    assert caught.value.category != "reference_value"

    extra = copy.deepcopy(valid)
    extra["transfer_log"][0]["step"] = "move"
    with pytest.raises(pipeline.ReferenceConflict) as caught:
        pipeline.check_representation([extra], fields, "test_type")
    assert (caught.value.category, caught.value.index) == ("test_type", 1)

    missing = copy.deepcopy(valid)
    missing["transfer_log"][0].pop("status")
    with pytest.raises(pipeline.ReferenceConflict) as caught:
        pipeline.check_representation([missing], fields, "test_type")
    assert (caught.value.category, caught.value.index) == ("test_type", 1)

    bool_number = copy.deepcopy(valid)
    bool_number["transfer_log"][0]["value"] = True
    with pytest.raises(pipeline.ReferenceConflict) as caught:
        pipeline.check_representation([bool_number], fields, "test_type")
    assert (caught.value.category, caught.value.index) == ("test_type", 1)

    null_allowed = copy.deepcopy(valid)
    null_allowed["transfer_log"][0]["value"] = None
    pipeline.check_representation([null_allowed], fields, "test_type")
    null_denied = copy.deepcopy(valid)
    null_denied["transfer_log"][0]["status"] = None
    with pytest.raises(pipeline.ReferenceConflict) as caught:
        pipeline.check_representation([null_denied], fields, "test_type")
    assert caught.value.category == "test_type"

    empty = {"transfer_log": []}
    pipeline.check_representation([empty], fields, "test_type")
    proof = asyncio.run(run_verify(
        monkeypatch, "program", [{}],
        [dict(name="空搬运", steps=[step()], expected=empty)],
        [{"transfer_log": []}], fields,
    ))
    assert proof["basis"] == "dynamic_crosscheck"


def test_non_stack_nested_object_enum_and_legacy_compatibility(monkeypatch):
    product = {"snapshot_fields": {
        "inventory": {
            "kind": "object", "meaning": "库存记录",
            "fields": {
                "items": {
                    "kind": "array", "item_kind": "object",
                    "fields": {
                        "sku": {"kind": "string"},
                        "qty": {"kind": "number"},
                        "tags": {"kind": "array", "item_kind": "string", "nullable": True},
                        "meta": {"kind": "object", "fields": {
                            "slot": {"kind": "string"}, "locked": {"kind": "boolean", "nullable": True}}},
                    },
                },
                "total": {"kind": "number"},
            },
        },
        "phase": {"kind": "string", "meaning": "当前阶段", "labels": {"count": "计数中", "done": "完成"}},
    }}
    fields = pipeline.reference_fields(product)
    assert fields["phase"]["labels"] == {"count": "计数中", "done": "完成"}
    valid = {"inventory": {
        "items": [
            {"sku": "A", "qty": 0, "tags": None, "meta": {"slot": "s1", "locked": None}},
            {"sku": "B", "qty": 2, "tags": ["x"], "meta": {"slot": "s2", "locked": True}},
        ], "total": 2}, "phase": "count"}
    pipeline.check_representation([valid], fields, "reference_type")
    pipeline.check_representation([{"inventory": {"items": [], "total": 0}, "phase": "done"}],
                                 fields, "reference_type")

    invalid_rows = [
        {"inventory": {"items": [{"sku": "A", "qty": 1, "tags": None,
                                  "meta": {"slot": "s1"}}], "total": 1}, "phase": "done"},
        {"inventory": {"items": [{"sku": "A", "qty": 1, "tags": None,
                                  "meta": {"slot": "s1", "locked": True, "extra": "x"}}],
                       "total": 1}, "phase": "done"},
        {"inventory": {"items": [{"sku": "A", "qty": True, "tags": None,
                                  "meta": {"slot": "s1", "locked": True}}], "total": 1},
         "phase": "done"},
        {"inventory": {"items": [{"sku": "A", "qty": 1, "tags": ["x", 1],
                                  "meta": {"slot": "s1", "locked": True}}], "total": 1},
         "phase": "done"},
        {"inventory": {"items": [], "total": 0}, "phase": "完成"},
    ]
    for row in invalid_rows:
        with pytest.raises(pipeline.ReferenceConflict) as caught:
            pipeline.check_representation([row], fields, "reference_type")
        assert (caught.value.category, caught.value.index) == ("reference_type", 1)

    legacy_product = {"snapshot_fields": {
        "transfer_log": {"kind": "array", "item_kind": "object", "meaning": "搬运步骤"}}}
    legacy_fields = pipeline.reference_fields(legacy_product)
    assert legacy_fields == {"transfer_log": {"kind": "array", "item_kind": "object"}}
    legacy_tests = {"transfer_log": [dict(value=1, step="move")]}
    legacy_ref = {"transfer_log": [dict(**{"from": "in", "to": "out"}, value=1, status="moved")]}
    pipeline.check_representation([legacy_tests], legacy_fields, "test_type")
    pipeline.check_representation([legacy_ref], legacy_fields, "reference_type")
    with pytest.raises(pipeline.ReferenceConflict) as caught:
        asyncio.run(run_verify(
            monkeypatch, "program", [{}],
            [dict(name="旧版深度比较", steps=[step()], expected=legacy_tests)],
            [legacy_ref], legacy_fields,
        ))
    assert (caught.value.category, caught.value.index) == ("reference_value", 1)
    with pytest.raises(pipeline.ReferenceConflict):
        pipeline.check_representation(
            [{"transfer_log": True}], legacy_fields, "test_type")


def test_declaration_change_changes_reference_projection():
    first = pipeline.reference_fields(transfer_product())
    second = pipeline.reference_fields(transfer_product(fields={
        "from": {"kind": "string"}, "to": {"kind": "string"},
        "value": {"kind": "number", "nullable": True}, "state": {"kind": "string"},
    }))
    assert first != second
    assert "status" in first["transfer_log"]["fields"]
    assert "state" in second["transfer_log"]["fields"]
    assert pipeline.digest(first) != pipeline.digest(second)


def test_malformed_nested_shape_is_reported_as_conflict():
    fields = {
        "bad_array": {"kind": "array", "item_kind": "number",
                      "fields": {"x": {"kind": "string"}}},
        "bad_kind": {"kind": "string", "fields": {"x": {"kind": "string"}}},
    }
    for row in ({"bad_array": [1]}, {"bad_kind": "x"}):
        with pytest.raises(pipeline.ReferenceConflict) as caught:
            pipeline.check_representation([row], fields, "reference_type")
        assert caught.value.category == "reference_type"


def test_invalid_shape_response_is_metered_without_leaking(monkeypatch):
    slot = dict(id="s", risk="high", delivery="canvas", state_schema="custom",
                acceptance=[dict(id="c")])
    events, calls = [], []

    async def account(usage, delta):
        events.append((copy.deepcopy(usage), delta))

    async def call(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        calls.append(phase)
        if phase == "plan":
            return dict(intent={"data_policy": "exact"}, plan={"slots": [slot]},
                        usage={"prompt_tokens": 10, "completion_tokens": 2})
        if phase == "plan_check":
            return dict(findings=[dict(id="c", status="pass", reason="一致")],
                        usage={"prompt_tokens": 1, "completion_tokens": 1})
        if phase == "compose":
            return dict(slot_id="s", plan_hash=payload["plan_hash"], state_schema="custom",
                        runtime_version="2", title="合成实验",
                        html='<button id="go">执行一次合成操作并更新结果显示</button>',
                        snapshot_fields=transfer_product()["snapshot_fields"],
                        usage={"prompt_tokens": 12, "completion_tokens": 4})
        if phase == "tests":
            raise pipeline.InvalidVisualOutput(
                usage={"prompt_tokens": 7, "completion_tokens": 3}, reason="contract")
        raise AssertionError(phase)

    async def inspect(html, cases):
        return dict(controls=[dict(id="go")], initial={"transfer_log": []})

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", inspect)
    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate(dict(
            stu_id=1, instruction="合成搬运", context={}, record_usage=account)))
    assert calls == ["plan", "plan_check", "compose", "tests", "tests"]
    cause = caught.value.__cause__
    assert isinstance(cause, pipeline.InvalidVisualOutput)
    assert cause.detail == "教学应用模型输出不符合协议"
    assert SENTINEL not in str(cause)
    final = events[-1][0]
    assert final["calls"] == 5
    assert final["tokens"] == 12 + 2 + 16 + 10 + 10
    assert final["tests_calls"] == 2
    assert final.get("unknown_calls", 0) == 0


def test_contract_rejection_headers_are_typed_metered_and_not_leaked():
    import httpx

    async def request():
        def handler(incoming):
            return httpx.Response(
                503,
                headers=[("X-Visual-Error", "invalid_output"),
                         ("X-Visual-Reason", "contract"),
                         ("X-Visual-Prompt-Tokens", "17"),
                         ("X-Visual-Completion-Tokens", "9")],
                content=json.dumps({"detail": SENTINEL, "raw": SENTINEL}).encode("utf-8"),
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            set_shared_http_client(client)
            try:
                with pytest.raises(pipeline.InvalidVisualOutput) as caught:
                    await PlanningClient()._post(
                        "/visual-apps/tests", {"probe": 1}, student=1,
                        timeout=5, max_bytes=2048, label="测试")
                return caught.value
            finally:
                set_shared_http_client(None)

    error = asyncio.run(request())
    assert error.reason == "contract"
    assert error.usage == {"prompt_tokens": 17, "completion_tokens": 9}
    assert error.detail == "教学应用模型输出不符合协议"
    assert not error.headers
    assert SENTINEL not in str(error) and SENTINEL not in str(error.detail)
