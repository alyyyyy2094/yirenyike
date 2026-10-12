"""依赖边体检：扫描基准图「依赖/前提」边的语义质量，产出治理清单（只读不改图）。

背景（2026-10-12 技能树 M2 落地后数据体检 + 拍板修订）：技能树闯关/可学清单/前置链路
点亮三处消费同一套「依赖/前提」边做**解锁判定**；视图分层已改为**教材章序锚定**
（依赖边存在概念粒度不一致的链式噪声——细术语逐词互挂出 14+ 层链，逐段都"合理"
串联却荒谬，撑不起拓扑分层；拍板修订见 STATUS）。依赖边质量仍影响三处解锁语义。

清单口径（环分量同前端旧版收缩逻辑）：
  A. 无前置枢纽——零前置知识点中全关系度数排名前 15% 者：2026-10-12 同章依赖边
     全量清退后，依赖边只承载**跨章先修时序**（解锁判定同章边不锁、章内先后由教材
     顺序保证），故零前置=无跨章前置，仅作跨章入口的信息性提示（如跨章枢纽概念
     "图"确应依赖"树"），不再视为章内失真；
  B. 前置环集群——沿依赖边互指的连通分量（解锁判定宁解锁勿假锁，环=全员解锁）：
     同域概念互指应定单向或删边；
  C. 跨章方向可疑边——前置节点的主章教材序 **晚于** 依赖方主章（如"栈→队列"、
     "Kruskal算法→排序"）：学习时序上前置应不晚于依赖方，晚于者多为方向错置或
     涵盖冒充依赖；同章内部依赖边一并列出（章内先后由教材顺序保证，无需依赖边）；
  D. 章序分布——各章知识点数概览（与技能树视图分层同口径）。

用法（Git Bash，ai 目录下）：
    .venv/Scripts/python.exe scripts/audit_dependency_edges.py [graph_name]
不传 graph_name 时解析默认图。只读不改图，结果全部打印到 stdout。
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.age_client import connect_age, execute_cypher  # noqa: E402
from app.kg_pipeline.queries import _strip_agtype  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402

PREREQ_RELATIONS = {"依赖", "前提"}
HUB_TOP_FRACTION = 0.15  # 无前置枢纽：全关系度数排名前 15%


def _rows(cur, graph_name: str, body: str, columns: str):
    execute_cypher(cur, graph_name, body, columns)
    return cur.fetchall()


def _strip_json_list(raw) -> list:
    try:
        value = json.loads(_strip_agtype(raw) or "[]")
    except (TypeError, ValueError):
        value = [_strip_agtype(raw)]
    return value if isinstance(value, list) else [value]


def chapter_order(name: str) -> int:
    """章教材序：「第N章」优先；数字开头的子章名（"5.6 哈夫曼树与哈夫曼编码"→5）次之。"""
    m = re.search(r"第(\d+)章", name)
    if m:
        return int(m.group(1))
    m = re.match(r"\s*(\d+)(?:\.\d+)?", name)
    return int(m.group(1)) if m else 10**9


def load_graph(cur, graph_name: str):
    """读实体/边/挂接章，并按前端同口径计算知识点主章（根章的直接子章）。

    返回 (nodes, edges, chapter_of, main_chapter)。"""
    nodes: dict[str, dict] = {}
    for row in _rows(cur, graph_name, "MATCH (n:Entity) RETURN n.id, n.name, n.type",
                     "nid agtype, name agtype, type agtype"):
        node_id = _strip_agtype(row[0])
        nodes[node_id] = {"name": _strip_agtype(row[1]), "type": _strip_agtype(row[2])}
    edges: list[tuple[str, str, str]] = []
    for row in _rows(cur, graph_name,
                     "MATCH (a:Entity)-[r:RELATION]->(b:Entity) "
                     "RETURN a.id, b.id, r.relationship_name",
                     "src agtype, dst agtype, rel agtype"):
        edges.append((_strip_agtype(row[0]), _strip_agtype(row[1]), _strip_agtype(row[2])))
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

    kp_ids = [nid for nid, n in nodes.items() if n["type"] != "Chapter"]
    dep_edges = [(s, d) for s, d, rel in edges
                 if rel in PREREQ_RELATIONS and s in nodes and d in nodes and s != d]
    degree: dict[str, int] = {}
    for s, d, _ in edges:
        degree[s] = degree.get(s, 0) + 1
        degree[d] = degree.get(d, 0) + 1
    name = lambda nid: nodes.get(nid, {}).get("name", nid)  # noqa: E731
    chap = lambda nid: main_chapter_of.get(nid, "未挂接")  # noqa: E731

    prereq: dict[str, list[str]] = {}
    for s, d in dep_edges:
        prereq.setdefault(d, [])
        if s not in prereq[d]:
            prereq[d].append(s)
    cyclic: set[str] = set()
    for start in prereq:
        stack = list(prereq.get(start, []))
        seen: set[str] = set()
        while stack:
            cur = stack.pop()
            if cur == start:
                cyclic.add(start)
                break
            if cur in seen:
                continue
            seen.add(cur)
            stack.extend(prereq.get(cur, []))
    comp_of: dict[str, int] = {}
    cyc_adj: dict[str, list[str]] = {}
    for dst, sources in prereq.items():
        for src in sources:
            if src in cyclic and dst in cyclic:
                cyc_adj.setdefault(src, []).append(dst)
                cyc_adj.setdefault(dst, []).append(src)
    comp = 0
    for start in cyclic:
        if start in comp_of:
            continue
        comp_of[start] = comp
        stack = [start]
        while stack:
            cur = stack.pop()
            for nxt in cyc_adj.get(cur, []):
                if nxt not in comp_of:
                    comp_of[nxt] = comp
                    stack.append(nxt)
        comp += 1

    print(f"[audit] graph={graph}  知识点 {len(kp_ids)} 个，依赖/前提边 {len(dep_edges)} 条")

    # D. 章序分布（与技能树视图分层同口径）
    by_chapter: dict[str, int] = {}
    for nid in kp_ids:
        by_chapter[chap(nid)] = by_chapter.get(chap(nid), 0) + 1
    zero = [nid for nid in kp_ids if not prereq.get(nid)]
    print(f"[audit] D. 章序分布（视图分层口径）：{len(by_chapter)} 章；零前置 {len(zero)} 个"
          f"（{len(zero) * 100 // max(1, len(kp_ids))}%，决定可学清单规模）")
    for chapter in sorted(by_chapter, key=lambda c: (chapter_order(c), c)):
        print(f"        {chapter}：{by_chapter[chapter]} 点")

    # A. 无前置枢纽（零前置 ∩ 度数前 15%）
    ranked = sorted(kp_ids, key=lambda nid: degree.get(nid, 0), reverse=True)
    hub_cut = max(1, round(len(kp_ids) * HUB_TOP_FRACTION))
    hub_ids = {nid for nid in ranked[:hub_cut] if not prereq.get(nid)}
    print(f"[audit] A. 跨章零前置枢纽（度数前 {HUB_TOP_FRACTION:.0%} 且零前置）{len(hub_ids)} 个"
          "——同章边已清退，零前置=无跨章前置；仅跨章枢纽概念需补边（章内时序由教材顺序保证）：")
    for nid in sorted(hub_ids, key=lambda x: degree.get(x, 0), reverse=True):
        downstream = [name(other) for other, sources in prereq.items() if nid in sources]
        print(f"  {name(nid)}（度 {degree.get(nid, 0)}｜{chap(nid)}｜下游 {len(downstream)} 个："
              f"{'、'.join(downstream[:6])}{'…' if len(downstream) > 6 else ''}）")

    # B. 前置环集群
    comps: dict[int, list[str]] = {}
    for nid, c in comp_of.items():
        comps.setdefault(c, []).append(nid)
    print(f"[audit] B. 前置环集群 {len(comps)} 组（同域互指应定单向或删边；解锁判定环内全员解锁）：")
    for c, members in sorted(comps.items()):
        inner = [f"{name(s)}→{name(d)}" for (s, d) in dep_edges
                 if comp_of.get(s) == c and comp_of.get(d) == c]
        print(f"  [{'、'.join(sorted(name(m) for m in members))}]  内部边：{'、'.join(inner)}")

    # C. 跨章方向可疑边（高置信：前置的所有挂接章序都晚于依赖方的所有挂接章序——
    # 多父并集挂接下用"min(前置) > max(依赖方)"消除单边挂接笔记章造成的假阳性）
    def chapter_orders(nid: str) -> list[int]:
        # 只收「编号章」的序（笔记/结语等无编号章不参与——它们挂在知识点上会污染
        # 方向判定）；两端全部只有无编号章才兜底为"最晚"
        chapters = {main_chapter_of.get(nid, "未挂接")}
        chapters |= {c for c in chapter_of.get(nid, []) if c in is_chapter}
        orders = [chapter_order(c) for c in chapters if chapter_order(c) < 10**9]
        return orders or [10**9]

    suspicious, in_chapter = [], []
    for s, d in dep_edges:
        cs, cd = chap(s), chap(d)
        if cs == "未挂接" or cd == "未挂接" or cs == cd:
            in_chapter.append((s, d, cs))
        elif min(chapter_orders(s)) > max(chapter_orders(d)):
            suspicious.append((s, d, cs, cd))
    suspicious.sort(key=lambda x: (chapter_order(x[3]), x[1]))
    print(f"[audit] C1. 跨章方向可疑边 {len(suspicious)} 条"
          "（前置章序晚于依赖方章序——学习时序上前置应不晚于依赖方，多为方向错置或涵盖冒充）：")
    for s, d, cs, cd in suspicious:
        print(f"  {name(s)} -> {name(d)}   ｜{cs}(前置) 晚于 {cd}(依赖方)")
    print(f"[audit] C2. 同章内部依赖边 {len(in_chapter)} 条"
        "（章内先后由教材顺序保证，无需依赖边表达——可酌情删减；『未挂接章』两端按信息列出）：")
    for s, d, c in in_chapter:
        print(f"  {name(s)} -> {name(d)}   ｜{c}")

    print(
        "[audit] 裁决提示：A 类补边方向 = 先修概念 → 该枢纽（仅跨章枢纽需补，章内零前置正常）；"
        "B 类同域互指定单向（更基础者为 source）；\n"
        "        C1 类核对教材序后翻转或删除；C2 类同章边可删（分层已用章序锚定，删后仅影响解锁判定）。\n"
        "        全部为只读体检，修复请走图谱页节点/边 CRUD 或合并链路，勿直接改库。"
    )


if __name__ == "__main__":
    audit(sys.argv[1] if len(sys.argv) > 1 else None)
