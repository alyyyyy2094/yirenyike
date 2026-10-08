"""合并描述的 LLM 融合摘要（改善项 1 收尾）

追加合并的描述融合原本是"去重拼接 + 超限截断"（_merge_descriptions）——
超过条数/长度上限时尾部内容直接丢弃。本模块对会触发截断的合并候选
先用 LLM 把新旧描述融合为一段简明摘要（保留全部事实要点、不臆造），
融合失败或未命中的节点回退纯追加，行为与原先完全一致（安静降级）。

纪律：只改变"描述怎么写"，不改节点身份/类型/uid（仍以基准图为准）；
去重口径复用 storage_append._dedup_description_parts，禁止出现第二套逻辑。
"""

import asyncio
import logging

from app.config import settings
from app.engines.llm.profiles import ModelProfile
from app.kg_pipeline.storage_append import _dedup_description_parts

logger = logging.getLogger(__name__)

# 触发阈值：去重拼接后行数/字符数超过任一阈值才可能被截断，才值得花一次 LLM 调用
FUSE_TRIGGER_PARTS = 4
FUSE_TRIGGER_CHARS = 400
# LLM 产出上限（字符）：超过视为异常输出丢弃，回退纯追加
FUSE_OUTPUT_MAX_CHARS = 1500
# 提示词里的目标长度（融合摘要不追求长，追求信息密度）
FUSE_TARGET_CHARS = 300


def _fusion_profile() -> ModelProfile:
    """复用 KG 抽取的 flash 档模型（便宜、够用），超时收紧到 30s"""
    return ModelProfile(
        base_url=settings.KG_MODEL_BASE_URL,
        model_name=settings.KG_MODEL_NAME,
        api_key=settings.KG_MODEL_API_KEY,
        timeout=30.0,
    )


def _select_fuse_candidates(graph, snapshot: dict, max_nodes: int) -> list[tuple[str, str, str]]:
    """筛选值得融合的合并候选：基准图与笔记都有描述、且拼接后会触发截断

    Returns:
        [(节点id, 已有描述, 新增描述), ...]，最多 max_nodes 个
    """
    node_info: dict = snapshot.get("node_info", {})
    candidates: list[tuple[str, str, str]] = []
    for node_id, attrs in graph.nodes(data=True):
        old = (node_info.get(node_id) or {}).get("description", "") or ""
        new = attrs.get("description", "") or ""
        if not old.strip() or not new.strip():
            continue
        parts = _dedup_description_parts(old, new)
        if len(parts) <= FUSE_TRIGGER_PARTS and len("\n".join(parts)) <= FUSE_TRIGGER_CHARS:
            continue
        candidates.append((node_id, old, new))
    return candidates[:max_nodes]


def _build_messages(old: str, new: str) -> list[dict]:
    return [
        {
            "role": "system",
            "content": (
                "你是知识图谱的描述编辑器。同一个知识点在基准图和用户新资料里各有一段描述，"
                "请把两段融合为一段简明描述：保留全部事实要点、去掉重复、不臆造新内容、"
                f"总长不超过{FUSE_TARGET_CHARS}字。直接输出融合后的描述正文，"
                "不要任何解释、前缀或标题。"
            ),
        },
        {"role": "user", "content": f"【已有描述】\n{old}\n\n【新增描述】\n{new}"},
    ]


async def fuse_merged_descriptions(graph, snapshot: dict, max_nodes: int | None = None) -> dict[str, str]:
    """对将触发截断的合并候选做 LLM 描述融合

    Returns:
        {节点id: 融合后的描述}；开关关闭/模型未配置/无候选/全部失败时返回空 dict，
        调用方（apply_merge_confirmed）据此回退纯追加，合并行为与从前一致。
    """
    if not settings.KG_MERGE_SUMMARY_ENABLED:
        return {}
    if not (settings.KG_MODEL_BASE_URL and settings.KG_MODEL_NAME):
        logger.info("[KG] desc fusion: KG model not configured, fallback to plain append")
        return {}
    if max_nodes is None:
        max_nodes = settings.KG_MERGE_SUMMARY_MAX_NODES
    candidates = _select_fuse_candidates(graph, snapshot, max_nodes)
    if not candidates:
        return {}

    from app.engines.llm.client import LLMClient

    llm = LLMClient(default_profile=_fusion_profile())
    semaphore = asyncio.Semaphore(4)

    async def fuse_one(node_id: str, old: str, new: str):
        async with semaphore:
            try:
                resp = await llm.chat(_build_messages(old, new), temperature=0.2)
                text = (resp.content or "").strip()
                if text and len(text) <= FUSE_OUTPUT_MAX_CHARS:
                    return node_id, text
                logger.warning(
                    f"[KG] desc fusion: node={node_id} output empty or too long ({len(text)}), fallback"
                )
            except Exception as e:
                logger.warning(f"[KG] desc fusion: node={node_id} failed, fallback to plain append: {e}")
        return node_id, None

    results = await asyncio.gather(*(fuse_one(*c) for c in candidates))
    fused = {nid: text for nid, text in results if text}
    logger.info(f"[KG] desc fusion: fused {len(fused)}/{len(candidates)} merged node description(s)")
    return fused
