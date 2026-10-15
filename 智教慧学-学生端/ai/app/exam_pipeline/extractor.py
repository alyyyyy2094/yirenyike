"""LLM 试卷拆题器

照 KGExtractor 的模式：专用 profile（复用 KG flash 档 KG_MODEL_*，拆题与图谱
抽取同属结构化抽取任务）、temperature 0.1、prompts/ 目录式 prompt 管理；
JSON 容错直接复用 kg_pipeline.extraction 的三级恢复（剥代码块 → 修 JSON →
正则抢救），避免重复实现第二套解析逻辑。
"""
import json
import logging
import os
import re
from typing import Optional

from app.config import settings
from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import ModelProfile
from app.exam_pipeline.models import ParsedQuestion
from app.kg_pipeline.extraction import (
    LlmExtractionError,
    _kg_extraction_profile,
    _parse_llm_json_response,
)

logger = logging.getLogger(__name__)

PROMPT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts")

# 整卷单次调用的文本上限：超出说明不是单人试卷量级（正常 2~5k 字），
# 截断会静默丢题，宁可诚实失败让用户拆分上传
MAX_PAPER_TEXT_LENGTH = 15000

# LLM 输出的中文题型 → 题库五题型码（对齐 questions 表；解答类归 Q_A）
_QUESTION_TYPE_MAP = {
    "单选": "single_choice",
    "单选题": "single_choice",
    "单项选择": "single_choice",
    "多选": "multiple_choice",
    "多选题": "multiple_choice",
    "多项选择": "multiple_choice",
    "判断": "true_false",
    "判断题": "true_false",
    "填空": "fill_blank",
    "填空题": "fill_blank",
    "简答": "Q_A",
    "简答题": "Q_A",
    "简答/问答": "Q_A",
    "名词解释": "Q_A",
    "问答": "Q_A",
    "论述": "Q_A",
    "综合应用": "Q_A",
    "计算": "Q_A",
    "算法设计": "Q_A",
    "应用": "Q_A",
    "分析": "Q_A",
}

# 教材习题号引用标记（如 "(12-A1)"、"（7-B2)"——原卷引用教材题号的痕迹）：
# 窄模式必须含"数字-字母+数字"成分（纯数字如 "(100-1)" 可能是语义内容，不碰）
_EXERCISE_REF_PATTERN = re.compile(r"\s*[（(]\s*\d{1,3}\s*[-–—]\s*[A-Za-z]\d{0,2}\s*[)）]\s*")


def sanitize_paper_text(text: str) -> str:
    """题面确定性净化（卷题入库规范清理立项 M1）：剥教材习题号引用标记 + 收拾空白。

    只办正则可判定的项；口语措辞规范化交拆题 prompt 约束（语义级改写不入规则层）。
    语义性括号（如"(7B3)"删除键值清单）不含连字号码型，天然不命中。
    标记两侧空格一并吞掉（中文卷面不留空隙），连续空白再收拾。
    """
    cleaned = _EXERCISE_REF_PATTERN.sub("", text)
    return re.sub(r"\s{2,}", " ", cleaned).strip()



def _load_prompt(filename: str = "paper_extraction.txt") -> str:
    path = os.path.join(PROMPT_DIR, filename)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def map_question_type(raw: str | None) -> str:
    """LLM 输出的题型词归一到题库题型码；未识别返回 unknown"""
    if not raw:
        return "unknown"
    key = str(raw).strip()
    if key in _QUESTION_TYPE_MAP:
        return _QUESTION_TYPE_MAP[key]
    # 宽松兜底：包含式匹配（如"单项选择题"含"单项选择"）
    for vocab, code in _QUESTION_TYPE_MAP.items():
        if vocab in key:
            return code
    return "unknown"


class PaperExtractionError(Exception):
    """试卷拆题失败（LLM 调用失败或输出无法解析）"""


class PaperExtractor:
    """把整卷 markdown 拆成结构化题目列表"""

    def __init__(
        self,
        llm_client: Optional[LLMClient] = None,
        profile: Optional[ModelProfile] = None,
        custom_prompt: Optional[str] = None,
    ):
        self.llm = llm_client or LLMClient()
        # 复用 KG 抽取的 flash 档（不新增配置组；拆题与图谱抽取同为廉价结构化任务）
        self.profile = profile or _kg_extraction_profile()
        self.system_prompt = custom_prompt or _load_prompt()

    async def extract(self, markdown_text: str) -> list[ParsedQuestion]:
        """按大题分批，避免整卷JSON被模型输出上限截断。任一批失败则整卷失败。"""
        if len(markdown_text)>MAX_PAPER_TEXT_LENGTH:
            raise PaperExtractionError("试卷文本过长，请拆分上传")
        from app.exam_pipeline.source_structure import _TOP_SECTION, _mask_code, normalize_source_layout
        markdown_text=normalize_source_layout(markdown_text)
        headings=list(_TOP_SECTION.finditer(_mask_code(markdown_text)))
        if len(headings)<2:
            return await self._extract_section(markdown_text)
        questions=[]
        multiple=sum(h.group(1)=='一' for h in headings)>1
        paper=0
        for index,heading in enumerate(headings):
            if heading.group(1)=='一' or not paper:
                paper+=1
            scope=(f'卷{paper}·' if multiple else '')+heading.group(1)
            chunk=markdown_text[heading.start():headings[index+1].start() if index+1<len(headings) else len(markdown_text)]
            batch=await self._extract_section(chunk)
            for question in batch:
                if re.match(r"^\d",question.no):
                    question.no=scope+question.no
                elif multiple and question.no.startswith(heading.group(1)):
                    question.no=f'卷{paper}·'+question.no
            questions.extend(batch)
        return questions

    async def _extract_section(self, markdown_text: str) -> list[ParsedQuestion]:
        """整卷单次调用拆题；输出无法修复时抛 PaperExtractionError"""
        text = markdown_text.strip()
        if not text:
            raise PaperExtractionError("试卷文本为空")
        if len(text) > MAX_PAPER_TEXT_LENGTH:
            raise PaperExtractionError(
                f"试卷文本过长（{len(text)} 字符 > {MAX_PAPER_TEXT_LENGTH}），请拆分后分份上传"
            )

        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": text},
        ]
        try:
            resp = await self.llm.chat(messages, temperature=0.1, profile=self.profile,
                                       response_format={"type": "json_object"})
        except Exception as e:
            raise PaperExtractionError(f"LLM call failed: {e}") from e

        raw = resp.content or ""
        # 模型可能把LaTeX的\log等直接放入JSON字符串；只补JSON非法转义，仍复用统一解析器。
        raw = re.sub(r'(?<!\\)\\(?!["\\/bfnrtu])', r'\\\\', raw)
        try:
            try:
                data = json.loads(raw)
            except (json.JSONDecodeError, ValueError):
                data = _parse_llm_json_response(raw)
        except (json.JSONDecodeError, ValueError) as e:
            from pathlib import Path
            import uuid
            output=Path(settings.OCR_OUTPUT_DIR)
            output.mkdir(parents=True,exist_ok=True)
            (output/('exam-invalid-'+uuid.uuid4().hex+'.txt')).write_text(raw,encoding='utf-8')
            logger.error(f"[Exam] Failed to parse extraction response: {raw[:200]}")
            raise PaperExtractionError(f"JSON parse failed: {e}") from e

        items = data.get("questions")
        if not isinstance(items, list) or not items:
            raise PaperExtractionError("拆题结果为空（未找到 questions 数组）")

        questions: list[ParsedQuestion] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            no = str(item.get("no", "")).strip()
            content = str(item.get("content", "")).strip()
            if not no or not content:
                continue  # 缺题号或缺题干的行无法使用，跳过
            score = item.get("score")
            if not isinstance(score, (int, float)) or score <= 0:
                score = None
            options_raw = item.get("options")
            options = (
                [sanitize_paper_text(str(o)) for o in options_raw if str(o).strip()]
                if isinstance(options_raw, list)
                else []
            )
            answer = item.get("answer")
            # 难度由拆题 LLM 按内容给出（1~5）；非整数或越界一律丢弃→入库回退题型默认档
            diff_raw = item.get("difficulty")
            difficulty = None
            if isinstance(diff_raw, bool):
                difficulty = None
            elif isinstance(diff_raw, (int, float)):
                difficulty = int(diff_raw)
            elif isinstance(diff_raw, str) and diff_raw.strip().isdigit():
                difficulty = int(diff_raw.strip())
            if difficulty is not None and not 1 <= difficulty <= 5:
                difficulty = None
            questions.append(
                ParsedQuestion(
                    no=no,
                    type=map_question_type(item.get("type")),
                    content=sanitize_paper_text(content),
                    options=options,
                    score=float(score) if score is not None else None,
                    answer=str(answer).strip() if answer else None,
                    knowledge_hint=str(item.get("knowledge_hint", "") or "").strip(),
                    difficulty=difficulty,
                )
            )
        if not questions:
            raise PaperExtractionError("拆题结果无有效题目（全部缺题号或题干）")
        logger.info(f"[Exam] Extracted {len(questions)} questions from paper")
        from app.exam_pipeline.source_fidelity import preserve_source
        return preserve_source(questions, text)
