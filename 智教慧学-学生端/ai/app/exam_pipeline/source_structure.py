"""扫描卷按原题保留小问和整题计分，模型只提供知识点提示。"""
import re

from app.exam_pipeline.models import ParsedQuestion
from app.exam_pipeline.source_fidelity import split_source_options

_TOP_SECTION = re.compile(r'^[ \t]*#{0,6}[ \t]*(?:\*\*|__)?([一二三四五六七八九十]+)[、.．][ \t]*\S', re.M)
_TOP_NUMBER = re.compile(r'^[ \t]*(\d{1,3})[、.．][ \t]*(?!\d)', re.M)


def _mask_code(text: str) -> str:
    """识别边界时跳过代码中的编号，但输出保留代码原字节。"""
    return re.sub(r'```.*?```', lambda match: re.sub(r'[^\r\n]', ' ', match.group()), text, flags=re.S)


def assemble_source_questions(markdown: str, hints: list[ParsedQuestion]):
    sections = list(_TOP_SECTION.finditer(_mask_code(markdown)))
    if not sections:
        # 不能确定题目边界时沿用既有抽取，不猜编号。
        return hints
    result = []
    paper = 0
    multiple = sum(m.group(1) == '一' for m in sections) > 1
    for index, heading in enumerate(sections):
        if heading.group(1) == '一' or not paper:
            paper += 1
        end = sections[index + 1].start() if index + 1 < len(sections) else len(markdown)
        chunk = markdown[heading.start():end]
        lines = chunk.lstrip().splitlines()
        title = lines[0]
        default = re.search(r'每小题\s*(\d+(?:\.\d+)?)\s*分', title)
        numbers = list(_TOP_NUMBER.finditer(_mask_code(chunk)))
        if not numbers:
            raise ValueError('原卷章节没有可定位题号，请人工核验后重试')
        expected = re.search(r'共\s*(\d+)\s*(?:小)?题', title)
        if expected and len(numbers) != int(expected.group(1)):
            raise ValueError('原卷章节声明题数与可定位题号不一致，请人工核验；不返回缺题结果')
        for position, number in enumerate(numbers):
            block = chunk[number.end():numbers[position + 1].start() if position + 1 < len(numbers) else len(chunk)].strip()
            # 下一套卷的页头/得分表不属于上一题；只认明确的课程标题。
            block = re.split(r'(?m)^\s*(?:20\d{2}\s*数据结构|《数据结构》课程)', block)[0].strip()
            block = re.sub(r'(?:\s*【原卷页：\d+】)+\s*$', '', block).strip()
            pages = sorted({int(v) for v in re.findall(r'【原卷页：(\d+)】', block)})
            preceding = re.findall(r'【原卷页：(\d+)】', markdown[:heading.start() + number.start()])
            if preceding:
                pages = sorted(set(pages + [int(preceding[-1])]))
            block = re.sub(r'【原卷页：\d+】', '', block).strip()
            block = re.sub(r'(?m)^[ \t]*《?数据结构》?试卷第[^\n]*页[^\n]*$', '', block).strip()
            score_text = re.sub(r'^(?:【公式需原图核验[^】]*】\s*)+', '', block)
            score = re.match(r'[（(]\s*(\d+(?:\.\d+)?)\s*分\s*[）)]', score_text)
            value = float(score.group(1)) if score else float(default.group(1)) if default else None
            kind = ('multiple_choice' if re.search(r'多项选择|多选', title) else 'single_choice' if '选择' in title else 'fill_blank' if '填空' in title
                    else 'true_false' if '判断' in title else 'Q_A')
            content, options = split_source_options(block) if kind in ('single_choice', 'multiple_choice') else (block, [])
            declared = re.search(r'(?<!\d)' + number.group(1) + r'题\s*(\d+(?:\.\d+)?)\s*分', title)
            if score and declared and value != float(declared.group(1)):
                content += '\n【原题分值冲突，需原图核验：章节标题与题内分值不同；当前仅记录题内分值】'
            if kind in ('single_choice', 'multiple_choice') and not options:
                content += '\n【选项结构需原图核验：无法可靠分离全部选项】'
            if kind in ('single_choice', 'multiple_choice'):
                stem = split_source_options(block)[0]
                incomplete = (not re.search(r'[?？。．.:：）)]\s*$', stem) or
                              re.search(r'当前\s*rear\s*和\s*front\s*的值\s*\n\s*当|则\s*(?:占\s*)?为\s*[（(]', stem, re.I))
                if incomplete:
                    content += '\n【题干完整性需原图核验：问句或条件可能被裁切，不根据选项猜补】'
            # 文本字符图不能证明原图的连线或箭头位置；仍保留候选供对照。
            drawings = [body for language, body in re.findall(r'```([^\n]*)\n(.*?)```', block, re.S)
                        if language.strip() in ('', 'text')]
            if any(re.search(r'[↑↓↗↘↖↙]|^[ \t]*/[ \t]*\\[ \t]*$', drawing, re.M) for drawing in drawings):
                content += '\n【字符图需原图核验：连线和箭头位置未经确认，不作自动解题依据】'
            labels = re.search(r'(\d+)个字母\s*([a-zA-Z\s，,、]+)组成', block)
            if labels and len(re.findall(r'[a-zA-Z]', labels.group(2))) != int(labels.group(1)):
                content += '\n【原题内容冲突，需原图核验：声明的字母数与列表不一致，不自动删改】'
            if pages:
                content += '\n【原卷页：' + ','.join(map(str, pages)) + '】'
            no = (f'卷{paper}·' if multiple else '') + heading.group(1) + number.group(1)
            scope = (f'卷{paper}·' if multiple else '') + heading.group(1)
            suffix = r'[（(]?' + number.group(1) + r'(?:[）)(（]|$)'
            candidates = [q for q in hints if re.match(re.escape(scope) + suffix, q.no)]
            if not candidates and not multiple and not any(re.match(r'^[一二三四五六七八九十]', q.no) for q in hints):
                candidates = [q for q in hints if re.match(suffix, q.no)]
            if not candidates:
                normalized = lambda value: re.sub(r'[^\w\u4e00-\u9fff]', '', value).casefold()
                source_stem = normalized(block)
                # 模型展平后重编号时，只靠同一大题中的完整题干证据恢复提示。
                candidates = [q for q in hints if len(source_stem) >= 12
                              and re.match(re.escape(scope) + r'[（(]?\d', q.no)
                              and len(normalized(q.content)) >= 12
                              and (normalized(q.content) in source_stem or source_stem in normalized(q.content))]
            # 同一原题拆出的几个小问若提示一致，可以保留；冲突时仍不猜单一知识点。
            values = {q.knowledge_hint.strip() for q in candidates if q.knowledge_hint.strip()}
            result.append(ParsedQuestion(no=no, type=kind, content=content, options=options,
                                         score=value, answer=None,
                                         knowledge_hint=next(iter(values)) if len(values) == 1 else ''))
    if len({q.no for q in result}) != len(result):
        raise ValueError('原卷题号重复且无法区分来源，请拆分上传')
    return result
