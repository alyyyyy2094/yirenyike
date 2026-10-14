"""PDF文字层只用于唯一、逐字符的旁证；不按代码语义补全括号。"""
import re


def compact(text: str):
    positions = [i for i, char in enumerate(text) if not char.isspace() and char not in '{}']
    return ''.join(text[i] for i in positions), positions


def reconcile_code(markdown: str, native: str) -> str:
    """代码除空白及花括号外完全一致且原文唯一时，按本页原文恢复括号。"""
    source, positions = compact(native)

    def restore(match):
        code = match.group(2)
        key, _ = compact(code)
        if len(key) < 60 or 'return' not in code or not re.search(r'\w+\s*\([^\n]*\)', code):
            return match.group(0)
        start = source.find(key)
        if start < 0 or source.find(key, start + 1) >= 0:
            return match.group(0)
        begin, end = positions[start], positions[start + len(key) - 1] + 1
        # 只取紧随代码的原卷闭括号，页尾没有就不补；不跨过页脚或下一题。
        tail = re.match(r'(?:\s*})*', native[end:]).group(0)
        original = native[begin:end] + tail
        if (original.count('{'), original.count('}')) == (code.count('{'), code.count('}')):
            return match.group(0)
        return match.group(1) + original.rstrip() + '\n```'

    return re.sub(r'(^```[^\n]*\n)(.*?)(?:\n```)', restore, markdown, flags=re.M | re.S)


def reconcile_split_word(markdown: str, native: str, next_native: str) -> str:
    """只解除有两页文字层旁证的“下/列”跨页误标，不清除其它未知标记。"""
    if not re.sub(r'\s+', '', next_native).startswith('列'):
        return markdown
    match = re.search(r'([^【】\n]{15,}下)【待核对】(\s*(?:-\d+-)?\s*)$', markdown)
    if not match:
        return markdown
    key = re.sub(r'\s+', '', match.group(1))[-20:]
    if len(key) < 15 or re.sub(r'\s+', '', native).count(key) != 1:
        return markdown
    return markdown[:match.start()] + match.group(1) + match.group(2)


def read_split_continuation(command, image: bytes) -> str:
    """后页没有文字层时，两种本地模式首句一致才提供跨页旁证。"""
    from app.exam_pipeline.alphabet_ocr import alphabet_text
    import subprocess
    try:
        first = re.sub(r'\s+', '', alphabet_text(command, image, 6))
        second = re.sub(r'\s+', '', alphabet_text(command, image, 3))
    except (OSError, TimeoutError, subprocess.SubprocessError):
        return ''
    if first.startswith('列') and len(first) >= 10 and first[:10] == second[:10]:
        return first
    return ''
