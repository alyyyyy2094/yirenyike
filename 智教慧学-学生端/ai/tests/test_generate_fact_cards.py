"""生成脚本测试：假模型传输，不发真实模型调用。"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "archive"))

import generate_fact_cards as gen  # noqa: E402
from app.kg_pipeline.fact_card_contract import (  # noqa: E402
    REVIEW_STATUS,
    SOURCE_KIND,
    SOURCE_NOTE,
)


def _entry(name="快速排序", tier="full", section="8.3 交换排序", has_card=False):
    return {
        "name": name,
        "type": "Algorithm",
        "node_role": None,
        "tier": tier,
        "tier_reason": f"type=Algorithm" if tier == "full" else "type=Chapter",
        "chapter": "第8章 排序" if tier == "full" else "第3章 栈和队列",
        "primary_section_name": section if tier == "full" else None,
        "description": "基于分治和划分的交换排序",
        "has_card": has_card,
        "candidate_chunk_ids": [1, 2],
    }


def _chunks():
    return {
        1: {
            "id": 1, "text": "这是 原文句子 用于测试快速排序的划分。", "chapter_path": "数据结构 > 第8章 排序",
            "heading_path": ["数据结构", "第8章 排序"],
        },
        2: {
            "id": 2, "text": "另一段原文：快速排序平均时间复杂度 O(n log n)。", "chapter_path": "数据结构 > 第8章 排序",
            "heading_path": ["数据结构", "第8章 排序"],
        },
    }


def _full_payload():
    return {
        "summary": "基于分治和划分的交换排序。",
        "conditions": ["元素可比较"],
        "complexity": {"time": "平均 O(n log n)", "space": "O(log n)"},
        "steps": ["选枢轴", "划分", "递归"],
        "invariants": ["枢轴就位"],
        "common_errors": ["边界写错"],
        "exam_tips": ["先画一趟划分"],
        "evidence": [{"chunk_id": 1, "quote": "原文句子"}],
    }


def _light_payload():
    return {
        "summary": "本章介绍栈与队列。",
        "evidence": [{"chunk_id": 2, "quote": "另一段原文"}],
    }


async def _fake_validate(card, chunks):
    enriched = []
    for item in card["evidence"]:
        chunk = chunks[item["chunk_id"]]
        start = chunk["text"].find(item["quote"])
        assert start >= 0
        enriched.append({
            "chunk_id": item["chunk_id"],
            "quote": item["quote"],
            "span": [start, start + len(item["quote"])],
            "chapter_path": chunk["chapter_path"],
        })
    return enriched


def test_parse_model_card_plain_and_fenced():
    assert gen.parse_model_card('{"a": 1}') == {"a": 1}
    assert gen.parse_model_card('```json\n{"a": 2}\n```') == {"a": 2}
    assert gen.parse_model_card('说明 {"a": 3}') == {"a": 3}
    for bad in ("", "not json", "[]", '{"a":'):
        try:
            gen.parse_model_card(bad)
            raise AssertionError(f"应拒绝: {bad!r}")
        except ValueError:
            pass


def test_process_node_full_generates_valid_card():
    chunks = _chunks()
    calls = []

    async def call_model(messages):
        calls.append(messages)
        return json.dumps(_full_payload(), ensure_ascii=False)

    async def validate(card):
        return await _fake_validate(card, chunks)

    result = asyncio.run(gen.process_node(
        _entry(), list(chunks.values()), call_model=call_model, validate_card_evidence=validate,
    ))
    assert result["status"] == "card"
    assert result["attempts"] == 1
    card = result["card"]
    assert card["node"] == "快速排序"
    assert card["card_tier"] == "full"
    assert card["source_kind"] == SOURCE_KIND
    assert card["source_note"] == SOURCE_NOTE
    assert card["review_status"] == REVIEW_STATUS
    assert card["evidence"][0]["span"] == [3, 7]
    assert len(calls) == 1


def test_process_node_light_forces_empty_fields():
    chunks = _chunks()

    async def call_model(messages):
        return json.dumps(_light_payload(), ensure_ascii=False)

    async def validate(card):
        return await _fake_validate(card, chunks)

    result = asyncio.run(gen.process_node(
        _entry(name="第3章 栈和队列", tier="light", section=None),
        list(chunks.values()), call_model=call_model, validate_card_evidence=validate,
    ))
    assert result["status"] == "card"
    card = result["card"]
    assert card["card_tier"] == "light"
    for field in ("conditions", "steps", "invariants", "common_errors", "exam_tips"):
        assert card[field] == []
    assert card["complexity"] == {}


def test_process_node_skip_branch():
    chunks = _chunks()
    calls = []

    async def call_model(messages):
        calls.append(messages)
        return '{"skip": true, "reason": "no_evidence"}'

    async def validate(card):
        raise AssertionError("skip 不应触发引文校验")

    result = asyncio.run(gen.process_node(
        _entry(), list(chunks.values()), call_model=call_model, validate_card_evidence=validate,
    ))
    assert result["status"] == "skipped"
    assert result["reason"] == "no_evidence"
    assert len(calls) == 1


def test_process_node_retries_once_without_duplicate_result():
    chunks = _chunks()
    calls = []

    async def call_model(messages):
        calls.append(messages)
        if len(calls) == 1:
            payload = _full_payload()
            payload.pop("steps")
            return json.dumps(payload, ensure_ascii=False)
        return json.dumps(_full_payload(), ensure_ascii=False)

    async def validate(card):
        return await _fake_validate(card, chunks)

    result = asyncio.run(gen.process_node(
        _entry(), list(chunks.values()), call_model=call_model, validate_card_evidence=validate,
    ))
    assert len(calls) == 2
    assert result["status"] == "card"
    assert result["attempts"] == 2
    assert result["card"]["steps"] == ["选枢轴", "划分", "递归"]


def test_process_node_failure_after_retry_records_reason():
    chunks = _chunks()
    calls = []

    async def call_model(messages):
        calls.append(messages)
        payload = _full_payload()
        payload["evidence"] = [{"chunk_id": 999, "quote": "原文句子"}]
        return json.dumps(payload, ensure_ascii=False)

    async def validate(card):
        raise AssertionError("不在候选的 chunk 应在 DB 校验前被拦下")

    result = asyncio.run(gen.process_node(
        _entry(), list(chunks.values()), call_model=call_model, validate_card_evidence=validate,
    ))
    assert result["status"] == "failure"
    assert result["attempts"] == 2
    assert "不在候选切片" in result["reason"]
    assert len(calls) == 2


def test_run_generation_writes_cards_and_failures_to_disk(tmp_path):
    chunks = _chunks()
    entries = [_entry(name="快速排序"), _entry(name="归并排序")]

    async def call_model(messages):
        prompt = messages[1]["content"]
        if "归并排序" in prompt:
            return "not json"
        return json.dumps(_full_payload(), ensure_ascii=False)

    async def validate(card):
        return await _fake_validate(card, chunks)

    out = tmp_path / "cards.json"
    failures = tmp_path / "failures.json"
    result = asyncio.run(gen.run_generation(
        entries, chunks, out_path=out, failures_path=failures,
        call_model=call_model, validate_card_evidence=validate,
        order=[e["name"] for e in entries], max_attempts=2, concurrency=2,
    ))
    data = json.loads(out.read_text(encoding="utf-8"))
    fail_data = json.loads(failures.read_text(encoding="utf-8"))
    assert result["cards"] == 1
    assert result["failures"] == 1
    assert [c["node"] for c in data["cards"]] == ["快速排序"]
    assert data["version"] == "3"
    assert data["review_status"] == "unreviewed"
    assert fail_data["failures"][0]["node"] == "归并排序"
    assert "JSON" in fail_data["failures"][0]["reason"]


def test_run_generation_resume_skips_completed_and_merges_existing(tmp_path):
    chunks = _chunks()
    entries = [_entry(name="快速排序"), _entry(name="归并排序")]
    out = tmp_path / "cards.json"
    failures = tmp_path / "failures.json"
    calls = []

    async def call_model(messages):
        calls.append(messages)
        return json.dumps(_full_payload(), ensure_ascii=False)

    async def validate(card):
        return await _fake_validate(card, chunks)

    asyncio.run(gen.run_generation(
        entries[:1], chunks, out_path=out, failures_path=failures,
        call_model=call_model, validate_card_evidence=validate, resume=False,
    ))
    existing = {
        "队列": [gen.normalize_existing_card({
            "node": "队列", "chapter": "第3章 栈和队列", "summary": "先进先出的线性表。",
            "conditions": ["FIFO"], "complexity": {"time": "O(1)", "space": "O(n)"},
            "steps": ["入队", "出队"], "invariants": ["先进先出"], "common_errors": ["假溢出"],
            "exam_tips": ["画循环队列"], "evidence": [{"chunk_id": 2, "quote": "另一段原文", "span": [0, 4], "chapter_path": "c"}],
            "source_kind": "课程讲义/基准语料", "source_note": "legacy", "review_status": "unreviewed",
        }, "full")],
    }
    result = asyncio.run(gen.run_generation(
        entries, chunks, out_path=out, failures_path=failures,
        call_model=call_model, validate_card_evidence=validate,
        preserved_cards=existing, resume=True,
        order=["快速排序", "归并排序", "队列"],
    ))
    assert len(calls) == 2
    assert result["cards"] == 3
    data = json.loads(out.read_text(encoding="utf-8"))
    by_node = {card["node"]: card for card in data["cards"]}
    assert set(by_node) == {"快速排序", "归并排序", "队列"}
    assert by_node["队列"]["source_kind"] == SOURCE_KIND
    assert by_node["队列"]["source_note"] == SOURCE_NOTE
    assert by_node["队列"]["card_tier"] == "full"
    assert [card["node"] for card in data["cards"]] == ["快速排序", "归并排序", "队列"]


def test_normalize_existing_card_only_fills_missing_tier_and_metadata():
    card = {
        "node": "哈夫曼树", "summary": "原摘要", "evidence": [{"chunk_id": 1, "quote": "q"}],
        "source_kind": "课程讲义/基准语料", "source_note": "legacy", "review_status": "unreviewed",
    }
    updated = gen.normalize_existing_card(card, "full")
    assert updated["card_tier"] == "full"
    assert updated["source_kind"] == SOURCE_KIND
    assert updated["summary"] == "原摘要"
    assert card["source_kind"] == "课程讲义/基准语料"
