"""视频导入二期回归：多平台路由 / YouTube 字幕解析 / 转写降级 / 风格 / TOC / 截图 / 视频理解参数

2026-10-11，feat/video-note 二期。全部纯函数与 mock 测试，不访问真实平台、不调用 LLM/whisper。
"""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.video_pipeline import bilibili, downloaders, screenshots
from app.video_pipeline.bilibili import SubtitleSegment, VideoMeta
from app.video_pipeline.note_generator import (
    build_toc,
    generate_note,
    replace_markers,
    slugify,
)
from app.video_pipeline.youtube import _parse_json3, _parse_vtt


# ---------------- 平台路由 ----------------

def test_detect_platform_bilibili():
    assert downloaders.detect_platform("https://www.bilibili.com/video/BV1x") == "bilibili"
    assert downloaders.detect_platform("https://b23.tv/abc") == "bilibili"


def test_detect_platform_youtube():
    assert downloaders.detect_platform("https://www.youtube.com/watch?v=abc") == "youtube"
    assert downloaders.detect_platform("https://youtu.be/abc") == "youtube"


def test_detect_platform_rejects_others():
    import pytest as _pytest

    for url in ["https://v.douyin.com/xxx", "https://www.kuaishou.com/xxx", "https://example.com/v"]:
        with _pytest.raises(downloaders.DownloadError):
            downloaders.detect_platform(url)


# ---------------- YouTube 字幕解析 ----------------

def test_parse_vtt_basic_and_tags():
    raw = """WEBVTT
Kind: captions
Language: zh

1
00:00:01.000 --> 00:00:04.000
大家好今天讲<c>链表</c>

2
00:00:04.000 --> 00:00:08.000
链表是一种<00:00:05.000>动态</00:00:05.000>数据结构
"""
    segs = _parse_vtt(raw)
    assert len(segs) == 2
    assert segs[0].start == 1.0 and segs[0].end == 4.0
    assert segs[0].text == "大家好今天讲链表"
    assert "<" not in segs[1].text


def test_parse_json3_basic():
    raw = json.dumps({
        "events": [
            {"tStartMs": 1000, "dDurationMs": 3000, "segs": [{"utf8": "顺序表"}, {"utf8": "回顾"}]},
            {"tStartMs": 5000, "dDurationMs": 2000, "segs": [{"utf8": "今天讲链表"}]},
            {"tStartMs": None, "segs": [{"utf8": "无时间戳跳过"}]},
        ]
    })
    segs = _parse_json3(raw)
    assert len(segs) == 2
    assert segs[0].start == 1.0
    assert segs[0].text == "顺序表回顾"


# ---------------- 转写降级（字幕失败 → 转写兜底） ----------------

@pytest.mark.asyncio
async def test_task_subtitle_falls_back_to_transcribe(monkeypatch):
    """平台字幕失败 → 提音频 → whisper 转写（全 mock，验证降级链调用顺序）"""
    from app.tasks import video_note as vt

    calls = []

    async def fake_dl_media(url, platform, need_video=False):
        calls.append("download_audio")
        return downloaders.MediaResult(file_path="/tmp/a.mp3", title="t", duration=60)

    async def fake_transcribe(path, on_progress=None):
        calls.append(f"transcribe:{path}")
        return bilibili.SubtitleResult(
            segments=[SubtitleSegment(start=0, end=5, text="内容")],
            track_name="Whisper 转写·base",
        )

    monkeypatch.setattr(downloaders, "download_media", fake_dl_media)
    monkeypatch.setattr(vt.transcriber, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(vt.bilibili, "fetch_subtitle", AsyncMock(side_effect=RuntimeError("该视频没有可用字幕")))
    monkeypatch.setattr(vt.bilibili, "resolve_video_url", AsyncMock(return_value=bilibili.BiliVideoRef("BV1x", 1)))

    meta = VideoMeta(bvid="BV1x", p=1, title="t", uploader="", duration=60, url="https://www.bilibili.com/video/BV1x", cid=1)
    result = await vt._get_subtitle("task-x", "bilibili", "https://www.bilibili.com/video/BV1x", meta, lambda *a, **k: _noop())
    assert calls[0] == "download_audio"
    assert calls[1].startswith("transcribe:")
    assert result.track_name.startswith("Whisper")


async def _noop(*a, **k):
    return None


def test_get_model_local_files_only_follows_cache(monkeypatch, tmp_path):
    """回归（2026-10-11 代理劫持治本）：缓存有权重时 local_files_only=True 零网络加载；
    无缓存 / 只有目录没有 model.bin（下载中断）时保持联网下载。全 mock 不碰真模型。"""
    pytest.importorskip("faster_whisper")
    from app.video_pipeline import transcriber

    captured = {}

    class FakeWhisperModel:
        def __init__(self, size, device, compute_type, download_root, local_files_only=False):
            captured["local_files_only"] = local_files_only

    monkeypatch.setattr(transcriber, "_model", None)
    monkeypatch.setattr(transcriber.settings, "WHISPER_MODEL_SIZE", "base")
    monkeypatch.setattr(transcriber.settings, "WHISPER_DOWNLOAD_ROOT", tmp_path)
    monkeypatch.setattr("faster_whisper.WhisperModel", FakeWhisperModel)

    snapshot = tmp_path / "models--Systran--faster-whisper-base" / "snapshots" / "abc123"

    # 1) 无缓存 → 联网下载
    transcriber._get_model()
    assert captured["local_files_only"] is False

    # 2) 有权重缓存 → 零网络加载（对系统代理劫持免疫）
    monkeypatch.setattr(transcriber, "_model", None)
    snapshot.mkdir(parents=True)
    (snapshot / "model.bin").write_bytes(b"x")
    transcriber._get_model()
    assert captured["local_files_only"] is True

    # 3) 下载中断（有目录无 model.bin）→ 仍联网补齐
    monkeypatch.setattr(transcriber, "_model", None)
    (snapshot / "model.bin").unlink()
    transcriber._get_model()
    assert captured["local_files_only"] is False


# ---------------- 风格 / TOC / 截图标记 / local 链接 ----------------

def _meta(url: str | None = "https://www.bilibili.com/video/BV1GJ411x7h7") -> VideoMeta:
    return VideoMeta(bvid="BV1GJ411x7h7", p=1, title="链表", uploader="UP", duration=600, url=url or "", cid=1)


def test_slugify_matches_frontend_rule():
    assert slugify("单链表的定义与结点结构") == "单链表的定义与结点结构"
    assert slugify("插入操作 O(1)") == "插入操作-o1"
    assert slugify("头结点的作用 00:32") == "头结点的作用-0032"


def test_build_toc_inserts_after_header():
    md = (
        "# 标题\n\n> 来源：x\n\n## 第一节 *Content-[00:01]\n内容A\n\n## 第二节\n内容B\n\n## 第三节\n内容C\n"
    )
    out = build_toc(md)
    assert "## 目录" in out
    assert "- [第一节](#第一节)" in out
    # 目录在正文之前、来源块之后
    assert out.index("## 目录") < out.index("## 第一节")
    assert out.index("> 来源") < out.index("## 目录")


def test_build_toc_skips_short_notes():
    md = "# t\n\n## 只有一节\n内容\n"
    assert build_toc(md) == md


def test_replace_markers_local_keeps_text_without_link():
    out = replace_markers("## 小节 *Content-[04:16]", _meta(url=None))
    assert "bilibili.com" not in out
    assert "（04:16）" in out


def test_screenshot_marker_extract_and_replace():
    md = "## 演示 *Content-[01:00]\n操作步骤 *Screenshot-[01:23]"
    markers = screenshots.extract_markers(md)
    assert markers == [("*Screenshot-[01:23]", "01:23")]
    out = screenshots.replace_markers(md, "task-uuid", {"*Screenshot-[01:23]": "shot_000_abcd1234.jpg"})
    assert "![原片截图 01:23](/api/video/notes/shot/task-uuid/shot_000_abcd1234.jpg)" in out


def test_screenshot_marker_removed_when_no_shot():
    out = screenshots.replace_markers("*Screenshot-[05:00]", "t", {})
    assert out == ""


def test_dhash_identical_frames_close_distance():
    from PIL import Image

    img = Image.new("RGB", (100, 100), (200, 200, 200))
    b1 = screenshots._dhash_bits(img)
    b2 = screenshots._dhash_bits(img)
    assert screenshots._hamming(b1, b2) == 0
    # 左半黑右半白：与纯色图必有区分度（LANCZOS 边界振铃使精确距离不定，只验非零）
    half = Image.new("RGB", (100, 100))
    half.paste(Image.new("RGB", (50, 100), (0, 0, 0)), (0, 0))
    half.paste(Image.new("RGB", (50, 100), (255, 255, 255)), (50, 0))
    b3 = screenshots._dhash_bits(half)
    assert screenshots._hamming(b1, b3) > 0


# ---------------- 生成编排（风格/多模态消息/mock LLM） ----------------

@pytest.mark.asyncio
async def test_generate_note_style_and_screenshot_prompt():
    meta = _meta()
    segments = [SubtitleSegment(start=i * 5, end=i * 5 + 5, text="要点") for i in range(10)]
    captured = {}

    async def fake_chat(messages, temperature=0.7, **kw):
        captured["system"] = messages[0]["content"]
        captured["user"] = messages[1]["content"]
        return MagicMock(content="## 小节 *Content-[00:05]\n*Screenshot-[00:10]")

    fake_llm = MagicMock()
    fake_llm.chat = AsyncMock(side_effect=fake_chat)

    with patch("app.video_pipeline.note_generator.LLMClient", return_value=fake_llm):
        result = await generate_note(meta, segments, style="tutorial", screenshot=True)

    assert result.style == "tutorial"
    assert "教程" in captured["user"]
    assert "Screenshot" in captured["user"]
    # 截图标记保留在输出（后续由任务层截帧替换）
    assert "*Screenshot-[00:10]" in result.markdown
    # TOC 已插入
    assert "## 目录" not in result.markdown  # 只 1 个小节 < 3 不插目录


@pytest.mark.asyncio
async def test_generate_note_vl_mode_uses_image_content():
    from app.video_pipeline.frames import FrameGrid

    meta = _meta()
    segments = [SubtitleSegment(start=0, end=5, text="要点")]
    grids = [FrameGrid(image_b64="AAAA", timestamps=["00:00", "00:15"])]
    captured = {}

    async def fake_chat(messages, temperature=0.7, **kw):
        captured["messages"] = messages
        return MagicMock(content="## 小节 *Content-[00:00]")

    fake_llm = MagicMock()
    fake_llm.chat = AsyncMock(side_effect=fake_chat)

    with patch("app.video_pipeline.note_generator.LLMClient", return_value=fake_llm), \
         patch("app.video_pipeline.note_generator.vl_profile", return_value=MagicMock()):
        await generate_note(meta, segments, grids=grids)

    content = captured["messages"][1]["content"]
    assert isinstance(content, list)
    assert content[0]["type"] == "text"
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].endswith("base64,AAAA")
    assert "画面" in captured["messages"][0]["content"]  # VL system prompt 含画面理解指令


# ---------------- 元信息分集名 / 截图去重不悬空（2026-10-11 修复） ----------------

def test_resolve_meta_fields_uses_part_title():
    """分 P 视频标题取分集名（part）而非合集名；缺失/越界回退。"""
    from app.video_pipeline.bilibili import resolve_meta_fields

    data = {
        "title": "浙江大学数据结构 陈越",
        "cid": 1,
        "duration": 100,
        "pages": [
            {"part": "第一讲 基本概念", "cid": 11, "duration": 300},
            {"part": "第二讲 线性表", "cid": 12, "duration": 600},
            {"part": "", "cid": 13, "duration": 900},
        ],
    }
    f = resolve_meta_fields(data, 2)
    assert f["title"] == "第二讲 线性表" and f["p"] == 2 and f["cid"] == 12
    # part 空白回退合集名
    assert resolve_meta_fields(data, 3)["title"] == "浙江大学数据结构 陈越"
    # p 越界回退第 1 集
    assert resolve_meta_fields(data, 99)["p"] == 1
    # 单 P（无 pages）用合集名与主 cid
    single = resolve_meta_fields({"title": "某单P视频", "cid": 7, "duration": 60}, 1)
    assert single == {"title": "某单P视频", "p": 1, "cid": 7, "duration": 60}


def test_capture_shots_keeps_every_referenced_file(monkeypatch, tmp_path):
    """回归（2026-10-11 悬空引用修复）：近重复去重后，返回的每个文件名都必须真实存在，
    无引用文件统一扫尾——旧实现边走边删会让共享旧帧的其他标记图片挂掉。"""
    from PIL import Image

    from app.video_pipeline import screenshots

    def fake_frame(video_path, seconds, out_path):
        # 渐变方向随秒数交替：相邻秒近重复（同向渐变），隔秒反向渐变有区分度
        width = 64
        img = Image.new("L", (width, 16))
        img.putdata([((x * 4) % 256 if seconds % 2 == 0 else ((width - x) * 4) % 256)
                     for y in range(16) for x in range(width)])
        img.save(out_path)

    monkeypatch.setattr(screenshots, "_ffmpeg_frame", fake_frame)
    monkeypatch.setattr(screenshots, "SHOT_ROOT", tmp_path)

    markers = [("*Screenshot-[00:01]", "00:01"),
               ("*Screenshot-[00:02]", "00:02"),
               ("*Screenshot-[00:03]", "00:03")]
    alias = screenshots.capture_shots("fake.mp4", "task-dedup-test", markers)

    assert len(alias) == 3
    referenced = set(alias.values())
    # 每个被引用的文件都真实存在（旧实现的悬空场景：引用指向已被删除的旧帧）
    for name in referenced:
        assert (tmp_path / "task-dedup-test" / name).exists(), f"悬空引用：{name}"
    # 目录里恰好只剩被引用的文件（无引用帧已扫尾）
    on_disk = {p.name for p in (tmp_path / "task-dedup-test").glob("shot_*.jpg")}
    assert on_disk == referenced
