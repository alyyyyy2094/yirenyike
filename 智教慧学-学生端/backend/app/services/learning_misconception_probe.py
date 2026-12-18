"""不计分误区检查题：只从事实卡 common_errors 与微知识点 misconceptions 生成。

固定模板、结构化答案键（由后端推导，不交给模型自由生成）；只读、不计分、
不写掌握度、不进正式题库。同题去重复用既有 ``learning_preview_exposures``。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.learning_preview_exposure import (
    preview_variant_signatures,
    record_preview_exposure,
)

ANSWER_YES = "A"
ANSWER_NO = "B"
CHOICES = {ANSWER_YES: "正确", ANSWER_NO: "错误"}
_TRUE_ANSWERS = frozenset({"A", "正确", "对", "是", "确实", "true", "yes"})
_FALSE_ANSWERS = frozenset({"B", "错误", "错", "不是", "否", "false", "no"})


@dataclass(frozen=True)
class MisconceptionCandidate:
    source: str
    item_id: str
    claim: str
    node_uid: str | None
    node_name: str
    topic_key: str = ""

    @property
    def signature(self) -> str:
        return f"misconception:{self.source}:{self.item_id}"

    def prompt(self) -> str:
        if self.source == "card_common_error":
            return (
                "判断以下说法是否正确（常见错误辨析）：\n"
                f"“{self.claim}”\n"
                f"这是「{self.node_name}」的常见错误做法或易错点。\n\n"
                "A. 正确（确实是常见错误）\n"
                "B. 错误（这不是常见错误）"
            )
        return (
            "判断以下说法是否正确（误区辨析）：\n"
            f"“{self.claim}”\n"
            f"这是学习「{self.node_name}」时登记的常见误区。\n\n"
            "A. 正确（确实是常见误区）\n"
            "B. 错误（这不是登记误区）"
        )

    def payload(self) -> dict[str, Any]:
        return {
            "version": 1,
            "probe_id": self.item_id,
            "source": self.source,
            "item_id": self.item_id,
            "node_uid": self.node_uid,
            "node_name": self.node_name,
            "topic_key": self.topic_key,
            "claim": self.claim,
            "prompt": self.prompt(),
            "choices": dict(CHOICES),
            "key": ANSWER_YES,
            "scored": False,
            "recorded_grade": False,
        }


def candidates_from_pack(pack: dict[str, Any] | None) -> list[MisconceptionCandidate]:
    """只消费已核验小包里的白名单字段；无来源返回空，不硬造。"""
    if not isinstance(pack, dict) or pack.get("status") != "ok":
        return []
    current = pack.get("current") if isinstance(pack.get("current"), dict) else {}
    node_uid = str(current.get("node_uid") or "") or None
    node_name = str(current.get("node_name") or "").strip()
    if not node_name:
        return []
    section_code = str(current.get("section_code") or "")
    result: list[MisconceptionCandidate] = []
    seen: set[str] = set()
    card = current.get("card") if isinstance(current.get("card"), dict) else {}
    if str(card.get("tier") or "") == "full":
        for index, raw in enumerate(card.get("common_errors") or []):
            claim = str(raw or "").strip()
            if not claim:
                continue
            item_id = f"card:{node_uid or node_name}:{index}"
            candidate = MisconceptionCandidate(
                source="card_common_error", item_id=item_id, claim=claim,
                node_uid=node_uid, node_name=node_name, topic_key=section_code,
            )
            if candidate.signature not in seen:
                seen.add(candidate.signature)
                result.append(candidate)
    for topic in current.get("micro_topics") or []:
        if not isinstance(topic, dict) or str(topic.get("link_status") or "") != "ok":
            continue
        topic_id = str(topic.get("id") or "").strip()
        for raw in topic.get("misconceptions") or []:
            if not isinstance(raw, dict):
                continue
            misconception_id = str(raw.get("id") or "").strip()
            claim = str(raw.get("claim") or "").strip()
            if not topic_id or not misconception_id or not claim:
                continue
            item_id = f"{topic_id}:{misconception_id}"
            candidate = MisconceptionCandidate(
                source="micro_topic_misconception", item_id=item_id, claim=claim,
                node_uid=node_uid, node_name=node_name, topic_key=section_code,
            )
            if candidate.signature not in seen:
                seen.add(candidate.signature)
                result.append(candidate)
    return result


def choose_candidate(
    candidates: list[MisconceptionCandidate], seen_signatures: set[str] | None = None,
) -> MisconceptionCandidate | None:
    seen = seen_signatures or set()
    for candidate in candidates:
        if candidate.signature not in seen:
            return candidate
    return None


def grade_probe(probe: dict[str, Any], answer: str | None, selected: str | None = None) -> bool | None:
    """作答判定：只返回对错，不写任何学习账本；无法解析时返回 None。"""
    raw = str(selected or "").strip()
    if not raw or raw == "__free_text__":
        raw = str(answer or "").strip()
    if not raw:
        return None
    normalized = raw.strip().upper()
    lowered = raw.strip().lower()
    if normalized == ANSWER_YES or lowered in _TRUE_ANSWERS:
        choice = ANSWER_YES
    elif normalized == ANSWER_NO or lowered in _FALSE_ANSWERS:
        choice = ANSWER_NO
    else:
        return None
    return choice == str(probe.get("key") or ANSWER_YES)


def feedback_text(probe: dict[str, Any], correct: bool) -> str:
    node_name = str(probe.get("node_name") or "当前知识点")
    if correct:
        return (
            f"判断正确：这确实是「{node_name}」登记过的易错点。"
            "接下来先避开它，再回到当前学习内容。本题不计分、不写掌握度。"
        )
    return (
        f"先纠正一下：这确实是「{node_name}」登记过的易错点，"
        "不是正确做法。后续练习里注意核对这一点。本题不计分、不写掌握度。"
    )


async def select_probe(
    db: Any, student: int, course_id: int, pack: dict[str, Any] | None,
) -> tuple[MisconceptionCandidate, dict[str, Any]] | None:
    """按曝光去重挑一道检查题并记录曝光；无可用来源/曝光失败返回 None。"""
    candidates = candidates_from_pack(pack)
    if not candidates:
        return None
    try:
        seen = await preview_variant_signatures(db, student, course_id)
    except Exception:  # noqa: BLE001
        seen = set()
    candidate = choose_candidate(candidates, seen)
    if candidate is None:
        return None
    current = (pack or {}).get("current") if isinstance((pack or {}).get("current"), dict) else {}
    try:
        exposure = await record_preview_exposure(
            db, student=student, course_id=course_id,
            # 复用既有 allowed source_kind，不新增表/迁移；item 编码在 source_id。
            source_kind="runtime_preview",
            source_id=f"misconception:{candidate.item_id}"[:80],
            variant_signature=candidate.signature,
            section_uid=str(current.get("section_uid") or "") or None,
        )
    except Exception:  # noqa: BLE001
        exposure = None
    if exposure is None:
        return None
    return candidate, candidate.payload()
