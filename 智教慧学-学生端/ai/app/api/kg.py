"""知识图谱管理路由"""

import asyncio
import json
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.account_scope import current_student
from app.db.redis import get_redis
from app.graph_access import require_graph_access
from app.kg_pipeline.markdown_hygiene import sanitize_markdown_for_merge
from app.kg_pipeline.models import PipelineResult
from app.kg_pipeline.neighbors import extract_neighborhood
from app.kg_pipeline.queries import GraphQueryError, get_fact_card, get_full_graph, search_nodes
from app.ocr.schemas import TaskSubmitResponse

logger = logging.getLogger(__name__)

router = APIRouter()


class AliasMergeItem(BaseModel):
    """合并预览中的"疑似同义并入已有"裁决对"""
    alias: str  # 待并入节点名（预览中标为将新建）
    target: str  # 基准图已有节点名（裁决的规范名）


class PrerequisiteGapQuery(BaseModel):
    """先修闭包只读查询参数；闭包只在 AI 侧计算，backend 只做掌握度/决策。"""
    graph_name: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_]+$")
    node_uid: str | None = Field(default=None, min_length=1, max_length=160)
    node_name: str | None = Field(default=None, min_length=1, max_length=160)
    max_depth: int = Field(default=2, ge=1, le=3)


class ConfirmMergeRequest(BaseModel):
    """确认合并请求体（可省略）"""
    alias_merges: list[AliasMergeItem] = []
    excluded_nodes: list[str] = []  # 预览中用户剔除的节点名——不落库，相关边一并丢弃


@router.post("/build", response_model=TaskSubmitResponse)
async def start_kg_build(
    file_path: str = Body(..., embed=True),
    graph_name: str | None = Body(default=None, embed=True),
    kg_graph_id: int | None = Body(default=None, embed=True),
):
    """提交知识图谱构建任务（异步）"""
    graph_name = await require_graph_access(graph_name, write=True)
    task_id = str(uuid.uuid4())

    r = get_redis()
    await r.lpush("chuma:tasks", json.dumps({
        "type": "kg_build",
        "student_id": current_student.get(),
        "task_id": task_id,
        "file_path": file_path,
        "output_key": f"kg:result:{task_id}",
        "graph_name": graph_name,
        "kg_graph_id": kg_graph_id,
    }))

    return TaskSubmitResponse(
        task_id=task_id,
        status="pending",
        status_url=f"/kg/build/status/{task_id}",
        result_url=f"/kg/build/result/{task_id}",
    )


@router.get("/build/status/{task_id}")
async def get_build_status(task_id: str):
    """查询构建任务状态；处理中时附带 chunk 级进度（改善项 5）"""
    r = get_redis()
    result = await r.get(f"kg:result:{task_id}")
    if result is None:
        resp = {"task_id": task_id, "status": "processing"}
        progress_raw = await r.get(f"kg:progress:{task_id}")
        if progress_raw:
            try:
                resp["progress"] = json.loads(progress_raw)
            except Exception:
                pass
        return resp
    return json.loads(result)


@router.post("/migration/plan")
async def build_migration_plan_route(req: dict):
    """图谱版本迁移配对（改善项 7）：旧图知识点 → 新图知识点三级配对（名字/别名/向量）

    只读不落库；映射由 backend 确认后改写业务表。
    """
    import uuid as _uuid

    from app.kg_pipeline.migration import build_migration_plan, cache_migration
    from app.kg_pipeline.storage import AgeStorage

    old_name = (req or {}).get("old_graph_name")
    new_name = (req or {}).get("new_graph_name")
    if not old_name or not new_name or old_name == new_name:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="需要 old_graph_name 与 new_graph_name 且二者不同")
    old_name = await require_graph_access(old_name, write=False)
    new_name = await require_graph_access(new_name, write=False)
    plan = await asyncio.to_thread(
        build_migration_plan, AgeStorage(graph_name=old_name), AgeStorage(graph_name=new_name)
    )
    task_id = str(_uuid.uuid4())
    r = get_redis()
    # 必须 await：异步 Redis 客户端不 await 时协程不会执行，确认阶段必然 404
    await cache_migration(r, task_id, plan, old_name, new_name)
    return {"task_id": task_id, "old_graph_name": old_name, "new_graph_name": new_name, **plan}


@router.get("/build/result/{task_id}")
async def get_build_result(task_id: str):
    """获取构建结果"""
    r = get_redis()
    result = await r.get(f"kg:result:{task_id}")
    if result is None:
        raise HTTPException(status_code=404, detail="Result not found")
    return PipelineResult.model_validate_json(result)


@router.get('/graph/skill-context')
async def skill_context(graph_name: str = Query(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_]+$'),
                        target_uid: str = Query(min_length=1, max_length=160), node_uid: str = Query(min_length=1, max_length=160)):
    from app.kg_pipeline.skill_context import get_skill_context, SkillContextError
    if current_student.get() is None:
        raise HTTPException(403, '缺少受信任学生上下文')
    graph_name = await require_graph_access(graph_name, write=False)
    try:
        return await asyncio.to_thread(get_skill_context, graph_name, target_uid, node_uid)
    except SkillContextError as error:
        raise HTTPException(409, str(error)) from None
    except GraphQueryError:
        raise HTTPException(503, '技能树结构事实暂不可读') from None


@router.post("/prerequisite-gap")
async def prerequisite_gap(req: PrerequisiteGapQuery):
    """先修上游闭包（只读）；掌握度 join、why/where 与决策仍由 backend 完成。"""
    from app.kg_pipeline.prerequisite_gap import get_prerequisite_closure
    if current_student.get() is None:
        raise HTTPException(403, '缺少受信任学生上下文')
    graph_name = await require_graph_access(req.graph_name, write=False)
    try:
        return await asyncio.to_thread(
            get_prerequisite_closure, graph_name,
            node_uid=req.node_uid, node_name=req.node_name, max_depth=req.max_depth,
        )
    except GraphQueryError:
        raise HTTPException(503, '先修结构事实暂不可读') from None


@router.get("/graph/data")
async def get_graph_data(graph_name: str | None = None):
    """获取知识图谱全量数据（节点 + 边 + 统计）"""
    graph_name = await require_graph_access(graph_name, write=False)
    try:
        data = await asyncio.get_event_loop().run_in_executor(
            None, get_full_graph, graph_name
        )
        return data
    except GraphQueryError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.get("/graph/search")
async def search_graph_nodes(q: str, graph_name: str | None = None):
    """按名称搜索实体节点"""
    graph_name = await require_graph_access(graph_name, write=False)
    try:
        results = await asyncio.get_event_loop().run_in_executor(
            None, search_nodes, q, graph_name
        )
        return {"results": results}
    except GraphQueryError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.get("/graph/fact-card")
async def get_graph_fact_card(
    concept: str = Query(min_length=1, max_length=120),
    graph_name: str | None = None,
):
    """按规范概念名读取事实卡；只读，不写图，不替代教材原文。"""
    graph_name = await require_graph_access(graph_name, write=False)
    try:
        return await asyncio.get_event_loop().run_in_executor(
            None, get_fact_card, concept, graph_name
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except GraphQueryError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


@router.get("/graph/neighbors")
async def get_graph_neighbors(
    graph_name: str | None = None,
    node_id: str = "",
    max_neighbors: int = 40,
):
    """以指定节点为中心的 1-hop 关联子图（含邻居间内部边）。

    图谱页双击知识点时的"关联子图"视图数据源；与 /graph/data 同构的
    nodes/edges 结构，前端可直接复用图渲染组件与掌握度染色。
    """
    if not node_id:
        raise HTTPException(status_code=422, detail="node_id is required")
    graph_name = await require_graph_access(graph_name, write=False)
    try:
        data = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: extract_neighborhood(
                get_full_graph(graph_name), node_id, max_neighbors
            ),
        )
    except GraphQueryError as e:
        raise HTTPException(status_code=502, detail=str(e))
    if data is None:
        raise HTTPException(status_code=404, detail=f"Node not found: {node_id}")
    return data


@router.post("/graph/delete")
async def delete_graph_data(graph_name: str):
    """清空并删除指定 AGE 图"""
    from app.kg_pipeline.storage import AgeStorage
    graph_name = await require_graph_access(graph_name, write=True)
    try:
        storage = AgeStorage(graph_name=graph_name)
        storage.drop_graph()
        return {"status": "ok", "graph_name": graph_name}
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))


# ---------------------------------------------------------------------------
# 节点/边 CRUD — 供知识图谱编辑使用
# ---------------------------------------------------------------------------

from app.dependencies import verify_service_token
from app.schemas.kg_crud import (
    NodeCreateRequest, NodeUpdateRequest, NodeResponse, NodeDeleteResponse,
    EdgeCreateRequest, EdgeUpdateRequest, EdgeResponse, EdgeDeleteResponse,
)
from app.kg_pipeline.storage import AgeStorage, AgeConnectionError


def _age_error_to_http(e: AgeConnectionError, default_status: int = 502):
    """将 AgeConnectionError 转为 HTTPException

    - 包含 "not found" → 404
    - 包含 "already exists" → 409
    - 其他 → default_status
    """
    msg = str(e)
    if "not found" in msg.lower():
        raise HTTPException(status_code=404, detail=msg)
    if "already exists" in msg.lower():
        raise HTTPException(status_code=409, detail=msg)
    raise HTTPException(status_code=default_status, detail=msg)


@router.post(
    "/graph/node",
    response_model=NodeResponse,
    dependencies=[Depends(verify_service_token)],
)
async def create_node(req: NodeCreateRequest):
    """创建单个节点"""
    req.graph_name = await require_graph_access(req.graph_name, write=True)
    try:
        storage = AgeStorage(graph_name=req.graph_name)
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: storage.create_node(
                name=req.name, ntype=req.type, description=req.description
            ),
        )
        return result
    except AgeConnectionError as e:
        raise _age_error_to_http(e)


@router.put(
    "/graph/node/{node_id}",
    response_model=NodeResponse,
    dependencies=[Depends(verify_service_token)],
)
async def update_node(node_id: str, req: NodeUpdateRequest):
    """更新节点属性"""
    req.graph_name = await require_graph_access(req.graph_name, write=True)
    try:
        storage = AgeStorage(graph_name=req.graph_name)
        fields = {k: v for k, v in req.model_dump().items()
                  if k != "graph_name" and v is not None}
        result = await asyncio.get_event_loop().run_in_executor(
            None, lambda: storage.update_node(node_id, **fields)
        )
        return result
    except AgeConnectionError as e:
        raise _age_error_to_http(e)


@router.delete(
    "/graph/node/{node_id}",
    response_model=NodeDeleteResponse,
    dependencies=[Depends(verify_service_token)],
)
async def delete_node(node_id: str, graph_name: str):
    """删除节点及其关联边"""
    graph_name = await require_graph_access(graph_name, write=True)
    try:
        storage = AgeStorage(graph_name=graph_name)
        deleted_id, edge_count = await asyncio.get_event_loop().run_in_executor(
            None, lambda: storage.delete_node(node_id)
        )
        return NodeDeleteResponse(
            deleted_node_id=deleted_id, deleted_edge_count=edge_count
        )
    except AgeConnectionError as e:
        raise _age_error_to_http(e)


@router.post(
    "/graph/edge",
    response_model=EdgeResponse,
    dependencies=[Depends(verify_service_token)],
)
async def create_edge(req: EdgeCreateRequest):
    """创建边"""
    req.graph_name = await require_graph_access(req.graph_name, write=True)
    try:
        storage = AgeStorage(graph_name=req.graph_name)
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: storage.create_edge(
                source_id=req.source_node_id,
                target_id=req.target_node_id,
                relationship_name=req.relationship_name,
                description=req.description,
            ),
        )
        return result
    except AgeConnectionError as e:
        raise _age_error_to_http(e)


@router.put(
    "/graph/edge",
    response_model=EdgeResponse,
    dependencies=[Depends(verify_service_token)],
)
async def update_edge(req: EdgeUpdateRequest):
    """更新边属性"""
    req.graph_name = await require_graph_access(req.graph_name, write=True)
    try:
        storage = AgeStorage(graph_name=req.graph_name)
        fields = {k: v for k, v in req.model_dump().items()
                  if k not in ("graph_name", "source_node_id", "target_node_id")
                  and v is not None}
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: storage.update_edge(
                req.source_node_id, req.target_node_id, **fields
            ),
        )
        return result
    except AgeConnectionError as e:
        raise _age_error_to_http(e)


@router.delete(
    "/graph/edge",
    response_model=EdgeDeleteResponse,
    dependencies=[Depends(verify_service_token)],
)
async def delete_edge(graph_name: str, source_node_id: str, target_node_id: str):
    """删除边"""
    graph_name = await require_graph_access(graph_name, write=True)
    try:
        storage = AgeStorage(graph_name=graph_name)
        src, tgt = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: storage.delete_edge(source_node_id, target_node_id),
        )
        return EdgeDeleteResponse(source_node_id=src, target_node_id=tgt)
    except AgeConnectionError as e:
        raise _age_error_to_http(e)


# ---------------------------------------------------------------------------
# 追加合并（改善项 1）——笔记/讲义并入基准图，合并预览确认制
# ---------------------------------------------------------------------------


@router.post("/merge/upload", response_model=TaskSubmitResponse)
async def start_kg_merge(
    file_path: str = Body(..., embed=True),
    graph_name: str | None = Body(default=None, embed=True),
    kg_graph_id: int | None = Body(default=None, embed=True),
    source_name: str | None = Body(default=None, embed=True),
):
    """提交追加合并任务（异步）：抽取 → 与目标基准图做差集 → 挂起等确认

    graph_name 为目标基准图；缺省时解析第一张 completed 图。
    source_name 为笔记原始文件名，用作检索切片的来源标识与重复合并幂等键。
    """
    target = graph_name
    if not target:
        from app.kg_pipeline.graph_registry import resolve_default_graph
        target = resolve_default_graph()
    if not target:
        raise HTTPException(status_code=404, detail="没有可用的基准图，请先构建基准图谱")
    target = await require_graph_access(target, write=True)

    # 合并输入净化（仅文本类）：视频笔记的自动生成物对图谱是纯杂质——头部
    # 「> 来源：…」引用块、H1 文档标题（分P名）与「## 目录」会被抽成 Chapter
    # 节点、标题里的 [mm:ss](url) 跳转链接会原样进入节点名与描述（2026-10-11
    # 用户实测反馈）。只清洗本临时文件，笔记原文/存档/前端预览不受影响；PDF
    # 为二进制不做文本处理；清洗失败安静放行（不卡合并主流程）。
    if file_path.lower().endswith((".md", ".txt")):
        try:
            cleaned = sanitize_markdown_for_merge(
                Path(file_path).read_text(encoding="utf-8", errors="replace")
            )
            stats = {k: v for k, v in cleaned.items() if k != "text"}
            if any(stats.values()):
                Path(file_path).write_text(cleaned["text"], encoding="utf-8")
                logger.info("[KG] Merge input sanitized: %s", stats)
        except OSError as e:
            logger.warning("[KG] Merge input sanitize skipped (io error): %s", e)

    task_id = str(uuid.uuid4())
    r = get_redis()
    await r.lpush("chuma:tasks", json.dumps({
        "type": "kg_build",
        "student_id": current_student.get(),
        "task_id": task_id,
        "file_path": file_path,
        "output_key": f"kg:result:{task_id}",
        "graph_name": target,
        "kg_graph_id": kg_graph_id,
        "source_name": source_name or "",
        "append": True,
    }))
    return TaskSubmitResponse(
        task_id=task_id,
        status="pending",
        status_url=f"/kg/merge/preview/{task_id}",
        result_url=f"/kg/merge/preview/{task_id}",
    )


@router.get("/merge/preview/{task_id}")
async def get_merge_preview(task_id: str):
    """查询追加合并进度；抽取完成后返回合并预览（status=pending_confirm + plan）"""
    r = get_redis()
    result = await r.get(f"kg:result:{task_id}")
    if result is None:
        return {"task_id": task_id, "status": "processing"}
    return json.loads(result)


@router.post("/merge/confirm/{task_id}")
async def confirm_kg_merge(task_id: str, payload: ConfirmMergeRequest | None = None):
    """确认合并：把预览阶段缓存的内存图追加落库（MERGE upsert + 描述融合 + 别名回写）

    payload.alias_merges 为预览页勾选的"疑似同义并入已有"裁决对
    （[{alias: 待并入节点名, target: 基准图节点名}]），可省略。
    payload.excluded_nodes 为预览页用户剔除的节点名（杂质节点不落库，
    连带相关边一并丢弃——从内存图移除，下游别名/收编拦截/切片标注天然不见）。
    """
    import networkx as nx

    from app.kg_pipeline import storage_append
    from app.kg_pipeline.pipeline import KGPipeline

    r = get_redis()
    raw = await r.get(f"kg:pending:{task_id}")
    if raw is None:
        raise HTTPException(status_code=404, detail="合并预览不存在或已过期（有效期 1 小时）")
    pending = json.loads(raw)
    pending["graph_name"] = await require_graph_access(pending.get("graph_name"), write=True)

    graph = nx.node_link_graph(pending["graph"])
    excluded_count = storage_append.drop_excluded_nodes(
        graph, payload.excluded_nodes if payload else []
    )
    pipeline = KGPipeline(graph_name=pending["graph_name"])
    try:
        stats = await pipeline.apply_merge_confirmed(
            graph, user_alias_pairs=[p.model_dump() for p in (payload.alias_merges if payload else [])]
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"合并落库失败: {e}")

    # 切片补灌 pgvector：让合并内容进入 RAG 检索域（deep 问答可引用笔记出处）。
    # 失败安静降级——合并落库已成功，缺切片只影响检索召回，不回滚主流程。
    chunks_ingested = 0
    chunks_payload = pending.get("chunks") or []
    kg_graph_id = pending.get("kg_graph_id")
    if chunks_payload and kg_graph_id:
        try:
            node_names = [
                attrs.get("name", nid) for nid, attrs in graph.nodes(data=True)
            ]
            chunks_ingested = await pipeline.ingest_note_chunks(
                chunks_payload,
                node_names=node_names,
                kg_graph_id=int(kg_graph_id),
                source=pending.get("source_name") or "",
            )
        except Exception as e:
            logger.warning(f"[KG] Merge confirm: chunk ingestion degraded (merge kept): {e}")

    # 更新任务结果为 completed（带全图总数），清理待确认缓存
    result_raw = await r.get(f"kg:result:{task_id}")
    if result_raw:
        result = json.loads(result_raw)
        result["status"] = "completed"
        result["nodes"] = stats["total_nodes"]
        result["edges"] = stats["total_edges"]
        await r.set(f"kg:result:{task_id}", json.dumps(result), ex=86400)
    await r.delete(f"kg:pending:{task_id}")

    return {"task_id": task_id, "status": "completed", "chunks_ingested": chunks_ingested,
            "excluded_nodes": excluded_count, **stats}


@router.post("/merge/discard/{task_id}")
async def discard_kg_merge(task_id: str):
    """放弃合并：清理待确认缓存，不落库任何内容"""
    r = get_redis()
    raw = await r.get(f"kg:pending:{task_id}")
    if raw is None:
        raise HTTPException(status_code=404, detail="合并预览不存在或已过期")
    await require_graph_access(json.loads(raw).get("graph_name"), write=True)
    deleted = await r.delete(f"kg:pending:{task_id}")
    result_raw = await r.get(f"kg:result:{task_id}")
    if result_raw:
        result = json.loads(result_raw)
        if result.get("status") == "pending_confirm":
            result["status"] = "discarded"
            await r.set(f"kg:result:{task_id}", json.dumps(result), ex=86400)
    if not deleted:
        raise HTTPException(status_code=404, detail="合并预览不存在或已过期")
    return {"task_id": task_id, "status": "discarded"}


# ---------------------------------------------------------------------------
# 同名异义节点拆分（改善项 6 延伸）——分析按章聚类，确认制拆分
# ---------------------------------------------------------------------------

class SplitAnalyzeRequest(BaseModel):
    graph_name: str
    node_name: str


class SplitConfirmRequest(BaseModel):
    sense_index: int
    new_name: str


@router.post("/split/analyze")
async def analyze_node_split(req: SplitAnalyzeRequest):
    """同名异义分析：节点关联边按对端顶层章聚成语境簇（规则可复算），产出拆分计划"""
    from app.kg_pipeline.node_split import NodeSplitError, analyze_split, cache_split_plan

    req.graph_name = await require_graph_access(req.graph_name, write=False)
    try:
        plan = await asyncio.to_thread(analyze_split, req.graph_name, req.node_name)
    except NodeSplitError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"拆分分析失败: {e}")
    task_id = await cache_split_plan(plan)
    return {"task_id": task_id, **plan}


@router.post("/split/confirm/{task_id}")
async def confirm_node_split(task_id: str, req: SplitConfirmRequest):
    """确认拆分：单事务新建拆分节点并重定向裁决簇的边（题目/掌握度保留在原名节点）"""
    from app.kg_pipeline.node_split import NodeSplitError, confirm_split, load_split_plan

    try:
        plan = await load_split_plan(task_id)
        await require_graph_access(plan.get("graph_name"), write=True)
        result = await asyncio.to_thread(confirm_split, plan, req.sense_index, req.new_name)
    except NodeSplitError as e:
        msg = str(e)
        status = 409 if "已存在" in msg or "不能与原名相同" in msg or "越界" in msg else 404
        raise HTTPException(status_code=status, detail=msg)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"拆分落库失败: {e}")
    return {"task_id": task_id, "status": "completed", **result}
