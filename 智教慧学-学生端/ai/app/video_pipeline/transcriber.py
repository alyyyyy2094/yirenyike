"""音频转写兜底（视频导入二期）：faster-whisper CPU 推理

字幕不可得时的通用兜底（YouTube 无字幕视频 / 本地视频 / B 站无字幕视频）。
模型默认 base（中文效果与速度的平衡点，约 140MB），WHISPER_MODEL_SIZE 可配；
惰性单例 + 加载锁；模型文件下载到 ai/data/models/whisper（HF 镜像由环境变量
HF_ENDPOINT 控制，见部署指南）；转写进度按已转秒数回调上报。
"""
import asyncio
import logging
import os
import threading
import time
from dataclasses import dataclass

# faster-whisper 模型经 huggingface_hub 下载，国内直连 HF 不可达——默认走 hf-mirror
# （与 BGE 模型部署同源），已显式设置 HF_ENDPOINT 时不覆盖
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

from app.config import settings
from app.video_pipeline.bilibili import SubtitleResult, SubtitleSegment

logger = logging.getLogger(__name__)

_model = None
_model_lock = threading.Lock()


class TranscribeError(RuntimeError):
    """转写失败（模型加载/推理异常）"""


def _cache_has_weights() -> bool:
    """本地缓存是否已有模型权重（快照目录下任一 revision 的 model.bin）。

    只认 model.bin 不认目录存在：下载中断会留下"有目录无权重"的缓存，
    此时仍须走联网下载补齐而不是零网络加载失败。
    """
    size = settings.WHISPER_MODEL_SIZE or "base"
    models_dir = settings.WHISPER_DOWNLOAD_ROOT / f"models--Systran--faster-whisper-{size}"
    return any(models_dir.glob("snapshots/*/model.bin"))


def _get_model():
    """惰性单例加载 WhisperModel（阻塞操作，调用方放 to_thread）。"""
    global _model
    if _model is not None:
        return _model
    with _model_lock:
        if _model is not None:
            return _model
        from faster_whisper import WhisperModel

        size = settings.WHISPER_MODEL_SIZE or "base"
        cached = _cache_has_weights()
        t0 = time.time()
        model = WhisperModel(
            size,
            device="cpu",
            compute_type="int8",
            download_root=str(settings.WHISPER_DOWNLOAD_ROOT),
            # 缓存完整即零网络加载：WhisperModel 默认每次加载都向 HF 端点做
            # 存在性校验，该请求经 huggingface_hub（requests）会走系统代理且被
            # 间歇劫持（伪 200 无 HF 头），这类失败不回退本地缓存直接报
            # "找不到模型"（2026-10-11 实测）——缓存完整时无需联网
            local_files_only=cached,
        )
        _model = model
        logger.info(
            f"[Transcriber] whisper-{size} loaded in {time.time() - t0:.1f}s"
            f"（{'本地缓存' if cached else '联网下载'}）"
        )
        return _model


def is_model_cached() -> bool:
    """模型是否已落盘（就绪门禁用：未下载时前端明牌"首次使用需下载模型"）。"""
    size = settings.WHISPER_MODEL_SIZE or "base"
    return (settings.WHISPER_DOWNLOAD_ROOT / f"models--Systran--faster-whisper-{size}").exists()


@dataclass
class TranscribeProgress:
    done_seconds: float = 0.0
    total_seconds: float = 0.0


async def transcribe_audio(
    audio_path: str,
    on_progress=None,
) -> SubtitleResult:
    """转写音频文件 → 字幕段（whisper segments 自带时间戳，与平台字幕同构）。

    on_progress: async callback(TranscribeProgress)，转写是长任务（CPU 上约为
    音频时长的 1/3~1/2 实时），按已转秒数上报供前端进度展示。

    解码绕开 PyAV：faster-whisper 1.2.1 的 av 解码与 av 19+ 不兼容（metadata_errors
    参数被移除，且 av 14 无 Windows wheel 不可降级）——ffmpeg 直出 16kHz float32 PCM
    喂 numpy 数组（whisper 原生接受 16k 波形），零兼容面。
    """
    def _run():
        model = _get_model()
        audio_np = _decode_audio_16k(audio_path)
        segments_iter, info = model.transcribe(audio_np, language="zh", vad_filter=True)
        total = float(info.duration or 0)
        segments: list[SubtitleSegment] = []
        done = 0.0
        for seg in segments_iter:
            text = (seg.text or "").strip()
            if text:
                segments.append(SubtitleSegment(start=float(seg.start), end=float(seg.end), text=text))
            done = float(seg.end)
        return segments, total, done

    try:
        segments, total, _ = await asyncio.to_thread(_run)
        if on_progress:
            await on_progress(TranscribeProgress(done_seconds=total, total_seconds=total))
    except Exception as e:
        raise TranscribeError(f"音频转写失败：{e}") from e

    if not segments:
        raise TranscribeError("转写结果为空（音频无可识别语音）")
    return SubtitleResult(segments=segments, track_name=f"Whisper 转写·{settings.WHISPER_MODEL_SIZE or 'base'}")


def _decode_audio_16k(audio_path: str):
    """ffmpeg 解码为 16kHz 单声道 float32 PCM → numpy 波形（whisper 输入契约）。"""
    import subprocess as _sp

    import numpy as np

    result = _sp.run(
        ["ffmpeg", "-v", "quiet", "-i", audio_path, "-ar", "16000", "-ac", "1",
         "-f", "f32le", "-"],
        capture_output=True, timeout=1800,
    )
    if result.returncode != 0 or not result.stdout:
        raise TranscribeError(f"音频解码失败（ffmpeg）：{result.stderr[-200:]}")
    return np.frombuffer(result.stdout, dtype=np.float32)
