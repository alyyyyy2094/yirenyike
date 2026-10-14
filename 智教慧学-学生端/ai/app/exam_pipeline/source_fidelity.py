"""按原卷题号保留条件：拆题可以分小问，不能静默修改数字或丢共同题干。"""
import re

_SECTION = re.compile(r"^\s*#{0,6}\s*([一二三四五六七八九十]+)[、.．]\s*\S", re.M)
_NUMBER = re.compile(r"^\s*(\d{1,3})[、.．]\s*(?!\d)", re.M)
_OPTION = re.compile(r"(?:^|(?<=\s)|(?<=[）)]))([A-D])(?:[ \t]*[.．][ \t]*|[ \t]+)|^[ \t]*([A-D])、[ \t]*",re.M)


def split_source_options(block: str):
    """共同矩阵、表格等不属于最后一个选项；不匹配行中顶点 D、。"""
    matches = list(_OPTION.finditer(block))
    if [m.group(1) or m.group(2) for m in matches] != list('ABCD'):
        return block, []
    tail_start = matches[-1].end()
    tail = re.search(r'\n\s*\n|\n(?=\s*(?:\$\$|```|\||【图))', block[tail_start:])
    end = tail_start + tail.start() if tail else len(block)
    options = [block[m.start():matches[i + 1].start() if i < 3 else end].strip()
               for i, m in enumerate(matches)]
    content = block[:matches[0].start()].strip()
    if block[end:].strip():
        content += '\n\n' + block[end:].strip()
    return content, options


def source_blocks(markdown: str) -> dict[tuple[str, str], str]:
    markdown='\n'.join(line for line in markdown.splitlines()
                       if not re.match(r'^\s*[*#\s]*(?:数据结构试卷第.*页|以下是.*转录.*[:：]|温馨提示：所有答案并非官方)',line)
                       and line.strip() != '---')
    sections = list(_SECTION.finditer(markdown))
    spans = [(m.group(1), m.end(), sections[i+1].start() if i+1 < len(sections) else len(markdown))
             for i,m in enumerate(sections)] or [("", 0, len(markdown))]
    result = {}
    for section,start,end in spans:
        body = markdown[start:end]
        numbers = list(_NUMBER.finditer(body))
        for i,m in enumerate(numbers):
            block = body[m.end():numbers[i+1].start() if i+1 < len(numbers) else len(body)].strip()
            result[(section,m.group(1))] = block
    return result


def preserve_source(questions, markdown: str):
    blocks = source_blocks(markdown)
    for question in questions:
        no = re.fullmatch(r"([一二三四五六七八九十]*)(?:[、.．])?[（(]?(\d+)[）)]?(?:[（(]\d+[）)])?", question.no)
        if not no:
            continue
        section,number = no.groups()
        normalized=lambda value: re.sub(r'[^\w\u4e00-\u9fff]','',value).casefold()
        stem=normalized(question.content)
        # 模型可能把四1(2)编号成四(2)；题干唯一完整命中时优先以原文定位，防拿错共享条件。
        matches=[value for (group,_),value in blocks.items()
                 if (not section or group==section) and len(stem)>=10 and stem in normalized(value)]
        if len(matches)==1:
            block=matches[0]
        else:
            hint=normalized(question.knowledge_hint)
            hinted=[value for (group,_),value in blocks.items()
                    if section and group==section and len(hint)>=4 and hint in normalized(value)]
            block=hinted[0] if len(hinted)==1 else blocks.get((section,number))
            # 单括号可能是模型展平后的小问序号，无原文证据时不据它覆盖为另一道题。
            if len(hinted)!=1 and re.fullmatch(r'[一二三四五六七八九十]+[（(]\d+[）)]',question.no):
                block=None
        # 无中文章节前缀时只允许第一节或唯一候选；不猜跨章同号。
        if block is None and not section:
            first_section = next(iter(blocks), ("", ""))[0]
            block = blocks.get((first_section,number))
        if not block:
            continue
        content, options = split_source_options(block)
        if options and question.type in ("single_choice", "multiple_choice"):
            question.content = content
            question.options = options
        else:
            # 子问保留整道原题条件，包含共同矩阵/频率/图关系；不由规则猜拆其语义。
            question.content = block
    return questions
