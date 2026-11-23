"""Capability prompt 包加载：YAML 文件是唯一来源，缺失时明确降级。"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

PROMPT_DIR = Path(__file__).parent


@lru_cache(maxsize=16)
def load_prompt_pack(capability: str) -> dict:
    path = PROMPT_DIR / f"{capability}.yaml"
    if not path.exists():
        return {"id": "tutor", "label": "讲解", "system": ""}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"prompt 包格式错误：{path.name}")
    return data


def prompt_system(capability: str) -> str:
    return str(load_prompt_pack(capability).get("system") or "")
