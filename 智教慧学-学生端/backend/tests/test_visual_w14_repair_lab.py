"""离线对照：仅向固定修复替身提供当前页、宿主接口片段和本轮失败记录。"""
import asyncio
import json
from types import SimpleNamespace

from pydantic import SecretStr

from app.services import visual_pipeline as pipeline
from test_visual_w14_deque_diagnostic import diagnostic_cases
from test_visual_w14_deque_open import DEQUE, PANEL
from test_visual_w14_entry_restore_isolation import intent, slot
from test_visual_w14_fixed_browser_e2e import FRONTEND, _install_real_browser_bridge


def test_two_round_repair_lab(monkeypatch):
    monkeypatch.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
    _install_real_browser_bridge(monkeypatch)
    asyncio.run(exercise())


async def exercise():
    from learning_agent.settings import ModelSettings
    from learning_agent.visual_apps import Request, run_app

    # 唯一允许的宿主源码来自固定文件、固定接口行，模型没有文件路径参数。
    runtime = (FRONTEND / "src/features/visual-apps/runtime.ts").read_text("utf8")
    api = [line.strip() for line in runtime.splitlines()
           if line.strip().startswith(("on(type,fn)", "stateChanged:state=>"))]
    assert len(api) == 2 and sum(map(len, api)) < 400
    code = DEQUE.replace("if(!s.size)return", "if(!s.size)s.last_result=null;if(!s.size)return")
    page = PANEL.split("\n", 1)[1].replace("算法", code).replace(
        '<button id="back">回退</button>', "").replace("</script>", """
let state=structuredClone(initial)
function publish(){render(state);LearningUI.stateChanged(state)}
document.querySelector('#next').onclick=()=>{applyInput(state,read());publish()}
document.querySelector('#reset').onclick=()=>{state=structuredClone(initial);publish()}
LearningUI.on('restore',saved=>{state=saved;render(state)})
publish()
</script>""")
    fields = dict(items=dict(kind="array", item_kind="string", meaning="队列顺序"),
                  size=dict(kind="number", meaning="队列长度"),
                  last_result=dict(kind="string", nullable=True, meaning="最近成功删除或查看结果"),
                  notice=dict(kind="string", meaning="反馈"))
    cases = diagnostic_cases()
    frozen = pipeline.digest(cases)
    for iteration, passed in enumerate((8, 12, 16)):
        pipeline.check_html(page)
        rows = await pipeline.inspect_browser(page, cases)
        assert len(rows) == 16 and pipeline.digest(cases) == frozen
        failures = [r for r in rows if not (r["ok"] and r["matched"])]
        assert len(rows) - len(failures) == passed, [(r["name"], r["mismatches"]) for r in failures]
        if not failures:
            break
        feedback = pipeline.repair_feedback(failures, cases, 0)
        request = Request(student_id="42", source=dict(kind="workspace"), mode="explicit",
                          instruction="双端队列，拒绝不改变最近成功结果，恢复后同步状态。",
                          intent=intent(), slot=slot("lesson.deque.v1"), plan_hash="offline",
                          context=dict(host_api=api), issues=feedback,
                          artifact=dict(title="双端队列", html=page, snapshot_fields=fields))

        async def complete(messages, **options):
            data = json.loads(messages[1]["content"])
            assert options["thinking"] and options["retries"] == 0
            assert data["artifact"]["html"] == page and data["context"]["host_api"] == api
            assert "student_id" not in data
            report = data["issues"]["first_failure"]
            assert "trace" not in report and "visibleText" not in report
            diff = report["mismatches"][0]
            if diff.get("error") == "恢复后快照不一致":
                assert iteration == 0 and data["repair_brief"]["first_difference"]["restore_after"] == 3
                assert "必须修改产生该字段的实际算法" not in messages[0]["content"]
                before, after = "state=saved;render(state)", "state=saved;publish()"
            else:
                assert "必须修改产生该字段的实际算法" in messages[0]["content"]
                assert iteration == 1 and diff["key"] == "last_result" and diff["actual"] == "null"
                before, after = "if(!s.size)s.last_result=null;if(!s.size)return", "if(!s.size)return"
            patch = dict(changes=[dict(before=before, after=after)])
            return SimpleNamespace(content=json.dumps(patch), prompt_tokens=10, completion_tokens=5)

        result = await run_app(ModelSettings(api_key=SecretStr("offline")), "repair", request,
                               transport=SimpleNamespace(complete=complete))
        page = result["html"]
