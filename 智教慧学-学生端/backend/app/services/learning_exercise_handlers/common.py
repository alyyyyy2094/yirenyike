"""练法处理器共享上下文与值格式化。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ExerciseContext:
    base: dict
    arguments: Any
    case: dict
    steps: list[dict]
    description: str
    form: str


def tokens(value) -> list[str]:
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return [str(value)]
    if isinstance(value, (tuple, list)) and all(isinstance(item, (str, int)) for item in value):
        return [str(item) for item in value] or ["空"]
    if value is None:
        return ["空"]
    return []


def format_tokens(values: list[str]) -> str:
    return " ".join(values) if values else "空"


def distance(value) -> str:
    return "∞" if value is None else str(value)
