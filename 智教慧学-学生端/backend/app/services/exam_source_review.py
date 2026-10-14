"""原页图关系、公式或读数未核准时，不自动生成答案或写入练习题库。"""
import re


def requires_source_review(content: str, options: str = '') -> bool:
    text = (content or '') + '\n' + (options or '')
    marked = re.search(r'需原图核验|待核对|【图\s*\d+\s*[：:]|如(?:下)?图|图\s*\d+\s*所示|^图\s*\d+[^\n]*(?:边|连线)', text, re.M)
    # 第一轮扫描卷未有逐题公式标记；只读识别其既有扫描来源，不回写用户卷。
    legacy_formula = ('扫描原卷自动转录' in text and
                      re.search(r'\$|\\(?:log|frac|sum|sqrt)|[\^⁰¹²³⁴⁵⁶⁷⁸⁹₀-₉]|\blog\b|对数|时间复杂度', text))
    return bool(marked or legacy_formula)
