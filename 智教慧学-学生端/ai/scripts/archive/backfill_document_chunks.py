"""为已有图谱补灌 pgvector 向量切片（document_chunks），幂等防重复。

背景：主建图路径的 Step 7 会写 pgvector，但两类存量场景没有切片——
① 基准图建图时 BGE 服务未部署（document_chunks=0）；
② 追加合并路径（append=true）在差集预览后直接返回，跳过 Step 7。
本脚本对指定 Markdown 语料重跑切片与实体标注后调用 DocIngestion 入库，
不重跑 LLM 抽取、不改动图谱本身。

实体标注不重新抽取：按"图节点名出现在切片文本中"恢复（RAG 第二阶段
图信号融合按实体度数加权，此标注即融合依据），与名字挂接纪律一致——
节点名直接取自图数据接口返回值。

用法（Git Bash，ai 目录下）：
    .venv/Scripts/python.exe scripts/archive/backfill_document_chunks.py <markdown路径> [kg_graph_id]
不传 kg_graph_id 时使用解析出的默认图；已有切片时拒绝执行（--force 覆盖）。
"""
import asyncio
import sys
from pathlib import Path

from app.config import settings
from app.engines.rag.ingestion import DocIngestion
from app.kg_pipeline.chunking import MarkdownChunker
from app.kg_pipeline.queries import list_nodes
from app.kg_pipeline.storage import AgeStorage

# 仅允许补灌仓库内语料（智教慧学-学生端/ 下），杜绝脚本被指到任意路径
PROJECT_ROOT = Path(__file__).resolve().parents[3]


async def _existing_count(kg_graph_id: int) -> int:
    import asyncpg

    conn = await asyncpg.connect(DocIngestion().pg_dsn)
    try:
        return await conn.fetchval(
            "SELECT count(*) FROM document_chunks WHERE kg_graph_id = $1",
            kg_graph_id,
        )
    finally:
        await conn.close()


async def run(markdown_path: Path, kg_graph_id: int | None, force: bool) -> None:
    if not markdown_path.is_file():
        raise SystemExit(f"文件不存在: {markdown_path}")
    if PROJECT_ROOT not in markdown_path.parents:
        raise SystemExit(f"仅允许补灌仓库内语料（{PROJECT_ROOT} 下）: {markdown_path}")
    markdown_text = markdown_path.read_text(encoding="utf-8")

    graph_name = AgeStorage(graph_name=None)._graph_name
    if not graph_name:
        raise SystemExit("kg_graphs 表为空，无目标图谱")
    nodes = list_nodes(graph_name=graph_name)
    node_names = [n["name"] for n in nodes if n.get("name")]
    print(f"[backfill] 目标图: {graph_name}（节点 {len(node_names)} 个）")

    chunks = MarkdownChunker().chunk(markdown_text)
    print(f"[backfill] 切片: {len(chunks)} 个（来源 {markdown_path.name}）")

    # 实体标注：图节点名在该切片文本中出现即计入（不重跑 LLM）
    entities_per_chunk: dict[int, list[str]] = {}
    for chunk in chunks:
        hits = [name for name in node_names if name in chunk.text]
        if hits:
            entities_per_chunk[chunk.chunk_index] = hits

    if kg_graph_id is None:
        # 默认取该图的 kg_graphs.id（按图名精确匹配）
        import psycopg2

        conn = psycopg2.connect(
            host=settings.AGE_HOST, port=settings.AGE_PORT, dbname=settings.AGE_DB,
            user=settings.AGE_USER, password=settings.AGE_PASSWORD,
        )
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM kg_graphs WHERE graph_name = %s "
                    "ORDER BY created_at DESC LIMIT 1",
                    (graph_name,),
                )
                row = cur.fetchone()
                if not row:
                    raise SystemExit(f"kg_graphs 表中找不到图 {graph_name}")
                kg_graph_id = row[0]
        finally:
            conn.close()

    existing = await _existing_count(kg_graph_id)
    if existing and not force:
        raise SystemExit(
            f"kg_graph_id={kg_graph_id} 已有 {existing} 条切片，"
            f"如确认重复灌入请加 --force"
        )

    inserted = await DocIngestion().ingest(
        chunks=chunks,
        entities_per_chunk=entities_per_chunk,
        kg_graph_id=kg_graph_id,
        course_id=None,
        source=markdown_path.name,
    )
    print(f"[backfill] 已写入 {inserted} 条子切片（kg_graph_id={kg_graph_id}）")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--force"]
    if not args:
        raise SystemExit(__doc__)
    asyncio.run(run(
        Path(args[0]).resolve(),
        int(args[1]) if len(args) > 1 else None,
        "--force" in sys.argv,
    ))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
