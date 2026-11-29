"""P7/A701 学情证据快照：把事实、观察假设和未知分区，不制造第二套掌握度。"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

FactKind = Literal[
    "verified_section", "verified_method", "learned_section", "learned_method",
    "completed_run", "in_progress_run", "attempt_record", "review_due",
]
HypothesisStatus = Literal["observed", "insufficient", "contradicted"]


class EvidenceFact(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    kind: FactKind
    ref: str
    label: str
    detail: str = ""
    method: str | None = None
    count: int = Field(default=1, ge=0)


class EvidenceHypothesis(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: str
    claim: str
    basis: str
    status: HypothesisStatus = "observed"
    confidence: Literal["low", "medium", "high"] = "low"
    evidence_refs: list[str] = Field(default_factory=list, max_length=12)
    scope: str = ""


class EvidenceUnknown(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    section_uid: str
    section_name: str
    method: str | None = None
    reason: str = "尚无本人记录"


class EvidenceCounts(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    verified_sections: int = Field(default=0, ge=0)
    verified_methods: int = Field(default=0, ge=0)
    learned_methods: int = Field(default=0, ge=0)
    observed_difficulty: int = Field(default=0, ge=0)
    pending_verification: int = Field(default=0, ge=0)
    unknown_sections: int = Field(default=0, ge=0)


class DiagnosticObservation(BaseModel):
    skill_id: str
    rule_version: str
    catalog_version: str
    shape: str
    correct: bool
    assisted: bool
    difference: str = ""
    matches: list[str] = Field(default_factory=list)
    ref: str
    at: str
    turn_id: str | None = None
    conversation_id: str | None = None
    run_id: str | None = None
    section_uid: str | None = None


class DiagnosticHypothesis(BaseModel):
    id: str
    claim: str
    status: Literal["mixed", "tentative"]
    support: list[str]
    counter: list[str]
    support_rule: str
    refutation_rule: str


class DiagnosticEvidence(BaseModel):
    skill_id: str
    topic: str
    form: str
    label: str
    section: str
    section_uid: str | None = None
    convention: str
    observable: str
    status: Literal["independent", "pending", "observed"]
    next_probe: str
    count: int
    independent_shapes: int
    wrong_shapes: int
    wrong_refs: list[str]
    latest: DiagnosticObservation
    hypothesis: DiagnosticHypothesis | None = None


class EvidenceSnapshot(BaseModel):
    model_config = {"extra": "forbid"}

    course_id: int
    captured_at: datetime
    evidence_version: str
    personalization_enabled: bool = True
    facts: list[EvidenceFact] = Field(default_factory=list)
    hypotheses: list[EvidenceHypothesis] = Field(default_factory=list)
    unknowns: list[EvidenceUnknown] = Field(default_factory=list)
    counts: EvidenceCounts = Field(default_factory=EvidenceCounts)
    diagnostics: list[DiagnosticEvidence] = Field(default_factory=list)
    note: str = "facts 只含本人已落库记录；hypotheses 是观察假设，不是掌握度结论。"
