"""题库选项质量 lint（卷题入库规范清理立项 M2，2026-10-12）。

确定性可判定的题面质量问题检查，只报告不拦截——确认制人工是最终裁决：
  1. 教材习题号标记残留（"(12-A1)" 形态，窄模式同 ai 侧 sanitize_paper_text 口径）；
  2. 答案选项内嵌解释性括号（正确答案带"（…）"解释而多数兄弟选项是裸值——选项形状泄底）；
  3. 数值等价重复选项（单选：纯数量短语（数字+可选量词）等值——判分歧义；
     只对纯数量形态生效，含运算符/函数记号的公式选项不参与，避免 "n(n-1)/2" 类假阳性）。

两个入库口共用：试卷 pending_confirm 详情（GET /exam/papers/{id}，确认面板标黄数据源）
与 AI 出题入库（POST /practice/questions/ingest，响应 warnings 透出）。
"""
from __future__ import annotations

import re

# 与 ai/app/exam_pipeline/extractor.py 的 _EXERCISE_REF_PATTERN 同口径（禁第二套判定）
_EXERCISE_REF = re.compile(r"[（(]\s*\d{1,3}\s*[-–—]\s*[A-Za-z]\d{0,2}\s*[)）]")
# 任意非空括号段（计数用——风格一致的公式选项如 O(n)/O(logn) 全带括号，不应告警）
_PAREN_ANY = re.compile(r"[（(][^（）()]+[）)]")
# 解释性括号摘录：优先最外层嵌套（"（⌈log₂(100+1)⌉）"），退内层
_PAREN_OUTER = re.compile(r"[（(][^（）()]*[（(][^（）()]*[）)][^（）()]*[）)]")
_PAREN_INNER = re.compile(r"[（(][^（）()]{3,}[）)]")
# 纯数量短语：可选约数前缀 + 数字 + 可选量词（公式/表达式一律不算）
_PURE_QUANTITY = re.compile(r"^\s*[约≈]?\d+(?:\.\d+)?\s*(?:层|个|趟|次|条|位|种|棵)?\s*$")
_OPTION_PREFIX = re.compile(r"^\s*([A-D])[\.、、]?\s*(.*)$", re.S)


def _excerpt_paren(option: str) -> str | None:
    m = _PAREN_OUTER.search(option) or _PAREN_INNER.search(option)
    return m.group(0) if m else None


def _strip_option_prefix(option: str) -> str:
    m = _OPTION_PREFIX.match(option or "")
    return (m.group(2) if m else (option or "")).strip()


def lint_question(
    question_type: str,
    description: str,
    options: list[str] | None,
    answer: str | None,
) -> list[str]:
    """返回人类可读的规范提醒清单（无问题返回空列表）。选项规则仅对选择题生效。"""
    warnings: list[str] = []
    # 1. 教材习题号标记残留（题干必查，跨题型）
    if _EXERCISE_REF.search(description or ""):
        warnings.append("疑似教材习题号标记残留（如 (12-A1)），建议删除")
    if question_type not in ("single_choice", "multiple_choice"):
        return warnings
    opts = [str(o) for o in (options or []) if str(o).strip()]
    if any(_EXERCISE_REF.search(o) for o in opts):
        if not warnings:
            warnings.append("疑似教材习题号标记残留（如 (12-A1)），建议删除")

    # 2. 答案选项内嵌解释性括号/推导等式（兄弟选项多为裸值时 = 选项形状泄底；
    #    计数口径宽松——风格一致的公式选项如 O(n)/O(logn) 全带括号则不触发；
    #    等式规则针对无括号的推导形态如 "⌈3/2⌉−1 = 1 个"）
    letters = {ch for ch in (answer or "").upper() if ch.isalpha()}
    n_paren = sum(1 for o in opts if _PAREN_ANY.search(o))
    bare_quantity = sum(1 for o in opts if _PURE_QUANTITY.match(_strip_option_prefix(o)))
    answer_idx = {
        i for i, o in enumerate(opts)
        if (m := _OPTION_PREFIX.match(o)) and m.group(1).upper() in letters
    } if letters else set()
    for i in answer_idx:
        if i >= len(opts):
            continue
        hit = _excerpt_paren(opts[i])
        if hit and n_paren <= max(1, len(opts) // 2):
            warnings.append(f"答案选项内嵌解释性括号「{hit}」（选项形状泄底，解释应放解析）")
            break
        if "=" in opts[i] and bare_quantity >= max(1, len(opts) // 2):
            warnings.append(f"答案选项内嵌推导等式「{_strip_option_prefix(opts[i])}」（选项形状泄底，推导应放解析）")
            break

    # 3. 数值等价重复选项（单选；纯数量形态才判等价，公式不参与）
    if question_type == "single_choice":
        seen: dict[str, str] = {}
        for o in opts:
            body = _strip_option_prefix(o)
            m = _PURE_QUANTITY.match(body)
            if not m:
                continue
            key = re.sub(r"\s", "", body)
            if key in seen:
                warnings.append(f"选项数值等价重复：「{seen[key]}」与「{o.strip()}」（判分歧义）")
                break
            seen[key] = o.strip()
    return warnings
