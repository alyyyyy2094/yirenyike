"""卡点归并 Agent —— 同一知识点多条 open 卡点归并为一条凝练卡点

软证据纪律：只产出归并建议（确认制），不落库——用户确认后由 backend
将旧条目标记 resolved 并新建归并条目，归并前旧卡点可追溯。

===== 输出格式 =====

{
    "merged": [
        {"kg_node_name": str, "merged_description": str, "merged_evidence": str}
    ]
}
"""
import json
import logging
from typing import Any

from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import deepseek_profile

logger = logging.getLogger(__name__)

DESCRIPTION_MAX_CHARS = 200
EVIDENCE_MAX_CHARS = 500


STUCK_DISTILL_SYSTEM_PROMPT = """你是一位数据结构辅导老师。学生在同一个知识点上积累了多条卡点（理解困惑记录），请把同一知识点下的多条卡点归并为一条更凝练的卡点。

## 归并要求

1. merged_description：把该知识点下所有卡点的困惑本质合并为一条表述（80 字以内）——不同困惑点都要覆盖，不丢信息；重复表述只留一处；
2. merged_evidence：从原始卡点的证据摘录中挑最有代表性的 1~2 条拼接（可轻度精简），保留可追溯性；
3. 只归并输入中给出的知识点，kg_node_name 必须与输入完全一致；
4. 若某组卡点其实讲的是同一件事，归并后的表述要合并共性而不是简单罗列。

## 输出格式

只输出一行纯 JSON，不要包含任何其他内容、解释或 markdown 标记：
{"merged": [{"kg_node_name": "知识点名", "merged_description": "归并后的卡点", "merged_evidence": "证据摘录"}]}"""


class StuckDistillAgent:
    """卡点归并 Agent：同点多条 open 卡点 → 一条凝练卡点建议"""

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    async def distill(self, groups: list[dict]) -> list[dict[str, Any]]:
        """归并同点多条卡点

        Args:
            groups: [{kg_node_name, cards: [{description, evidence}]}]（同点 ≥2 条的组）

        Returns:
            [{"kg_node_name", "merged_description", "merged_evidence"}]；失败返回空
        """
        if not groups:
            return []
        try:
            response = await self.llm.chat(
                [
                    {"role": "system", "content": STUCK_DISTILL_SYSTEM_PROMPT},
                    {"role": "user", "content": self._build_user_prompt(groups)},
                ],
                temperature=0.1,
                response_format={"type": "json_object"},
            )
            if response.content:
                return self._parse_merged(response.content)
        except Exception as e:
            logger.error(f"[StuckDistillAgent] 卡点归并异常: {e}", exc_info=True)
        return []

    @staticmethod
    def _build_user_prompt(groups: list[dict]) -> str:
        blocks = []
        for g in groups:
            lines = [f"### 知识点：{g['kg_node_name']}（{len(g['cards'])} 条卡点）"]
            for i, card in enumerate(g["cards"], 1):
                evidence = card.get("evidence") or "（无证据摘录）"
                lines.append(f"{i}. 卡点：{card.get('description', '')}\n   证据：{evidence}")
            blocks.append("\n".join(lines))
        return "以下是学生同一知识点下的多条卡点，请按归并要求输出合并建议。\n\n" + "\n\n".join(blocks)

    @staticmethod
    def _parse_merged(text: str) -> list[dict[str, Any]]:
        text = text.strip()
        parsed: Any = None
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            first = text.find("{")
            last = text.rfind("}")
            if first != -1 and last > first:
                try:
                    parsed = json.loads(text[first:last + 1])
                except json.JSONDecodeError:
                    pass
        if not isinstance(parsed, dict) or not isinstance(parsed.get("merged"), list):
            logger.warning(f"[StuckDistillAgent] 无法解析 LLM 输出: {text[:200]}...")
            return []
        result: list[dict[str, Any]] = []
        for item in parsed["merged"]:
            if not isinstance(item, dict):
                continue
            node = str(item.get("kg_node_name", "")).strip()
            desc = str(item.get("merged_description", "")).strip()
            if not node or not desc:
                continue
            result.append({
                "kg_node_name": node[:128],
                "merged_description": desc[:DESCRIPTION_MAX_CHARS],
                "merged_evidence": str(item.get("merged_evidence", "")).strip()[:EVIDENCE_MAX_CHARS],
            })
        return result


async def distill_stuck_points(groups: list[dict]) -> list[dict[str, Any]]:
    """同点多条卡点归并（便捷函数）；失败返回空列表"""
    llm = LLMClient(default_profile=deepseek_profile())
    return await StuckDistillAgent(llm_client=llm).distill(groups)
