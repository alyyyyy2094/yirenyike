"""P1/A104 结构场景与故障注入宿主。

场景 JSON 冻结输入、预期、故障点和指标；宿主只负责按操作序列驱动候选、
记录耗时与用量，不执行任何业务写入。P2 的 LangGraph/PydanticAI 候选通过
实现 `Candidate` 协议复用同一宿主。
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_SCENARIOS = (
    Path(__file__).resolve().parents[4] / "docs" / "engineering" / "agent-runtime-scenarios-2026-11-19.json"
)


class ScenarioOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["accept", "run", "snapshot", "resume_wait", "cancel", "events"]
    input: dict[str, Any] = Field(default_factory=dict)
    after_seq: int = Field(default=0, ge=0)


class ScenarioExpected(BaseModel):
    model_config = ConfigDict(extra="allow")

    turn_status: str | None = None
    execution_status: str | None = None
    wait_kind: str | None = None
    error_code: str | None = None
    event_types: tuple[str, ...] = ()
    invariants: tuple[str, ...] = ()


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=3, max_length=40)
    group: str = Field(pattern=r"^V\d{2}$")
    title: str = Field(min_length=1, max_length=120)
    preconditions: dict[str, Any] = Field(default_factory=dict)
    operations: list[ScenarioOperation] = Field(min_length=1)
    expected: ScenarioExpected
    fault_injection: dict[str, Any] | None = None
    metrics: tuple[str, ...] = ()
    evidence_path: str = ""


class Candidate(Protocol):
    name: str

    async def accept(self, payload: dict[str, Any]) -> dict[str, Any]:
        ...

    async def run(self, turn_id: str) -> dict[str, Any]:
        ...

    async def snapshot(self, turn_id: str) -> dict[str, Any]:
        ...

    async def resume_wait(self, wait_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        ...

    async def cancel(self, turn_id: str) -> dict[str, Any]:
        ...

    async def events(self, turn_id: str, after_seq: int) -> list[dict[str, Any]]:
        ...

    def metrics(self) -> dict[str, Any]:
        ...


class StepRecord(BaseModel):
    op: str
    elapsed_ms: int = Field(ge=0)
    result: Any = None
    error: str | None = None


class ScenarioRun(BaseModel):
    scenario_id: str
    candidate: str
    steps: list[StepRecord]
    metrics: dict[str, Any] = Field(default_factory=dict)
    completed: bool
    error: str | None = None


def load_scenarios(path: Path | str = DEFAULT_SCENARIOS) -> list[Scenario]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    scenarios = [Scenario.model_validate(item) for item in data["scenarios"]]
    ids = [scenario.id for scenario in scenarios]
    if len(ids) != len(set(ids)):
        raise ValueError("场景 ID 重复")
    groups: dict[str, int] = {}
    for scenario in scenarios:
        groups[scenario.group] = groups.get(scenario.group, 0) + 1
    if len(scenarios) < 24:
        raise ValueError(f"至少需要 24 例，当前 {len(scenarios)}")
    if any(count < 2 for count in groups.values()):
        raise ValueError("每个用例组至少两例")
    return scenarios


class ScenarioHost:
    """按场景操作驱动候选；不持有数据库会话，不提交业务事务。"""

    async def run(self, scenario: Scenario, candidate: Candidate) -> ScenarioRun:
        turn_id: str | None = None
        wait_id: str | None = None
        steps: list[StepRecord] = []
        for operation in scenario.operations:
            started = time.perf_counter()
            try:
                if operation.op == "accept":
                    result = await candidate.accept(operation.input)
                    turn_id = result.get("turn_id", turn_id)
                elif operation.op == "run":
                    result = await candidate.run(operation.input.get("turn_id") or turn_id or "")
                elif operation.op == "snapshot":
                    result = await candidate.snapshot(operation.input.get("turn_id") or turn_id or "")
                elif operation.op == "resume_wait":
                    result = await candidate.resume_wait(
                        operation.input.get("wait_id") or wait_id or "", operation.input,
                    )
                    wait_id = result.get("wait_id", wait_id)
                elif operation.op == "cancel":
                    result = await candidate.cancel(operation.input.get("turn_id") or turn_id or "")
                else:
                    result = await candidate.events(
                        operation.input.get("turn_id") or turn_id or "", operation.after_seq,
                    )
                if isinstance(result, dict):
                    wait_id = result.get("wait_id", wait_id)
                steps.append(StepRecord(
                    op=operation.op, result=result,
                    elapsed_ms=max(0, int((time.perf_counter() - started) * 1000)),
                ))
            except Exception as exc:  # 宿主记录候选异常，不替候选伪造成功。
                steps.append(StepRecord(
                    op=operation.op, error=f"{type(exc).__name__}: {exc}",
                    elapsed_ms=max(0, int((time.perf_counter() - started) * 1000)),
                ))
                return ScenarioRun(
                    scenario_id=scenario.id, candidate=candidate.name, steps=steps,
                    metrics=self._metrics(candidate), completed=False,
                    error=f"{type(exc).__name__}: {exc}",
                )
        return ScenarioRun(
            scenario_id=scenario.id, candidate=candidate.name, steps=steps,
            metrics=self._metrics(candidate), completed=True,
        )

    @staticmethod
    def _metrics(candidate: Candidate) -> dict[str, Any]:
        getter = getattr(candidate, "metrics", None)
        return getter() if callable(getter) else {}
