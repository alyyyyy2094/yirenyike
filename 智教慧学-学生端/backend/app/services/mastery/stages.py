"""Mastery Path 阶段映射：只做展示/建议，不创建第二套掌握度账本。"""
from __future__ import annotations

from typing import Literal

MasteryStage = Literal[
    "diagnostic", "explain", "feynman", "practice", "error_diagnosis", "review", "completed",
]

STAGES: tuple[dict[str, str], ...] = (
    {"id": "diagnostic", "label": "诊断", "description": "读取本人证据、错题、卡点和先修。"},
    {"id": "explain", "label": "讲解", "description": "教材/资料解释或方法演示。"},
    {"id": "feynman", "label": "概念复述", "description": "用自己的话解释，只做预检，需人工复核。"},
    {"id": "practice", "label": "练习", "description": "带练或独立验证；作答前不给完整答案。"},
    {"id": "error_diagnosis", "label": "错因诊断", "description": "结构/步骤/应用/元认知分类。"},
    {"id": "review", "label": "复习", "description": "复用 SM-2 到期复习和延迟复测。"},
    {"id": "completed", "label": "完成", "description": "仅由任务/回执/确定性门禁决定。"},
)


def stage_for(*, capability: str = "tutor", strategy: str = "",
              has_error: bool = False, review_due: bool = False,
              completed: bool = False) -> MasteryStage:
    if completed:
        return "completed"
    if review_due or capability == "review" or strategy == "verify":
        return "review"
    if has_error or capability == "diagnose" or strategy == "prerequisite":
        return "error_diagnosis" if has_error else "diagnostic"
    if capability == "practice" or strategy in {"practice", "predict"}:
        return "practice"
    if strategy == "reflect":
        return "feynman"
    if capability in {"tutor", "demo"} or strategy in {"explain", "contrast", "recalculate"}:
        return "explain"
    return "diagnostic"


def stage_index(stage: str) -> int:
    ids = [item["id"] for item in STAGES]
    return ids.index(stage) if stage in ids else 0
