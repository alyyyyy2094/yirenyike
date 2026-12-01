"""教学实验分组与揭盲前冻结的统计口径。

只做确定性分组和描述统计，不写数据库、不判分、不做因果推断。
分组按账号 + 课程 + 实验版本哈希，首次进入即固定；回访缺失保留在分母。
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Iterable

EXPERIMENT_VERSION = "bfs-transfer/1"
GROUPS = ("A", "B", "C")
WINDOW_HOURS = (24, 72)


@dataclass(frozen=True)
class ExperimentSpec:
    version: str = EXPERIMENT_VERSION
    groups: tuple[str, ...] = GROUPS
    window_hours: tuple[int, int] = WINDOW_HOURS
    assignment: str = "sha256(student_id, course_id, version) mod 3"
    dedupe: str = "首次分组固定；同一账号同一课程不重复分配"
    followup: str = "24～72 小时无提示新题首答；未回访保留在分母"


SPEC = ExperimentSpec()


def assign_group(student_id: int, course_id: int, *, version: str = EXPERIMENT_VERSION) -> str:
    """确定性分组；同一账号、课程和实验版本始终得到同一组。"""
    raw = f"{version}:{int(student_id)}:{int(course_id)}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return GROUPS[int(digest[:8], 16) % len(GROUPS)]


def summarize(rows: Iterable[dict]) -> dict:
    """按组汇总首次作答、回访和隔日迁移；缺失值不伪造为失败或成功。"""
    buckets = {group: {
        "group": group, "assigned": 0, "first_attempt": 0, "first_correct": 0,
        "assisted": 0, "returned": 0, "delayed_attempt": 0, "delayed_correct": 0,
        "minutes_total": 0.0, "steps_total": 0,
    } for group in GROUPS}
    for row in rows:
        group = str(row.get("group") or "")
        if group not in buckets:
            continue
        bucket = buckets[group]
        bucket["assigned"] += 1
        if row.get("first_attempt") is not None:
            bucket["first_attempt"] += 1
            bucket["first_correct"] += int(bool(row.get("first_correct")))
        if row.get("assisted") is not None:
            bucket["assisted"] += int(bool(row.get("assisted")))
        if row.get("returned") is not None:
            bucket["returned"] += int(bool(row.get("returned")))
        if row.get("delayed_attempt") is not None:
            bucket["delayed_attempt"] += 1
            bucket["delayed_correct"] += int(bool(row.get("delayed_correct")))
        if isinstance(row.get("minutes"), (int, float)):
            bucket["minutes_total"] += float(row["minutes"])
        if isinstance(row.get("steps"), int):
            bucket["steps_total"] += row["steps"]
    for bucket in buckets.values():
        first = bucket["first_attempt"]
        delayed = bucket["delayed_attempt"]
        assigned = bucket["assigned"]
        bucket["first_accuracy"] = round(bucket["first_correct"] / first, 3) if first else None
        bucket["assisted_rate"] = round(bucket["assisted"] / first, 3) if first else None
        bucket["return_rate"] = round(bucket["returned"] / assigned, 3) if assigned else None
        bucket["delayed_accuracy"] = round(bucket["delayed_correct"] / delayed, 3) if delayed else None
        bucket["avg_minutes"] = round(bucket["minutes_total"] / first, 2) if first else None
        bucket["avg_steps"] = round(bucket["steps_total"] / first, 2) if first else None
        bucket.pop("minutes_total")
        bucket.pop("steps_total")
    return {
        "version": EXPERIMENT_VERSION,
        "window_hours": list(WINDOW_HOURS),
        "groups": [buckets[group] for group in GROUPS],
        "note": "只做描述统计；未回访保留在分母，不把缺失当失败或成功，也不做因果结论。",
    }
