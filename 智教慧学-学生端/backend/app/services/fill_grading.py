"""填空确定性等价判分；仅归一答案文本，不处理知识点名字。"""
import re


TERM_ALIASES = (
    {'后进先出', '后入先出', 'lifo', 'last in first out'},
    {'先进先出', '先入先出', 'fifo', 'first in first out'},
)


def normalize_answer(value):
    # 只转换全角ASCII和全角空格；不使用NFKC折叠上标/数学字母等有意义符号。
    value = ''.join(chr(ord(c)-0xFEE0) if 0xFF01 <= ord(c) <= 0xFF5E
                    else ' ' if c == '\u3000' else c for c in value)
    return re.sub(r'\s+', ' ', value).strip()


def answers_equivalent(expected, actual, *, case_sensitive=True):
    expected, actual = normalize_answer(expected), normalize_answer(actual)
    if not expected or not actual:
        return False
    if expected == actual:
        return True
    if any(expected.casefold() in group and actual.casefold() in group for group in TERM_ALIASES):
        return True
    return not case_sensitive and expected.casefold() == actual.casefold()


def score_fill(answer, submitted, options=None):
    blanks = answer.split(',')
    if any(not normalize_answer(blank) for blank in blanks):
        raise ValueError('填空题标准答案包含空项，需先修正题库')
    rules = options if isinstance(options, dict) else {}
    variants = rules.get('accepted_answers', [])
    # 非法配置不扩大判分范围；标准答案始终有效，逐空配置须与空数一致。
    valid_variants = (isinstance(variants, list) and len(variants) == len(blanks)
        and all(isinstance(group, list) and len(group) <= 20
                and all(isinstance(v, str) and 0 < len(v) <= 400 for v in group) for group in variants))
    case_sensitive = rules.get('case_sensitive') is not False
    student = submitted.split(',')
    if len(student) > len(blanks):
        return 0.0  # 多余答案不能被静默截掉后判满分。
    correct = 0
    for index, expected in enumerate(blanks):
        accepted = [expected] + (variants[index] if valid_variants else [])
        if index < len(student) and any(answers_equivalent(v, student[index],
                case_sensitive=case_sensitive) for v in accepted):
            correct += 1
    return round(10.0 * correct / len(blanks), 2)
