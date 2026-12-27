"""开放 C 高风险合成规划。明确运行本文件才启动本地隔离浏览器与参考容器。"""
import asyncio
import json
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.services import visual_pipeline as pipeline
from test_visual_w14_entry_restore_isolation import intent, slot
from test_visual_w14_open_pair import ROOT
from test_visual_w14_trace_graph_input import SWAP, fragment

# 独立算法枚举所有三边组合，按可达性选总权最小者，不复用页面的并查集。
PROGRAM = """
({steps}) => {
  if (steps.length !== 5 || !steps.every(s=>s.action==='click' && s.selector==='#next')) throw Error()
  const edges = ['A-C','C-D','A-B','B-C','B-D']
  let best = {total: Infinity}
  for (let mask=1;mask<32;mask++) {
    const selected = edges.filter((e,i)=>mask & (1<<i))
    if (selected.length!==3) continue
    const seen = new Set(['A'])
    for (let i=0;i<3;i++) for (const e of selected) {
      const [a,b] = e.split('-')
      if (seen.has(a) || seen.has(b)) {seen.add(a);seen.add(b)}
    }
    const total = selected.reduce((sum,e)=>sum+edges.indexOf(e)+1,0)
    if (seen.size===4 && total<best.total) best = {selected,total}
  }
  return best
}
"""


@pytest.mark.parametrize("conflict", [False, True])
def test_high_reference(monkeypatch, conflict):
    monkeypatch.syspath_prepend(str(ROOT / "agents" / "learning_agent"))
    from learning_agent.settings import ModelSettings
    from learning_agent.visual_apps import Request, run_app

    settings = ModelSettings(api_key=SecretStr("offline"))
    source, commands = fragment(SWAP, False)
    goal = "Kruskal 依次检查全部五条边，展示选边顺序与总权：" + "、".join(commands)
    phases, proofs = [], []

    def answer(phase, data):
        if phase == "plan":
            target = dict(slot("lesson.graph.v1"), risk="high", form="最小生成树",
                          required_actions=["下一条边"], acceptance=[dict(id="a", check=goal)])
            return dict(intent=dict(intent(), goal=goal, required=[goal], convention="按边权递增"),
                        plan=dict(needed=True, dominance="ui", slots=[target]))
        if phase == "plan_check":
            return dict(findings=[dict(id="a", status="pass", reason="给定边权互异")])
        if phase == "compose":
            schema = {key: dict(kind="number", meaning=label) for key, label in
                      [("index", "步号"), ("total", "已选总权"), ("count", "检查数")]}
            for key in ("selected", "inputs"):
                schema[key] = dict(kind="array", item_kind="string", meaning="已选边" if key=="selected" else "输入")
            schema.update(done=dict(kind="boolean", meaning="完成"), links=dict(kind="object", meaning="父节点"),
                          considered=dict(kind="string", meaning="当前边"), result=dict(kind="string", meaning="取舍"))
            return dict(title="最小生成树", html=source, snapshot_fields=schema)
        if phase == "tests":
            assert "html" not in data["artifact"]
            chosen = ["A-C", "C-D", "B-C" if conflict else "A-B"]
            return dict(cases=[dict(name="检查全部边", steps=[dict(action="click", selector="#next")] * 5,
                                    expected=dict(selected=chosen, total=6))])
        if phase == "reference":
            assert "artifact" not in data
            item, = data["observations"]["inputs"]
            assert set(item) == {"steps", "keys", "initial"} and item["keys"] == ["selected", "total"]
            return dict(contract="consistent", program=PROGRAM)
        assert phase == "review" and not conflict
        assert data["artifact"]["html"] == pipeline.bundle_trace(source)
        return dict(verdict="pass", checks=[dict(id="a", status="pass", reason="已核对选边和总权")])

    async def post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)

        async def complete(messages, **options):
            result = answer(phase, json.loads(messages[1]["content"]))
            return SimpleNamespace(content=json.dumps(result), prompt_tokens=10, completion_tokens=5)

        return await run_app(settings, phase, Request.model_validate(payload),
                             transport=SimpleNamespace(complete=complete))

    monkeypatch.setattr(pipeline.experiment_routes.settings, "VISUAL_EXPERIMENT_ROUTE", "c")
    monkeypatch.setattr(pipeline.PlanningClient, "_post", post)
    payload = dict(source=dict(kind="workspace", id="synthetic"), mode="explicit", context={},
                   stu_id=42, instruction=goal, capture_reference=proofs.append)
    if conflict:
        with pytest.raises(pipeline.ReferenceConflict) as raised:
            asyncio.run(pipeline.generate(payload))
        assert raised.value.category == "reference_value" and raised.value.fields == ("selected",)
    else:
        result, = asyncio.run(pipeline.generate(payload))
        report = result["verification"]
        assert report["oracle"]["basis"] == "dynamic_crosscheck"
        assert report["oracle"]["checked_count"] == 1 and len(report["screenshots"]) == 12
        assert report["usage"]["calls"] == 6 and report["usage"]["repairs"] == 0
    assert phases == ["plan", "plan_check", "compose", "tests", "reference"] + ([] if conflict else ["review"])
    assert len(proofs) == 1 and proofs[0]["outputs"] == [{"selected": ["A-C", "C-D", "A-B"], "total": 6}]
