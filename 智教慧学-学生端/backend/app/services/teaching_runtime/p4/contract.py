"""可验证教学契约：冻结题面、规则版本、题库版本和选题策略版本。

契约只用于进入试点的教学动作。它把“这次要核对什么、按哪一版规则核对、
用什么策略选题”写进等待快照，使刷新、重试和离线回放能按原版本执行。
契约不保存标准答案到公开投影，也不改变判分、掌握度或正式任务边界。
"""
from __future__ import annotations

import hashlib
import json

from app.services.teaching_runtime.p4 import pilot
from app.services.teaching_runtime.p4.course_checkpoints import RuleQuestion

CONTRACT_VERSION = "teaching-contract/1.0.0"
PILOT_BANK_VERSION = "teaching-pilot-v1"
COURSE_BANK_VERSION = "course-checkpoint-v1"
STRATEGY_VERSION = "pilot-selection/1"
PROBLEM_VERSIONS = {"bfs": "pilot-bfs/1", "quick_partition": "pilot-quick/1"}


def versions(question: pilot.Question | RuleQuestion) -> tuple[str, str]:
    """返回（题面/规则版本，题库版本）。"""
    if isinstance(question, RuleQuestion):
        return question.rule_version or "v1", COURSE_BANK_VERSION
    return PROBLEM_VERSIONS.get(question.problem.method, "pilot-v1"), PILOT_BANK_VERSION


def fingerprint(*, question: pilot.Question | RuleQuestion, stage: str, focus: str,
                mode: str, case_id: str) -> str:
    problem_version, bank_version = versions(question)
    payload = {
        "contract_version": CONTRACT_VERSION,
        "case_id": case_id,
        "mode": mode,
        "stage": stage,
        "focus": focus,
        "problem_version": problem_version,
        "bank_version": bank_version,
        "strategy_version": STRATEGY_VERSION,
        "question": question.model_dump(mode="json"),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def freeze(record: pilot.PilotWait) -> pilot.PilotWait:
    """补齐契约字段；已冻结的记录保持不变。"""
    if record.contract_id:
        return record
    problem_version, bank_version = versions(record.question)
    return record.model_copy(update={
        "contract_version": CONTRACT_VERSION,
        "contract_id": fingerprint(
            question=record.question, stage=record.stage, focus=record.focus,
            mode=record.mode, case_id=record.case_id,
        ),
        "problem_version": problem_version,
        "bank_version": bank_version,
        "strategy_version": STRATEGY_VERSION,
    })


def verify(record: pilot.PilotWait) -> bool:
    """旧快照允许为空；新快照必须与冻结题面和版本一致。"""
    if not record.contract_id:
        return True
    return record.contract_id == fingerprint(
        question=record.question, stage=record.stage, focus=record.focus,
        mode=record.mode, case_id=record.case_id,
    )


def summary(record: pilot.PilotWait) -> dict[str, str]:
    """可写入事件和完成回执的公开契约摘要。"""
    return {
        "contract_version": record.contract_version,
        "contract_id": record.contract_id,
        "problem_version": record.problem_version,
        "strategy_version": record.strategy_version,
        "bank_version": record.bank_version,
    }
