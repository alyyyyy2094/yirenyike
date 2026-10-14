"""原页图关系、公式或读数未核准时，不自动生成答案或写入练习题库。"""
import re
import hashlib
import json


def source_fingerprint(question) -> str:
    """仅绑定题型、完整题干和选项，不把改挂/改答案误当题面核验。"""
    payload = [question.question_type, question.content, question.options or None]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode('utf-8')).hexdigest()


def source_reviewed(question) -> bool:
    return getattr(question, 'source_review_hash', None) == source_fingerprint(question)


def question_requires_review(question) -> bool:
    # 空串是人工保存但未确认的草稿；删掉文字警告也不能解除守卫。
    return (getattr(question, 'source_review_hash', None) is not None or
            requires_source_review(question.content, question.options)) and not source_reviewed(question)


def requires_source_review(content: str, options: str = '') -> bool:
    text = (content or '') + '\n' + (options or '')
    marked = re.search(r'需原图核验|待核对|【图\s*\d+\s*[：:]|如(?:下)?图|图\s*\d+\s*所示|^图\s*\d+[^\n]*(?:边|连线)', text, re.M)
    # 第一轮扫描卷未有逐题公式标记；只读识别其既有扫描来源，不回写用户卷。
    legacy_formula = ('扫描原卷自动转录' in text and
                      re.search(r'\$|\\(?:log|frac|sum|sqrt)|[\^⁰¹²³⁴⁵⁶⁷⁸⁹₀-₉]|\blog\b', text))
    return bool(marked or legacy_formula)
