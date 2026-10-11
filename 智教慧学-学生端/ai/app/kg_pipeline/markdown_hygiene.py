"""合并输入的 Markdown 净化（改善项 1 延伸，2026-10-11 用户实测反馈）。

视频笔记的自动生成物对知识图谱是纯杂质：头部「> 来源：…」引用块、文档标题
（H1 分P名）、「## 目录」块会被抽取成多余节点，章节标题里的时间戳跳转链接
`[00:00](url)` 会原样进入节点名与描述。本模块在合并入口（/kg/merge/upload）
对文本类输入做确定性清洗——只清洗待抽取的临时文件，笔记原文
（video_notes.markdown）、存档与前端预览/下载不受影响。规则只认项目内代码
生成的确定格式（video_pipeline 的笔记头/目录块、Content/Screenshot 标记
替换出的时间戳链接），不做任何内容改写。
"""
import re

# 时间戳跳转链接：[mm:ss](url) / [h:mm:ss](url)（video_pipeline 标记替换的产物，
# 分钟位允许 1~3 位覆盖长视频）；链接文字恰为时间戳才剥离，普通链接不碰
_TIMESTAMP_LINK = re.compile(r"\[\d{1,3}:[0-5]\d(?::[0-5]\d)?\]\([^)]*\)")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_TRAILING_SPACES = re.compile(r"[ \t]+$", re.MULTILINE)
_MULTI_BLANK = re.compile(r"\n{3,}")

_TOC_TITLES = ("目录", "TOC", "toc")


def strip_source_header(text: str) -> tuple[str, bool]:
    """剥掉视频笔记头部「> 来源：…」引用块（URL/UP主/时长是元数据不是知识点）。

    从文档开头扫描（跳过空行与标题行——笔记头常在 H1 分P标题之后），首个其他
    内容行若是「> 来源：」开头的 blockquote 则剥掉——note_generator 笔记头的
    确定格式；正文中的普通引用块不动。
    """
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith(">") and stripped.lstrip(">").lstrip("　 \t").startswith("来源："):
            return "".join(lines[:i] + lines[i + 1:]), True
        break  # 首个实质内容行不是来源引用头：无笔记头可剥
    return text, False


def strip_document_title(text: str) -> tuple[str, bool]:
    """剥掉文档标题（首个一级标题）——合并场景中标题是元数据不是知识点。

    视频笔记的 H1 是分P/视频标题（常带 B 站分集序号前缀，如「31_3.1.4 树的
    定义和术语」），一般笔记的 H1 是文件标题——都会被抽成多余的章节节点；
    章节结构由二级及以下标题承载（浮动章节按 BGE 语义挂载进基准章节树），
    标题信息已随 source_name 存档。只剥第一个 H1，其余标题不动。
    """
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        m = _HEADING.match(line.rstrip("\r\n"))
        if not m:
            continue
        if len(m.group(1)) == 1:
            return "".join(lines[:i] + lines[i + 1:]), True
        return text, False  # 第一个标题不是 H1：无文档标题可剥
    return text, False


def strip_toc_block(text: str) -> tuple[str, bool]:
    """删掉「目录」标题及其下属块（目录对图谱是无意义章节，还会遮蔽真实结构）。

    只匹配标题文字恰为「目录/TOC」的标题行，向下删到下一个不高于该层级的
    标题为止（目录条目列表与更低层级标题一并清除）；其余标题原样保留。
    """
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    removed = False
    i = 0
    while i < len(lines):
        m = _HEADING.match(lines[i].rstrip("\r\n"))
        if m and m.group(2).strip() in _TOC_TITLES:
            level = len(m.group(1))
            removed = True
            i += 1
            while i < len(lines):
                m2 = _HEADING.match(lines[i].rstrip("\r\n"))
                if m2 and len(m2.group(1)) <= level:
                    break
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return "".join(out), removed


def strip_timestamp_links(text: str) -> tuple[str, int]:
    """剥掉 [mm:ss](url) 时间戳跳转链接（标题与正文一律清洗），返回（文本, 剥离数）"""
    hits = _TIMESTAMP_LINK.findall(text)
    if not hits:
        return text, 0
    text = _TIMESTAMP_LINK.sub("", text)
    # 链接剥离后标题/行尾会留空格，顺手收掉（纯空白修饰，不改内容）
    return _TRAILING_SPACES.sub("", text), len(hits)


def sanitize_markdown_for_merge(text: str) -> dict:
    """净化入口：{"text", "header_removed", "title_removed", "toc_removed",
    "links_stripped"}——调用方以 text 落盘"""
    text, header_removed = strip_source_header(text)
    text, title_removed = strip_document_title(text)
    text, toc_removed = strip_toc_block(text)
    text, links_stripped = strip_timestamp_links(text)
    text = _MULTI_BLANK.sub("\n\n", text)
    return {
        "text": text,
        "header_removed": header_removed,
        "title_removed": title_removed,
        "toc_removed": toc_removed,
        "links_stripped": links_stripped,
    }
