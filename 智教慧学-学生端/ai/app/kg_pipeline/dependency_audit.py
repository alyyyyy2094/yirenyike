"""依赖边体检共享核（脚本与建图流水线共用的唯一实现——禁止第二套体检口径）。

背景（2026-10-12 技能树 M2 数据治理）：技能树闯关/可学清单/前置链路点亮消费同一套
「依赖/前提」边做解锁判定，视图分层已改为教材章序锚定。依赖边质量影响解锁语义：
  A. 跨章零前置枢纽——同章边清退后"零前置=无跨章前置"（章内时序由教材顺序保证），
     仅度数前 15% 且无任何前置的枢纽概念列出供人工裁决（信息性提示非失真定性）；
  B. 前置环集群——沿依赖边互指的连通分量（解锁判定宁解锁勿假锁，环=全员解锁）；
  C1. 跨章方向可疑边——前置的所有编号章序晚于依赖方的所有编号章序（min>max 消除
      笔记章单边挂接假阳性），多为方向错置或涵盖冒充依赖；
  C2. 同章/未挂接端点的依赖边——章内先后由教材顺序保证，信息性计数（不参与锁定）；
  D. 章序分布概览。

口径与前端 computeSkillStates/computeMainChapters（skillTree.ts）保持一致：
主章 = 直接挂接章沿"包含"链上溯到根章的直接子章，多父取教材序最小者。
"""
from __future__ import annotations

import re

PREREQ_RELATIONS = {"依赖", "前提"}
CONTAIN_RELATION = "包含"
HUB_TOP_FRACTION = 0.15  # 无前置枢纽：全关系度数排名前 15%
_UNORDERED = 10**9


def chapter_order(name: str) -> int:
    """章教材序：「第N章」优先；数字开头子章名（"5.6 哈夫曼树"→5）次之；无编号靠后。"""
    m = re.search(r"第(\d+)章", name)
    if m:
        return int(m.group(1))
    m = re.match(r"\s*(\d+)(?:\.\d+)?", name)
    return int(m.group(1)) if m else _UNORDERED


def audit_dependency_graph(
    nodes: dict[str, dict], edges: list[tuple[str, str, str]]
) -> dict:
    """对一张图（节点/边内存表示）做依赖边体检，返回结构化报告。

    Args:
        nodes: {node_id: {"name": str, "type": str}}（type=="Chapter" 为章节节点）
        edges: [(source_id, target_id, relationship_name)]
    Returns:
        见模块 docstring；清单条目为人类可读结构（全量返回，截断由消费方决定——
        脚本打印全量清单，流水线写 quality_report 时自行取头部）。
    """
    name = {nid: d.get("name", nid) for nid, d in nodes.items()}
    is_chapter = {nid for nid, d in nodes.items() if d.get("type") == "Chapter"}

    # 章 → 直接包含成员（知识点）；章父子（父章 id → 直接子章 id）
    chapter_of: dict[str, list[str]] = {}
    parent_of: dict[str, str] = {}
    for s, d, rel in edges:
        if rel != CONTAIN_RELATION or s not in nodes or d not in nodes:
            continue
        if s not in is_chapter:
            continue
        if d in is_chapter:
            parent_of.setdefault(d, s)
        else:
            chapter_of.setdefault(d, [])
            if s not in chapter_of[d]:
                chapter_of[d].append(s)

    top = {nid for nid in is_chapter if nid not in parent_of}
    root_cache: dict[str, str] = {}
    root_name_of = {nid: name[nid] for nid in top}

    def main_chapter(chapter_id: str) -> str:
        if chapter_id in root_cache:
            return root_cache[chapter_id]
        chain: list[str] = []
        seen = {chapter_id}
        cur = chapter_id
        while cur not in root_cache:
            chain.append(cur)
            parent = parent_of.get(cur)
            # 停在顶层章的直接子章（parent 是顶层 / 无 parent），或防环兜底
            if not parent or parent == cur or parent in seen or not parent_of.get(parent):
                break
            seen.add(parent)
            cur = parent
        result = root_cache.get(cur) or root_name_of.get(cur) or name.get(cur, "未挂接")
        for nid in chain:
            root_cache[nid] = result
        return result

    main_chapter_of: dict[str, str] = {}
    for nid in nodes:
        if nid in is_chapter:
            continue
        chapters = [c for c in chapter_of.get(nid, []) if c in is_chapter]
        if not chapters:
            main_chapter_of[nid] = "未挂接"
            continue
        mains = {main_chapter(cid) for cid in chapters}
        main_chapter_of[nid] = sorted(
            mains, key=lambda c: (chapter_order(c), c))[0]

    dep_edges = [(s, d) for s, d, rel in edges
                 if rel in PREREQ_RELATIONS and s in nodes and d in nodes and s != d]

    degree: dict[str, int] = {}
    for s, d, _ in edges:
        degree[s] = degree.get(s, 0) + 1
        degree[d] = degree.get(d, 0) + 1

    def chapter_orders(nid: str) -> list[int]:
        chapters = {main_chapter_of.get(nid, "未挂接")}
        chapters |= set(chapter_of.get(nid, []))
        orders = [chapter_order(name[c]) for c in chapters if c in name
                  and chapter_order(name[c]) < _UNORDERED]
        return orders or [_UNORDERED]

    # A. 无前置枢纽（度数前 15% 且零前置）
    kp_ids = [nid for nid in nodes if nid not in is_chapter]
    prereq: dict[str, list[str]] = {}
    for s, d in dep_edges:
        prereq.setdefault(d, [])
        if s not in prereq[d]:
            prereq[d].append(s)
    ranked = sorted(kp_ids, key=lambda nid: degree.get(nid, 0), reverse=True)
    hub_cut = max(1, round(len(kp_ids) * HUB_TOP_FRACTION))
    hubs = []
    for nid in ranked[:hub_cut]:
        if prereq.get(nid):
            continue
        downstream = [name.get(other, other) for other, sources in prereq.items() if nid in sources]
        hubs.append({
            "name": name.get(nid, nid),
            "chapter": main_chapter_of.get(nid, "未挂接"),
            "degree": degree.get(nid, 0),
            "downstream": downstream[:6],
        })

    # B. 前置环集群（DFS 自达 + 环内并查归并）
    cyclic: set[str] = set()
    for start in prereq:
        stack = list(prereq[start])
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
    cyc_adj: dict[str, list[str]] = {}
    for s, d in dep_edges:
        if s in cyclic and d in cyclic:
            cyc_adj.setdefault(s, []).append(d)
            cyc_adj.setdefault(d, []).append(s)
    comp_of: dict[str, int] = {}
    cycles: list[dict] = []
    comp = 0
    for start in cyclic:
        if start in comp_of:
            continue
        for nid in (start,):
            stack = [nid]
            while stack:
                cur = stack.pop()
                if cur in comp_of:
                    continue
                comp_of[cur] = comp
                stack.extend(cyc_adj.get(cur, []))
        members = sorted(nid for nid, c in comp_of.items() if c == comp)
        inner = [f"{name.get(s, s)}→{name.get(d, d)}" for s, d in dep_edges
                 if comp_of.get(s) == comp and comp_of.get(d) == comp]
        cycles.append({"members": [name.get(m, m) for m in members], "inner_edges": inner})
        comp += 1

    # C1/C2. 方向可疑与同章边
    suspicious, same_chapter_list = [], []
    for s, d in dep_edges:
        cs, cd = main_chapter_of.get(s, "未挂接"), main_chapter_of.get(d, "未挂接")
        if cs == "未挂接" or cd == "未挂接" or cs == cd:
            same_chapter_list.append((s, d, cs))
        elif min(chapter_orders(s)) > max(chapter_orders(d)):
            suspicious.append({
                "source": name.get(s, s), "target": name.get(d, d),
                "source_chapter": cs, "target_chapter": cd,
            })
    suspicious.sort(key=lambda x: (chapter_order(x["target_chapter"]), x["target"]))

    by_chapter: dict[str, int] = {}
    for nid in kp_ids:
        by_chapter[main_chapter_of.get(nid, "未挂接")] = (
            by_chapter.get(main_chapter_of.get(nid, "未挂接"), 0) + 1)

    return {
        "knowledge_points": len(kp_ids),
        "prereq_edges": len(dep_edges),
        "zero_prereq_count": sum(1 for nid in kp_ids if not prereq.get(nid)),
        "hubs_without_prereq": hubs,
        "cycles": cycles,
        "cross_chapter_suspicious": suspicious,
        "same_chapter_edges": [
            {"source": name.get(s, s), "target": name.get(d, d), "chapter": cs}
            for s, d, cs in same_chapter_list
        ],
        "chapter_distribution": dict(sorted(
            by_chapter.items(), key=lambda kv: (chapter_order(kv[0]), kv[0]))),
    }
