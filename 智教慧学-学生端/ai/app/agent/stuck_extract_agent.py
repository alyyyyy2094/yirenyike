"""卡点提炼 Agent —— 从做题问答对话中识别"理解困惑"候选

按确认制设计：只产出候选卡点（description/evidence），不落库——
候选经前端展示、用户确认后走 POST /api/stuck-points 入库（source='chat'）。
来源与提炼规则的对齐记录见 docs/plans/智教慧学-卡点提炼-题目对话确认制.md。

===== 输出格式 =====

{
    "stuck_points": [
        {"description": str, "evidence": str}   # 最多 2 条，没有困惑输出空数组
    ]
}
"""
import json
import logging
from typing import Any

from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import deepseek_profile

logger = logging.getLogger(__name__)

# 产出上限：宁缺毋滥，与建图抽取 prompt 同一纪律
MAX_STUCK_POINTS = 2
DESCRIPTION_MAX_CHARS = 200
EVIDENCE_MAX_CHARS = 500


# ── 提炼系统提示词 ─────────────────────────────────────────────
STUCK_EXTRACT_SYSTEM_PROMPT = """你是一位数据结构辅导老师，任务是回顾一段"学生做题时的问答对话"，判断学生是否暴露了值得记录的"卡点"（理解困惑）。卡点将记入学生的卡点本，用于后续针对性复习，误记的条目会污染学习记录。

## 什么算卡点（判入，满足其一即可）

1. 直接的困惑表述：没看懂、为什么是这样、这不矛盾吗、还是不明白；
2. 概念混淆提问：把两个概念当成一回事、或关系理解搞反，且回答后仍有追问；
3. 错题驱动的基础性追问：题目作答被判错（题目上下文有标注），之后问的是该知识点定义、性质级别的基础问题；
4. 同一疑问换说法追问两次及以上。

## 什么不算卡点（排除，宁缺毋滥）

1. 延伸好奇：问应用场景、考试范围——是好学不是困惑；
2. 操作请求：举个例子、再讲一遍、画个图——可能只是没细看；
3. 对话中已被讲明白、学生明确表示理解了的（"哦原来如此"）——不记；
4. 空泛感受：这题好难、学不动——没有具体困惑内容，无法行动；
5. 与知识点无关的闲聊或界面操作问题。

## 产出要求

1. 每条卡点两个字段：
   - description：一句人话提炼困惑的本质（50 字以内），不是复制学生原话；质量标准是两周后看到这条，能想起当时卡在哪；
   - evidence：对话原文摘录（学生最关键的一两句提问，可带必要的回答语境），用于学生确认时判断"记的是不是我"；
2. 最多输出 2 条，没有把握就不输出；
3. 「已有卡点」中列出的相似困惑不要重复提炼；
4. 对话中没有符合判入标准的困惑时，输出空数组。

## 输出格式

只输出一行纯 JSON，不要包含任何其他内容、解释或 markdown 标记：
{"stuck_points": [{"description": "困惑本质的提炼", "evidence": "对话原文摘录"}]}"""


class StuckExtractAgent:
    """卡点提炼 Agent：题目问答会话 → 候选卡点列表"""

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    async def extract(
        self,
        question_context: str,
        chat_history: list[dict[str, str]],
        existing_points: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """从一段题目问答会话中提炼候选卡点

        Args:
            question_context: 题目上下文文本（题干/选项/作答与判分状态）
            chat_history: 问答对话，[{role: user|assistant, content: ...}]
            existing_points: 该知识点已有的未解决卡点描述（防重复提炼）

        Returns:
            [{"description", "evidence"}]；解析失败或无困惑时返回空列表
        """
        user_prompt = self._build_user_prompt(question_context, chat_history, existing_points or [])
        messages: list[dict] = [
            {"role": "system", "content": STUCK_EXTRACT_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

        try:
            response = await self.llm.chat(
                messages,
                temperature=0.1,
                response_format={"type": "json_object"},
            )
            if response.content:
                return self._parse_stuck_points(response.content)
        except Exception as e:
            logger.error(f"[StuckExtractAgent] 卡点提炼异常: {e}", exc_info=True)

        return []

    @staticmethod
    def _build_user_prompt(
        question_context: str,
        chat_history: list[dict[str, str]],
        existing_points: list[str],
    ) -> str:
        dialogue_lines = []
        for turn in chat_history:
            speaker = "学生" if turn.get("role") == "user" else "老师"
            dialogue_lines.append(f"{speaker}：{turn.get('content', '')}")
        dialogue = "\n".join(dialogue_lines) or "（无对话内容）"

        existing = "\n".join(f"- {p}" for p in existing_points) if existing_points else "（无）"

        return f"""请回顾以下做题问答对话，判断是否有值得记录的卡点。

## 题目上下文

{question_context or "（无题目信息）"}

## 问答对话

{dialogue}

## 该知识点已有卡点（不要重复提炼）

{existing}

请根据判入与排除规则输出候选卡点 JSON。"""

    @staticmethod
    def _parse_stuck_points(text: str) -> list[dict[str, Any]]:
        """解析 LLM 输出的卡点 JSON，带多层容错；任何异常都降级为空列表"""
        text = text.strip()

        parsed: Any = None
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            if "```json" in text:
                try:
                    parsed = json.loads(text.split("```json")[1].split("```")[0].strip())
                except (json.JSONDecodeError, IndexError):
                    pass
            elif "```" in text:
                try:
                    parsed = json.loads(text.split("```")[1].split("```")[0].strip())
                except (json.JSONDecodeError, IndexError):
                    pass
            if parsed is None:
                first_brace = text.find("{")
                last_brace = text.rfind("}")
                if first_brace != -1 and last_brace > first_brace:
                    try:
                        parsed = json.loads(text[first_brace:last_brace + 1])
                    except json.JSONDecodeError:
                        pass

        if not isinstance(parsed, dict):
            logger.warning(f"[StuckExtractAgent] 无法解析 LLM 输出为 JSON: {text[:200]}...")
            return []

        raw_points = parsed.get("stuck_points")
        if not isinstance(raw_points, list):
            return []

        result: list[dict[str, Any]] = []
        for item in raw_points[:MAX_STUCK_POINTS]:
            if not isinstance(item, dict):
                continue
            description = str(item.get("description", "")).strip()
            evidence = str(item.get("evidence", "")).strip()
            if not description:
                continue
            result.append({
                "description": description[:DESCRIPTION_MAX_CHARS],
                "evidence": evidence[:EVIDENCE_MAX_CHARS],
            })
        return result


# 便捷函数
async def extract_stuck_points(
    question_context: str,
    chat_history: list[dict[str, str]],
    existing_points: list[str] | None = None,
) -> list[dict[str, Any]]:
    """从题目问答会话提炼候选卡点（便捷函数）

    Returns:
        [{"description", "evidence"}]；失败返回空列表
    """
    llm = LLMClient(default_profile=deepseek_profile())
    agent = StuckExtractAgent(llm_client=llm)
    return await agent.extract(question_context, chat_history, existing_points)
