"""AI 出题生成器 — LLM 产草稿 + 服务端确定性净化（防幻觉纪律）

设计要点（docs/plans/一人一课-题库覆盖缺口分析.md 与 视频笔记消费深化 共用组件）：
- 复用 KG 抽取 flash 档（_kg_extraction_profile，不新增配置组——与试卷拆题同先例）；
- 题型五码 + 答案格式对齐判分口径（与 /exam/answers 的 _ANSWER_TYPE_HINT 同源），
  否则入库后 /practice/submit 直接 ValueError；
- 净化是确定性的（不靠模型自觉）：题型归一白名单、选项/答案一致性校验、
  难度 clamp、字段截断——不合格草稿整题丢弃（宁可少一道，不出坏题）；
- 解析容错走 kg_pipeline 的 _parse_llm_json_response 三级容错；
- LLM 失败/解析失败安静降级空列表（调用方明牌"生成失败可重试"）。
"""
import logging
import re

from app.config import settings
from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import ModelProfile
from app.kg_pipeline.extraction import _kg_extraction_profile, _parse_llm_json_response

logger = logging.getLogger(__name__)

# 与 exam_pipeline 的 MAX_PAPER_TEXT_LENGTH 同口径：超长截断（单次调用预算内）
MAX_CONTENT_LENGTH = 15000
MAX_QUESTIONS = 8
MAX_DESC_LENGTH = 800
MAX_ANSWER_LENGTH = 400
MAX_OPTION_LENGTH = 200

VALID_TYPES = {"single_choice", "multiple_choice", "true_false", "fill_blank", "Q_A"}
# 中文题型词兜底归一（LLM 未按五码输出时的第二道防线；对齐 exam_pipeline._QUESTION_TYPE_MAP 的宽松口径）
_TYPE_FALLBACK = [
    ("单选", "single_choice"), ("单项", "single_choice"),
    ("多选", "multiple_choice"),
    ("判断", "true_false"),
    ("填空", "fill_blank"),
]
DEFAULT_DIFFICULTY = {"true_false": 1, "single_choice": 2, "multiple_choice": 2, "fill_blank": 2, "Q_A": 3}

QUESTION_GEN_SYSTEM_PROMPT = """你是数据结构单科的出题老师，根据给定的学习内容出练习题。

要求：
1. 只出给定内容范围内的题，不发明内容外的概念；每道题聚焦一个知识点。
2. question_type 只能取：single_choice（单选）/ multiple_choice（多选）/ true_false（判断）/ fill_blank（填空）/ Q_A（简答）。
3. 选项格式：单选/多选给 4 个选项，question_options 为字符串数组且每项带字母前缀（如 "A. 进栈出栈"）；其他题型 question_options 为 null。
4. question_answer 格式（判分口径，必须严格遵守）：
   - single_choice：只输出正确选项字母（如 "B"）
   - multiple_choice：只输出所有正确选项字母，单个空格分隔（如 "A C"）
   - true_false：只输出小写 true 或 false
   - fill_blank：按空给答案，多个空用英文逗号分隔（如 "栈顶,先进后出"）
   - Q_A：要点式参考答案（150 字以内）
5. question_difficulty 取 1~5 整数（1 最易）；question_explanation 给一句解析（可空）。
6. kg_node_name：从内容中挑一个真实出现的数据结构术语作为知识点挂结名（不要发明术语）。

只输出一个 JSON 对象，不要任何解释或 markdown 标记，格式：
{"questions": [{"question_type": "...", "question_description": "...", "question_options": null, "question_answer": "...", "question_explanation": "...", "kg_node_name": "...", "question_difficulty": 2}]}"""


class QuestionGenerator:
    def __init__(self, llm_client: LLMClient, profile: ModelProfile | None = None):
        self.llm = llm_client
        self.profile = profile or _kg_extraction_profile()

    async def generate(self, content: str, count: int = 5) -> list[dict]:
        content = (content or "").strip()
        if len(content) < 50:
            return []
        count = max(1, min(count, MAX_QUESTIONS))
        if len(content) > MAX_CONTENT_LENGTH:
            content = content[:MAX_CONTENT_LENGTH]
        messages = [
            {"role": "system", "content": QUESTION_GEN_SYSTEM_PROMPT},
            {"role": "user", "content": f"请根据以下内容出 {count} 道题：\n\n{content}"},
        ]
        try:
            response = await self.llm.chat(
                messages, temperature=0.3, profile=self.profile,
                response_format={"type": "json_object"},
            )
            data = _parse_llm_json_response(response.content)
        except Exception as exc:
            logger.warning("[QuestionGen] 生成失败，安静降级空草稿: %s", exc)
            return []
        drafts = self._sanitize(data.get("questions") if isinstance(data, dict) else None, count)
        return drafts

    def _sanitize(self, raw_questions, count: int) -> list[dict]:
        """确定性净化：白名单外/选项答案不一致/空题干的草稿整题丢弃"""
        if not isinstance(raw_questions, list):
            return []
        drafts: list[dict] = []
        for raw in raw_questions[: count * 3]:  # 超额候选允许净化淘汰后仍凑满 count
            if not isinstance(raw, dict):
                continue
            qtype = self._normalize_type(raw.get("question_type"))
            description = str(raw.get("question_description") or "").strip()
            answer = str(raw.get("question_answer") or "").strip()
            if qtype not in VALID_TYPES or not description or not answer:
                continue
            options = raw.get("question_options")
            if qtype in ("single_choice", "multiple_choice"):
                options = self._clean_options(options)
                if not options or not self._answer_in_options(qtype, answer, options):
                    continue
            else:
                options = None
            if qtype == "true_false" and answer.casefold() not in ("true", "false"):
                continue
            try:
                difficulty = int(raw.get("question_difficulty") or DEFAULT_DIFFICULTY[qtype])
            except (TypeError, ValueError):
                difficulty = DEFAULT_DIFFICULTY[qtype]
            drafts.append({
                "question_type": qtype,
                "question_description": description[:MAX_DESC_LENGTH],
                "question_options": options,
                "question_answer": answer[:MAX_ANSWER_LENGTH],
                "question_explanation": (str(raw.get("question_explanation") or "").strip() or None),
                "kg_node_name": (str(raw.get("kg_node_name") or "").strip()[:128] or None),
                "question_difficulty": max(1, min(difficulty, 5)),
            })
            if len(drafts) >= count:
                break
        return drafts

    @staticmethod
    def _normalize_type(raw) -> str:
        text = str(raw or "").strip()
        if text in VALID_TYPES:
            return text
        for keyword, qtype in _TYPE_FALLBACK:
            if keyword in text:
                return qtype
        if "问答" in text or "简答" in text or text in ("Q&A", "qa"):
            return "Q_A"
        return text

    @staticmethod
    def _clean_options(raw) -> list[str] | None:
        if not isinstance(raw, list):
            return None
        options = [str(o).strip()[:MAX_OPTION_LENGTH] for o in raw if str(o).strip()]
        return options if len(options) >= 2 else None

    @staticmethod
    def _answer_in_options(qtype: str, answer: str, options: list[str]) -> bool:
        """答案字母必须能在选项前缀里找到（"B" ↔ "B. xxx"），防答案悬空"""
        letters = set(re.findall(r"[A-Za-z]", answer.upper()))
        if not letters:
            return False
        option_letters = {
            m.group(1)
            for o in options
            for m in [re.match(r"\s*([A-Za-z])[\.、]?", o)]
            if m
        }
        return letters <= option_letters


async def generate_questions(content: str, count: int = 5) -> list[dict]:
    """模块级便捷函数（路由层只 import 这个）"""
    generator = QuestionGenerator(LLMClient(default_profile=_kg_extraction_profile()))
    return await generator.generate(content, count)
