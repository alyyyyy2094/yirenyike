"""统一轨迹显式装配的零付费边界夹具。

页面内容为合成页面。测试只判断装配边界和旧路线安全回退，不推断模型是否会主动选择运行时。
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

SIMILAR = "<p>顺序表、KMP、AVL 和 playTrace()</p>" + LEGACY.replace(
    "let value", "const note = 'playTrace('; let value"
)

EXPLICIT = r"""<div id="view"></div><input id="value" value="1">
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


def test_legacy_pages_without_explicit_runtime_are_byte_stable():
    for page in (LEGACY, SIMILAR):
        assert pipeline.bundle_trace(page) == page
        pipeline.check_html(page)


def test_explicit_runtime_is_the_only_assembly_trigger():
    with pytest.raises(pipeline.FragmentRejected):
        pipeline.bundle_trace(EXPLICIT + EXPLICIT)
    prefix = "<!-- <script>playTrace() -->\n"
    assert pipeline.bundle_trace(prefix + EXPLICIT) == prefix + pipeline.bundle_trace(EXPLICIT)
    assembled = pipeline.bundle_trace(EXPLICIT)
    assert assembled != EXPLICIT
    assert assembled.count("function playTrace(") == 1
    assert pipeline.bundle_trace(assembled) == assembled
    pipeline.check_html(assembled)


def test_invalid_or_indirect_runtime_reference_falls_back_without_assembly():
    for page in (
        "<!-- <script>playTrace()</script> -->",
        '<input value="<script>playTrace()">',
        '<script>const example = "<script>playTrace("</script>',
        "<textarea><script>playTrace()</script></textarea>",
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
        "name": "执行一次",
        "steps": [{"action": "click", "selector": "#go"}],
        "expected": {"result": 1},
    }]
    proc = subprocess.run(
        [node, "--experimental-strip-types", str(CHECK)],
        input=json.dumps({"html": pipeline.bundle_trace(page), "cases": cases}, ensure_ascii=False).encode(),
        cwd=str(FRONTEND),
        capture_output=True,
        timeout=115,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")[-500:]
    rows = json.loads(proc.stdout.decode("utf-8"))
    assert sorted(row["width"] for row in rows) == [360, 390, 768, 960]
    assert all(row["ok"] and row["matched"] and row["stateChanged"] for row in rows)


def test_declared_test_projection_and_progress():
    product = dict(html="原片段", snapshot_fields=dict(index={}, inputs={}, done={}, selected={}))
    for controls in [[{"id": "next"}, {"id": "next"}], [{"id": ""}], [{"id": "a" * 64}],
                     [{"id": f"b{i}"} for i in range(48)]]:
        assert pipeline._trace_test_artifact(product, dict(controls=controls)) == product
    projected = pipeline._trace_test_artifact(product, dict(controls=[{"id": "next"}]))
    assert projected == {"snapshot_fields": product["snapshot_fields"]}
    assert "html" in product
    progress = [dict(expected={"index": 1}), dict(expected={"done": True, "inputs": ["A"]})]
    with pytest.raises(pipeline.EvidenceIncomplete, match="状态断言"):
        pipeline._require_trace_assertion(product, progress + [dict(expected={"unknown": 1})])
    pipeline._require_trace_assertion(product, progress + [dict(expected={"selected": []})])


def test_declared_trace_boundary():
    marker = "@playTrace:fixedInputs\n"
    assert pipeline.bundle_trace(marker + LEGACY, declarations=False) == marker + LEGACY
    for source in [f"<!--{marker}-->", f'<p title="{marker}">提示</p>',
                   f"<script>const note = `{marker}`</script>", "<p>说明</p>" + marker]:
        assert pipeline.bundle_trace(source) == source
    for source in [marker, marker + marker + LEGACY, marker + "@playTrace:read\n" + LEGACY,
                   "@playTrace:alert(1)\n", marker + "<script>playTrace(a,b)</script>",
                   marker + "<script>const x=1"]:
        with pytest.raises(pipeline.FragmentRejected):
            pipeline.bundle_trace(source)
    with pytest.raises(pipeline.FragmentRejected):
        pipeline.check_html(pipeline.bundle_trace(marker + '<script>fetch("https://example.org")</script>'))
