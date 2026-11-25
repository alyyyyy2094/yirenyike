"""两项证据独立验证的通用规则。

快排保留「完整推演 / 相等元素停位」两个专门形式；其他知识点使用
「完整推演 / 变式迁移」两个结构不同的未见变式，并复用同一套通过、
替换和隔日复验流程。
"""
from __future__ import annotations

from hashlib import sha256

from app.services.learning_quick_partition_checks import FORMS as QUICK_FORMS
from app.services.learning_quick_partition_checks import review_after_miss as quick_review_after_miss

QUICK_METHOD = "quick_partition"
GENERIC_FORMS = (("primary", "完整推演"), ("transfer", "变式迁移"))


def forms_for(capability_id: str, method: str = "") -> list[tuple[str, str]]:
    """返回两项证据的稳定形式与展示名。"""
    if method == QUICK_METHOD:
        return list(QUICK_FORMS.items())
    if method == "bfs":
        return [("queue_state", "队列状态"), ("visit_order", "完整访问顺序")]
    return list(GENERIC_FORMS)


def form_for_index(forms: list[tuple[str, str]], index: int) -> tuple[str, str]:
    return forms[index % len(forms)]


def form_for_instance(forms: list[tuple[str, str]], signature: str, index: int) -> tuple[str, str]:
    """通用知识点按签名固定形式，避免同一变式在补练前后被改挂到另一项证据。"""
    if tuple(forms) == GENERIC_FORMS and signature:
        return forms[int(sha256(signature.encode("utf-8")).hexdigest(), 16) % len(forms)]
    return form_for_index(forms, index)


def evidence_of(content: dict | None) -> dict | None:
    return (content or {}).get("verification_evidence")


def check_forms(planning: dict | None) -> list[dict]:
    value = (planning or {}).get("verification_checks") or {}
    return list(value.get("forms") or [])


def review_after_miss(content: dict, answer: str | None) -> dict:
    """返回首个不一致项；快排沿用已有的补练小题。"""
    if content.get("quick_partition_verification"):
        return quick_review_after_miss(content, answer)
    fields = content.get("answer_fields") or []
    expected = content.get("question_answer") or ""
    if fields:
        wanted = expected.split(",")
        chosen = (answer or "").split(",")
        for index, label in enumerate(fields):
            actual = chosen[index] if index < len(chosen) else ""
            target = wanted[index] if index < len(wanted) else ""
            if actual != target:
                return {"missing": label, "chosen": actual, "expected": target, "practice": None}
    evidence = evidence_of(content) or {}
    options = content.get("question_options") or {}
    chosen = options.get(answer or "", answer or "") if isinstance(options, dict) else (answer or "")
    wanted = options.get(expected, expected) if isinstance(options, dict) else expected
    return {
        "missing": evidence.get("label") or "本题",
        "chosen": chosen,
        "expected": wanted,
        "practice": None,
    }
