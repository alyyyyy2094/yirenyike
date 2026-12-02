# -*- coding: utf-8 -*-
"""学科适配器注册表与四类兼容夹具的确定性校验。

产品正式发布仍只覆盖数据结构；本模块提供跨学科底座：
- 每个学科声明可复用的工具白名单、评价方式和夹具；
- 夹具只调用已有的确定性工具（数值复算、引文核对），不调用模型；
- 新增学科通过注册配置完成，不复制会话、任务或工具调度核心。

边界：这是工程兼容夹具，不是正式课程、题库或教师审结论。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.services.learning_materials import MaterialQuoteInput, verify_quotes
from app.services.learning_open_review import PROFILES, OpenReviewInput, open_review
from app.services.learning_quantitative import QuantitativeInput, analyze
from app.services.tool_specs import TOOL_SPECS

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "subjects"


@dataclass(frozen=True)
class SubjectAdapter:
    id: str
    label: str
    language: str
    course_scope: str
    tool_allowlist: tuple[str, ...]
    evaluation_modes: tuple[str, ...]
    rubric_profiles: tuple[str, ...]
    fixture: str
    notes: str = ""


ADAPTERS: dict[str, SubjectAdapter] = {
    "data_structures": SubjectAdapter(
        id="data_structures",
        label="数据结构",
        language="中文",
        course_scope="8 章 47 小节、45 方法项、2 细目标",
        tool_allowlist=tuple(TOOL_SPECS),
        evaluation_modes=("single_choice", "fill_blank", "operation_sequence", "trace_steps"),
        rubric_profiles=("concept", "reasoning", "proof", "complexity", "programming", "writing"),
        fixture="",
        notes="正式发布范围；夹具由 P6 课程覆盖与工作台矩阵覆盖。",
    ),
    "mathematics": SubjectAdapter(
        id="mathematics",
        label="数学",
        language="中文",
        course_scope="表达式等价、定义域与代入检验",
        tool_allowlist=("analyze_quantitative", "review_open_answer"),
        evaluation_modes=("expression_equivalence",),
        rubric_profiles=("reasoning", "proof"),
        fixture="mathematics.json",
        notes="只做确定性等价/定义域核对；分步推导待补专门工具，不由算法过程演示顶替。",
    ),
    "natural_science": SubjectAdapter(
        id="natural_science",
        label="自然科学",
        language="中文",
        course_scope="同物理量单位换算与观测表统计",
        tool_allowlist=(
            "analyze_quantitative", "verify_material_quotes", "review_open_answer",
        ),
        evaluation_modes=("unit_conversion", "table_statistics"),
        rubric_profiles=("reasoning",),
        fixture="natural_science.json",
        notes="只支持已登记单位；数据到结论的证据链与实验量表仍待补。",
    ),
    "humanities": SubjectAdapter(
        id="humanities",
        label="人文",
        language="中文",
        course_scope="单材料逐字引文；跨材料观点对照待人工复核",
        tool_allowlist=("verify_material_quotes", "review_open_answer"),
        evaluation_modes=("quote_verification",),
        rubric_profiles=("reasoning", "writing"),
        fixture="humanities.json",
        notes="夹具只证明逐字引文；观点归属和跨材料对照保存为待复核草稿，不计确定性通过。",
    ),
    "language": SubjectAdapter(
        id="language",
        label="语言",
        language="中文",
        course_scope="写作反馈契约与逐字引文",
        tool_allowlist=("verify_material_quotes", "review_open_answer"),
        evaluation_modes=("writing_rubric",),
        rubric_profiles=("writing",),
        fixture="language.json",
        notes="调用真实 review_open_answer 契约；写作质量仍保存为待复核草稿。",
    ),
}
FIXTURE_SCHEMA = "subject-fixture/1.0.0"
# 课程名是服务端可信字段；未知课程不默认放行，避免把数学课当数据结构课。
COURSE_SUBJECTS = {
    "数据结构": "data_structures",
}


def subject_for_course_name(course_name: str | None) -> str:
    """把服务端课程名映射到学科适配器；未知课程返回空串。"""
    key = str(course_name or "").strip()
    if not key:
        return "data_structures"
    return COURSE_SUBJECTS.get(key, "")


def adapter_for(subject_id: str | None) -> SubjectAdapter:
    key = str(subject_id or "data_structures")
    if key not in ADAPTERS:
        raise KeyError(f"未注册的学科适配器：{key}")
    return ADAPTERS[key]


def validate_adapter(adapter: SubjectAdapter) -> list[str]:
    errors: list[str] = []
    for name in adapter.tool_allowlist:
        if name not in TOOL_SPECS:
            errors.append(f"{adapter.id}: 未登记工具 {name}")
    for profile in adapter.rubric_profiles:
        if profile not in PROFILES:
            errors.append(f"{adapter.id}: 未登记量规 profile {profile}")
    if adapter.fixture:
        path = FIXTURE_DIR / adapter.fixture
        if not path.exists():
            errors.append(f"{adapter.id}: 夹具不存在 {path}")
        else:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                errors.append(f"{adapter.id}: 夹具不是合法 JSON：{exc}")
            else:
                tool = str(data.get("tool") or "")
                if tool not in adapter.tool_allowlist:
                    errors.append(f"{adapter.id}: 夹具工具 {tool} 不在白名单")
                if tool not in TOOL_SPECS:
                    errors.append(f"{adapter.id}: 夹具工具 {tool} 未登记")
    if not adapter.evaluation_modes:
        errors.append(f"{adapter.id}: 缺少评价方式")
    return errors


def load_fixture(adapter: SubjectAdapter) -> dict[str, Any]:
    if not adapter.fixture:
        raise ValueError(f"{adapter.id} 没有可执行的兼容夹具")
    path = FIXTURE_DIR / adapter.fixture
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != FIXTURE_SCHEMA:
        raise ValueError(f"{adapter.id}: 夹具 schema 不匹配")
    if data.get("subject") != adapter.id:
        raise ValueError(f"{adapter.id}: 夹具 subject 不匹配")
    return data


def _quote_result(material: dict[str, Any], quotes: list[str]) -> list[dict[str, Any]]:
    result = verify_quotes(MaterialQuoteInput(quotes=quotes), "fixture-turn", material)
    return result["findings"]


def evaluate_fixture(adapter_id: str) -> dict[str, Any]:
    """执行一个学科的确定性夹具；返回 passed、实际结果与失败原因。"""
    adapter = adapter_for(adapter_id)
    fixture = load_fixture(adapter)
    tool = str(fixture.get("tool") or "")
    payload = dict(fixture.get("input") or {})
    expect = dict(fixture.get("expect") or {})
    try:
        if tool == "analyze_quantitative":
            actual = analyze(QuantitativeInput(**payload))
        elif tool == "verify_material_quotes":
            actual = {
                "findings": _quote_result(
                    dict(payload.get("material") or {}),
                    list(payload.get("quotes") or ()),
                )
            }
        elif tool == "open_answer_contract":
            response = str(payload.get("response") or "")
            quotes = list(payload.get("quotes") or ())
            actual = {
                "criteria": list(payload.get("criteria") or ()),
                "findings": [
                    {"quote": quote, "found": quote in response}
                    for quote in quotes
                ],
            }
        elif tool == "review_open_answer":
            source_text = str(payload.get("source_text") or payload.get("response") or "")
            source_turn = str(payload.get("source_turn") or "fixture-source")
            body = {
                key: value for key, value in payload.items()
                if key not in {"source_text", "source_turn"}
            }
            actual = open_review(OpenReviewInput(**body), [(source_turn, source_text)])
        else:
            raise ValueError(f"{adapter_id}: 夹具工具不在确定性校验范围：{tool}")
    except Exception as exc:  # noqa: BLE001 - 夹具失败要返回可读原因
        return {"subject": adapter_id, "passed": False, "error": str(exc), "actual": None}
    failures = []
    for key, expected in expect.items():
        if key == "found":
            found = [bool(item.get("found")) for item in actual.get("findings", ())]
            if found != list(expected):
                failures.append(f"found={found!r}，期望 {expected!r}")
        elif key == "line_start":
            lines = [item.get("line_start") for item in actual.get("findings", ())]
            if lines != list(expected):
                failures.append(f"line_start={lines!r}，期望 {expected!r}")
        elif key == "criteria_ids":
            ids = [item.get("id") for item in actual.get("criteria", ())]
            if ids != list(expected):
                failures.append(f"criteria_ids={ids!r}，期望 {expected!r}")
        elif actual.get(key) != expected:
            failures.append(f"{key}={actual.get(key)!r}，期望 {expected!r}")
    return {
        "subject": adapter_id,
        "passed": not failures,
        "failures": failures,
        "actual": actual,
        "fixture": fixture.get("name"),
    }


def evaluate_all() -> list[dict[str, Any]]:
    return [evaluate_fixture(key) for key, adapter in ADAPTERS.items() if adapter.fixture]
