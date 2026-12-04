"""图谱版本迁移配对（改善项 7）：基准图重建后学习记录不清零

配对在 ai 侧完成（读两张 AGE 图 + BGE 向量），产出 old→new 映射清单；
业务表改写（掌握度/题目/做题记录/卡点/课程换绑）由 backend 确认后执行。
三级配对：normalize 精确名字 → 新图节点别名 → BGE 向量 top-1（阈值同别名建议）。
配对范围只含知识点（非 Chapter）——章节节点不承载学习记录。

命名纪律（AGENTS.md 红线 6）：归一化一律走 normalize_name，不引入第二套逻辑。
"""
import json
import logging
from typing import Dict

from app.kg_pipeline.storage import AgeStorage
from app.kg_pipeline.storage_append import _embed_texts, snapshot_existing

logger = logging.getLogger(__name__)

# 向量配对阈值：与别名建议同档——低于此值不自动配对，进 unmatched 人工裁决
MIGRATION_VECTOR_THRESHOLD = 0.70

MIGRATION_CACHE_PREFIX = "kg:migration:"  # 与 backend/app/api/kg_migration.py 读缓存保持同一 key
MIGRATION_TTL = 3600  # 迁移映射缓存（确认制，1 小时内确认）


def migration_cache_key(task_id: str) -> str:
    """迁移映射缓存 key（生成与读取共用，避免两处字面量漂移）"""
    return f"{MIGRATION_CACHE_PREFIX}{task_id}"


def _normalize(name: str) -> str:
    from app.kg_pipeline.pruning import normalize_name

    return normalize_name(name)


def _index_new_graph(new_snap: dict) -> tuple[Dict[str, str], Dict[str, str], Dict[str, dict]]:
    """新图索引：normalize 名字 → 节点 id；别名 normalize → 节点 id；id → 属性"""
    name_index: Dict[str, str] = {}
    alias_index: Dict[str, str] = {}
    info = new_snap.get("node_info", {})
    for nid, attrs in info.items():
        if attrs.get("type") == "Chapter":
            continue
        name_index.setdefault(_normalize(attrs.get("name") or nid), nid)
        for alias in attrs.get("aliases") or []:
            alias_index.setdefault(_normalize(alias), nid)
    return name_index, alias_index, info


def build_migration_plan(old_storage: AgeStorage, new_storage: AgeStorage) -> dict:
    """三级配对：旧图知识点 → 新图知识点（只读，不落库）"""
    old_snap = snapshot_existing(old_storage)
    new_snap = snapshot_existing(new_storage)
    name_index, alias_index, new_info = _index_new_graph(new_snap)
    old_info = old_snap.get("node_info", {})

    mappings: list[dict] = []
    unmatched: list[dict] = []
    vector_candidates: list[tuple[str, dict]] = []

    for oid, attrs in old_info.items():
        if attrs.get("type") == "Chapter":
            continue
        entry = {
            "old_name": attrs.get("name") or oid,
            "old_uid": attrs.get("uid"),
            "old_id": oid,
        }
        key = _normalize(attrs.get("name") or oid)
        hit_id = name_index.get(key)
        if hit_id:
            hit = new_info.get(hit_id, {})
            mappings.append({**entry, "new_name": hit.get("name") or hit_id, "new_uid": hit.get("uid"),
                             "new_id": hit_id, "match_type": "exact", "similarity": 1.0})
            continue
        hit_id = alias_index.get(key)
        if hit_id:
            hit = new_info.get(hit_id, {})
            mappings.append({**entry, "new_name": hit.get("name") or hit_id, "new_uid": hit.get("uid"),
                             "new_id": hit_id, "match_type": "alias", "similarity": 0.9})
            continue
        vector_candidates.append((oid, attrs))
        unmatched.append({**entry})

    # 向量降级：未命中名字/别名的旧知识点 vs 新图全部知识点，top-1 余弦
    if vector_candidates and new_info:
        embeddings = _embed_texts(
            [f"{a.get('name', oid)} {(a.get('description') or '').splitlines()[0] if a.get('description') else ''}".strip()
             for oid, a in vector_candidates]
            + [f"{a.get('name', nid)} {(a.get('description') or '').splitlines()[0] if a.get('description') else ''}".strip()
               for nid, a in new_info.items()]
        )
        if embeddings:
            old_vecs = embeddings[: len(vector_candidates)]
            new_ids = list(new_info.keys())
            new_vecs = embeddings[len(vector_candidates):]
            still_unmatched: list[dict] = []
            for (oid, attrs), ovec in zip(vector_candidates, old_vecs):
                best_id, best_sim = None, -1.0
                for nid, nvec in zip(new_ids, new_vecs):
                    if new_info[nid].get("type") == "Chapter":
                        continue
                    sim = sum(a * b for a, b in zip(ovec, nvec))
                    if sim > best_sim:
                        best_id, best_sim = nid, sim
                entry = next(u for u in unmatched if u["old_id"] == oid)
                if best_id and best_sim >= MIGRATION_VECTOR_THRESHOLD:
                    hit = new_info[best_id]
                    mappings.append({**entry, "new_name": hit.get("name") or best_id,
                                     "new_uid": hit.get("uid"), "new_id": best_id,
                                     "match_type": "vector", "similarity": round(float(best_sim), 3)})
                    unmatched.remove(entry)
                else:
                    entry["suggestion"] = (
                        {"name": new_info[best_id].get("name"), "similarity": round(float(best_sim), 3)}
                        if best_id and best_sim >= 0.5 else None
                    )
                    still_unmatched.append(entry)
            unmatched = still_unmatched

    logger.info(
        f"[KG Migration] plan: old_kp={sum(1 for a in old_info.values() if a.get('type') != 'Chapter')} "
        f"mapped={len(mappings)} unmatched={len(unmatched)}"
    )
    return {"mappings": mappings, "unmatched": unmatched}


async def cache_migration(r, task_id: str, plan: dict, old_graph_name: str,
                          new_graph_name: str) -> None:
    """写入迁移映射缓存（异步 Redis 客户端；AM-02 前误用同步函数，实际从未写入）"""
    payload = json.dumps({**plan, "old_graph_name": old_graph_name, "new_graph_name": new_graph_name},
                         ensure_ascii=False)
    await r.set(migration_cache_key(task_id), payload, ex=MIGRATION_TTL)


async def load_migration(r, task_id: str) -> dict | None:
    """读取迁移映射缓存；不存在（过期/已消费）返回 None"""
    raw = await r.get(migration_cache_key(task_id))
    if raw is None:
        return None
    return json.loads(raw)
