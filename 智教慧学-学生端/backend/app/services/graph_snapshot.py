"""按图版本缓存的 AI 图谱快照。

普通学情读取复用 Redis 中的整图快照，不再每次经 `load_scope` 拉 AI 全量图；
图元数据版本变化自动换 key。AI 短暂不可用时优先返回最近成功快照（明确标记
stale），没有旧快照才抛 `GraphUnavailable`。本模块只读，不写业务表或 AGE。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime

import redis.asyncio as aioredis

from app.core.config import settings
from app.core.observability import record_graph_snapshot
from app.models.kg_graph import KgGraph

logger = logging.getLogger(__name__)

SNAPSHOT_PREFIX = "kg:graph:snapshot"
STALE_PREFIX = "kg:graph:last"


class GraphUnavailable(RuntimeError):
    """图既无缓存也无 AI 回源时使用；上层转 503/降级。"""


@dataclass(frozen=True)
class GraphSnapshot:
    data: dict
    version: str
    source: str


def graph_version(graph: KgGraph) -> str:
    """由图元数据生成稳定版本；构建/换绑/统计变化都会换 key。"""
    updated = getattr(graph, "updated_at", None)
    if isinstance(updated, datetime):
        updated = updated.isoformat()
    payload = {
        "id": getattr(graph, "id", None),
        "name": getattr(graph, "graph_name", None),
        "status": getattr(graph, "status", None),
        "updated_at": updated,
        "node_count": getattr(graph, "node_count", None),
        "edge_count": getattr(graph, "edge_count", None),
        "chunk_count": getattr(graph, "chunk_count", None),
        "quality_report": getattr(graph, "quality_report", None),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _snapshot_key(graph: KgGraph, version: str) -> str:
    return f"{SNAPSHOT_PREFIX}:{graph.id}:{version}"


def _stale_key(graph: KgGraph) -> str:
    return f"{STALE_PREFIX}:{graph.id}"


def _decode(raw) -> dict | None:
    if raw is None:
        return None
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


async def _read(client, key: str) -> dict | None:
    if client is None:
        return None
    try:
        return _decode(await client.get(key))
    except Exception as exc:  # noqa: BLE001
        logger.debug("graph snapshot redis read failed key=%s: %s", key, exc)
        return None


async def _write(client, key: str, payload: dict, ttl: int) -> None:
    if client is None:
        return
    try:
        await client.set(
            key,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            ex=ttl,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("graph snapshot redis write failed key=%s: %s", key, exc)


async def _stale_snapshot(client, graph: KgGraph) -> GraphSnapshot | None:
    payload = await _read(client, _stale_key(graph))
    data = payload.get("data") if payload else None
    if not isinstance(data, dict):
        return None
    return GraphSnapshot(
        data=data,
        version=str(payload.get("version") or "stale"),
        source="stale",
    )


async def load_graph_snapshot(
    graph: KgGraph,
    loader,
    *,
    refresh: bool = False,
    allow_stale: bool = True,
) -> GraphSnapshot:
    """读取/回源一张图快照。

    `refresh=True` 用于写入口，跳过当前版本缓存；`allow_stale=False` 时 AI
    不可用直接失败，不把旧图借给需要新鲜身份的写入。
    """
    started = time.perf_counter()
    version = graph_version(graph)

    def elapsed() -> int:
        return int((time.perf_counter() - started) * 1000)

    if not settings.GRAPH_SNAPSHOT_CACHE_ENABLED:
        record_graph_snapshot("bypass", elapsed())
        try:
            data = await asyncio.wait_for(
                loader(graph.graph_name),
                timeout=settings.GRAPH_SNAPSHOT_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            record_graph_snapshot("timeout", elapsed())
            raise GraphUnavailable("graph_timeout") from None
        except Exception as exc:  # noqa: BLE001
            record_graph_snapshot("error", elapsed())
            raise GraphUnavailable("graph_unavailable") from exc
        if not isinstance(data, dict):
            record_graph_snapshot("unavailable", elapsed())
            raise GraphUnavailable("graph_unavailable")
        return GraphSnapshot(data=data, version=version, source="ai")

    client = None
    try:
        client = aioredis.from_url(settings.REDIS_URL)
    except Exception as exc:  # noqa: BLE001
        logger.warning("graph snapshot redis unavailable: %s", exc)

    try:
        if not refresh:
            payload = await _read(client, _snapshot_key(graph, version))
            data = payload.get("data") if payload else None
            if isinstance(data, dict) and payload.get("version") == version:
                record_graph_snapshot("hit", elapsed())
                return GraphSnapshot(data=data, version=version, source="cache")

        try:
            data = await asyncio.wait_for(
                loader(graph.graph_name),
                timeout=settings.GRAPH_SNAPSHOT_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            record_graph_snapshot("timeout", elapsed())
            if allow_stale:
                stale = await _stale_snapshot(client, graph)
                if stale is not None:
                    record_graph_snapshot("stale", elapsed())
                    return stale
            record_graph_snapshot("unavailable", elapsed())
            raise GraphUnavailable("graph_timeout") from None
        except Exception as exc:  # noqa: BLE001
            record_graph_snapshot("error", elapsed())
            if allow_stale:
                stale = await _stale_snapshot(client, graph)
                if stale is not None:
                    record_graph_snapshot("stale", elapsed())
                    return stale
            record_graph_snapshot("unavailable", elapsed())
            raise GraphUnavailable("graph_unavailable") from exc

        if not isinstance(data, dict):
            record_graph_snapshot("unavailable", elapsed())
            if allow_stale:
                stale = await _stale_snapshot(client, graph)
                if stale is not None:
                    record_graph_snapshot("stale", elapsed())
                    return stale
            raise GraphUnavailable("graph_unavailable")

        payload = {"version": version, "data": data}
        await _write(
            client,
            _snapshot_key(graph, version),
            payload,
            settings.GRAPH_SNAPSHOT_TTL_SECONDS,
        )
        await _write(
            client,
            _stale_key(graph),
            payload,
            settings.GRAPH_SNAPSHOT_STALE_SECONDS,
        )
        record_graph_snapshot("miss", elapsed())
        return GraphSnapshot(data=data, version=version, source="ai")
    finally:
        if client is not None:
            try:
                await client.aclose()
            except Exception:  # noqa: BLE001
                pass
