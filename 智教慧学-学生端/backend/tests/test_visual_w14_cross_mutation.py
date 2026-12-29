"""冻结五个真实制品。隔离浏览器只接收操作，不接收摘要答案。"""

import asyncio
import hashlib
import json
import os
import re
from pathlib import Path

import pytest

from app.services import visual_pipeline as pipeline
from tools.visual_w14_evidence_check import collect

ROOT = Path(__file__).resolve().parents[2] / "tmp/w14-transfer-05a"
# 输入、独立手算真值、预先锁定的错误答案、只改一处的故障和原件摘要。
CASES = [
    (
        "tree-shell",
        list("5284"),
        "5248",
        "5824",
        "preorder(n.l,a);preorder(n.r,a)",
        "preorder(n.r,a);preorder(n.l,a)",
        "1ac695a5ba31b13a0af03c8d89888f42cfeef1effabe7edec2d6c10b6a4bcfcf",
    ),
    (
        "graph",
        ["AB", "BC", "CD"],
        "ABCD",
        "AB",
        "if(ra!==rb)",
        "if(e!=='BC' && ra!==rb)",
        "637628d082a53af9045d8f5f823a165556a3d99ace7b00ee76d91b25acb3f0d1",
    ),
    (
        "sort",
        ["2A", "1B", "2C"],
        "BAC",
        "BCA",
        "if (c.k > nk)",
        "if (c.k >= nk)",
        "86159c462be995c84b7375bcd4084d14b0433c918f49c4037ff5866c94043658",
    ),
    (
        "stack",
        list("38-"),
        "-5",
        "5",
        "left - right",
        "right - left",
        "9b523e1db8310fe2f4dd772660492c24c90c8a5e629116ea668b78f6ec966d35",
    ),
    (
        "queue",
        list("aBC<"),
        "BC",
        "AB",
        "q.shift()",
        "q.pop()",
        "d2c0748c9de0be61b03cb78618a9cd3bbf14508384e8f926b5951d0c9ab89847",
    ),
]


def compare(reference, planned, text):
    values = re.findall(r"(?m)^[ \t]*摘要[：:][ \t]*([^\s]+)[ \t]*$", text)
    if len(values) != 1:
        raise pipeline.VerificationUnavailable("可见摘要缺失或有歧义")
    return planned == reference, values[0] == reference


@pytest.mark.parametrize("text", ["", "摘要：A\n摘要：B", "解释摘要：A"])
def test_ambiguous_observation_is_not_a_wrong_answer(text):
    with pytest.raises(pipeline.VerificationUnavailable):
        compare("A", "A", text)


async def observe(name, html, ops):
    steps = []
    for i, value in enumerate(ops, 1):
        steps.extend(
            [
                {"action": "fill", "selector": "#arg", "value": value},
                {"action": "click", "selector": "#next", "expected": {"index": i}},
            ]
        )
    case = {
        "name": name,
        "steps": steps,
        "expected": {"index": len(ops)},
        "restoreAfter": 2,
    }
    rows = await pipeline.inspect_browser(html, [case])
    return collect(rows, {name: (ops, {"index": len(ops)})})


@pytest.mark.skipif(
    os.getenv("W14_CROSS_MUTATION") != "1", reason="需要本机原件和无网浏览器"
)
@pytest.mark.parametrize(
    "name,ops,truth,wrong,old,new,digest", CASES, ids=[row[0] for row in CASES]
)
def test_independent_answers(name, ops, truth, wrong, old, new, digest):
    raw = (ROOT / name / "assembled.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == digest
    html = json.loads(raw)["html"]
    assert html.count(old) == 1 and truth != wrong
    for source, good in [(html, True), (html.replace(old, new, 1), False)]:
        seen = asyncio.run(observe(name, source, ops))
        assert len(seen) == 4
        for item in seen:
            assert compare(truth, truth, item.text) == (True, good)
            assert compare(truth, wrong, item.text) == (False, good)
            if not good:
                # 确认故障确实产生了与错误计划相同的结果，而非任意页面错误。
                assert compare(wrong, wrong, item.text) == (True, True)
