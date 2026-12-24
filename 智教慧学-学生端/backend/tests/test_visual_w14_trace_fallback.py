"""统一轨迹显式装配的零付费盲测夹具。

页面内容为合成页面。盲测只判断装配边界和旧路线安全回退，不推断模型是否会主动选择运行时。
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.services import visual_pipeline as pipeline

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
CHECK = FRONTEND / "tools" / "visual-check.mjs"

LEGACY = """<h3>旧页面</h3><button id="go">执行</button><output id="state"></output>
<script>
let value = 0
function render() {
  document.querySelector('#state').textContent = String(value)
  LearningUI.stateChanged({result: value})
}
document.querySelector('#go').onclick = () => { value += 1; render() }
render()
</script>"""

SIMILAR = """<p id="state">普通页面文本 playTrace()</p>
<script>
const note = 'playTrace('
LearningUI.stateChanged({})
 </script>"""

EXPLICIT = """<div id="view"></div><input id="value" value="1">
<button id="next">执行</button><button id="back">回退</button><button id="reset">复位</button>
<script>playTrace({
  initial: {result: 0},
  read: () => document.querySelector('#value').value,
  applyInput(state, input) {
    if (!/^\d+$/.test(input)) return
    return {result: Number(input)}
  },
}, state => {
  document.querySelector('#view').textContent = String(state.result)
})</script>"""


def test_blind_pages_without_explicit_runtime_are_byte_stable():
    for page in (LEGACY, SIMILAR):
        assert pipeline.bundle_trace(page) == page
        pipeline.check_html(page)


def test_explicit_runtime_is_the_only_assembly_trigger():
    assembled = pipeline.bundle_trace(EXPLICIT)
    assert assembled != EXPLICIT
    assert assembled.count("function playTrace(") == 1
    assert pipeline.bundle_trace(assembled) == assembled
    pipeline.check_html(assembled)


def test_invalid_or_indirect_runtime_reference_falls_back_without_assembly():
    for page in (
        "<script>window.playTrace()</script>",
        "<script>const call = playTrace; call()</script>",
        "<script>/* playTrace( */</script>",
    ):
        assert pipeline.bundle_trace(page) == page


@pytest.mark.parametrize("page", [LEGACY, SIMILAR])
def test_legacy_fallback_runs_in_offline_chrome(page):
    node = shutil.which("node")
    assert node and CHECK.is_file()
    cases = [{
        "name": "初始状态",
        "steps": [],
        "expected": {"result": 0} if page is LEGACY else {},
    }]
    proc = subprocess.run(
        [node, "--experimental-strip-types", str(CHECK)],
        input=json.dumps({"html": page, "cases": cases}, ensure_ascii=False).encode(),
        cwd=str(FRONTEND),
        capture_output=True,
        timeout=115,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")[-500:]
    rows = json.loads(proc.stdout.decode("utf-8"))
    assert len(rows) == 4
    assert all(row["ok"] is True for row in rows)
