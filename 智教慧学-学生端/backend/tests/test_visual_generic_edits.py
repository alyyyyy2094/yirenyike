"""非队列通用主题连续修改、编辑保留与独立参考覆盖的离线回归用例。

所有模型回复、浏览器发现/运行报告与快照夹具均为本文件内的合成数据。
测试只 monkeypatch 流水线边界，不调用真实模型、浏览器、隔离执行器、
数据库、密钥或正式文件，也不执行任何生成代码。
"""

import asyncio
import copy
import inspect

import pytest

from app.services import visual_pipeline as pipeline
from app.services.visual_oracle import reference_cases, traversal_cases
from app.services.visual_reference_coverage import (
    DIAGNOSTIC_CODES,
    audit_reference_coverage_report,
)

WIDTHS = (960, 360, 390, 768)
SHA_A = "a" * 64


def slot_def(
    slot_id="s",
    *,
    schema="custom.v1",
    form="交互实验",
    acceptance=("c1",),
    risk="low",
    required_actions=(),
):
    return {
        "id": slot_id,
        "section_id": "main",
        "delivery": "canvas",
        "form": form,
        "required_actions": list(required_actions),
        "acceptance": [{"id": item, "check": "合成验收项"} for item in acceptance],
        "evidence_refs": [],
        "state_schema": schema,
        "risk": risk,
    }


def intent_def(goal, convention, required=(), excluded=()):
    return {
        "goal": goal,
        "required": list(required),
        "excluded": list(excluded),
        "convention": convention,
        "data_policy": "exact",
    }


def plan_reply(slot, intent):
    return {
        "intent": copy.deepcopy(intent),
        "plan": {"needed": True, "slots": [copy.deepcopy(slot)]},
    }


def product_reply(payload, *, title, html, fields, shared_stack=None):
    product = {
        "slot_id": payload["slot"]["id"],
        "title": title,
        "plan_hash": payload["plan_hash"],
        "state_schema": payload["slot"]["state_schema"],
        "runtime_version": "2",
        "html": html,
        "snapshot_fields": copy.deepcopy(fields),
    }
    if shared_stack is not None:
        product["shared_stack"] = copy.deepcopy(shared_stack)
    return product


def review_reply(slot):
    return {
        "verdict": "pass",
        "checks": [
            {"id": item["id"], "status": "pass", "reason": "合成证据一致"}
            for item in slot["acceptance"]
        ],
    }


def generate_payload(instruction, *, previous=None, on_evidence=None, on_discovery=None):
    payload = {"stu_id": 1, "instruction": instruction, "context": {}}
    if previous is not None:
        payload["previous"] = previous
    if on_evidence is not None:
        payload["on_evidence"] = on_evidence
    if on_discovery is not None:
        payload["on_discovery"] = on_discovery
    return payload


def previous_detail(
    *,
    title,
    schema,
    form,
    fields,
    html,
    convention,
    required=(),
    excluded=(),
    required_actions=(),
    reference_count=0,
    case_count=1,
    shared_stack=None,
    state_snapshot=None,
):
    artifact = {
        "title": title,
        "html": html,
        "runtime_version": "2",
        "slot_id": "s",
        "state_schema": schema,
        "plan_hash": "old-plan-hash",
        "snapshot_fields": copy.deepcopy(fields),
    }
    if shared_stack is not None:
        artifact["shared_stack"] = copy.deepcopy(shared_stack)
    return {
        "version": 1,
        "title": title,
        "verification": {
            "scope": "limited",
            "validator": "browser-v3",
            "intent": {
                "goal": title,
                "required": list(required),
                "excluded": list(excluded),
                "convention": convention,
                "data_policy": "exact",
                "givens": [],
                "assumptions": [],
                "supersedes": [],
            },
            "slot": {
                "id": "s",
                "section_id": "main",
                "delivery": "canvas",
                "form": form,
                "required_actions": list(required_actions),
                "acceptance": [{"id": "c1", "check": "合成验收项"}],
                "evidence_refs": [],
                "state_schema": schema,
                "risk": "low",
            },
            "oracle": {
                "scope": "limited",
                "sha256": SHA_A,
                "case_count": case_count,
                "reference_count": reference_count,
                "basis": "independent_reference" if reference_count else "observations_only",
            },
        },
        "artifact": artifact,
        "state": {
            "schema": schema,
            "revision": 1,
            "last_seq": 0,
            "snapshot": copy.deepcopy(state_snapshot or {}),
        },
    }


def previous_from_result(result, *, state_schema=None, state_snapshot=None):
    schema = state_schema or result["artifact"]["state_schema"]
    return {
        "version": 1,
        "title": result["title"],
        "verification": copy.deepcopy(result["verification"]),
        "artifact": copy.deepcopy(result["artifact"]),
        "state": {
            "schema": schema,
            "revision": 1,
            "last_seq": 0,
            "snapshot": copy.deepcopy(state_snapshot or {}),
        },
    }


class FakeModel:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def install(self, monkeypatch):
        async def post(client, path, payload, **kwargs):
            phase = path.rsplit("/", 1)[-1]
            self.calls.append({"phase": phase, "payload": copy.deepcopy(payload)})
            result = self.handler(phase, payload)
            if inspect.isawaitable(result):
                result = await result
            return result

        monkeypatch.setattr(pipeline.PlanningClient, "_post", post)
        return self


def browser_rows(cases, *, ok=True, matched=True, mismatches=None):
    rows = []
    for width in WIDTHS:
        for case in cases:
            rows.append(
                {
                    "name": case["name"],
                    "width": width,
                    "ok": ok,
                    "matched": matched,
                    "before": "a" * 64,
                    "after": "b" * 64,
                    "intermediate": None,
                    "layout": {"overflow": False, "obscured": [], "clipped": []},
                    "mismatches": copy.deepcopy(mismatches or []),
                    "domChanged": True,
                    "stateChanged": True,
                    "trace": [],
                }
            )
    return rows


def install_browser(monkeypatch, *, initial, controls, fail_first=False):
    state = {"round": 0, "suites": [], "discoveries": []}

    async def inspect(html, cases):
        if cases is None:
            state["discoveries"].append(
                {
                    "html": html,
                    "controls": copy.deepcopy(controls),
                    "initial": copy.deepcopy(initial),
                }
            )
            return {
                "controls": copy.deepcopy(controls),
                "error": None,
                "initial": copy.deepcopy(initial),
            }
        state["round"] += 1
        state["suites"].append(copy.deepcopy(cases))
        if fail_first and state["round"] == 1:
            return browser_rows(
                cases,
                ok=False,
                matched=False,
                mismatches=[
                    {
                        "index": 1,
                        "key": "items",
                        "expected": "[]",
                        "actual": "[2]",
                    }
                ],
            )
        return browser_rows(cases)

    monkeypatch.setattr(pipeline, "inspect_browser", inspect)
    return state


def install_offline(monkeypatch, handler, *, initial, controls, fail_first=False):
    model = FakeModel(handler).install(monkeypatch)
    browser = install_browser(
        monkeypatch, initial=initial, controls=controls, fail_first=fail_first
    )

    async def isolated(*args, **kwargs):
        raise AssertionError("离线用例不得调用隔离参考执行器")

    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    return model, browser


def callback_sink():
    events, discoveries = [], []

    async def evidence(slot_id, report):
        events.append((slot_id, copy.deepcopy(report)))

    async def discovery(slot_id, report):
        discoveries.append((slot_id, copy.deepcopy(report)))

    return events, discoveries, evidence, discovery


def calls_of(model, phase):
    return [call["payload"] for call in model.calls if call["phase"] == phase]


def plain_stack_fields(include_size=False):
    fields = {
        "items": {
            "kind": "array",
            "item_kind": "number",
            "meaning": "当前栈元素，从栈底到栈顶",
        },
        "result": {
            "kind": "mixed",
            "nullable": True,
            "meaning": "最近一次操作的返回值",
            "result_scope": "last_operation",
        },
        "ok": {"kind": "boolean", "meaning": "本次操作是否成功"},
    }
    if include_size:
        fields["size"] = {"kind": "number", "meaning": "当前元素个数"}
    return fields


def plain_stack_initial(include_size=False):
    initial = {"items": [], "result": None, "ok": True}
    if include_size:
        initial["size"] = 0
    return initial


def plain_stack_controls():
    return [
        {"tag": "INPUT", "id": "value", "disabled": False, "label": "输入元素", "value": "1"},
        {"tag": "BUTTON", "id": "pushBtn", "disabled": False, "label": "入栈", "value": ""},
        {"tag": "BUTTON", "id": "popBtn", "disabled": False, "label": "出栈", "value": ""},
        {"tag": "BUTTON", "id": "resetBtn", "disabled": False, "label": "复位", "value": ""},
    ]


def plain_stack_case(include_size):
    first_push = {"items": [2], "result": None, "ok": True}
    second_push = {"items": [2, 3], "result": None, "ok": True}
    pop = {"items": [2], "result": 3, "ok": True}
    reset = {"items": [], "result": None, "ok": True}
    if include_size:
        first_push["size"] = 1
        second_push["size"] = 2
        pop["size"] = 1
        reset["size"] = 0
    return {
        "name": "新增长度字段后栈后进先出与恢复检查"
        if include_size
        else "栈后进先出与恢复检查",
        "restoreAfter": 4,
        "steps": [
            {"action": "fill", "selector": "#value", "value": "2"},
            {"action": "click", "selector": "#pushBtn", "expected": first_push},
            {"action": "fill", "selector": "#value", "value": "3"},
            {"action": "click", "selector": "#pushBtn", "expected": second_push},
            {"action": "click", "selector": "#popBtn", "expected": pop},
            {"action": "click", "selector": "#resetBtn", "expected": reset},
        ],
        "expected": copy.deepcopy(reset),
    }


def test_plain_stack_create_then_edit_keeps_fields_controls_restore_and_lifo_coverage(monkeypatch):
    schema = "stack.lifo.v1"
    create_fields = plain_stack_fields(False)
    create_initial = plain_stack_initial(False)
    create_controls = plain_stack_controls()
    create_case = plain_stack_case(False)
    create_html = "<div>栈实验 #value #pushBtn #popBtn #resetBtn</div>"
    create_slot = slot_def("s", schema=schema, form="栈实验", required_actions=("复位",))
    create_intent = intent_def(
        "普通栈后进先出实验", "后进先出", required=["后进先出"], excluded=["固定分区"]
    )

    def create_handler(phase, payload):
        if phase == "plan":
            return plan_reply(create_slot, create_intent)
        if phase == "compose":
            return product_reply(payload, title="栈实验", html=create_html, fields=create_fields)
        if phase == "tests":
            return {"cases": [copy.deepcopy(create_case)]}
        if phase == "review":
            return review_reply(payload["slot"])
        raise AssertionError(phase)

    model, browser = install_offline(
        monkeypatch, create_handler, initial=create_initial, controls=create_controls
    )
    events, discoveries, evidence_cb, discovery_cb = callback_sink()
    created = asyncio.run(
        pipeline.generate(
            generate_payload(
                "栈实验",
                on_evidence=evidence_cb,
                on_discovery=discovery_cb,
            )
        )
    )[0]
    assert discoveries == [("s", {"status": "ready"})]
    assert created.get("status", "ready") == "ready"
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "tests", "review"]
    assert created["artifact"]["state_schema"] == schema
    assert created["artifact"]["snapshot_fields"] == create_fields
    assert created["verification"]["oracle"]["basis"] == "observations_only"
    assert created["verification"]["oracle"]["reference_count"] == 0
    assert created["verification"]["oracle"]["case_count"] == 1
    assert created["verification"]["reference_coverage"] == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
    }
    assert created["verification"]["reference_coverage_diagnostics"] == ["verified"]
    assert len(browser["suites"]) == 1
    assert browser["suites"][0][0]["restoreAfter"] == 4
    assert browser["discoveries"][0]["html"] == create_html
    create_cov = [
        report.get("reference_coverage")
        for _, report in events
        if report.get("reference_coverage")
    ]
    assert create_cov and create_cov[-1] == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
    }

    previous = previous_from_result(created, state_snapshot=create_initial)
    expected_requirements = {
        "required": ["后进先出"],
        "excluded": ["固定分区"],
        "convention": "后进先出",
        "required_actions": ["复位"],
    }
    assert pipeline.previous_requirements(previous) == expected_requirements

    edit_fields = copy.deepcopy(create_fields)
    edit_fields["size"] = {"kind": "number", "meaning": "当前元素个数"}
    edit_initial = dict(create_initial, size=0)
    edit_controls = plain_stack_controls()
    edit_case = plain_stack_case(True)
    edit_html = create_html + '<p id="sizeLabel">长度 #sizeLabel</p>'
    edit_slot_plan = slot_def("s", schema="custom.v1", form="栈实验", required_actions=())
    edit_intent = intent_def("普通栈后进先出实验", "后进先出")

    def edit_handler(phase, payload):
        if phase == "plan":
            return plan_reply(edit_slot_plan, edit_intent)
        if phase == "compose":
            old = payload["previous"]["artifact"]
            fields = copy.deepcopy(old["snapshot_fields"])
            fields["size"] = {"kind": "number", "meaning": "当前元素个数"}
            return product_reply(
                payload,
                title="栈实验",
                html=old["html"] + '<p id="sizeLabel">长度 #sizeLabel</p>',
                fields=fields,
            )
        if phase == "tests":
            return {"cases": [copy.deepcopy(edit_case)]}
        if phase == "review":
            return review_reply(payload["slot"])
        raise AssertionError(phase)

    edit_model, edit_browser = install_offline(
        monkeypatch, edit_handler, initial=edit_initial, controls=edit_controls
    )
    edit_events, edit_discoveries, edit_evidence, edit_discovery = callback_sink()
    edited = asyncio.run(
        pipeline.generate(
            generate_payload(
                "栈实验：新增长度显示",
                previous=previous,
                on_evidence=edit_evidence,
                on_discovery=edit_discovery,
            )
        )
    )[0]
    assert edit_discoveries == [("s", {"status": "ready"})]
    assert edited.get("status", "ready") == "ready"
    assert [call["phase"] for call in edit_model.calls] == [
        "plan",
        "compose",
        "tests",
        "review",
    ]
    edit_plan = calls_of(edit_model, "plan")[0]
    assert edit_plan["previous"] == {"title": "栈实验"}
    assert edit_plan["context"]["previous_requirements"] == expected_requirements
    edit_compose = calls_of(edit_model, "compose")[0]
    assert edit_compose["slot"]["state_schema"] == schema
    assert edit_compose["previous"]["artifact"] == created["artifact"]
    assert edit_compose["previous"]["artifact"]["snapshot_fields"] == create_fields
    assert edit_compose["previous"]["artifact"]["html"] == create_html

    assert edited["artifact"]["state_schema"] == schema
    assert edited["verification"]["slot"]["state_schema"] == schema
    new_fields = edited["artifact"]["snapshot_fields"]
    for name, spec in create_fields.items():
        assert new_fields[name] == spec
    assert new_fields["size"] == {"kind": "number", "meaning": "当前元素个数"}
    assert edited["artifact"]["html"].startswith(create_html)
    for token in ("#value", "#pushBtn", "#popBtn", "#resetBtn", "#sizeLabel"):
        assert token in edited["artifact"]["html"]
    assert edit_browser["discoveries"][0]["html"] == edited["artifact"]["html"]
    assert edit_browser["discoveries"][0]["controls"] == edit_controls
    assert {item["id"] for item in edit_controls} == {
        "value",
        "pushBtn",
        "popBtn",
        "resetBtn",
    }
    assert len(edit_browser["suites"]) == 1
    edit_suite = edit_browser["suites"][0]
    assert len(edit_suite) == 1
    assert edit_suite[0]["restoreAfter"] == 4
    assert [step["selector"] for step in edit_suite[0]["steps"]] == [
        "#value",
        "#pushBtn",
        "#value",
        "#pushBtn",
        "#popBtn",
        "#resetBtn",
    ]
    assert edited["verification"]["intent"]["required"] == ["后进先出"]
    assert edited["verification"]["intent"]["excluded"] == ["固定分区"]
    assert edited["verification"]["slot"]["required_actions"] == ["复位"]
    assert edited["verification"]["reference_coverage"] == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
    }
    assert edited["verification"]["reference_coverage_diagnostics"] == ["verified"]
    edit_cov = [
        report.get("reference_coverage")
        for _, report in edit_events
        if report.get("reference_coverage")
    ]
    assert edit_cov and edit_cov[-1] == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
    }


def shared_stack_spec(capacity=3):
    return {
        "capacity": capacity,
        "input": "#value",
        "push_left": "#pushLeft",
        "push_right": "#pushRight",
        "pop_left": "#popLeft",
        "pop_right": "#popRight",
        "reset": "#reset",
        "cells": "cells",
        "left": "left",
        "right": "right",
        "accepted": "accepted",
        "removed": "removed",
    }


def shared_stack_fields(include_occupied=False):
    fields = {
        "cells": {
            "kind": "array",
            "item_kind": "number",
            "meaning": "共享数组各单元，从栈底到栈顶方向",
        },
        "left": {"kind": "number", "meaning": "左侧栈顶下标"},
        "right": {"kind": "number", "meaning": "右侧栈顶下标"},
        "accepted": {"kind": "boolean", "meaning": "本次操作是否成功"},
        "removed": {"kind": "number", "nullable": True, "meaning": "最近一次弹出的元素"},
    }
    if include_occupied:
        fields["occupied"] = {"kind": "number", "meaning": "已占用单元个数"}
    return fields


def shared_stack_initial(capacity=3, include_occupied=False):
    initial = {
        "cells": [None] * capacity,
        "left": -1,
        "right": capacity,
        "accepted": True,
        "removed": None,
    }
    if include_occupied:
        initial["occupied"] = 0
    return initial


def shared_stack_controls():
    return [
        {"tag": "INPUT", "id": "value", "disabled": False, "label": "输入元素", "value": "1"},
        {"tag": "BUTTON", "id": "pushLeft", "disabled": False, "label": "左端入栈", "value": ""},
        {"tag": "BUTTON", "id": "pushRight", "disabled": False, "label": "右端入栈", "value": ""},
        {"tag": "BUTTON", "id": "popLeft", "disabled": False, "label": "左端出栈", "value": ""},
        {"tag": "BUTTON", "id": "popRight", "disabled": False, "label": "右端出栈", "value": ""},
        {"tag": "BUTTON", "id": "reset", "disabled": False, "label": "复位", "value": ""},
    ]


def shared_reference_case(spec):
    case = copy.deepcopy(reference_cases("共享栈实验", {"shared_stack": spec})[0])
    case["name"] = "共享栈容量边界复核"
    return case


def test_shared_stack_edit_keeps_mapping_capacity_fields_and_is_ready(monkeypatch):
    schema = "shared.stack.v1"
    spec = shared_stack_spec(3)
    create_fields = shared_stack_fields(False)
    create_initial = shared_stack_initial(3, False)
    create_controls = shared_stack_controls()
    create_case = shared_reference_case(spec)
    create_html = (
        "<div>共享栈实验 #value #pushLeft #pushRight #popLeft #popRight #reset</div>"
    )
    create_slot = slot_def("s", schema=schema, form="共享栈实验", required_actions=("复位",))
    create_intent = intent_def(
        "共享栈实验",
        "左端为栈顶",
        required=["共享空间", "双端入出栈"],
        excluded=["固定分区"],
    )

    def create_handler(phase, payload):
        if phase == "plan":
            return plan_reply(create_slot, create_intent)
        if phase == "compose":
            return product_reply(
                payload,
                title="共享栈实验",
                html=create_html,
                fields=create_fields,
                shared_stack=spec,
            )
        if phase == "tests":
            return {"cases": [copy.deepcopy(create_case)]}
        if phase == "review":
            return review_reply(payload["slot"])
        raise AssertionError(phase)

    model, browser = install_offline(
        monkeypatch, create_handler, initial=create_initial, controls=create_controls
    )
    events, discoveries, evidence_cb, discovery_cb = callback_sink()
    created = asyncio.run(
        pipeline.generate(
            generate_payload(
                "共享栈实验",
                on_evidence=evidence_cb,
                on_discovery=discovery_cb,
            )
        )
    )[0]
    assert discoveries == [("s", {"status": "ready"})]
    assert created.get("status", "ready") == "ready"
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "tests", "review"]
    assert created["artifact"]["state_schema"] == schema
    assert created["artifact"]["shared_stack"] == spec
    assert created["artifact"]["snapshot_fields"] == create_fields
    assert created["verification"]["oracle"]["basis"] == "independent_reference"
    assert created["verification"]["oracle"]["reference_count"] == 3
    assert created["verification"]["oracle"]["case_count"] == 4
    assert created["verification"]["reference_coverage"] == {
        "status": "unsupported",
        "checked_count": 0,
        "conflicts": [],
    }
    assert created["verification"]["reference_coverage_diagnostics"] == [
        "shared_stack_unsupported"
    ]
    assert len(browser["suites"]) == 1
    assert any(case.get("restoreAfter") == 6 for case in browser["suites"][0])

    previous = previous_from_result(created, state_snapshot=create_initial)
    expected_requirements = {
        "required": ["共享空间", "双端入出栈"],
        "excluded": ["固定分区"],
        "convention": "左端为栈顶",
        "required_actions": ["复位"],
    }
    assert pipeline.previous_requirements(previous) == expected_requirements

    edit_fields = shared_stack_fields(True)
    edit_initial = shared_stack_initial(3, True)
    edit_controls = shared_stack_controls()
    edit_case = shared_reference_case(spec)
    edit_case["name"] = "编辑后共享栈容量边界复核"
    edit_html = create_html + '<p id="occupiedLabel">占用 #occupiedLabel</p>'
    edit_slot_plan = slot_def("s", schema="custom.v1", form="共享栈实验", required_actions=())
    edit_intent = intent_def("共享栈实验", "左端为栈顶")

    def edit_handler(phase, payload):
        if phase == "plan":
            return plan_reply(edit_slot_plan, edit_intent)
        if phase == "compose":
            old = payload["previous"]["artifact"]
            fields = copy.deepcopy(old["snapshot_fields"])
            fields["occupied"] = {"kind": "number", "meaning": "已占用单元个数"}
            return product_reply(
                payload,
                title="共享栈实验",
                html=old["html"] + '<p id="occupiedLabel">占用 #occupiedLabel</p>',
                fields=fields,
                shared_stack=old["shared_stack"],
            )
        if phase == "tests":
            return {"cases": [copy.deepcopy(edit_case)]}
        if phase == "review":
            return review_reply(payload["slot"])
        raise AssertionError(phase)

    edit_model, edit_browser = install_offline(
        monkeypatch, edit_handler, initial=edit_initial, controls=edit_controls
    )
    edit_events, edit_discoveries, edit_evidence, edit_discovery = callback_sink()
    edited = asyncio.run(
        pipeline.generate(
            generate_payload(
                "共享栈实验：新增占用展示",
                previous=previous,
                on_evidence=edit_evidence,
                on_discovery=edit_discovery,
            )
        )
    )[0]
    assert edit_discoveries == [("s", {"status": "ready"})]
    assert edited.get("status", "ready") == "ready"
    assert [call["phase"] for call in edit_model.calls] == [
        "plan",
        "compose",
        "tests",
        "review",
    ]
    edit_plan = calls_of(edit_model, "plan")[0]
    assert edit_plan["context"]["previous_requirements"] == expected_requirements
    edit_compose = calls_of(edit_model, "compose")[0]
    assert edit_compose["slot"]["state_schema"] == schema
    assert edit_compose["previous"]["artifact"] == created["artifact"]
    assert edit_compose["previous"]["artifact"]["shared_stack"] == spec
    assert edit_compose["previous"]["state"]["snapshot"] == create_initial

    assert edited["artifact"]["state_schema"] == schema
    assert edited["verification"]["slot"]["state_schema"] == schema
    assert edited["artifact"]["shared_stack"] == spec
    assert edited["artifact"]["shared_stack"]["capacity"] == 3
    new_fields = edited["artifact"]["snapshot_fields"]
    for name, value in create_fields.items():
        assert new_fields[name] == value
    assert new_fields["occupied"] == {"kind": "number", "meaning": "已占用单元个数"}
    assert edited["artifact"]["html"].startswith(create_html)
    for token in ("#pushLeft", "#pushRight", "#popLeft", "#popRight", "#reset", "#occupiedLabel"):
        assert token in edited["artifact"]["html"]
    assert edit_browser["discoveries"][0]["html"] == edited["artifact"]["html"]
    assert edit_browser["discoveries"][0]["controls"] == edit_controls
    assert {item["id"] for item in edit_controls} == {
        "value",
        "pushLeft",
        "pushRight",
        "popLeft",
        "popRight",
        "reset",
    }
    assert edit_browser["discoveries"][0]["initial"] == edit_initial
    assert len(edit_browser["suites"]) == 1
    suite = edit_browser["suites"][0]
    assert len(suite) == 4
    assert any(case.get("restoreAfter") == 6 for case in suite)
    assert any(
        step.get("expected", {}).get("accepted") is False
        for case in suite
        for step in case["steps"]
    )
    assert edited["verification"]["intent"]["required"] == ["共享空间", "双端入出栈"]
    assert edited["verification"]["intent"]["excluded"] == ["固定分区"]
    assert edited["verification"]["slot"]["required_actions"] == ["复位"]
    assert edited["verification"]["oracle"]["basis"] == "independent_reference"
    assert edited["verification"]["oracle"]["reference_count"] == 3
    assert edited["verification"]["oracle"]["case_count"] == 4
    assert edited["verification"]["reference_coverage"] == {
        "status": "unsupported",
        "checked_count": 0,
        "conflicts": [],
    }
    assert edited["verification"]["reference_coverage_diagnostics"] == [
        "shared_stack_unsupported"
    ]
    edit_cov = [
        report.get("reference_coverage")
        for _, report in edit_events
        if report.get("reference_coverage")
    ]
    assert edit_cov and all(
        item == {"status": "unsupported", "checked_count": 0, "conflicts": []}
        for item in edit_cov
    )


def tree_fields(include_node_count=False):
    fields = {
        "treeRoot": {"kind": "string", "meaning": "当前树根节点标识"},
        "treeLinks": {"kind": "object", "meaning": "当前左右孩子连接映射"},
        "preorder": {"kind": "array", "item_kind": "string", "meaning": "先序遍历序列"},
        "inorder": {"kind": "array", "item_kind": "string", "meaning": "中序遍历序列"},
        "postorder": {"kind": "array", "item_kind": "string", "meaning": "后序遍历序列"},
    }
    if include_node_count:
        fields["nodeCount"] = {"kind": "number", "meaning": "当前节点个数"}
    return fields


TREE_STATE = {
    "traversalKind": "tree-v1",
    "treeRoot": "A",
    "treeLinks": {"A": ["B", "C"], "B": [None, None], "C": [None, None]},
}


def tree_controls():
    return [
        {"tag": "SELECT", "id": "target", "disabled": False, "label": "选择目标节点", "value": "A"},
        {"tag": "INPUT", "id": "label", "disabled": False, "label": "新节点标识", "value": "Z"},
        {"tag": "BUTTON", "id": "addLeft", "disabled": False, "label": "插入左孩子", "value": ""},
        {"tag": "BUTTON", "id": "addRight", "disabled": False, "label": "插入右孩子", "value": ""},
        {"tag": "BUTTON", "id": "deleteLeaf", "disabled": False, "label": "删除叶节点", "value": ""},
        {"tag": "BUTTON", "id": "reset", "disabled": False, "label": "复位", "value": ""},
    ]


def tree_edit_case(state):
    cases = traversal_cases(state, "traversal.tree.v1")
    template = copy.deepcopy(cases[0])
    template["name"] = "节点计数与三序编辑复核"
    template["steps"] = template["steps"][:3]
    template["steps"][-1]["expected"]["nodeCount"] = 4
    template["expected"] = copy.deepcopy(template["steps"][-1]["expected"])
    return template


def test_tree_edit_keeps_node_operations_orders_and_is_ready(monkeypatch):
    schema = "traversal.tree.v1"
    title = "二叉树三序实验"
    old_fields = tree_fields(False)
    old_html = "<div>二叉树实验 #target #label #addLeft #addRight #deleteLeaf #reset</div>"
    previous = previous_detail(
        title=title,
        schema=schema,
        form="树实验",
        fields=old_fields,
        html=old_html,
        convention="先左后右递归三序",
        required=["三序遍历", "叶节点插入删除"],
        excluded=["固定分区"],
        required_actions=["复位"],
        reference_count=3,
        case_count=3,
        state_snapshot=TREE_STATE,
    )
    expected_requirements = {
        "required": ["三序遍历", "叶节点插入删除"],
        "excluded": ["固定分区"],
        "convention": "先左后右递归三序",
        "required_actions": ["复位"],
    }
    assert pipeline.previous_requirements(previous) == expected_requirements

    initial = dict(
        TREE_STATE,
        preorder=["A", "B", "C"],
        inorder=["B", "A", "C"],
        postorder=["B", "C", "A"],
        nodeCount=3,
    )
    controls = tree_controls()
    case = tree_edit_case(initial)
    plan_slot = slot_def("s", schema="custom.v1", form="树实验", required_actions=())
    plan_intent = intent_def(title, "先左后右递归三序")

    def handler(phase, payload):
        if phase == "plan":
            return plan_reply(plan_slot, plan_intent)
        if phase == "compose":
            old = payload["previous"]["artifact"]
            fields = copy.deepcopy(old["snapshot_fields"])
            fields["nodeCount"] = {"kind": "number", "meaning": "当前节点个数"}
            return product_reply(
                payload,
                title=title,
                html=old["html"] + '<p id="nodeCountLabel">节点数 #nodeCount</p>',
                fields=fields,
            )
        if phase == "tests":
            return {"cases": [copy.deepcopy(case)]}
        if phase == "review":
            return review_reply(payload["slot"])
        raise AssertionError(phase)

    model, browser = install_offline(
        monkeypatch, handler, initial=initial, controls=controls
    )
    events, discoveries, evidence_cb, discovery_cb = callback_sink()
    edited = asyncio.run(
        pipeline.generate(
            generate_payload(
                "二叉树实验：新增节点计数展示",
                previous=previous,
                on_evidence=evidence_cb,
                on_discovery=discovery_cb,
            )
        )
    )[0]
    assert discoveries == [("s", {"status": "ready"})]
    assert edited.get("status", "ready") == "ready"
    assert [call["phase"] for call in model.calls] == [
        "plan",
        "compose",
        "tests",
        "review",
    ]
    plan_call = calls_of(model, "plan")[0]
    assert plan_call["previous"] == {"title": title}
    assert plan_call["context"]["previous_requirements"] == expected_requirements
    compose_call = calls_of(model, "compose")[0]
    assert compose_call["slot"]["state_schema"] == schema
    assert compose_call["previous"]["artifact"]["snapshot_fields"] == old_fields
    assert compose_call["previous"]["artifact"]["html"] == old_html

    assert edited["artifact"]["state_schema"] == schema
    assert edited["verification"]["slot"]["state_schema"] == schema
    new_fields = edited["artifact"]["snapshot_fields"]
    for name, value in old_fields.items():
        assert new_fields[name] == value
    assert new_fields["nodeCount"] == {"kind": "number", "meaning": "当前节点个数"}
    assert edited["artifact"]["html"].startswith(old_html)
    for token in ("#target", "#label", "#addLeft", "#addRight", "#deleteLeaf", "#reset", "#nodeCount"):
        assert token in edited["artifact"]["html"]
    assert browser["discoveries"][0]["html"] == edited["artifact"]["html"]
    assert browser["discoveries"][0]["controls"] == controls
    assert {item["id"] for item in controls} == {
        "target",
        "label",
        "addLeft",
        "addRight",
        "deleteLeaf",
        "reset",
    }
    assert edited["verification"]["intent"]["required"] == ["三序遍历", "叶节点插入删除"]
    assert edited["verification"]["intent"]["excluded"] == ["固定分区"]
    assert edited["verification"]["slot"]["required_actions"] == ["复位"]
    assert edited["verification"]["oracle"]["basis"] == "independent_reference"
    assert edited["verification"]["oracle"]["reference_count"] == 3
    assert edited["verification"]["oracle"]["case_count"] == 4
    assert edited["verification"]["reference_coverage"] == {
        "status": "unsupported",
        "checked_count": 0,
        "conflicts": [],
    }
    assert edited["verification"]["reference_coverage_diagnostics"] == [
        "multiple_sequence_fields"
    ]
    assert len(browser["suites"]) == 1
    suite = browser["suites"][0]
    assert len(suite) == 4
    selectors = {
        step["selector"]
        for test_case in suite
        for step in test_case["steps"]
    }
    assert {"#target", "#label", "#addLeft", "#addRight", "#deleteLeaf"} <= selectors
    assert selectors <= {"#target", "#label", "#addLeft", "#addRight", "#deleteLeaf", "#reset"}
    expected_keys = set()
    for test_case in suite:
        expected_keys.update(test_case["expected"])
        for step in test_case["steps"]:
            if "expected" in step:
                expected_keys.update(step["expected"])
    assert {"preorder", "inorder", "postorder"} <= expected_keys
    assert any(
        step.get("expected", {}).get("nodeCount") == 4
        for test_case in suite
        for step in test_case["steps"]
    )
    assert [
        report.get("reference_coverage")
        for _, report in events
        if report.get("reference_coverage")
    ][-1] == {"status": "unsupported", "checked_count": 0, "conflicts": []}


def graph_fields(include_visited=False):
    fields = {
        "start": {"kind": "string", "meaning": "遍历起点"},
        "adjacency": {"kind": "object", "meaning": "邻接表映射"},
        "bfsOrder": {"kind": "array", "item_kind": "string", "meaning": "广度优先访问序列"},
        "dfsOrder": {"kind": "array", "item_kind": "string", "meaning": "深度优先访问序列"},
    }
    if include_visited:
        fields["visitedCount"] = {"kind": "number", "meaning": "当前已访问节点个数"}
    return fields


GRAPH_STATE = {
    "traversalKind": "graph-v1",
    "start": "A",
    "adjacency": {"A": ["B", "C"], "B": ["D"], "C": ["D"], "D": []},
}


def graph_controls():
    return [
        {"tag": "BUTTON", "id": "next", "disabled": False, "label": "下一步", "value": ""},
        {"tag": "BUTTON", "id": "runAll", "disabled": False, "label": "一次完成", "value": ""},
        {"tag": "BUTTON", "id": "reset", "disabled": False, "label": "复位", "value": ""},
    ]


def graph_edit_case():
    full = {"bfsOrder": ["A", "B", "C", "D"], "dfsOrder": ["A", "B", "D", "C"]}
    return {
        "name": "编辑后逐步与一次完成复核",
        "steps": [
            {
                "action": "click",
                "selector": "#next",
                "expected": {
                    "bfsOrder": ["A"],
                    "dfsOrder": ["A"],
                    "visitedCount": 1,
                },
            },
            {
                "action": "click",
                "selector": "#runAll",
                "expected": {**full, "visitedCount": 4},
            },
        ],
        "expected": {**full, "visitedCount": 4},
    }


def test_graph_edit_keeps_adjacency_orders_and_run_contract_and_is_ready(monkeypatch):
    schema = "traversal.graph.v1"
    title = "同图遍历实验"
    old_fields = graph_fields(False)
    old_html = "<div>图遍历实验 #next #runAll #reset</div>"
    previous = previous_detail(
        title=title,
        schema=schema,
        form="图遍历实验",
        fields=old_fields,
        html=old_html,
        convention="邻接顺序广度优先与深度优先",
        required=["同图遍历", "逐步与一次完成"],
        excluded=["固定分区"],
        required_actions=["复位"],
        reference_count=2,
        case_count=2,
        state_snapshot=GRAPH_STATE,
    )
    expected_requirements = {
        "required": ["同图遍历", "逐步与一次完成"],
        "excluded": ["固定分区"],
        "convention": "邻接顺序广度优先与深度优先",
        "required_actions": ["复位"],
    }
    assert pipeline.previous_requirements(previous) == expected_requirements

    initial = dict(
        GRAPH_STATE,
        bfsOrder=["A", "B", "C", "D"],
        dfsOrder=["A", "B", "D", "C"],
        visitedCount=0,
    )
    controls = graph_controls()
    case = graph_edit_case()
    plan_slot = slot_def("s", schema="custom.v1", form="图遍历实验", required_actions=())
    plan_intent = intent_def(title, "邻接顺序广度优先与深度优先")

    def handler(phase, payload):
        if phase == "plan":
            return plan_reply(plan_slot, plan_intent)
        if phase == "compose":
            old = payload["previous"]["artifact"]
            fields = copy.deepcopy(old["snapshot_fields"])
            fields["visitedCount"] = {"kind": "number", "meaning": "当前已访问节点个数"}
            return product_reply(
                payload,
                title=title,
                html=old["html"] + '<p id="visitedLabel">访问数 #visitedCount</p>',
                fields=fields,
            )
        if phase == "tests":
            return {"cases": [copy.deepcopy(case)]}
        if phase == "review":
            return review_reply(payload["slot"])
        raise AssertionError(phase)

    model, browser = install_offline(
        monkeypatch, handler, initial=initial, controls=controls
    )
    events, discoveries, evidence_cb, discovery_cb = callback_sink()
    edited = asyncio.run(
        pipeline.generate(
            generate_payload(
                "图遍历实验：新增访问计数展示",
                previous=previous,
                on_evidence=evidence_cb,
                on_discovery=discovery_cb,
            )
        )
    )[0]
    assert discoveries == [("s", {"status": "ready"})]
    assert edited.get("status", "ready") == "ready"
    assert [call["phase"] for call in model.calls] == [
        "plan",
        "compose",
        "tests",
        "review",
    ]
    plan_call = calls_of(model, "plan")[0]
    assert plan_call["previous"] == {"title": title}
    assert plan_call["context"]["previous_requirements"] == expected_requirements
    compose_call = calls_of(model, "compose")[0]
    assert compose_call["slot"]["state_schema"] == schema
    assert compose_call["previous"]["artifact"]["snapshot_fields"] == old_fields
    assert compose_call["previous"]["artifact"]["html"] == old_html

    assert edited["artifact"]["state_schema"] == schema
    assert edited["verification"]["slot"]["state_schema"] == schema
    new_fields = edited["artifact"]["snapshot_fields"]
    for name, value in old_fields.items():
        assert new_fields[name] == value
    assert new_fields["visitedCount"] == {"kind": "number", "meaning": "当前已访问节点个数"}
    assert edited["artifact"]["html"].startswith(old_html)
    for token in ("#next", "#runAll", "#reset", "#visitedCount"):
        assert token in edited["artifact"]["html"]
    assert browser["discoveries"][0]["html"] == edited["artifact"]["html"]
    assert browser["discoveries"][0]["controls"] == controls
    assert {item["id"] for item in controls} == {"next", "runAll", "reset"}
    assert edited["verification"]["intent"]["required"] == ["同图遍历", "逐步与一次完成"]
    assert edited["verification"]["intent"]["excluded"] == ["固定分区"]
    assert edited["verification"]["slot"]["required_actions"] == ["复位"]
    assert edited["verification"]["oracle"]["basis"] == "independent_reference"
    assert edited["verification"]["oracle"]["reference_count"] == 2
    assert edited["verification"]["oracle"]["case_count"] == 3
    assert edited["verification"]["reference_coverage"] == {
        "status": "unsupported",
        "checked_count": 0,
        "conflicts": [],
    }
    assert edited["verification"]["reference_coverage_diagnostics"] == [
        "multiple_sequence_fields"
    ]
    assert len(browser["suites"]) == 1
    suite = browser["suites"][0]
    assert len(suite) == 3
    selectors = {step["selector"] for test_case in suite for step in test_case["steps"]}
    assert {"#next", "#runAll", "#reset"} <= selectors
    assert any(
        step.get("expected", {}).get("visitedCount") == 4
        for test_case in suite
        for step in test_case["steps"]
    )
    assert [
        report.get("reference_coverage")
        for _, report in events
        if report.get("reference_coverage")
    ][-1] == {"status": "unsupported", "checked_count": 0, "conflicts": []}


def sorting_fields(include_min=False):
    fields = {
        "items": {"kind": "array", "item_kind": "number", "meaning": "当前待排序序列"},
        "passCount": {"kind": "number", "meaning": "已完成排序的趟数"},
        "ok": {"kind": "boolean", "meaning": "本次操作是否成功"},
    }
    if include_min:
        fields["minValue"] = {"kind": "number", "meaning": "本趟选出的最小元素"}
    return fields


def sorting_initial(include_min=False):
    initial = {"items": [5, 3, 1, 4], "passCount": 0, "ok": True}
    if include_min:
        initial["minValue"] = 1
    return initial


def sorting_controls():
    return [
        {"tag": "BUTTON", "id": "nextPass", "disabled": False, "label": "下一趟", "value": ""},
        {"tag": "BUTTON", "id": "reset", "disabled": False, "label": "复位", "value": ""},
    ]


def sorting_case(include_min):
    first = {"items": [1, 3, 5, 4], "passCount": 1, "ok": True}
    reset = {"items": [5, 3, 1, 4], "passCount": 0, "ok": True}
    if include_min:
        first["minValue"] = 1
        reset["minValue"] = 1
    return {
        "name": "新增最小值展示后选择排序一趟与复位"
        if include_min
        else "选择排序一趟与复位",
        "steps": [
            {"action": "click", "selector": "#nextPass", "expected": copy.deepcopy(first)},
            {"action": "click", "selector": "#reset", "expected": copy.deepcopy(reset)},
        ],
        "expected": copy.deepcopy(reset),
    }


def test_custom_sorting_create_and_edit_keep_fields_controls_and_coverage(monkeypatch):
    schema = "custom.v1"
    create_fields = sorting_fields(False)
    create_initial = sorting_initial(False)
    create_controls = sorting_controls()
    create_case = sorting_case(False)
    create_html = "<div>选择排序实验 #nextPass #reset</div>"
    create_slot = slot_def("s", schema=schema, form="选择排序实验", required_actions=("复位",))
    create_intent = intent_def(
        "简单选择排序演示",
        "升序选择排序",
        required=["每趟选择最小元素"],
        excluded=["固定分区"],
    )

    def create_handler(phase, payload):
        if phase == "plan":
            return plan_reply(create_slot, create_intent)
        if phase == "compose":
            return product_reply(
                payload, title="选择排序实验", html=create_html, fields=create_fields
            )
        if phase == "tests":
            return {"cases": [copy.deepcopy(create_case)]}
        if phase == "review":
            return review_reply(payload["slot"])
        raise AssertionError(phase)

    model, browser = install_offline(
        monkeypatch, create_handler, initial=create_initial, controls=create_controls
    )
    events, discoveries, evidence_cb, discovery_cb = callback_sink()
    created = asyncio.run(
        pipeline.generate(
            generate_payload(
                "简单选择排序演示",
                on_evidence=evidence_cb,
                on_discovery=discovery_cb,
            )
        )
    )[0]
    assert discoveries == [("s", {"status": "ready"})]
    assert created.get("status", "ready") == "ready"
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "tests", "review"]
    assert created["artifact"]["state_schema"] == schema
    assert created["artifact"]["snapshot_fields"] == create_fields
    assert created["verification"]["oracle"]["basis"] == "observations_only"
    assert created["verification"]["oracle"]["case_count"] == 1
    assert created["verification"]["reference_coverage"] == {
        "status": "unsupported",
        "checked_count": 0,
        "conflicts": [],
    }
    assert created["verification"]["reference_coverage_diagnostics"] == [
        "ambiguous_structure"
    ]
    assert len(browser["suites"]) == 1
    assert {step["selector"] for step in browser["suites"][0][0]["steps"]} == {
        "#nextPass",
        "#reset",
    }

    previous = previous_from_result(created, state_snapshot=create_initial)
    expected_requirements = {
        "required": ["每趟选择最小元素"],
        "excluded": ["固定分区"],
        "convention": "升序选择排序",
        "required_actions": ["复位"],
    }
    assert pipeline.previous_requirements(previous) == expected_requirements

    edit_fields = sorting_fields(True)
    edit_initial = sorting_initial(True)
    edit_controls = sorting_controls()
    edit_case = sorting_case(True)
    edit_html = create_html + '<p id="minValueLabel">最小值 #minValue</p>'
    edit_slot_plan = slot_def("s", schema="custom.drifted.v1", form="选择排序实验", required_actions=())
    edit_intent = intent_def("简单选择排序演示", "升序选择排序")

    def edit_handler(phase, payload):
        if phase == "plan":
            return plan_reply(edit_slot_plan, edit_intent)
        if phase == "compose":
            old = payload["previous"]["artifact"]
            fields = copy.deepcopy(old["snapshot_fields"])
            fields["minValue"] = {"kind": "number", "meaning": "本趟选出的最小元素"}
            return product_reply(
                payload,
                title="选择排序实验",
                html=old["html"] + '<p id="minValueLabel">最小值 #minValue</p>',
                fields=fields,
            )
        if phase == "tests":
            return {"cases": [copy.deepcopy(edit_case)]}
        if phase == "review":
            return review_reply(payload["slot"])
        raise AssertionError(phase)

    edit_model, edit_browser = install_offline(
        monkeypatch, edit_handler, initial=edit_initial, controls=edit_controls
    )
    edit_events, edit_discoveries, edit_evidence, edit_discovery = callback_sink()
    edited = asyncio.run(
        pipeline.generate(
            generate_payload(
                "简单选择排序演示：新增最小值展示",
                previous=previous,
                on_evidence=edit_evidence,
                on_discovery=edit_discovery,
            )
        )
    )[0]
    assert edit_discoveries == [("s", {"status": "ready"})]
    assert edited.get("status", "ready") == "ready"
    assert [call["phase"] for call in edit_model.calls] == [
        "plan",
        "compose",
        "tests",
        "review",
    ]
    edit_plan = calls_of(edit_model, "plan")[0]
    assert edit_plan["previous"] == {"title": "选择排序实验"}
    assert edit_plan["context"]["previous_requirements"] == expected_requirements
    edit_compose = calls_of(edit_model, "compose")[0]
    assert edit_compose["slot"]["state_schema"] == schema
    assert edit_compose["previous"]["artifact"] == created["artifact"]

    assert edited["artifact"]["state_schema"] == schema
    assert edited["verification"]["slot"]["state_schema"] == schema
    new_fields = edited["artifact"]["snapshot_fields"]
    for name, value in create_fields.items():
        assert new_fields[name] == value
    assert new_fields["minValue"] == {"kind": "number", "meaning": "本趟选出的最小元素"}
    assert edited["artifact"]["html"].startswith(create_html)
    for token in ("#nextPass", "#reset", "#minValue", 'id="minValueLabel"'):
        assert token in edited["artifact"]["html"]
    assert edit_browser["discoveries"][0]["html"] == edited["artifact"]["html"]
    assert edit_browser["discoveries"][0]["controls"] == edit_controls
    assert {item["id"] for item in edit_controls} == {"nextPass", "reset"}
    assert edited["verification"]["intent"]["required"] == ["每趟选择最小元素"]
    assert edited["verification"]["intent"]["excluded"] == ["固定分区"]
    assert edited["verification"]["slot"]["required_actions"] == ["复位"]
    assert edited["verification"]["reference_coverage"] == {
        "status": "unsupported",
        "checked_count": 0,
        "conflicts": [],
    }
    assert edited["verification"]["reference_coverage_diagnostics"] == [
        "ambiguous_structure"
    ]
    assert len(edit_browser["suites"]) == 1
    suite = edit_browser["suites"][0]
    assert len(suite) == 1
    assert [step["selector"] for step in suite[0]["steps"]] == [
        "#nextPass",
        "#reset",
    ]
    assert suite[0]["expected"]["minValue"] == 1
    assert [
        report.get("reference_coverage")
        for _, report in edit_events
        if report.get("reference_coverage")
    ][-1] == {"status": "unsupported", "checked_count": 0, "conflicts": []}


STACK_TOP_FIELDS = {
    "items": {
        "kind": "array",
        "item_kind": "number",
        "meaning": "当前栈元素，从栈底到栈顶",
    },
    "result": {
        "kind": "mixed",
        "nullable": True,
        "meaning": "最近一次操作的返回值",
        "result_scope": "last_operation",
    },
    "ok": {"kind": "boolean", "meaning": "本次操作是否成功"},
    "size": {"kind": "number", "meaning": "当前元素个数"},
    "top": {"kind": "number", "nullable": True, "meaning": "当前栈顶元素"},
}


def stack_top_initial():
    return {
        "items": [],
        "result": None,
        "ok": True,
        "size": 0,
        "top": None,
    }


def stack_top_controls():
    return [
        {"tag": "INPUT", "id": "item", "disabled": False, "label": "输入元素", "value": "1"},
        {"tag": "BUTTON", "id": "pushBtn", "disabled": False, "label": "入栈", "value": ""},
        {"tag": "BUTTON", "id": "popBtn", "disabled": False, "label": "出栈", "value": ""},
        {"tag": "BUTTON", "id": "peekBtn", "disabled": False, "label": "查看栈顶", "value": ""},
        {"tag": "BUTTON", "id": "resetBtn", "disabled": False, "label": "复位", "value": ""},
    ]


def test_stack_top_and_readonly_peek_partial_assertions_do_not_conflict():
    controls = stack_top_controls()
    cases = [
        {
            "name": "查看栈顶不改变结构",
            "steps": [
                {"action": "fill", "selector": "#item", "value": "4"},
                {
                    "action": "click",
                    "selector": "#pushBtn",
                    "expected": {
                        "items": [4],
                        "result": None,
                        "ok": True,
                        "size": 1,
                        "top": 4,
                    },
                },
                {
                    "action": "click",
                    "selector": "#peekBtn",
                    "expected": {
                        "items": [4],
                        "result": 4,
                        "ok": True,
                        "size": 1,
                        "top": 4,
                    },
                },
            ],
            "expected": {
                "items": [4],
                "result": 4,
                "ok": True,
                "size": 1,
                "top": 4,
            },
        },
        {
            "name": "空栈查看返回空",
            "steps": [
                {
                    "action": "click",
                    "selector": "#peekBtn",
                    "expected": {
                        "items": [],
                        "result": None,
                        "ok": False,
                        "size": 0,
                        "top": None,
                    },
                }
            ],
            "expected": {
                "items": [],
                "result": None,
                "ok": False,
                "size": 0,
                "top": None,
            },
        },
        {
            "name": "部分断言只核对可确定字段",
            "steps": [
                {"action": "fill", "selector": "#item", "value": "2"},
                {
                    "action": "click",
                    "selector": "#pushBtn",
                    "expected": {"items": [2], "top": 2},
                },
            ],
            "expected": {"items": [2], "top": 2},
        },
        {
            "name": "未建模字段只降级不完整",
            "steps": [
                {"action": "fill", "selector": "#item", "value": "2"},
                {
                    "action": "click",
                    "selector": "#pushBtn",
                    "expected": {"items": [2], "top": 2, "phase": "idle"},
                },
            ],
            "expected": {"items": [2], "top": 2, "phase": "idle"},
        },
    ]
    snapshot = copy.deepcopy(cases)
    report = audit_reference_coverage_report(
        instruction="栈实验",
        slot={"state_schema": "stack.lifo.v1", "form": "栈实验"},
        initial=stack_top_initial(),
        controls=controls,
        cases=cases,
        snapshot_fields=STACK_TOP_FIELDS,
    )
    assert cases == snapshot
    assert report == {
        "status": "partial",
        "checked_count": 3,
        "conflicts": [],
        "diagnostics": ["assertion_incomplete", "case_incomplete"],
    }
    assert all(code in DIAGNOSTIC_CODES for code in report["diagnostics"])

    wrong_top = {
        "name": "错误栈顶预期",
        "steps": [
            {"action": "fill", "selector": "#item", "value": "1"},
            {"action": "click", "selector": "#pushBtn"},
        ],
        "expected": {"top": 9},
    }
    assert audit_reference_coverage_report(
        instruction="栈实验",
        slot={"state_schema": "stack.lifo.v1", "form": "栈实验"},
        initial=stack_top_initial(),
        controls=controls,
        cases=[copy.deepcopy(wrong_top)],
        snapshot_fields=STACK_TOP_FIELDS,
    ) == {
        "status": "conflict",
        "checked_count": 1,
        "conflicts": [
            {"case_index": 1, "step_index": None, "reason": "value_mismatch"}
        ],
        "diagnostics": [],
    }


def test_queue_ends_and_heap_sorting_derived_fields_do_not_misreport_conflict():
    queue_fields = {
        "items": {
            "kind": "array",
            "item_kind": "number",
            "meaning": "当前队列元素，从队首到队尾",
        },
        "result": {
            "kind": "mixed",
            "nullable": True,
            "meaning": "最近一次操作的返回值",
            "result_scope": "last_operation",
        },
        "ok": {"kind": "boolean", "meaning": "本次操作是否成功"},
        "size": {"kind": "number", "meaning": "当前元素个数"},
        "front": {"kind": "number", "nullable": True, "meaning": "当前队首元素"},
        "back": {"kind": "number", "nullable": True, "meaning": "当前队尾元素"},
    }
    queue_controls = [
        {"tag": "INPUT", "id": "val", "disabled": False, "label": "输入元素", "value": "1"},
        {"tag": "BUTTON", "id": "enq", "disabled": False, "label": "入队", "value": ""},
        {"tag": "BUTTON", "id": "deq", "disabled": False, "label": "出队", "value": ""},
        {"tag": "BUTTON", "id": "reset", "disabled": False, "label": "复位", "value": ""},
    ]
    queue_initial = {
        "items": [],
        "result": None,
        "ok": True,
        "size": 0,
        "front": None,
        "back": None,
    }
    queue_cases = [
        {
            "name": "队首队尾部分断言",
            "steps": [
                {"action": "fill", "selector": "#val", "value": "5"},
                {
                    "action": "click",
                    "selector": "#enq",
                    "expected": {
                        "items": [5],
                        "front": 5,
                        "back": 5,
                        "ok": True,
                    },
                },
            ],
            "expected": {"items": [5], "front": 5, "back": 5},
        },
        {
            "name": "未建模字段只降级",
            "steps": [
                {"action": "fill", "selector": "#val", "value": "2"},
                {
                    "action": "click",
                    "selector": "#enq",
                    "expected": {"items": [2], "front": 2, "phase": "ok"},
                },
            ],
            "expected": {"items": [2], "front": 2, "phase": "ok"},
        },
    ]
    queue_report = audit_reference_coverage_report(
        instruction="队列实验",
        slot={"state_schema": "custom.v1", "form": "队列实验"},
        initial=queue_initial,
        controls=queue_controls,
        cases=queue_cases,
        snapshot_fields=queue_fields,
    )
    assert queue_report == {
        "status": "partial",
        "checked_count": 1,
        "conflicts": [],
        "diagnostics": ["assertion_incomplete", "case_incomplete"],
    }

    heap_fields = {
        "items": {"kind": "array", "item_kind": "number", "meaning": "当前堆序列"},
        "heapTop": {"kind": "number", "meaning": "当前堆顶元素"},
        "passCount": {"kind": "number", "meaning": "已完成筛选的趟数"},
        "ok": {"kind": "boolean", "meaning": "本次操作是否成功"},
    }
    heap_initial = {"items": [5, 3, 1], "heapTop": 5, "passCount": 0, "ok": True}
    heap_controls = [
        {"tag": "BUTTON", "id": "buildHeap", "disabled": False, "label": "构建大顶堆", "value": ""},
        {"tag": "BUTTON", "id": "reset", "disabled": False, "label": "复位", "value": ""},
    ]
    heap_case = {
        "name": "构建大顶堆",
        "steps": [{"action": "click", "selector": "#buildHeap", "expected": {"ok": True}}],
        "expected": {"ok": True},
    }
    heap_report = audit_reference_coverage_report(
        instruction="堆排序演示",
        slot={"state_schema": "custom.v1", "form": "堆排序实验"},
        initial=heap_initial,
        controls=heap_controls,
        cases=[heap_case],
        snapshot_fields=heap_fields,
    )
    assert heap_report == {
        "status": "unsupported",
        "checked_count": 0,
        "conflicts": [],
        "diagnostics": ["ambiguous_structure"],
    }


def test_partial_coverage_with_top_derived_field_does_not_block_repair_feedback(monkeypatch):
    schema = "stack.lifo.v1"
    slot = slot_def("s", schema=schema, form="栈实验", acceptance=("c1",))
    intent = intent_def("普通栈后进先出实验", "后进先出", required=["后进先出"])
    fields = copy.deepcopy(STACK_TOP_FIELDS)
    initial = stack_top_initial()
    controls = stack_top_controls()
    cases = [
        {
            "name": "完整断言核对栈顶",
            "steps": [
                {"action": "fill", "selector": "#item", "value": "2"},
                {"action": "click", "selector": "#pushBtn"},
            ],
            "expected": {"items": [2], "top": 2, "ok": True, "size": 1},
        },
        {
            "name": "未建模字段只降级",
            "steps": [
                {"action": "fill", "selector": "#item", "value": "3"},
                {"action": "click", "selector": "#pushBtn"},
            ],
            "expected": {"items": [3], "top": 3, "phase": "idle"},
        },
    ]
    repairs = []

    def handler(phase, payload):
        if phase == "plan":
            return plan_reply(slot, intent)
        if phase == "compose":
            return product_reply(
                payload,
                title="栈实验",
                html="<div>初版栈实验 #item #pushBtn #peekBtn</div>",
                fields=fields,
            )
        if phase == "tests":
            return {"cases": copy.deepcopy(cases)}
        if phase == "repair":
            repairs.append(copy.deepcopy(payload.get("issues")))
            return product_reply(
                payload,
                title="栈实验",
                html="<div>修复版栈实验 #item #pushBtn #peekBtn</div>",
                fields=fields,
            )
        if phase == "review":
            return review_reply(payload["slot"])
        raise AssertionError(phase)

    model, browser = install_offline(
        monkeypatch,
        handler,
        initial=initial,
        controls=controls,
        fail_first=True,
    )
    events, discoveries, evidence_cb, discovery_cb = callback_sink()
    result = asyncio.run(
        pipeline.generate(
            generate_payload(
                "栈实验",
                on_evidence=evidence_cb,
                on_discovery=discovery_cb,
            )
        )
    )[0]
    assert discoveries == [("s", {"status": "ready"})]
    assert [call["phase"] for call in model.calls] == [
        "plan",
        "compose",
        "tests",
        "repair",
        "review",
    ]
    assert len(repairs) == 1
    issues = repairs[0]
    assert {"first_failure", "other_failures", "cases", "reference_count"} <= set(issues)
    first = issues["first_failure"]
    assert first["case_index"] == 1
    assert first["width"] == 960
    assert first["categories"] == ["snapshot_mismatch"]
    assert issues["reference_count"] == 0
    assert [item["name"] for item in issues["cases"]] == [
        "完整断言核对栈顶",
        "未建模字段只降级",
    ]
    assert browser["round"] == 2
    assert len(browser["suites"]) == 2
    assert browser["suites"][0] == browser["suites"][1]
    assert result.get("status", "ready") == "ready"
    assert result["artifact"]["html"].startswith("<div>修复版栈实验")
    assert result["artifact"]["snapshot_fields"] == fields
    assert result["artifact"]["state_schema"] == schema
    assert result["verification"]["usage"]["repairs"] == 1
    assert result["verification"]["reference_coverage"] == {
        "status": "partial",
        "checked_count": 1,
        "conflicts": [],
    }
    assert result["verification"]["reference_coverage_diagnostics"] == [
        "assertion_incomplete",
        "case_incomplete",
    ]
    coverage_events = [
        report.get("reference_coverage")
        for _, report in events
        if report.get("reference_coverage")
    ]
    assert len(coverage_events) == 2
    assert all(
        item == {"status": "partial", "checked_count": 1, "conflicts": []}
        for item in coverage_events
    )
