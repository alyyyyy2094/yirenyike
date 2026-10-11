"""B 站视频信息与字幕获取（视频导入功能，借鉴 BiliNote bilibili_subtitle.py / url_parser.py）

流程（借鉴其选轨优先级，重写为本项目 httpx async 风格）：
1. 从 URL 提 BV 号与分 P 序号；b23.tv 短链跟随重定向还原
2. GET /x/web-interface/view?bvid=xxx&p=N → 标题/UP主/时长/第 N 集 cid
3. GET /x/player/wbi/v2?bvid=...&cid=... → data.subtitle.subtitles[]
4. 选轨：人工中文 > AI 中文 > 任意非空（AI 字幕需登录 cookie SESSDATA）
5. 拉 subtitle_url（服务端已签名的完整地址）解析 {body:[{from,to,content}]}

纪律：全部请求 trust_env=False 直连（本机代理劫持治本同款，2026-10-08）；
cookie 从 settings.BILIBILI_COOKIE 惰性读取（每次任务最新值，不学 BiliNote 的
"模块导入时实例化、换 cookie 需重启"）。
"""
import logging
import re
from dataclasses import dataclass, field
from urllib.parse import quote

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

_BV_RE = re.compile(r"(BV[0-9A-Za-z]{10})")
_P_RE = re.compile(r"[?&]p=(\d+)")


@dataclass
class BiliVideoRef:
    bvid: str
    p: int = 1  # 分 P 序号，从 1 开始


@dataclass
class SubtitleSegment:
    start: float  # 秒
    end: float
    text: str


@dataclass
class VideoMeta:
    bvid: str
    p: int
    title: str
    uploader: str
    duration: int  # 当前分 P 时长（秒）
    url: str  # 规范化后的原片链接
    cid: int


@dataclass
class SubtitleResult:
    segments: list[SubtitleSegment] = field(default_factory=list)
    track_name: str = ""  # 命中的字幕轨名（人工/AI），供结果展示


class BiliUrlError(ValueError):
    """URL 无法解析出 BV 号"""


class BiliApiError(RuntimeError):
    """B 站接口返回错误或风控拦截"""


class NoSubtitleError(RuntimeError):
    """视频没有可用字幕（一期不做转写兜底，明牌失败）"""


def _headers(cookie: str) -> dict[str, str]:
    h = {"User-Agent": UA, "Referer": "https://www.bilibili.com"}
    if cookie:
        h["Cookie"] = cookie
    return h


def _client() -> httpx.AsyncClient:
    # trust_env=False：B 站 API 直连，不走系统代理（避免本机代理劫持）
    return httpx.AsyncClient(trust_env=False, timeout=15.0, headers=None)


async def resolve_video_url(url: str) -> BiliVideoRef:
    """解析任意形态的 B 站链接为 (BV 号, 分 P)。

    支持：/video/BVxxx、/video/av 号转 BV 由 view API 处理（此处统一要求 BV）、
    b23.tv 短链（跟随重定向）、URL 带 ?p=N 分 P、"标题+链接"混合分享文本。
    """
    text = (url or "").strip()
    # 分享文本形态：从任意文本中提取第一个 b23.tv 或 /video/ 链接
    m = re.search(r"https?://[^\s，,、\"']+|b23\.tv/[^\s，,、\"']+", text)
    if m:
        text = m.group(0)
    if not text.startswith("http"):
        text = "https://" + text.lstrip("/")

    # b23.tv 短链：跟随重定向拿真实地址
    if "b23.tv" in text:
        try:
            async with _client() as client:
                resp = await client.get(text, headers=_headers(""), follow_redirects=True)
            final = str(resp.url)
            if "bilibili.com" in final:
                text = final
        except httpx.HTTPError as e:
            raise BiliUrlError(f"短链接解析失败：{e}") from e

    bv = _BV_RE.search(text)
    if not bv:
        raise BiliUrlError("无法从链接中识别出 B 站视频（BV 号），仅支持 B 站视频链接")
    p_m = _P_RE.search(text)
    return BiliVideoRef(bvid=bv.group(1), p=int(p_m.group(1)) if p_m else 1)


def resolve_meta_fields(data: dict, p_wanted: int) -> dict:
    """从 view API 响应解析标题/cid/时长/实际 P 号（纯函数，回归可断言）。

    分 P 视频标题取分集名（pages[p].part）——合集名只是外壳（如"浙江大学数据结构"），
    用户看/存/检索的是这一集；part 缺失或空白回退合集名。无 pages 的单 P 视频用合集名。
    """
    fallback_title = str(data.get("title") or "未知标题")
    pages = data.get("pages") or []
    if not pages:
        return {
            "title": fallback_title,
            "p": 1,
            "cid": int(data["cid"]),
            "duration": int(data.get("duration") or 0),
        }
    idx = p_wanted - 1 if 1 <= p_wanted <= len(pages) else 0
    page = pages[idx]
    return {
        "title": str(page.get("part") or "").strip() or fallback_title,
        "p": idx + 1,
        "cid": int(page["cid"]),
        "duration": int(page.get("duration") or 0),
    }


async def fetch_video_meta(ref: BiliVideoRef, cookie: str | None = None) -> VideoMeta:
    """拉视频元信息（标题/UP主/时长/第 p 集 cid）。风控或接口错误抛 BiliApiError。"""
    async with _client() as client:
        resp = await client.get(
            "https://api.bilibili.com/x/web-interface/view",
            params={"bvid": ref.bvid},
            headers=_headers(cookie or settings.BILIBILI_COOKIE),
        )
        data = _check_api(resp, "视频信息")

    fields = resolve_meta_fields(data, ref.p)
    p = fields["p"]
    p_suffix = f"?p={p}" if p > 1 else ""
    return VideoMeta(
        bvid=ref.bvid,
        p=p,
        title=fields["title"],
        uploader=str((data.get("owner") or {}).get("name") or ""),
        duration=fields["duration"],
        url=f"https://www.bilibili.com/video/{ref.bvid}{p_suffix}",
        cid=fields["cid"],
    )


def pick_track(tracks: list[dict]) -> dict | None:
    """选轨：人工中文 > AI 中文 > 任意非空（借鉴 BiliNote）。空清单返回 None。"""
    if not tracks:
        return None

    def _rank(t: dict) -> int:
        ai = bool(t.get("ai_status"))
        zh = "zh" in str(t.get("lan", ""))
        if zh and not ai:
            return 0
        if zh and ai:
            return 1
        return 2

    return min(tracks, key=_rank)


async def fetch_subtitle(ref: BiliVideoRef, meta: VideoMeta) -> SubtitleResult:
    """拉当前分 P 的字幕（人工中文 > AI 中文 > 任意非空）。

    无任何字幕轨或全部拉取失败抛 NoSubtitleError（一期无转写兜底，明牌失败）。
    """
    cookie = settings.BILIBILI_COOKIE
    async with _client() as client:
        resp = await client.get(
            "https://api.bilibili.com/x/player/wbi/v2",
            params={"bvid": ref.bvid, "cid": meta.cid},
            headers=_headers(cookie),
        )
        data = _check_api(resp, "字幕信息")
        picked = pick_track((data.get("subtitle") or {}).get("subtitles") or [])
        if picked is None:
            raise NoSubtitleError(
                "该视频没有可用字幕（AI 字幕需在 .env 配置 BILIBILI_COOKIE 登录态）"
            )

        track_name = f"{'AI 字幕' if picked.get('ai_status') else '人工字幕'}·{picked.get('lan_doc') or picked.get('lan', '')}"
        sub_url = str(picked.get("subtitle_url") or "")
        if not sub_url:
            raise NoSubtitleError("字幕轨存在但无字幕文件地址")
        if sub_url.startswith("//"):
            sub_url = "https:" + sub_url

        resp = await client.get(sub_url, headers=_headers(cookie))
        if resp.status_code >= 400:
            raise BiliApiError(f"字幕文件拉取失败：HTTP {resp.status_code}")
        body = (resp.json() or {}).get("body") or []

    segments = [
        SubtitleSegment(start=float(it.get("from") or 0), end=float(it.get("to") or 0),
                        text=str(it.get("content") or "").strip())
        for it in body
    ]
    segments = [s for s in segments if s.text]
    if not segments:
        raise NoSubtitleError("字幕内容为空")
    return SubtitleResult(segments=segments, track_name=track_name)


def _check_api(resp: httpx.Response, what: str) -> dict:
    """统一校验 B 站 API 响应（code==0），风控/失效时给出可读错误。"""
    if resp.status_code == 412:
        raise BiliApiError(f"{what}请求被 B 站风控拦截（HTTP 412），请稍后重试")
    if resp.status_code >= 400:
        raise BiliApiError(f"{what}接口请求失败：HTTP {resp.status_code}")
    payload = resp.json()
    if payload.get("code") != 0:
        raise BiliApiError(f"{what}接口返回错误：code={payload.get('code')} {payload.get('message', '')}")
    return payload.get("data") or {}


def quote_url(url: str) -> str:
    """URL 透传（笔记头展示用），非 ASCII 不转义——B 站链接本身是 ASCII 安全的。"""
    return quote(url, safe=":/?&=_%")
