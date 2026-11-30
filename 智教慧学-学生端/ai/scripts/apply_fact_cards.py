"""把试点事实卡写入 AGE 节点 `fact_cards` JSON 属性（默认 dry-run）。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.age_client import connect_age, execute_cypher
from app.kg_pipeline.storage import AgeStorage

DATA = Path(r"G:\数媒\智教慧学-学生端\docs\audits\kg-baseline-2026-11-29\fact-cards-pilot-2026-11-30.json")
LOG = DATA.with_name("fact-cards-apply-2026-11-30.json")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    data = json.loads(DATA.read_text(encoding="utf-8"))
    storage = AgeStorage()
    conn = connect_age()
    results = []
    try:
        with conn.cursor() as cur:
            for card in data["cards"]:
                execute_cypher(
                    cur, storage._graph_name,
                    "MATCH (n:Entity {name: $name}) RETURN n.id",
                    "id agtype",
                    {"name": card["node"]},
                )
                row = cur.fetchone()
                if not row:
                    print("MISSING", card["node"])
                    continue
                from app.kg_pipeline.queries import _strip_agtype
                node_id = _strip_agtype(row[0])
                print(("APPLY " if args.apply else "DRY   ") + card["node"] + " -> " + node_id)
                if args.apply:
                    execute_cypher(
                        cur, storage._graph_name,
                        "MATCH (n:Entity {id: $id}) SET n.fact_cards = $cards",
                        "n agtype",
                        {"id": node_id,
                         "cards": json.dumps([card], ensure_ascii=False)},
                    )
                results.append({"node": card["node"], "node_id": node_id})
    finally:
        conn.close()
    if args.apply:
        LOG.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("applied", len(results), "log", LOG)
    else:
        print("dry-run only; add --apply to write")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
