"""视频导入（B 站 → 笔记）回归：URL 解析 / 选轨 / 分组 / 标记替换 / 笔记头 / 入队契约

2026-10-10，feat/video-note。全部为纯函数与 mock 测试，不访问 B 站真实接口、
不调用 LLM、不连 Redis。
"""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.video_pipeline import bilibili
from app.video_pipeline.bilibili import (
    BiliUrlError,
    BiliVideoRef,
    SubtitleSegment,
    VideoMeta,
    pick_track,
    resolve_video_url,
)
from app.video_pipeline.note_generator import (
    NoteResult,
    _build_header,
    generate_note,
    group_transcripts,
    replace_markers,
    render_transcript,
)


# ---------------- URL 解析 ----------------

@pytest.mark.asyncio
async def test_resolve_standard_bv_url():
    ref = await resolve_video_url("https://www.bilibili.com/video/BV1GJ411x7h7")
    assert ref.bvid == "BV1GJ411x7h7"
    assert ref.p == 1


@pytest.mark.asyncio
async def test_resolve_with_p_param():
    ref = await resolve_video_url("https://www.bilibili.com/video/BV1GJ411x7h7?p=12")
    assert ref.bvid == "BV1GJ411x7h7"
    assert ref.p == 12


@pytest.mark.asyncio
async def test_resolve_from_share_text():
    """B 站 App 分享文本形态：标题 + 完整链接 + 杂讯（短链还原另有 mock 测试）"""
    ref = await resolve_video_url(
        "数据结构 王道考研 https://www.bilibili.com/video/BV1GJ411x7h7?p=2 火速保存"
    )
    assert ref.bvid == "BV1GJ411x7h7"
    assert ref.p == 2


@pytest.mark.asyncio
async def test_resolve_rejects_non_bilibili():
    with pytest.raises(BiliUrlError):
        await resolve_video_url("https://www.youtube.com/watch?v=abc")


@pytest.mark.asyncio
async def test_resolve_rejects_empty():
    with pytest.raises(BiliUrlError):
        await resolve_video_url("   ")


@pytest.mark.asyncio
async def test_resolve_short_link_follows_redirect():
    """b23.tv 短链 → 跟随重定向拿 BV 号（mock httpx 响应）"""
    fake_resp = MagicMock()
    fake_resp.url = "https://www.bilibili.com/video/BV1xx411c7mD?p=3&vd_source=x"
    fake_client = MagicMock()
    fake_client.get = AsyncMock(return_value=fake_resp)
    fake_client.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client.__aexit__ = AsyncMock(return_value=False)

    with patch.object(bilibili.httpx, "AsyncClient", return_value=fake_client):
        ref = await resolve_video_url("https://b23.tv/abc123")
    assert ref.bvid == "BV1xx411c7mD"
    assert ref.p == 3


# ---------------- 字幕选轨 ----------------

def test_pick_track_prefers_manual_chinese():
    tracks = [
        {"lan": "en", "ai_status": 0, "lan_doc": "英语"},
        {"lan": "zh-CN", "ai_status": 1, "lan_doc": "中文（自动生成）"},
        {"lan": "zh-Hans", "ai_status": 0, "lan_doc": "中文字幕"},
    ]
    picked = pick_track(tracks)
    assert picked["lan"] == "zh-Hans"


def test_pick_track_falls_back_to_ai_chinese():
    tracks = [
        {"lan": "en", "ai_status": 0, "lan_doc": "英语"},
        {"lan": "zh-CN", "ai_status": 1, "lan_doc": "中文（自动生成）"},
    ]
    assert pick_track(tracks)["lan"] == "zh-CN"


def test_pick_track_any_when_no_chinese():
    tracks = [{"lan": "ko", "ai_status": 0, "lan_doc": "한국어"}]
    assert pick_track(tracks)["lan"] == "ko"


def test_pick_track_empty():
    assert pick_track([]) is None


# ---------------- 分组与渲染 ----------------

def _seg(i: int, text: str = "内容") -> SubtitleSegment:
    return SubtitleSegment(start=float(i * 5), end=float(i * 5 + 5), text=text)


def test_group_single_when_within_budget():
    segments = [_seg(i) for i in range(100)]
    groups = group_transcripts(segments, budget=100000)
    assert len(groups) == 1
    assert len(groups[0]) == 100


def test_group_splits_by_budget():
    segments = [_seg(i, "x" * 500) for i in range(50)]  # 每段 ~508 字符
    groups = group_transcripts(segments, budget=2000)
    assert len(groups) >= 3
    # 分组不丢段、保序
    flattened = [s for g in groups for s in g]
    assert flattened == segments


def test_group_empty():
    assert group_transcripts([], budget=1000) == []


def test_render_transcript_has_timestamps():
    lines = render_transcript([_seg(0, "定义"), _seg(12, "性质")]).splitlines()
    assert lines[0].startswith("[00:00] 定义")
    assert lines[1].startswith("[01:00] 性质")


# ---------------- 标记替换与笔记头 ----------------

def _meta(p: int = 1) -> VideoMeta:
    return VideoMeta(
        bvid="BV1GJ411x7h7", p=p, title="链表", uploader="测试UP",
        duration=600, url="https://www.bilibili.com/video/BV1GJ411x7h7", cid=1,
    )


def test_replace_markers_single_p():
    out = replace_markers("## 头插法 *Content-[04:16]", _meta(p=1))
    assert "[04:16](https://www.bilibili.com/video/BV1GJ411x7h7?t=256s)" in out
    assert "*Content-" not in out


def test_replace_markers_multi_p():
    out = replace_markers("## 小节 *Content-[00:30]", _meta(p=2))
    assert "BV1GJ411x7h7?p=2&t=30s" in out


def test_replace_markers_hour_form():
    out = replace_markers("*Content-[01:02:03]", _meta())
    assert "?t=3723s" in out


def test_build_header_has_source_and_disclaimer():
    header = _build_header(_meta())
    assert header.startswith("# 链表")
    assert "AI 根据视频字幕整理" in header
    assert "https://www.bilibili.com/video/BV1GJ411x7h7" in header


# ---------------- 生成编排（mock LLM） ----------------

@pytest.mark.asyncio
async def test_generate_note_single_call():
    meta = _meta()
    segments = [_seg(i) for i in range(10)]
    fake_llm = MagicMock()
    fake_llm.chat = AsyncMock(return_value=MagicMock(content="## 小节 *Content-[00:05]\n要点"))

    with patch("app.video_pipeline.note_generator.LLMClient", return_value=fake_llm):
        result: NoteResult = await generate_note(meta, segments)

    fake_llm.chat.assert_awaited_once()
    assert result.llm_calls == 1
    assert "bilibili.com" in result.markdown  # 头部来源链接
    assert "?t=5s" in result.markdown  # 标记已替换


@pytest.mark.asyncio
async def test_generate_note_map_reduce_when_over_budget():
    meta = _meta()
    segments = [_seg(i, "x" * 600) for i in range(120)]  # ~72k 字符，超默认预算
    fake_llm = MagicMock()
    fake_llm.chat = AsyncMock(side_effect=[
        MagicMock(content=f"## 片段{i} *Content-[00:05]") for i in range(10)
    ] + [MagicMock(content="## 合并后 *Content-[00:05]")])

    with patch("app.video_pipeline.note_generator.LLMClient", return_value=fake_llm):
        result = await generate_note(meta, segments)

    # 分组数（N）+ 一次合并 = N+1 次调用
    assert fake_llm.chat.await_count == result.llm_calls
    assert fake_llm.chat.await_count >= 2
