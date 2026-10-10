"""视频字幕 → 结构化学习笔记（视频导入；二期：风格三档 / 目录 / 截图标记 / 视频理解）

生成纪律（借鉴 BiliNote BASE_PROMPT + 本项目"宁缺毋滥"）：
- 中文输出、术语保留英文、数学公式强制 LaTeX（做题页 KaTeX 渲染同口径）
- 去广告/问候/口水话，保留定义、性质、步骤、例题与结论
- 风格三档：minimal 精简（默认）/ detailed 详细 / tutorial 教程
- 章节标题后附 `*Content-[mm:ss]` 占位标记 → 后处理替换原片跳转链接
  （单 P `?t=`、分 P `?p=N&t=`，修正 BiliNote 单 P 缺 `?` 的 quirk；local 视频无跳转只留文本）
- 截图开启时允许 `*Screenshot-[mm:ss]` 占位 → 后处理 ffmpeg 截帧 dHash 去重内嵌
- 目录由代码生成（解析 ## 标题插「## 目录」块），slug 与前端 marked heading id 同规则

超长字幕分组 map-reduce：预算内单次生成；超出时按段分组"分段总结 → 一次合并"
（合并纪律：只做合并去重不发明新内容，保留全部标记）。视频理解的帧拼图按组均摊进消息。
"""
import logging
import re
import unicodedata
from dataclasses import dataclass

from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import ModelProfile, deepseek_profile
from app.video_pipeline.bilibili import SubtitleSegment, VideoMeta
from app.video_pipeline.frames import FrameGrid

logger = logging.getLogger(__name__)

# 单次 LLM 调用的字幕字符预算（deepseek 上下文内留足输出空间）
SEGMENT_CHAR_BUDGET = 22000

MARKER_RE = re.compile(r"\*Content-\[(\d{1,2}:\d{2}(?::\d{2})?)\]")

NOTE_SYSTEM_PROMPT = (
    "你是数据结构课程的学习笔记整理助手，把网课字幕整理成结构清晰的学习笔记。"
    "规则：1) 全文中文，专有名词/术语保留英文；2) 数学公式必须用 LaTeX（$...$ 或 $$...$$）；"
    "3) 剔除广告、问候、求赞求关注等口水话；4) 保留定义、性质、算法步骤、例题与结论，"
    "宁可精炼不可虚构——字幕与画面里没有的内容不要编造；5) 只输出 Markdown 正文，"
    "不要包裹代码块，不要有序列表形式的'1. **xxx**'（用 ## 标题代替）。"
)

# 风格三档（借鉴 BiliNote style_map，只保留学习向档位；minimal 为默认）
STYLE_PROMPTS = {
    "minimal": "风格要求：精简——只记录最重要的内容，简洁明了，每小节 3~6 条要点。",
    "detailed": "风格要求：详细——尽可能完整地记录视频内容，包括讲解细节与推导过程。",
    "tutorial": "风格要求：教程——详细记录关键点和重要结论步骤，突出可操作的解题流程。",
}

NOTE_USER_TMPLT = """视频标题：{title}
UP主：{uploader}
{style_line}{screenshot_line}
下面是这段视频的字幕（格式：[mm:ss] 内容）。请整理成 Markdown 学习笔记：
- 用"## 小节标题"组织（3~8 个小节，覆盖全片，不遗漏知识点）
- 【格式硬性要求】每个小节标题必须以时间戳标记结尾，格式严格为：`## 小节标题 *Content-[mm:ss]`——
  是星号+Content-+[方括号]的原样记号（如 `## 头结点的作用 *Content-[00:16]`），
  不要写成（00:16）或 (00:16) 等任何括号形式，系统依赖该记号生成原片跳转链接
- 每个小节下用要点/短段落记录核心内容；例题保留题目与解法步骤
{screenshot_rule}
字幕：
---
{transcript}
---"""

SCREENSHOT_PROMPT_LINE = "\n用户已开启原片截图，你可以在合适位置插入截图占位标记：\n"
SCREENSHOT_PROMPT_RULE = """- 截图占位规则：在演示操作、代码走查、PPT 图表等画面有助于理解的位置，插入 ` *Screenshot-[mm:ss]`（格式固定，与标题标记同款前缀 *）；只用在真正有帮助处，且放在画面完整展示的时刻（动画放完之后）
"""

MERGE_SYSTEM_PROMPT = (
    "你将收到同一视频的多段 Markdown 笔记片段，请合并成一份完整笔记。"
    "规则：只做合并与去重，不要发明新内容；保持原有标题层级与全部 *Content-[mm:ss] / "
    "*Screenshot-[mm:ss] 标记；去掉重复出现的小节；只输出 Markdown 正文，不要包裹代码块。"
)

MERGE_USER_TMPT = "视频标题：{title}\n\n以下是笔记片段，请合并：\n\n{partials}"

VL_SYSTEM_PROMPT = (
    NOTE_SYSTEM_PROMPT
    + " 6) 你会同时收到视频画面的网格拼图（每格左上角有黄色 mm:ss 时间戳水印），"
      "请结合画面内容整理笔记：PPT 图表、代码演示、板书推导都要纳入对应小节；"
      "引用画面时刻时使用画面左上角的时间戳。"
)

# slug 规则：小写、保留字母数字中文与连字符、空白转 -（前端 marked heading id 同规则，锚点可跳转）
_SLUG_KEEP_RE = re.compile(r"[^\w\u4e00-\u9fff-]+", re.UNICODE)


@dataclass
class NoteResult:
    markdown: str
    llm_calls: int  # 生成消耗的 LLM 调用次数（分段+合并），供状态展示
    style: str = "minimal"


def slugify(text: str) -> str:
    """与前端渲染层同一规则的标题锚点 id（尾部连字符剥除两端对齐）。"""
    text = unicodedata.normalize("NFC", (text or "").strip().lower())
    text = text.replace(" ", "-")
    return (_SLUG_KEEP_RE.sub("", text).rstrip("-")) or "section"


_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_TAIL_TS_RE = re.compile(r"[（(]?\s*\d{1,2}:\d{2}(?::\d{2})?\s*[))]?\s*$")


def build_toc(markdown: str) -> str:
    """解析 `##` 标题生成目录块（代码生成不靠 LLM）。

    标题清洗：Content 标记此时可能已被替换为 `[00:00](url)` 链接形态——先剥链接
    语法还原纯文本，再剥尾部时间戳，slug 与前端 heading id 同规则（锚点可跳转）。
    """
    titles = []
    for line in markdown.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if not m:
            continue
        title = MARKER_RE.sub("", m.group(1))
        title = _MD_LINK_RE.sub(r"\1", title).strip()
        title = _TAIL_TS_RE.sub("", title).strip()
        if title and title != "目录":
            titles.append(title)
    if len(titles) < 3:
        return markdown  # 太短的笔记不需要目录
    lines = ["## 目录", ""]
    for t in titles:
        lines.append(f"- [{t}](#{slugify(t)})")
    lines.append("")
    # 插在头部引用块（> 来源…）之后：找到第一个非引用/非标题/非空行前
    insert_at = _find_body_start(markdown)
    return markdown[:insert_at] + "\n".join(lines) + "\n" + markdown[insert_at:]


def _find_body_start(markdown: str) -> int:
    """跳过开头的 H1 与引用块（来源元信息），返回正文起始偏移。"""
    pos = 0
    for line in markdown.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("# ") or stripped.startswith(">") or not stripped:
            pos += len(line)
            continue
        break
    return pos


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


async def generate_note(
    meta: VideoMeta,
    segments: list[SubtitleSegment],
    style: str = "minimal",
    screenshot: bool = True,
    grids: list[FrameGrid] | None = None,
) -> NoteResult:
    """字幕（+可选画面拼图）→ 笔记 Markdown（含来源头、目录、跳转链接）。

    grids 非空表示视频理解模式：走 VL 模型、帧图按组均摊进消息。
    """
    vl_mode = bool(grids)
    if vl_mode:
        profile = vl_profile()
        system_prompt = VL_SYSTEM_PROMPT
    else:
        profile = deepseek_profile()
        system_prompt = NOTE_SYSTEM_PROMPT
    llm = LLMClient(profile)

    groups = group_transcripts(segments)
    logger.info(f"[VideoNote] 字幕 {len(segments)} 段分为 {len(groups)} 组生成（style={style}, vl={vl_mode}）")

    if len(groups) == 1:
        body = await _generate_one(
            llm, meta, render_transcript(groups[0]), style, screenshot,
            system_prompt, grids,
        )
        calls = 1
    else:
        partials = []
        grid_total = len(grids or [])
        for i, group in enumerate(groups, 1):
            # 帧图按组序号均摊（与 BiliNote RequestChunker 同思路）
            my_grids: list[FrameGrid] = []
            if grid_total:
                lo = (i - 1) * grid_total // len(groups)
                hi = i * grid_total // len(groups)
                my_grids = (grids or [])[lo:hi]
            logger.info(f"[VideoNote] 生成分段 {i}/{len(groups)}（grids={len(my_grids)}）")
            partials.append(await _generate_one(
                llm, meta, render_transcript(group), style, screenshot,
                system_prompt, my_grids,
            ))
        body = await _merge_partials(llm, meta, partials, profile)
        calls = len(groups) + 1

    markdown = _build_header(meta) + body
    markdown = replace_markers(markdown, meta)
    markdown = build_toc(markdown)
    return NoteResult(markdown=markdown, llm_calls=calls, style=style)


def vl_profile() -> ModelProfile:
    """多模态模型档（视频理解）。未配置时由调用方明牌拒绝。"""
    from app.config import settings as s

    return ModelProfile(
        base_url=s.VIDEO_VL_BASE_URL,
        api_key=s.VIDEO_VL_API_KEY,
        model_name=s.VIDEO_VL_MODEL_NAME,
        timeout=300.0,  # 帧图 payload 大，给足超时
        max_retries=2,
    )


async def _generate_one(
    llm: LLMClient,
    meta: VideoMeta,
    transcript: str,
    style: str,
    screenshot: bool,
    system_prompt: str,
    grids: list[FrameGrid] | None,
) -> str:
    style_line = "\n" + STYLE_PROMPTS.get(style, STYLE_PROMPTS["minimal"])
    screenshot_line = SCREENSHOT_PROMPT_LINE if screenshot else ""
    screenshot_rule = SCREENSHOT_PROMPT_RULE if screenshot else ""
    text = NOTE_USER_TMPLT.format(
        title=meta.title, uploader=meta.uploader or "未知",
        style_line=style_line, screenshot_line=screenshot_line,
        screenshot_rule=screenshot_rule, transcript=transcript,
    )
    if grids:
        # 多模态消息：文本 + 帧拼图（LLMClient 原样透传 content 数组）
        content: list[dict] = [{"type": "text", "text": text}]
        for g in grids:
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{g.image_b64}"},
            })
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content},
        ]
    else:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ]
    resp = await llm.chat(messages, temperature=0.3)
    return (resp.content or "").strip()


async def _merge_partials(
    llm: LLMClient, meta: VideoMeta, partials: list[str], profile: ModelProfile | None = None,
) -> str:
    messages = [
        {"role": "system", "content": MERGE_SYSTEM_PROMPT},
        {"role": "user", "content": MERGE_USER_TMPT.format(
            title=meta.title, partials="\n\n---\n\n".join(partials))},
    ]
    resp = await llm.chat(messages, temperature=0.2)
    return (resp.content or "").strip()


def _build_header(meta: VideoMeta) -> str:
    m, s = divmod(meta.duration, 60)
    source = f"[{meta.url}]({meta.url})" if meta.url else "本地视频上传"
    return (
        f"# {meta.title}\n\n"
        f"> 来源：{source}　UP主：{meta.uploader or '未知'}　"
        f"时长：{m:02d}:{s:02d}　由 AI 根据视频字幕整理，仅供参考\n\n"
    )


def replace_markers(markdown: str, meta: VideoMeta) -> str:
    """`*Content-[mm:ss]` → 原片跳转链接；本地视频（无 url）保留 mm:ss 文本不加链接。"""
    if not meta.url:
        return MARKER_RE.sub(lambda m: f"（{m.group(1)}）", markdown)

    base = f"https://www.bilibili.com/video/{meta.bvid}"

    def _link(match: re.Match) -> str:
        ts = match.group(1)
        parts = [int(x) for x in ts.split(":")]
        seconds = parts[-1] + parts[-2] * 60 + (parts[-3] * 3600 if len(parts) == 3 else 0)
        p_param = f"?p={meta.p}&" if meta.p > 1 else "?"
        return f"[{ts}]({base}{p_param}t={seconds}s)"

    return MARKER_RE.sub(_link, markdown)
