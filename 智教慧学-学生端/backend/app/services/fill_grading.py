"""填空确定性等价判分；仅归一答案文本，不处理知识点名字。

等价档位（2026-10-13 A+B）：
- A 档（符号统一）：全角→半角、统一 Unicode 数学符号变体（− – — × ⋅ ÷ √ 等）、去全部空白，
  解决 `2^h - 1` 与 `2^h-1` 这类空格/全角/减号差异；
- B 档（中文数学词转写）：仅当答案里的汉字**全部**属于数学词表时，把自然语言数学表述转成符号
  （`2的h次方减1` → `2^h-1`、`二的h次方减一` → `2^h-1`、`四十` → `40`），避免误改中文概念答案；
- 全程确定性字符串归一：不改大小写、不折叠上标/单位/顺序，不做语义/子串猜测（保持既有纪律）。
"""
import re


TERM_ALIASES = (
    {'后进先出', '后入先出', 'lifo', 'last in first out'},
    {'先进先出', '先入先出', 'fifo', 'first in first out'},
)

# 数学符号变体统一（A 档）：全角字符已由 _to_half_width 处理，这里收敛常见 Unicode 变体
_MINUS_VARIANTS = '−–—―﹣'          # U+2212 减号、U+2013 en dash、U+2014 em dash、U+2015、U+FE63
_MULTIPLY_VARIANTS = '×⋅·∙✕✖⨯∗'   # U+00D7、U+22C5、U+00B7、U+2219、U+2715、U+2716、U+2A2F、U+2217
_DIVIDE_VARIANTS = '÷∕'             # U+00F7、U+2215
_SYMBOL_TABLE = {
    **{ord(ch): '-' for ch in _MINUS_VARIANTS},
    **{ord(ch): '*' for ch in _MULTIPLY_VARIANTS},
    **{ord(ch): '/' for ch in _DIVIDE_VARIANTS},
}

# B 档：中文数字与数学词表。仅当答案里的汉字全部属于本集合时才做中文数学转写，
# 避免误改中文概念答案（如"线性结构"含词表外的"线/结/构"即整体跳过）。
_CN_DIGIT_VALUES = {'零': 0, '一': 1, '二': 2, '三': 3, '四': 4,
                    '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
_CN_MATH_CHARS = set('的次方幂平方立加减去以乘除根号点负正十') | set(_CN_DIGIT_VALUES)
_CN_OPERATOR_WORDS = (
    ('减去', '-'), ('加上', '+'), ('乘以', '*'), ('除以', '/'),
    ('减', '-'), ('加', '+'), ('乘', '*'), ('除', '/'),
    ('负', '-'), ('正', '+'), ('点', '.'),
)


def normalize_answer(value):
    # 只转换全角ASCII和全角空格；不使用NFKC折叠上标/数学字母等有意义符号。
    value = ''.join(chr(ord(c)-0xFEE0) if 0xFF01 <= ord(c) <= 0xFF5E
                    else ' ' if c == '\u3000' else c for c in value)
    return re.sub(r'\s+', ' ', value).strip()


def _to_half_width(value):
    # 只转换全角 ASCII 与全角空格；不折叠上标、数学字母等有意义符号。
    return ''.join(chr(ord(c) - 0xFEE0) if 0xFF01 <= ord(c) <= 0xFF5E
                   else ' ' if c == '\u3000' else c for c in value)


def _cn_run_to_int(run):
    """把一段连续中文数字（0~99，支持"十"）转成整数。"""
    if run in ('十', '一十'):
        return 10
    if '十' in run:
        left, right = run.split('十', 1)
        tens = 1 if left in ('', '一') else _CN_DIGIT_VALUES.get(left[-1], 0)
        units = _CN_DIGIT_VALUES.get(right, 0) if right else 0
        return tens * 10 + units
    digits = [_CN_DIGIT_VALUES.get(ch) for ch in run]
    if any(d is None for d in digits):
        return None
    return int(''.join(str(d) for d in digits))


def _translate_cn_math(value):
    """B 档：自然语言数学表述 -> 符号（仅在汉字全属 _CN_MATH_CHARS 时调用）。"""
    # 幂表述：X的Y次方 / X的Y次幂 / X的平方 / X的立方（Y 允许再含中文数字）
    value = re.sub(
        r'([0-9A-Za-z\u4e00-\u9fff^(]+)的([0-9A-Za-z\u4e00-\u9fff+\-*/^()]+?)(?:次方|次幂)',
        r'\1^\2', value)
    value = re.sub(r'([0-9A-Za-z\u4e00-\u9fff^(]+)的平方', r'\1^2', value)
    value = re.sub(r'([0-9A-Za-z\u4e00-\u9fff^(]+)的立方', r'\1^3', value)
    # 中文数字 -> 阿拉伯数字
    value = re.sub(r'[零一二三四五六七八九十]+',
                   lambda m: str(_cn_run_to_int(m.group(0))), value)
    # 中文运算符词 -> 符号（长词优先，避免"除以"被"除"先拆）
    for word, symbol in _CN_OPERATOR_WORDS:
        value = value.replace(word, symbol)
    return value


def canonicalize(value):
    """答案规范化（A+B 档）：符号统一 + 去全部空白 + 中文数学词转写。

    不改大小写、不折叠上标/单位/顺序；纯中文概念答案（含词表外汉字）只做符号/空白统一。
    """
    if not value:
        return ''
    text = _to_half_width(str(value)).translate(_SYMBOL_TABLE).replace('√', 'sqrt')
    text = re.sub(r'\s+', '', text)
    cn_chars = {ch for ch in text if '\u4e00' <= ch <= '\u9fff'}
    if cn_chars and cn_chars <= _CN_MATH_CHARS:
        text = re.sub(r'\s+', '', _translate_cn_math(text))
    return text


def answers_equivalent(expected, actual, *, case_sensitive=True):
    expected, actual = normalize_answer(expected), normalize_answer(actual)
    if not expected or not actual:
        return False
    if expected == actual:
        return True
    # A+B 档：符号统一/去空白/中文数学词转写后等价（2^h - 1 == 2的h次方减1）
    canonical_expected, canonical_actual = canonicalize(expected), canonicalize(actual)
    if canonical_expected and canonical_expected == canonical_actual:
        return True
    if any(expected.casefold() in group and actual.casefold() in group for group in TERM_ALIASES):
        return True
    return not case_sensitive and expected.casefold() == actual.casefold()


def _concept_answer(expected, actual, accepted, rules, count, index, case_sensitive):
    """匹配完整的简短肯定答句，不按任意包含词推断正确性。"""
    modes = rules.get('match_modes')
    if (isinstance(modes, list) and len(modes) == count
            and all(mode in ('keyword', 'exact') for mode in modes) and modes[index] == 'exact'):
        return False
    configured = rules.get('keyword_answers')
    valid = (isinstance(configured, list) and len(configured) == count
        and all(isinstance(group, list) and len(group) <= 20
                and all(isinstance(word, str) and 0 < len(normalize_answer(word)) <= 80
                        for word in group) for group in configured))
    expected = normalize_answer(expected)
    group = next((group for group in TERM_ALIASES if expected.casefold() in group), None)
    if not (group or re.fullmatch(r'[\u4e00-\u9fff]{1,30}', expected) or (valid and configured[index])):
        return False
    candidates = [normalize_answer(word) for word in accepted if normalize_answer(word)]
    if valid:
        candidates += [normalize_answer(word) for word in configured[index]]
    if group:
        candidates += sorted(group)
    subject = r'(?:栈|队列|数组|链表|该结构|该算法|该排序|这种结构|这种算法|这种排序|它|其)'
    label = r'(?:(?:的)?(?:访问顺序|特点|特性|存储方式))?'
    prefix = rf'(?:(?:{subject}{label})?\s*(?:采用|遵循|使用|属于|是|为|只在|在)(?:的)?(?:是)?\s*)?'
    suffix = r'\s*(?:(?:的)?(?:方式|原则|规则|结构|特性|特点|排序|操作))?[。.!！]?'
    flags = re.IGNORECASE if group or not case_sensitive else 0
    return any(re.fullmatch(prefix + re.escape(word) + suffix, normalize_answer(actual), flags)
               for word in candidates)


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
        if index < len(student) and (any(answers_equivalent(v, student[index],
                case_sensitive=case_sensitive) for v in accepted) or _concept_answer(
                    expected, student[index], accepted, rules, len(blanks), index, case_sensitive)):
            correct += 1
    return round(10.0 * correct / len(blanks), 2)
