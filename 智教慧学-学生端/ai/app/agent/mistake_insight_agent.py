"""错题共性误区归纳 Agent —— 按知识点归纳当前错题暴露的共性理解偏差

软证据纪律：归纳结果只影响"讲法/补救建议"的展示，不落库、不进掌握度账本、
不影响任何判分与排序（与复习路径 LLM 建议文案同款定位——规则算数字，LLM 管说法）。
输入为按知识点分组的当前错题明细（题干/学生答案/标准答案），输出每个知识点的
共性误区与补救建议；只基于证据归纳，看不出的知识点不硬凑。

===== 输出格式 =====

{
    "insights": [
        {"node_name": str, "mistake": str, "suggestion": str}   # 最多 12 个知识点
    ]
}
"""
import json
import logging
from typing import Any

from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import deepseek_profile

logger = logging.getLogger(__name__)

# 产出上限：最多归纳 12 个知识点，题目明细超长截断
MAX_INSIGHT_NODES = 12
MISTAKE_MAX_CHARS = 200
SUGGESTION_MAX_CHARS = 150


# ── 归纳系统提示词 ─────────────────────────────────────────────
MISTAKE_INSIGHT_SYSTEM_PROMPT = """你是一位数据结构辅导老师。学生当前有一批错题，请按知识点归纳共性误区——不是批改单题，而是找出"反复出现的理解偏差"。

## 归纳要求

1. mistake：该知识点下错题暴露的共性误区（一句话，80 字以内）。聚焦理解偏差而不是表面错误——"混淆了队满与队空的判断条件"比"答错了第 3 题"有价值；
2. suggestion：针对该误区给一个具体可执行的补救动作（一句话，60 字以内），例如"手画环形数组推一遍 front/rear 移动，再重做判断条件类题目"；
3. 只基于给出的错题证据归纳，不得臆造没有出现的错误；学生答案与标准答案的差距是主要证据；
4. 某知识点错题太少、看不出共性偏差时，不要为它出条目（宁缺毋滥）；
5. node_name 必须与输入中的知识点名完全一致，不得改名或合并不同知识点；
6. 最多输出 12 个知识点。

## 输出格式

只输出一行纯 JSON，不要包含任何其他内容、解释或 markdown 标记：
{"insights": [{"node_name": "知识点名", "mistake": "共性误区", "suggestion": "补救动作"}]}"""


class MistakeInsightAgent:
    """错题共性误区归纳 Agent：当前错题明细 → 按知识点的误区与补救建议"""

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    async def analyze(self, wrong_questions: list[dict[str, str]]) -> list[dict[str, Any]]:
        """从当前错题明细归纳共性误区

        Args:
            wrong_questions: 错题明细 [{node_name, question_type, question_description,
                             stu_answer, question_answer}]（题干与答案已由网关截断）

        Returns:
            [{"node_name", "mistake", "suggestion"}]；解析失败或无错题时返回空列表
        """
        if not wrong_questions:
            return []

        user_prompt = self._build_user_prompt(wrong_questions)
        messages: list[dict] = [
            {"role": "system", "content": MISTAKE_INSIGHT_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

        try:
            response = await self.llm.chat(
                messages,
                temperature=0.2,
                response_format={"type": "json_object"},
            )
            if response.content:
                return self._parse_insights(response.content)
        except Exception as e:
            logger.error(f"[MistakeInsightAgent] 误区归纳异常: {e}", exc_info=True)

        return []

    @staticmethod
    def _build_user_prompt(wrong_questions: list[dict[str, str]]) -> str:
        known_nodes = sorted({q.get("node_name") or "未关联知识点" for q in wrong_questions})
        blocks = []
        for i, q in enumerate(wrong_questions, 1):
            node = q.get("node_name") or "未关联知识点"
            blocks.append(
                f"### 错题 {i}（知识点：{node}，题型：{q.get('question_type', 'unknown')}）\n"
                f"题干：{q.get('question_description', '')}\n"
                f"学生答案：{q.get('stu_answer', '')}\n"
                f"标准答案：{q.get('question_answer', '')}"
            )
        return (
            "以下是学生的当前错题明细，请按知识点归纳共性误区。\n\n"
            + "\n\n".join(blocks)
            + "\n\n涉及的知识点：" + "、".join(known_nodes)
            + "\n\n请根据归纳要求输出误区 JSON。"
        )

    @staticmethod
    def _parse_insights(text: str) -> list[dict[str, Any]]:
        """解析 LLM 输出的归纳 JSON，多层容错；任何异常都降级为空列表"""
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
            logger.warning(f"[MistakeInsightAgent] 无法解析 LLM 输出为 JSON: {text[:200]}...")
            return []

        raw_items = parsed.get("insights")
        if not isinstance(raw_items, list):
            return []

        result: list[dict[str, Any]] = []
        seen_nodes: set[str] = set()
        for item in raw_items:
            if len(result) >= MAX_INSIGHT_NODES:
                break
            if not isinstance(item, dict):
                continue
            node = str(item.get("node_name", "")).strip()
            mistake = str(item.get("mistake", "")).strip()
            if not node or not mistake or node in seen_nodes:
                continue
            seen_nodes.add(node)
            result.append({
                "node_name": node[:128],
                "mistake": mistake[:MISTAKE_MAX_CHARS],
                "suggestion": str(item.get("suggestion", "")).strip()[:SUGGESTION_MAX_CHARS],
            })
        return result


# 便捷函数
async def analyze_mistake_insight(wrong_questions: list[dict[str, str]]) -> list[dict[str, Any]]:
    """从当前错题明细归纳共性误区（便捷函数）

    Returns:
        [{"node_name", "mistake", "suggestion"}]；失败返回空列表
    """
    llm = LLMClient(default_profile=deepseek_profile())
    agent = MistakeInsightAgent(llm_client=llm)
    return await agent.analyze(wrong_questions)
