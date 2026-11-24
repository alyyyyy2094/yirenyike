"""聊天附件回读与逐字引文核对。只读取已验证会话中的摘录。"""
from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select

from app.models.teaching_runtime import LearningTurn


class MaterialQuoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    quotes: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]] = Field(
        min_length=1, max_length=8,
    )


async def read_chat_material(db, turn: LearningTurn, *, allow_previous: bool = False) -> tuple[str, dict] | None:
    if material := (turn.input or {}).get("material"):
        return turn.id, material
    if not allow_previous or not turn.conversation_id.startswith("chat-"):
        return None
    previous = await db.scalar(select(LearningTurn).where(
        LearningTurn.stu_id == turn.stu_id, LearningTurn.conversation_id == turn.conversation_id,
        LearningTurn.revision < turn.revision, LearningTurn.deleted_at.is_(None),
        LearningTurn.input["material"]["name"].as_string().is_not(None),
    ).order_by(LearningTurn.revision.desc()).limit(1))
    return (previous.id, previous.input["material"]) if previous else None


def verify_quotes(args: MaterialQuoteInput, source_turn: str, material: dict) -> dict:
    excerpt = material["text"]
    findings = []
    for quote in args.quotes:
        offset = excerpt.find(quote)
        line = excerpt.count("\n", 0, offset) + 1 if offset >= 0 else None
        findings.append({
            "quote": quote,
            "found": offset >= 0,
            "line_start": line,
            "line_end": line + quote.count("\n") if line is not None else None,
            "occurrences": excerpt.count(quote),
        })
    return {"source_turn": source_turn, "source_name": material["name"], "findings": findings}
