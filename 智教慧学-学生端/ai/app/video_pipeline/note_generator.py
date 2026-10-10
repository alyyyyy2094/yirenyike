"""视频字幕 → 结构化学习笔记（视频导入功能）

生成纪律（借鉴 BiliNote BASE_PROMPT + 本项目"宁缺毋滥"）：
- 中文输出、术语保留英文、数学公式强制 LaTeX（做题页 KaTeX 渲染同口径）
- 去广告/问候/口水话，保留定义、性质、步骤、例题与结论
- 章节标题后附 `*Content-[mm:ss]` 占位标记，由本模块后处理替换为真实
  原片跳转链接（单 P `?t=`，分 P `?p=N&t=`——修正 BiliNote 单 P 缺 `?` 的 quirk）

超长字幕分组 map-reduce：单节课字幕通常 5k~20k 字符，预算内单次生成；
超出时按段分组"分段总结 → 一次合并"（合并纪律：只做合并去重不发明新内容，
保留全部时间戳标记）。
"""
import logging
import re
from dataclasses import dataclass

from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import deepseek_profile
from app.video_pipeline.bilibili import SubtitleSegment, VideoMeta

logger = logging.getLogger(__name__)

# 单次 LLM 调用的字幕字符预算（deepseek 上下文内留足输出空间）
SEGMENT_CHAR_BUDGET = 22000

MARKER_RE = re.compile(r"\*Content-\[(\d{1,2}:\d{2}(?::\d{2})?)\]")

NOTE_SYSTEM_PROMPT = (
    "你是数据结构课程的学习笔记整理助手，把网课字幕整理成结构清晰的学习笔记。"
    "规则：1) 全文中文，专有名词/术语保留英文；2) 数学公式必须用 LaTeX（$...$ 或 $$...$$）；"
    "3) 剔除广告、问候、求赞求关注等口水话；4) 保留定义、性质、算法步骤、例题与结论，"
    "宁可精炼不可虚构——字幕里没有的内容不要编造；5) 只输出 Markdown 正文，"
    "不要包裹代码块，不要有序列表形式的'1. **xxx**'（用 ## 标题代替）。"
)

NOTE_USER_TMPLT = """视频标题：{title}
UP主：{uploader}

下面是这段视频的字幕（格式：[mm:ss] 内容）。请整理成 Markdown 学习笔记：
- 按"## 小节标题"组织（3~8 个小节，覆盖全片，不遗漏知识点）
- 每个小节标题后追加该小节在视频中的起始位置标记，格式固定为 ` *Content-[mm:ss]`（标题在前、标记在后）
- 每个小节下用要点/短段落记录核心内容；例题保留题目与解法步骤

字幕：
---
{transcript}
---"""


MERGE_SYSTEM_PROMPT = (
    "你将收到同一视频的多段 Markdown 笔记片段，请合并成一份完整笔记。"
    "规则：只做合并与去重，不要发明新内容；保持原有标题层级与全部 *Content-[mm:ss] 标记；"
    "去掉重复出现的小节；只输出 Markdown 正文，不要包裹代码块。"
)

MERGE_USER_TMPT = "视频标题：{title}\n\n以下是笔记片段，请合并：\n\n{partials}"


@dataclass
class NoteResult:
    markdown: str
    llm_calls: int  # 生成消耗的 LLM 调用次数（分段+合并），供状态展示


def render_transcript(segments: list[SubtitleSegment]) -> str:
    """字幕段 → [mm:ss] 文本 行（LLM 输入形态）。"""
    lines = []
    for seg in segments:
        m, s = divmod(int(seg.start), 60)
        lines.append(f"[{m:02d}:{s:02d}] {seg.text}")
    return "\n".join(lines)


def group_transcripts(segments: list[SubtitleSegment], budget: int = SEGMENT_CHAR_BUDGET) -> list[list[SubtitleSegment]]:
    """按字符预算把字幕分段分组（组数 = LLM 生成调用数）。

    单段超预算时整段独立成组（不再切分单段——字幕单条很短，实际不会发生）。
    """
    groups: list[list[SubtitleSegment]] = []
    current: list[SubtitleSegment] = []
    size = 0
    for seg in segments:
        seg_len = len(seg.text) + 8  # [mm:ss] 前缀与换行开销
        if current and size + seg_len > budget:
            groups.append(current)
            current, size = [], 0
        current.append(seg)
        size += seg_len
    if current:
        groups.append(current)
    return groups


async def generate_note(meta: VideoMeta, segments: list[SubtitleSegment]) -> NoteResult:
    """字幕 → 笔记 Markdown（含来源元信息头与原片跳转链接）。"""
    llm = LLMClient(deepseek_profile())
    groups = group_transcripts(segments)
    logger.info(f"[VideoNote] 字幕 {len(segments)} 段分为 {len(groups)} 组生成")

    if len(groups) == 1:
        body = await _generate_one(llm, meta, render_transcript(groups[0]))
        calls = 1
    else:
        partials = []
        for i, group in enumerate(groups, 1):
            logger.info(f"[VideoNote] 生成分段 {i}/{len(groups)}")
            partials.append(await _generate_one(llm, meta, render_transcript(group)))
            # 分段只覆盖各自区间，合并前把各段标记保留原样（合并 prompt 不改标记）
        body = await _merge_partials(llm, meta, partials)
        calls = len(groups) + 1

    markdown = _build_header(meta) + replace_markers(body, meta)
    return NoteResult(markdown=markdown, llm_calls=calls)


async def _generate_one(llm: LLMClient, meta: VideoMeta, transcript: str) -> str:
    messages = [
        {"role": "system", "content": NOTE_SYSTEM_PROMPT},
        {"role": "user", "content": NOTE_USER_TMPLT.format(
            title=meta.title, uploader=meta.uploader or "未知", transcript=transcript)},
    ]
    resp = await llm.chat(messages, temperature=0.3)
    return (resp.content or "").strip()


async def _merge_partials(llm: LLMClient, meta: VideoMeta, partials: list[str]) -> str:
    messages = [
        {"role": "system", "content": MERGE_SYSTEM_PROMPT},
        {"role": "user", "content": MERGE_USER_TMPT.format(
            title=meta.title, partials="\n\n---\n\n".join(partials))},
    ]
    resp = await llm.chat(messages, temperature=0.2)
    return (resp.content or "").strip()


def _build_header(meta: VideoMeta) -> str:
    m, s = divmod(meta.duration, 60)
    return (
        f"# {meta.title}\n\n"
        f"> 来源：[{meta.url}]({meta.url})　UP主：{meta.uploader or '未知'}　"
        f"时长：{m:02d}:{s:02d}　由 AI 根据视频字幕整理，仅供参考\n\n"
    )


def replace_markers(markdown: str, meta: VideoMeta) -> str:
    """`*Content-[mm:ss]` → 原片跳转链接；未识别标记原样保留的残留一并清理。"""
    base = f"https://www.bilibili.com/video/{meta.bvid}"

    def _link(match: re.Match) -> str:
        ts = match.group(1)
        parts = [int(x) for x in ts.split(":")]
        seconds = parts[-1] + parts[-2] * 60 + (parts[-3] * 3600 if len(parts) == 3 else 0)
        p_param = f"?p={meta.p}&" if meta.p > 1 else "?"
        return f"[{ts}]({base}{p_param}t={seconds}s)"

    return MARKER_RE.sub(_link, markdown)
