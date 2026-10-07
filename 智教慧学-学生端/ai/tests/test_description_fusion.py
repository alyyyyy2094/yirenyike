"""合并描述 LLM 融合摘要（description_fusion）回归

覆盖：
- 候选筛选：仅"新旧描述都有 + 拼接会触发截断"的节点入选；
- 开关关闭 / 模型未配置 / 无候选 → 空映射（纯追加回退）；
- LLM 失败或超长输出 → 该节点丢弃，其余正常融合；
- max_nodes 上限截断。

LLMClient 用替身替换，不发起真实请求。
"""
import asyncio

import networkx as nx
import pytest

from app.config import settings
from app.kg_pipeline import description_fusion
from app.kg_pipeline.description_fusion import fuse_merged_descriptions


class FakeLLMClient:
    def __init__(self, outputs: dict | None = None, fail_ids: set | None = None, default: str = "融合摘要"):
        self.outputs = outputs or {}
        self.fail_ids = fail_ids or set()
        self.default = default
        self.calls: list[dict] = []

    async def chat(self, messages, temperature=0.7, **kwargs):
        user_msg = messages[-1]["content"]
        for node_id in self.fail_ids:
            if node_id in user_msg:
                raise RuntimeError("llm down")
        self.calls.append({"messages": messages, "temperature": temperature})
        for key, text in self.outputs.items():
            if key in user_msg:
                return type("R", (), {"content": text})()
        return type("R", (), {"content": self.default})()


def _graph_with(descs: dict[str, str]) -> nx.DiGraph:
    g = nx.DiGraph()
    for nid, desc in descs.items():
        g.add_node(nid, name=nid, type="Concept", description=desc)
    return g


def _snapshot_with(descs: dict[str, str]) -> dict:
    return {
        "node_info": {
            nid: {"name": nid, "type": "Concept", "description": desc, "uid": None}
            for nid, desc in descs.items()
        },
        "edge_keys": set(),
    }


def _long_desc(lines: int) -> str:
    return "\n".join(f"第{i}行要点说明" for i in range(lines))


@pytest.fixture(autouse=True)
def _enable_and_model(monkeypatch):
    """测试默认打开开关并配置模型；单测内可再覆盖"""
    monkeypatch.setattr(settings, "KG_MERGE_SUMMARY_ENABLED", True)
    monkeypatch.setattr(settings, "KG_MERGE_SUMMARY_MAX_NODES", 8)


def test_below_threshold_no_fuse(monkeypatch):
    """去重拼接后未超阈值（行数≤4 且字符≤400）→ 不调用 LLM，回退纯追加"""
    fake = FakeLLMClient()
    import app.engines.llm.client as client_mod
    monkeypatch.setattr(client_mod, "LLMClient", lambda **kw: fake)

    graph = _graph_with({"栈": _long_desc(2)})
    snapshot = _snapshot_with({"栈": _long_desc(2)})

    fused = asyncio.run(fuse_merged_descriptions(graph, snapshot))
    assert fused == {}
    assert fake.calls == []


def test_over_threshold_fuses(monkeypatch):
    """拼接后超阈值 → 调 LLM 融合，返回 {节点id: 融合文本}"""
    fake = FakeLLMClient(default="栈：受限线性表，后进先出，含顺序栈与链栈。")
    import app.engines.llm.client as client_mod
    monkeypatch.setattr(client_mod, "LLMClient", lambda **kw: fake)

    graph = _graph_with({"栈": _long_desc(5)})
    snapshot = _snapshot_with({"栈": _long_desc(5)})

    fused = asyncio.run(fuse_merged_descriptions(graph, snapshot))
    assert fused == {"栈": "栈：受限线性表，后进先出，含顺序栈与链栈。"}
    assert len(fake.calls) == 1
    assert "【已有描述】" in fake.calls[0]["messages"][-1]["content"]


def test_llm_failure_drops_node(monkeypatch):
    """单个节点 LLM 失败 → 该节点回退纯追加（不出现在结果中），不抛异常"""
    fake = FakeLLMClient(fail_ids={"栈"})
    import app.engines.llm.client as client_mod
    monkeypatch.setattr(client_mod, "LLMClient", lambda **kw: fake)

    # 描述带节点名，便于替身按消息内容命中失败目标
    graph = _graph_with({"栈": "栈。" + _long_desc(5), "队列": "队列。" + _long_desc(5)})
    snapshot = _snapshot_with({"栈": "栈。" + _long_desc(5), "队列": "队列。" + _long_desc(5)})

    fused = asyncio.run(fuse_merged_descriptions(graph, snapshot))
    assert "栈" not in fused
    assert "队列" in fused


def test_overlong_output_dropped(monkeypatch):
    """LLM 输出超过 FUSE_OUTPUT_MAX_CHARS → 视为异常丢弃"""
    fake = FakeLLMClient(default="长" * 1600)
    import app.engines.llm.client as client_mod
    monkeypatch.setattr(client_mod, "LLMClient", lambda **kw: fake)

    graph = _graph_with({"栈": _long_desc(5)})
    snapshot = _snapshot_with({"栈": _long_desc(5)})

    fused = asyncio.run(fuse_merged_descriptions(graph, snapshot))
    assert fused == {}


def test_disabled_switch(monkeypatch):
    """开关关闭 → 空映射，不调用 LLM"""
    monkeypatch.setattr(settings, "KG_MERGE_SUMMARY_ENABLED", False)
    fake = FakeLLMClient()
    import app.engines.llm.client as client_mod
    monkeypatch.setattr(client_mod, "LLMClient", lambda **kw: fake)

    graph = _graph_with({"栈": _long_desc(5)})
    snapshot = _snapshot_with({"栈": _long_desc(5)})

    assert asyncio.run(fuse_merged_descriptions(graph, snapshot)) == {}
    assert fake.calls == []


def test_model_not_configured(monkeypatch):
    """模型未配置（base_url/model_name 为空）→ 安静回退"""
    monkeypatch.setattr(settings, "KG_MODEL_BASE_URL", "")
    monkeypatch.setattr(settings, "KG_MODEL_NAME", "")

    graph = _graph_with({"栈": _long_desc(5)})
    snapshot = _snapshot_with({"栈": _long_desc(5)})

    assert asyncio.run(fuse_merged_descriptions(graph, snapshot)) == {}


def test_max_nodes_cap(monkeypatch):
    """候选数超过 KG_MERGE_SUMMARY_MAX_NODES → 只融合前 N 个"""
    monkeypatch.setattr(settings, "KG_MERGE_SUMMARY_MAX_NODES", 2)
    fake = FakeLLMClient()
    import app.engines.llm.client as client_mod
    monkeypatch.setattr(client_mod, "LLMClient", lambda **kw: fake)

    names = ["甲", "乙", "丙"]
    graph = _graph_with({n: _long_desc(5) for n in names})
    snapshot = _snapshot_with({n: _long_desc(5) for n in names})

    fused = asyncio.run(fuse_merged_descriptions(graph, snapshot))
    assert len(fused) == 2
    assert len(fake.calls) == 2


def test_new_nodes_never_fused():
    """新建节点（基准图无旧描述）不进入融合候选——只有合并增强才需要"""
    graph = _graph_with({"新概念": _long_desc(10)})
    snapshot = _snapshot_with({"已有概念": _long_desc(10)})

    candidates = description_fusion._select_fuse_candidates(graph, snapshot, 8)
    assert candidates == []
