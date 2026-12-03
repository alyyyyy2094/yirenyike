"""依赖边体检：扫描基准图「依赖/前提」边的语义质量，产出治理清单（只读不改图）。

背景（2026-10-12 技能树 M2 落地后数据体检 + 拍板修订）：技能树闯关/可学清单/前置链路
点亮三处消费同一套「依赖/前提」边做**解锁判定**；视图分层已改为**教材章序锚定**。
依赖边质量仍影响三处解锁语义。

分类口径与建图流水线的 quality_report.audit **共用同一实现**
（app/kg_pipeline/dependency_audit.py——脚本与流水线唯一体检核，禁止第二套口径）：
  A. 无前置枢纽——零前置知识点中全关系度数排名前 15% 者：同章依赖边清退后，
     零前置=无跨章前置，仅作跨章入口的信息性提示（如跨章枢纽概念"图"确应依赖
     "树"），不再视为章内失真；
  B. 前置环集群——沿依赖边互指的连通分量（解锁判定宁解锁勿假锁，环=全员解锁）：
     同域概念互指应定单向或删边；
  C1. 跨章方向可疑边——前置节点的所有编号章序晚于依赖方（min>max 消除笔记章
      单边挂接假阳性）：多为方向错置或涵盖冒充依赖；
  C2. 同章/未挂接端点依赖边——章内先后由教材顺序保证，信息性列出；
  D. 章序分布——各章知识点数概览（与技能树视图分层同口径）。

用法（Git Bash，ai 目录下）：
    .venv/Scripts/python.exe scripts/audits/audit_dependency_edges.py [graph_name]
不传 graph_name 时解析默认图。只读不改图，结果全部打印到 stdout。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.age_client import connect_age, execute_cypher  # noqa: E402
from app.kg_pipeline.dependency_audit import (  # noqa: E402
    HUB_TOP_FRACTION, audit_dependency_graph)
from app.kg_pipeline.edge_relations import relations_of  # noqa: E402
from app.kg_pipeline.queries import _strip_agtype  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402


def _rows(cur, graph_name: str, body: str, columns: str):
    execute_cypher(cur, graph_name, body, columns)
    return cur.fetchall()


def _strip_json_list(raw) -> list:
    import json
    from app.kg_pipeline.queries import _strip_agtype as strip
    try:
        value = json.loads(strip(raw) or "[]")
    except (TypeError, ValueError):
        value = [strip(raw)]
    return value if isinstance(value, list) else [value]


def chapter_order(name: str) -> int:
    from app.kg_pipeline.dependency_audit import chapter_order as co
    return co(name)


def load_graph(cur, graph_name: str):
    """读实体/边/挂接章，并按前端同口径计算知识点主章（根章的直接子章）。

    返回 (nodes, edges, chapter_of, main_chapter_of, is_chapter)。"""
    nodes: dict[str, dict] = {}
    for row in _rows(cur, graph_name, "MATCH (n:Entity) RETURN n.id, n.name, n.type",
                     "nid agtype, name agtype, type agtype"):
        nodes[_strip_agtype(row[0])] = {"name": _strip_agtype(row[1]), "type": _strip_agtype(row[2])}
    edges: list[tuple[str, str, str]] = []
    for row in _rows(cur, graph_name,
                     "MATCH (a:Entity)-[r:RELATION]->(b:Entity) "
                     "RETURN a.id, b.id, r.relationship_name, r.relations",
                     "src agtype, dst agtype, rel agtype, relations agtype"):
        source, destination, relation, raw_relations = map(_strip_agtype, row)
        for item in relations_of({
            "relationship_name": relation,
            "relations": raw_relations,
        }):
            edges.append((source, destination, item["relationship_name"]))
    chapter_of: dict[str, list[str]] = {}
    for row in _rows(cur, graph_name,
                     "MATCH (c:Entity)-[:RELATION {relationship_name:'包含'}]->(k:Entity) "
                     "WHERE c.type = 'Chapter' RETURN k.id, collect(c.name)",
                     "kid agtype, chapters agtype"):
        chapter_of[_strip_agtype(row[0])] = [
            str(c) for c in _strip_json_list(row[1])]
    # 章父子（父章 id → 直接子章 id）；知识点主章 = 直接挂接章上溯到「父章是顶层」的那层
    parent_of: dict[str, str] = {}
    is_chapter = {nid for nid, n in nodes.items() if n["type"] == "Chapter"}
    for row in _rows(cur, graph_name,
                     "MATCH (p:Entity {type:'Chapter'})-[:RELATION {relationship_name:'包含'}]->"
                     "(c:Entity {type:'Chapter'}) RETURN p.id, c.id",
                     "pid agtype, cid agtype"):
        pid, cid = _strip_agtype(row[0]), _strip_agtype(row[1])
        parent_of.setdefault(cid, pid)
    top = {nid for nid in is_chapter if nid not in parent_of}
    root_cache: dict[str, str] = {}
    root_name_of: dict[str, str] = {nid: nodes[nid]["name"] for nid in top}

    def main_chapter(chapter_id: str) -> str:
        if chapter_id in root_cache:
            return root_cache[chapter_id]
        chain: list[str] = []
        seen = {chapter_id}
        cur_id = chapter_id
        while cur_id not in root_cache:
            chain.append(cur_id)
            parent = parent_of.get(cur_id)
            # 停在顶层章的直接子章（parent 是顶层 / 无 parent），或防环兜底
            if not parent or parent == cur_id or parent in seen or not parent_of.get(parent):
                break
            seen.add(parent)
            cur_id = parent
        name = root_cache.get(cur_id) or root_name_of.get(cur_id) or nodes.get(cur_id, {}).get("name", "未挂接")
        for nid in chain:
            root_cache[nid] = name
        return name

    main_chapter_of: dict[str, str] = {}
    for nid in nodes:
        if nodes[nid]["type"] == "Chapter":
            continue
        chapters = [c for c in chapter_of.get(nid, []) if c in is_chapter]
        if not chapters:
            main_chapter_of[nid] = "未挂接"
            continue
        mains = {main_chapter(cid) for cid in chapters}
        # 多章归属（并集语义）取教材序最小者——知识点归入最早可学的章，确定性稳定
        main_chapter_of[nid] = sorted(mains, key=lambda c: (chapter_order(c), c))[0]
    return nodes, edges, chapter_of, main_chapter_of, is_chapter


def audit(graph_name: str | None = None) -> None:
    storage = AgeStorage(graph_name=graph_name)
    graph = storage._graph_name
    conn = connect_age()
    try:
        with conn.cursor() as cur:
            nodes, edges, chapter_of, main_chapter_of, is_chapter = load_graph(cur, graph)
    finally:
        conn.close()

    # 分类判定全部来自共享体检核（与建图流水线 quality_report.audit 同一实现）
    report = audit_dependency_graph(nodes, edges)
    chap = lambda nid: main_chapter_of.get(nid, "未挂接")  # noqa: E731

    print(f"[audit] graph={graph}  知识点 {report['knowledge_points']} 个，"
          f"依赖/前提边 {report['prereq_edges']} 条")

    # D. 章序分布（与技能树视图分层同口径）
    zero = report["zero_prereq_count"]
    kp = report["knowledge_points"]
    print(f"[audit] D. 章序分布（视图分层口径）：{len(report['chapter_distribution'])} 章；"
          f"零前置 {zero} 个（{zero * 100 // max(1, kp)}%，决定可学清单规模）")
    for chapter, count in report["chapter_distribution"].items():
        print(f"        {chapter}：{count} 点")

    # A. 无前置枢纽（零前置 ∩ 度数前 15%）
    print(f"[audit] A. 跨章零前置枢纽（度数前 {HUB_TOP_FRACTION:.0%} 且零前置）"
          f"{len(report['hubs_without_prereq'])} 个"
          "——同章边已清退，零前置=无跨章前置；仅跨章枢纽概念需补边（章内时序由教材顺序保证）：")
    for hub in report["hubs_without_prereq"]:
        downstream = hub["downstream"]
        print(f"  {hub['name']}（度 {hub['degree']}｜{hub['chapter']}｜下游 {len(downstream)} 个："
              f"{'、'.join(downstream)}{'…' if len(downstream) > 6 else ''}）")

    print(f"[audit] B. 前置环集群 {len(report['cycles'])} 组"
          "（同域互指应定单向或删边；解锁判定环内全员解锁）：")
    for cyc in report["cycles"]:
        print(f"  [{'、'.join(cyc['members'])}]  内部边：{'、'.join(cyc['inner_edges'])}")

    sus = report["cross_chapter_suspicious"]
    print(f"[audit] C1. 跨章方向可疑边 {len(sus)} 条"
          "（前置章序晚于依赖方章序——学习时序上前置应不晚于依赖方，多为方向错置或涵盖冒充）：")
    for item in sus:
        print(f"  {item['source']} -> {item['target']}   ｜"
              f"{item['source_chapter']}(前置) 晚于 {item['target_chapter']}(依赖方)")

    same = report["same_chapter_edges"]
    print(f"[audit] C2. 同章内部依赖边 {len(same)} 条"
        "（章内先后由教材顺序保证，无需依赖边表达——可酌情删减；『未挂接章』两端按信息列出）：")
    for item in same:
        print(f"  {item['source']} -> {item['target']}   ｜{item['chapter']}")

    print(
        "[audit] 裁决提示：A 类补边方向 = 先修概念 → 该枢纽（仅跨章枢纽需补，章内零前置正常）；"
        "B 类同域互指定单向（更基础者为 source）；\n"
        "        C1 类核对教材序后翻转或删除；C2 类同章边可删（分层已用章序锚定，删后仅影响解锁判定）。\n"
        "        全部为只读体检，修复请走图谱页节点/边 CRUD 或合并链路，勿直接改库。"
    )


if __name__ == "__main__":
    audit(sys.argv[1] if len(sys.argv) > 1 else None)
