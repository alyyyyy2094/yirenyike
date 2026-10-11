"""合并输入 Markdown 净化（markdown_hygiene）回归

背景（2026-10-11 用户实测反馈）：视频笔记合并进图谱产生杂质——「## 目录」
被抽成 Chapter 节点、章节标题里的时间戳跳转链接 [00:00](url) 原样进入节点名。

覆盖：
- strip_source_header：头部「> 来源：…」笔记头引用块剥离，正文引用块不动；
- strip_document_title：首个 H1 文档标题（视频分P名）剥离，其余标题不动；
- strip_toc_block：目录块整块删除（条目列表 + 更低层级标题），其余标题不动；
- strip_timestamp_links：mm:ss 与 h:mm:ss 两种形态剥离、普通链接不碰、行尾空格收拾；
- sanitize_markdown_for_merge：统计数字正确、连续空行收敛、空输入安全。

纯函数测试，无 IO、无 LLM、无数据库。
"""
from app.kg_pipeline.markdown_hygiene import (
    sanitize_markdown_for_merge,
    strip_document_title,
    strip_source_header,
    strip_timestamp_links,
    strip_toc_block,
)

# 视频笔记真实形态的样例：H1 分P标题 → 头部引用块 → 目录块 → 带时间戳链接的正文
_NOTE = """# 31_3.1.4 树的定义和术语

> 来源：BV1H4411N7o

## 目录

- [树的定义](#树的定义)
- [子树的划分示例](#子树的划分示例)
- [树与非树](#树与非树)

## 树的定义 [00:00](https://www.bilibili.com/video/BV1H4411N7o?p=1&t=0)

树的定义正文。

### 树的相关术语 [00:45](https://www.bilibili.com/video/BV1H4411N7o?p=1&t=45)

结点、度等术语。

## 树与非树 [01:45](https://www.bilibili.com/video/BV1H4411N7o?p=1&t=105)

树必为图，图未必为树。
"""


def test_source_header_stripped_only_at_doc_head():
    """头部「> 来源：…」笔记头剥掉；正文引用块与首个非空行非来源头的场景不动"""
    out, removed = strip_source_header(_NOTE)
    assert removed is True
    assert "> 来源：" not in out
    assert "31_3.1.4" in out  # 标题行不受影响（由 strip_document_title 负责）

    body_quote = "正文开头\n\n> 来源：这篇引用出现在正文里要保留\n"
    out2, removed2 = strip_source_header(body_quote)
    assert removed2 is False and out2 == body_quote

    plain = "# 直接以标题开头\n\n内容\n"
    out3, removed3 = strip_source_header(plain)
    assert removed3 is False and out3 == plain


def test_document_title_stripped():
    """H1 分P标题（含 B 站分集序号前缀）剥掉，二级章节与其余标题原样保留"""
    text, removed = strip_document_title(_NOTE)
    assert removed is True
    assert "31_3.1.4" not in text
    assert "## 树的定义" in text and "### 树的相关术语" in text


def test_document_title_only_first_h1_and_only_if_first_heading():
    """只剥第一个 H1；首个标题不是 H1 时不动"""
    text = "## 顶层就是二级\n\n# 后出现的 H1 保留\n"
    out, removed = strip_document_title(text)
    assert removed is False and out == text

    text2 = "# 文档标题\n\n正文\n\n# 章节H1\n\n内容\n"
    out2, removed2 = strip_document_title(text2)
    assert removed2 is True
    assert "文档标题" not in out2 and "# 章节H1" in out2


def test_document_title_safe_without_headings():
    text = "没有标题的纯正文\n第二行\n"
    out, removed = strip_document_title(text)
    assert removed is False and out == text


def test_toc_block_removed_with_entries():
    text, removed = strip_toc_block(_NOTE)
    assert removed is True
    assert "## 目录" not in text
    assert "[树的定义](#树的定义)" not in text
    # 目录块删到下一个同级标题为止：第一个正文章节保留
    assert "## 树的定义" in text


def test_toc_removes_deeper_headings_inside_block():
    text = "# 教材\n\n## 目录\n\n- [a](#a)\n\n### 目录里的三级标题\n\n杂content\n\n## 正文\n\n内容\n"
    out, removed = strip_toc_block(text)
    assert removed is True
    assert "目录里的三级标题" not in out
    assert "杂content" not in out
    assert "## 正文" in out


def test_toc_only_matches_exact_title():
    text = "## 目录学概论\n\n这是正文内容不是目录。\n"
    out, removed = strip_toc_block(text)
    assert removed is False
    assert out == text


def test_timestamp_links_stripped_both_forms():
    text, n = strip_timestamp_links(
        "## 树的定义 [00:00](https://example.com/?t=0) \n\n见 [1:02:03](https://example.com/?t=3723)。"
    )
    assert n == 2
    assert "https://example.com" not in text
    assert "[00:00]" not in text and "[1:02:03]" not in text
    assert "## 树的定义\n" in text  # 行尾空格被收拾
    assert "见 。" in text


def test_normal_links_not_touched():
    text = "- [树的定义](#树的定义) 与 [B 站主页](https://www.bilibili.com) 保持原样"
    out, n = strip_timestamp_links(text)
    assert n == 0
    assert out == text


def test_sanitize_end_to_end_stats():
    result = sanitize_markdown_for_merge(_NOTE)
    assert result["header_removed"] is True
    assert result["title_removed"] is True
    assert result["toc_removed"] is True
    assert result["links_stripped"] == 3  # 3 个章节标题里的时间戳链接（目录条目是锚点链接不碰）
    text = result["text"]
    assert "> 来源：" not in text
    assert "31_3.1.4" not in text
    assert "目录" not in text
    assert "bilibili.com" not in text
    assert "树的定义正文" in text and "树必为图" in text


def test_sanitize_collapses_blank_runs_and_safe_on_empty():
    result = sanitize_markdown_for_merge("a\n\n\n\n\nb\n")
    assert "\n\n\n" not in result["text"]
    empty = sanitize_markdown_for_merge("")
    assert empty == {
        "text": "", "header_removed": False, "title_removed": False,
        "toc_removed": False, "links_stripped": 0,
    }
