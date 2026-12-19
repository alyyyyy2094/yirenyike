"""学生确认流服务（EP-4）：候选匹配只读、确认反馈只写本人过程事件。

不写 student_ability_mastery；不修改公共错误规则；other 的个人想法只进本人事件，
不对外展示、不被模型当作公共规则。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.learning_process import ProcessEventIn
from app.schemas.misconception import MisconceptionFeedbackRequest
from app.services.learning_error_rule_engine import match_candidates
from app.services.learning_methods.registry import METHOD_NAMES
from app.services.learning_process_service import LearningProcessService

_COVERAGE_FILE = Path(__file__).resolve().with_name("learning_prerequisite_coverage.json")
_PROBE_FILE = Path(__file__).resolve().with_name("learning_prerequisite_probe_topics.json")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@lru_cache(maxsize=1)
def _method_index() -> tuple[dict[str, str], dict[str, str]]:
    by_uid: dict[str, str] = {}
    by_name: dict[str, str] = {}
    try:
        coverage = json.loads(_COVERAGE_FILE.read_text(encoding="utf-8"))
        for method, info in (coverage.get("methods") or {}).items():
            if method not in METHOD_NAMES:
                continue
            uid = str(info.get("node_uid") or "").strip()
            name = str(info.get("node_name") or "").strip()
            if uid:
                by_uid[uid] = method
            if name:
                by_name[name] = method
    except (OSError, ValueError):
        pass
    try:
        probe = json.loads(_PROBE_FILE.read_text(encoding="utf-8"))
        for name, info in (probe.get("topics") or {}).items():
            method = str((info or {}).get("method") or "").strip()
            if method in METHOD_NAMES:
                by_name[str(name).strip()] = method
    except (OSError, ValueError):
        pass
    return by_uid, by_name


def infer_method(kg_node_uid: str | None = None, kg_node_name: str | None = None) -> str | None:
    by_uid, by_name = _method_index()
    uid = str(kg_node_uid or "").strip()
    name = str(kg_node_name or "").strip()
    if uid and uid in by_uid:
        return by_uid[uid]
    if name and name in by_name:
        return by_name[name]
    return None


class MisconceptionService:
    async def match(
        self, method: str | None = None, kg_node_uid: str | None = None,
        kg_node_name: str | None = None, observation=None,
    ) -> dict:
        resolved = str(method or "").strip()
        if resolved and resolved not in METHOD_NAMES:
            return {"status": "none", "message": "证据不够：未知的方法标识，暂不能匹配错误做法候选。",
                    "candidates": []}
        if not resolved:
            resolved = infer_method(kg_node_uid, kg_node_name) or ""
        if not resolved:
            return {"status": "none", "message": "证据不够：当前知识点未映射到可匹配的方法。",
                    "candidates": []}
        candidates = match_candidates(resolved, kg_node_uid, observation)
        if not candidates:
            return {
                "status": "none",
                "message": "证据不够：当前提交/过程没有对上任何已登记错误做法候选，请继续核对或补充自己的想法。",
                "candidates": [],
            }
        return {
            "status": "candidates",
            "message": f"找到 {len(candidates)} 条可核对的错误做法候选（最多 3 条）；确认与否不会改写原有判分或公共规则。",
            "candidates": candidates[:3],
        }

    async def feedback(self, stu_id: int, data: MisconceptionFeedbackRequest,
                       db: AsyncSession) -> dict:
        choice = data.choice
        rule_ids = [str(item).strip()[:80] for item in (data.rule_ids or []) if str(item).strip()][:3]
        from app.services.learning_error_rules import rule_by_id

        for rule_id in rule_ids:
            if not rule_id.startswith("err:"):
                continue  # 兼容题目选项自带的旧误区候选 id；仅错误规则目录 id 做存在性校验
            rule = rule_by_id(rule_id)
            if rule is None:
                raise HTTPException(422, f"错误做法候选不存在：{rule_id}")
            if data.method and rule.get("method") != data.method:
                raise HTTPException(422, f"错误做法候选与当前方法不一致：{rule_id}")
        own_words = data.own_words
        if own_words is not None:
            own_words = own_words.strip()
        if own_words and choice != "other":
            raise HTTPException(422, "只有“都不是”的个人想法可以附带 own_words")
        payload = {"rule_ids": rule_ids, "choice": choice}
        if own_words:
            payload["own_words"] = own_words
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > 1024:
            raise HTTPException(422, "反馈内容编码后过长（过程事件载荷上限 1024 字节），请精简后再提交")
        event = ProcessEventIn(
            event_type="misconception_feedback",
            client_event_id=(data.client_event_id or f"mfb-{uuid4().hex}")[:64],
            occurred_at=_utcnow(),
            source_type="study",
            source_id=rule_ids[0] if rule_ids else None,
            course_id=data.course_id,
            kg_id=data.kg_id,
            kg_node_uid=data.kg_node_uid,
            kg_node_name=data.kg_node_name,
            payload=payload,
        )
        result = await LearningProcessService().submit_events(stu_id, db, [event])
        recorded = int(result.get("accepted") or 0) > 0
        if recorded:
            message = "已记录你的确认；仅作为本人错因反馈，不改写判分、掌握度或公共错误规则。"
        elif int(result.get("ignored") or 0) > 0:
            message = "过程记录已关闭或该反馈已记录过，未新增落库；原有学习记录不受影响。"
        else:
            message = "反馈未能保存；原有学习记录与判分不受影响。"
        return {
            "recorded": recorded,
            "choice": choice,
            "rule_ids": rule_ids,
            "own_words_saved": bool(recorded and own_words),
            "message": message,
        }
