"""只用合成制品与固定传输，比较相同浏览器差异下的一次局部修复和整页替换。"""
import asyncio
import json
from types import SimpleNamespace

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_buttons_reopen import run
from test_visual_w14_fixed_browser_e2e import FRONTEND

BAD = "if(!s.size){s.last_result=null;return 'empty_removal_rejected'}"
GOOD = BAD.replace("s.last_result=null;", "")


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def bounded_patch(agent, source, allowed, answer):
    """仅供试验的文本范围限制。实际合并仍由 Agent 解析器完成。"""
    changes = agent.Patch.model_validate(answer).changes
    if len(changes) != 1 or source.count(allowed) != 1:
        raise ValueError("范围不唯一")
    change = changes[0]
    if change.before != allowed or change.after == allowed or len(change.after.encode()) > 160:
        raise ValueError("越界或无效变更")
    if any(c in change.after for c in "<>\r\n"):
        raise ValueError("禁止插入标记或换行")


class Lab:
    def __init__(self, mode):
        runtime = (FRONTEND / "src/features/visual-apps/runtime.ts").read_text("utf8")
        self.host_api = [line.strip() for line in runtime.splitlines()
                         if line.strip().startswith(("on(type,fn)", "stateChanged:state=>"))]
        assert len(self.host_api) == 2 and sum(map(len, self.host_api)) < 400
        self.mode = mode
        self.tokens = 0
        self.requests = []
        self.generate_real = pipeline.generate
        self.stop = None

    async def generate(self, payload, progress=None):
        try:
            return await self.generate_real(payload, progress, strict_experiment=True)
        except pipeline.BudgetExceeded as exc:
            self.stop = (exc.phase, exc.reason)
            raise

    def respond(self, phase, messages, answer):
        from learning_agent import visual_apps as agent

        self.requests.append(phase)
        if phase == "compose":
            self.original = encode(answer)
        if phase == "repair":
            data = json.loads(messages[1]["content"])
            assert data["context"]["host_api"] == self.host_api and "student_id" not in data
            first = data["issues"]["first_failure"]
            assert "trace" not in first and "visibleText" not in first
            assert any(m.get("key") == "last_result" for m in first["mismatches"])
            page = json.loads(self.original)
            source = data["artifact"]["html"]
            assert source == page["html"] and source.count(BAD) == 1
            self.request_digest = pipeline.digest(messages)
            self.request_bytes = len(encode(messages).encode())
            if self.mode.startswith("full"):
                page["html"] = source.replace(BAD, GOOD)
                if self.mode == "full_regression":
                    page["html"] = page["html"].replace("s.items.unshift(x)", "s.items.push(x)")
                answer = page
            else:
                after = GOOD if self.mode == "patch" else BAD.replace("null", "'B'")
                answer = dict(changes=[dict(before=BAD, after=after)])
                bounded_patch(agent, source, BAD, answer)
            self.output_bytes = len(encode(answer).encode())
        prompt = 73000 if phase == "tests" and self.mode == "low" else 10
        self.tokens += prompt + 5
        return SimpleNamespace(content=encode(answer), prompt_tokens=prompt, completion_tokens=5)

    def check(self, result, phases, runs, usage):
        assert self.requests == phases
        assert phases[:3] == ["plan", "compose", "tests"]
        assert len(runs) >= 1 and all(r["cases"] == runs[0]["cases"] for r in runs)
        self.cases = pipeline.digest(runs[0]["cases"])
        original = json.loads(self.original)["html"]
        assert runs[0]["artifact_digest"] == pipeline.digest(pipeline.bundle_trace(original))
        widths = {360, 390, 768, 960}
        for attempt in runs:
            rows = attempt["raw_observations"]
            assert len(rows) == 16 and {r["width"] for r in rows} == widths
            assert all(r.get("after") for r in rows)
        baseline = runs[0]["raw_observations"]
        assert {r["width"] for r in baseline if r["ok"]} == widths
        assert all(r["ok"] == (r["name"] == "两端插入") for r in baseline)
        if self.mode == "low":
            assert self.stop == ("repair", "tokens_insufficient")
            assert result["status"] == "failed" and len(runs) == 1 and len(phases) == 3
            return
        assert phases.count("repair") == usage["repairs"] == 1
        assert len(runs) == 2
        final = runs[1]["raw_observations"]
        if self.mode.endswith("regression"):
            assert self.stop == ("browser", "repairs_insufficient")
            assert result["status"] == "failed" and phases[-1] == "repair"
            target = "两端插入" if self.mode == "full_regression" else "空删"
            failed = [r for r in final if r["name"] == target and not r["ok"]]
            assert {r["width"] for r in failed} == widths
            key = "items" if self.mode == "full_regression" else "last_result"
            assert all(any(m.get("key") == key for m in r["mismatches"]) for r in failed)
        else:
            assert self.stop is None
            assert result["status"] == "ready" and all(r["ok"] and r["matched"] for r in final)
            expected = pipeline.bundle_trace(original.replace(BAD, GOOD))
            assert runs[1]["artifact_digest"] == pipeline.digest(expected)


def exercise(monkeypatch, mode):
    with monkeypatch.context() as scoped:
        scoped.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
        lab = Lab(mode)
        result = asyncio.run(run(scoped, "patch", lab=lab))
        return lab, result


def test_same_feedback_patch_vs_full(monkeypatch):
    patch, local = exercise(monkeypatch, "patch")
    full, replacement = exercise(monkeypatch, "full")
    assert local and local == replacement
    assert patch.original == full.original and patch.cases == full.cases
    assert patch.request_digest == full.request_digest
    assert patch.output_bytes < full.output_bytes
    print("修复消息、补丁、整页 UTF-8 字节", patch.request_bytes, patch.output_bytes, full.output_bytes)


@pytest.mark.parametrize("mode", ["patch_regression", "full_regression", "low"])
def test_no_publish(monkeypatch, mode):
    _, result = exercise(monkeypatch, mode)
    assert result is None


def test_reject_scope_escape(monkeypatch):
    monkeypatch.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
    from learning_agent import visual_apps as agent

    valid = dict(before=BAD, after=GOOD)
    source = BAD + ";render(s)"
    bounded_patch(agent, source, BAD, dict(changes=[valid]))
    for changes in ([dict(before="render(s)", after="render(null)")],
                    [valid, valid], [dict(valid, after="</script>")], [dict(valid, after="x" * 161)]):
        with pytest.raises(ValueError):
            bounded_patch(agent, source, BAD, dict(changes=changes))
    with pytest.raises(ValueError):
        bounded_patch(agent, source + BAD, BAD, dict(changes=[valid]))
