"""工作台练习的题型与题源约束。新请求和待答修改共用同一套解析。"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

FILL = "Fill_blanks"
CHOICE = "single_choice"
_TYPE_LABELS = {FILL: "填空题", CHOICE: "单选题", "unsupported": "指定题型"}
_FORMATS = re.compile(r"填空题?|单选题?|选择题|程序设计题|编程题|证明题|简答题|判断题")
_REQUEST = re.compile(r"换|改|出|来|给|找|搜|想(?:做|练)|要|不要|试试")
_CHANGE = re.compile(r"换[^。？！?]{0,8}题型|(?:这|那|同|其他|别的|不同)种?题型|不要[^。？！?]{0,8}题型")
_NO_CHOICE = re.compile(r"(?:别|不要|不用|不想)[^。？！?]{0,8}(?:单选|选择题)")
_NO_FILL = re.compile(r"(?:别|不要|不用|不想)[^。？！?]{0,8}填空")
_ONLINE = re.compile(r"联网|上网|网上|在线|站外|外站|外部|原站")
_NO_ONLINE = re.compile(r"(?:别|不要|不用|不)[^。？！?]{0,6}(?:联网|上网|搜索)|只用站内")
_SHORT_ONLINE = re.compile(r"^(?:请|可以|通过|用|帮我|改用|先|那就|还是)*\s*(?:联网|上网|在线|外部|站外|网上)\s*(?:搜索|搜|检索|找题)(?:吧|一下|看看)?[。！!？?]*$")


@dataclass(frozen=True)
class PracticeIntent:
    question_type: str = ""
    change_format: bool = False
    online: bool = False

    def resolve_format(self, previous: str) -> PracticeIntent:
        if not self.change_format or self.question_type:
            return self
        return replace(self, question_type={CHOICE: FILL, FILL: CHOICE}.get(previous, ""))


def question_type_label(question_type: str) -> str:
    return _TYPE_LABELS.get(question_type, "另一种题型")


def practice_intent(message: str, *, waiting: bool = False) -> PracticeIntent | None:
    """识别明说的约束。待答时还允许补充题源的短句。"""
    message = message.strip()
    requested = bool(_REQUEST.search(message))
    question_type = ""
    if requested and (match := _FORMATS.search(message)):
        label = match[0]
        if _NO_CHOICE.search(message) or label.startswith("填空") and not _NO_FILL.search(message):
            question_type = FILL
        elif _NO_FILL.search(message) or label.startswith(("单选", "选择")):
            question_type = CHOICE
        else:
            question_type = "unsupported"
    change = requested and bool(_CHANGE.search(message))
    online = not _NO_ONLINE.search(message) and bool(_ONLINE.search(message))
    if question_type or change or (waiting and online and _SHORT_ONLINE.fullmatch(message)):
        return PracticeIntent(question_type, change, online)
    return None
