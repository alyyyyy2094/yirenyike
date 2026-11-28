"""工作台长尾检索、外部条目准入和开放题反馈的回归。"""
import asyncio
from dataclasses import replace
from itertools import product
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import settings
from app.services.learning_example_algorithms import quick_partition_trace
from app.services.learning_reading_guide import reading_guide, reading_focus
from app.services.learning_process_demo import ProcessDemo
from app.services.learning_online_search import _load_opendsa_index, _opendsa_links, discover, public_query
from app.services.learning_open_review import OpenReviewInput, open_review
from app.services.learning_public_resources import EXERCISE_COLLECTIONS, RESOURCES, public_references
from app.services.learning_reference_search import discoverable_link
from app.services.learning_source_review import SOURCE_REVIEWS, reviewed_link
from app.services.teaching_runtime.catalog import FindReferenceAdapter, FindReferenceInput
from app.services.teaching_runtime.contracts import ToolContext


def test_catalog_denies_unknown_and_withdrawn_licenses():
    assert reviewed_link({"id": "unregistered"}) is None
    assert all(item.public()["allowed_uses"] == ["link"] for item in (*RESOURCES, *EXERCISE_COLLECTIONS))
    original = SOURCE_REVIEWS["oi-bplus"]
    with patch.dict(SOURCE_REVIEWS, {"oi-bplus": replace(original, decision="withdrawn")}):
        assert "oi-bplus" not in {row["id"] for row in public_references("b+树", "7.3")}
        assert not discoverable_link("https://next.oi-wiki.org/ds/bplus-tree/#example")


def test_online_search_forwards_only_public_topic_terms():
    assert public_query("查线索二叉树，附私人内容甲和 test@example.org", None) == "线索二叉树"
    assert public_query("我的私人报告里写了温度", None) == ""
    assert public_query("更多在线资料", "4.1") == "串"
    assert public_query("Shell sort exercise，附私人内容甲", None) == "Shellsort"
    assert public_query("SHELL–SORT", None) == "Shellsort"
    assert public_query("更多快排的资料，更想看双指针交换法，学号 ABC", None) == "快速排序 双指针交换"
    assert public_query("Quicksort", None) == "快速排序"
    assert public_query("更多外部资料，关注相等元素", "8.3") == "交换排序"


def test_live_search_combines_catalog_and_discovery_without_private_content(monkeypatch):
    monkeypatch.setattr(settings, "TEACHING_RUNTIME_ONLINE_SEARCH_ENABLED", True)
    lookup = AsyncMock(return_value=([
        {"url": "https://en.wikipedia.org/?curid=1", "title": "Threaded binary tree",
         "review_status": "discovered", "allowed_uses": ["link"]},
    ], "searched"))
    args = FindReferenceInput(query="网上查英文线索二叉树，我的答卷内容甲", section_code="5.4", online="expand")
    with patch("app.services.teaching_runtime.catalog.discover", lookup):
        result = asyncio.run(FindReferenceAdapter()(args, ToolContext(student_id=7, course_id=2)))
        lookup.assert_awaited_once_with("线索二叉树", "英文", "reading", allow_other_language=False)
        assert result["online_status"] == "searched"
        assert any(row["review_status"] == "discovered" for row in result["sources"])
        lookup.reset_mock()
        asyncio.run(FindReferenceAdapter()(args, ToolContext(independent_check_active=True)))
        lookup.assert_not_awaited()


def test_formal_quick_sort_reading_exposes_topic_links_without_network():
    run = SimpleNamespace(planning_input={"general_method": "quick_partition", "target": {"section_name": "8.3 交换排序"}})
    resource = SimpleNamespace(title="8.3 交换排序", version="v1", content={"body": "**快速排序**\n\n正文。"})
    guide = reading_guide(run, resource)
    assert guide["reference_query"] == {"topic": "快速排序划分", "section": "8.3"}
    assert all(row["allowed_uses"] == ["link"] for row in guide["references"])
    assert {"hello-quick-sort", "oi-quick-sort"} <= {row["id"] for row in guide["references"]}
    focus = guide["example"]["data"]["steps"][0]["focus_id"]
    assert reading_focus(guide, focus)[0] == "保存枢轴"


def test_quicksort_exchange_trace_preserves_values_and_partition_invariant():
    for size in range(2, 6):
        for values in product([-1, 0, 1], repeat=size):
            for pivot_index, pivot in enumerate(values):
                steps = quick_partition_trace(list(values), pivot_index=pivot_index, scheme="swap")
                final = steps[-1]
                array, position = final["array"], final["pivot_position"]
                assert all(sorted(frame["array"]) == sorted(values) for frame in steps)
                assert array[position] == pivot
                assert all(value <= pivot for value in array[:position])
                assert all(value >= pivot for value in array[position + 1:])


def test_generated_process_rejects_unknown_fields_and_out_of_bounds_highlights():
    first = {"title": "初始", "detail": "读取首项",
             "state": [{"label": "输入", "items": ["4"], "highlight": [1]}]}
    data = {"title": "示例", "example": "输入为 4", "steps": [first, {"title": "结束", "detail": "完成"}]}
    with pytest.raises(ValidationError, match="高亮位置"):
        ProcessDemo.model_validate(data)
    first["state"][0]["highlight"] = [0]
    assert ProcessDemo.model_validate(data).steps[0].state[0].highlight == [0]
    with pytest.raises(ValidationError, match="extra_forbidden"):
        ProcessDemo.model_validate({**data, "code": "ignored"})


def test_catalog_exercise_search_uses_a_matching_exercise_heading():
    index = {
        "docnames": ["AnalProgram", "BST", "BinarySearch"],
        "alltitles": {
            "Binary Search Practice Exercise": [[0, "binary-search-practice-exercise"]],
            "Binary Search Tree Exercise": [[1, "binary-search-tree-exercise"]],
            "Binary Search": [[2, None]],
        },
    }
    result = _opendsa_links(index, "Binary search", "exercise")
    assert len(result) == 1
    assert result[0]["url"].endswith("AnalProgram.html#binary-search-practice-exercise")
    assert result[0]["review_status"] == "discovered"
    assert asyncio.run(discover("未经登记的私人查询 abc@example.org", "中文", "reading")) == ([], "empty")


def test_sphinx_search_only_needs_titles_and_document_names():
    index_prefix = (
        b'Search.setIndex({"alltitles":{"Example":[[0,null]]},"docnames":["Example"],'
        b'"terms":{"unused":'
    )

    async def load():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, content=index_prefix))
        async with httpx.AsyncClient(transport=transport) as client:
            return await _load_opendsa_index(client)

    assert asyncio.run(load()) == {"alltitles": {"Example": [[0, None]]}, "docnames": ["Example"]}


def test_open_feedback_exposes_missing_criteria_without_adopting_scores():
    response = "我先把节点入队，再设置访问标记。"
    args = OpenReviewInput(profile="reasoning", response=response, findings=[
        {"criterion": "evidence", "quote": "设置访问标记", "suggestion": "补充标记发生的时机和原因。"},
    ])
    result = open_review(args, [("turn-mine", "点评我的作答。"+response)])
    assert result["source_turn"] == "turn-mine"
    assert result["review_status"] == "pending_manual_review"
    assert result["formal_score"] is None and result["recorded_grade"] is False
    assert result["criteria"][0]["quote"] is None
    assert result["criteria"][1]["quote"] == "设置访问标记"
    with pytest.raises(ValueError, match="学生提交"):
        open_review(args, [("turn-mine", "另一种写法。")])
    wrong_quote = args.findings[0].model_copy(update={"quote": "捏造的引文"})
    with pytest.raises(ValueError, match="原话"):
        open_review(args.model_copy(update={"findings": [wrong_quote]}), [("turn-mine", response)])
    scoring = args.findings[0].model_copy(update={"suggestion": "正式得分为九分。"})
    with pytest.raises(ValueError, match="不能给"):
        open_review(args.model_copy(update={"findings": [scoring]}), [("turn-mine", response)])
