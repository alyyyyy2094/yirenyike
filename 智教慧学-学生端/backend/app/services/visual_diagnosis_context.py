"""W11-C 诊断证据组织：把本人已完成诊断的投影整理为有界、可追溯的生成上下文。

本模块只做纯数据变换，不读库、不调用模型、不执行代码，也不补写学生表现。
账号、诊断状态和独立作答权限仍由调用方在读取来源前校验。输出中的 observed 只来自
已记录字段，hypotheses 明确标为推测，suggestions 与补救建议单独存放；缺失或无法归类
的证据不会被静默丢弃，而是进入 unclassified 或由调用方拒绝生成。
"""
from __future__ import annotations

import hashlib
import json
import re

SCHEMA = "visual.diagnosis-context.v1"
MAX_CONTEXT_BYTES = 16000
MAX_PROJECTION_BYTES = 4000
MAX_TEXT_CHARS = 200
MAX_SUMMARY_CHARS = 400
MAX_OBSERVATIONS = 6
MAX_HYPOTHESES = 4
MAX_CONDITIONS = 8
MAX_COUNTEREXAMPLES = 6
MAX_SUGGESTIONS = 4
MAX_BACKGROUND = 4
MAX_UNCLASSIFIED = 4

# 只允许把本人诊断结果中的教学字段带入生成上下文；模型名、调用记录等内部字段不在其中。
DIAGNOSIS_CONTEXT_KEYS = frozenset({
    "status", "summary", "observations", "hypotheses", "skill_gaps", "verification_needs",
    "next_action", "suggestion", "suggestions", "recommendations", "teaching",
    "skill_checks", "assessment", "conventions", "givens", "excluded", "conditions",
    "counterexample", "counterexamples", "challenge", "challenges", "exploration",
})

_BLOCKED_KEYS = frozenset({
    "account_id", "api_key", "apikey", "authorization", "cookie", "credentials",
    "debug", "dsn", "email", "engine", "evidence_id", "file_path", "log", "logs",
    "model", "model_input", "password", "path", "payload", "phone", "private",
    "prompt", "raw", "request_id", "run_id", "secret", "source_path", "sql",
    "stacktrace", "student_id", "stu_id", "token", "traceback", "trace_id",
    "attempt_id", "conversation_id", "owner_id", "user_id",
    "evidence_ids", "supporting_evidence_ids",
    # 诊断核验题的答案与讲解不回传给生成模型，避免替学生作答。
    "expected", "explanation", "feedback", "correct_answer", "expected_answer", "answer_key", "standard_answer",
})
_BLOCKED_PARTS = frozenset({
    "apikey", "authorization", "cookie", "credential", "credentials", "password",
    "email", "phone", "mobile", "answers", "solution", "passwords", "private",
    "passwd", "secret", "secrets", "stacktrace", "token", "tokens", "traceback",
})

_TEXT_KEYS = ("summary", "statement", "observation", "body", "description",
              "detail", "details", "reason", "message", "note", "conclusion", "claim",
              "text")
_SUBJECT_KEYS = ("skill_id", "node_uid", "knowledge_point", "topic", "question_id",
                 "capability_id", "field", "aspect", "stage")
_CONDITION_KEYS = ("condition", "conditions", "convention", "conventions",
                   "constraint", "constraints", "given", "givens", "premise",
                   "premises", "assumption", "assumptions", "requirement",
                   "requirements", "excluded")
_COUNTEREXAMPLE_KEYS = ("counterexample", "counterexamples", "counter_example",
                         "counter_examples", "negative_example", "negative_examples",
                         "invalid_case", "invalid_cases", "misconception",
                         "misconceptions")
_GUIDANCE = (
    "以下为本人已授权诊断的脱敏整理。observed 是已记录事实，conditions 与 counterexamples 是"
    "必须保留的条件和反例，hypotheses 是未验证推测，remediation 与 suggestions 是建议。"
    "只针对一个核心薄弱点设计可操作补救；挑战可跳过且不得阻塞补救。"
    "不得虚构学生操作轨迹、作答过程、掌握度或错误原因，不得替学生作答或提前给出独立检验答案。"
    "关键条件或反例缺失时应澄清或拒绝生成，不得静默补全。"
)


def _digest(value) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def _bytes(value) -> int:
    return len(json.dumps(value, ensure_ascii=False, default=str).encode())


def _key_blocked(key) -> bool:
    if not isinstance(key, str) or len(key) > 80:
        return True
    normalized = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", key.strip())
    normalized = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", normalized).lower()
    normalized = re.sub(r"[^a-z0-9]+", "_", normalized).strip("_")
    if re.search(r"(?:^|_)(?:api_key|correct_answer|expected_answer|answer_key|standard_answer)(?:_|$)", normalized):
        return True
    if normalized in _BLOCKED_KEYS:
        return True
    return bool(set(re.split(r"[^a-z0-9]+", normalized)) & _BLOCKED_PARTS)


def _text(value, limit=MAX_TEXT_CHARS) -> str:
    """只保留单行可读文本；零和 False 不是空证据，由调用方另行判断。"""
    if not isinstance(value, str):
        return ""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", value)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        return text[:limit - 1].rstrip() + "…"
    return text


def _scalar(value) -> bool:
    return value is None or type(value) in (str, int, float, bool)


def _first_text(value, limit=MAX_TEXT_CHARS) -> str:
    if not isinstance(value, dict):
        return _text(value, limit) if isinstance(value, str) else ""
    for key in _TEXT_KEYS:
        text = _text(value.get(key), limit)
        if text:
            return text
    return ""


def _items(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _facts(value, *, limit=MAX_TEXT_CHARS) -> dict:
    if not isinstance(value, dict):
        return {}
    facts = {}
    for key in sorted(value):
        if _key_blocked(key):
            continue
        item = value[key]
        if _scalar(item):
            if isinstance(item, str):
                text = _text(item, limit)
                if not text:
                    continue
                item = text
            facts[key] = item
        elif isinstance(item, (list, tuple)) and all(_scalar(v) for v in item):
            facts[key] = [(_text(v, limit) if isinstance(v, str) else v) for v in item][:4]
    return facts


def _summarize(value, *, depth=0, limit=120) -> str:
    if depth > 2:
        return ""
    if isinstance(value, str):
        return _text(value, limit)
    if _scalar(value):
        return "" if value is None else _text(str(value), limit)
    if isinstance(value, dict):
        parts = []
        for key in sorted(value):
            if _key_blocked(key):
                continue
            text = _summarize(value[key], depth=depth + 1, limit=limit)
            if text:
                parts.append(text)
            if len(parts) >= 4:
                break
        return _text("；".join(parts), limit)
    if isinstance(value, (list, tuple)):
        parts = []
        for item in value[:4]:
            text = _summarize(item, depth=depth + 1, limit=limit)
            if text:
                parts.append(text)
        return _text("；".join(parts), limit)
    return ""


def _bounded(value, *, text_limit, list_cap, depth=0):
    """按固定上限复制，供模型读取的兼容投影使用；不修改原始对象。"""
    if depth > 6:
        return None
    if isinstance(value, str):
        return _text(value, text_limit) if text_limit else value.strip()
    if _scalar(value):
        return value
    if isinstance(value, dict):
        result = {}
        for key in sorted(value)[:16]:
            if _key_blocked(key):
                continue
            item = _bounded(value[key], text_limit=text_limit, list_cap=list_cap, depth=depth + 1)
            if item is not None:
                result[key] = item
        return result
    if isinstance(value, (list, tuple)):
        items = list(value) if list_cap is None else list(value)[:list_cap]
        return [_bounded(item, text_limit=text_limit, list_cap=list_cap, depth=depth + 1)
                for item in items]
    return None


def bound_projection(projection: dict) -> tuple[dict, bool]:
    """有界复制原始诊断投影，保留旧版可读字段但去掉内部键和超长内容。"""
    if not isinstance(projection, dict):
        return {}, True
    if _bytes(projection) <= MAX_PROJECTION_BYTES:
        return _bounded(projection, text_limit=None, list_cap=None), False
    for text_limit, list_cap in ((MAX_SUMMARY_CHARS, 8), (320, 6), (240, 4),
                                 (160, 3), (100, 2), (60, 1), (40, 1)):
        candidate = _bounded(projection, text_limit=text_limit, list_cap=list_cap)
        if _bytes(candidate) <= MAX_PROJECTION_BYTES:
            return candidate, True
    return {}, True


def _outcome(item: dict) -> str:
    correct = item.get("correct")
    if type(correct) is bool:
        return "passed" if correct else "failed"
    score = item.get("score")
    if type(score) in (int, float) and not isinstance(score, bool) and score == 0:
        return "zero_score"
    return "unknown"


def _rank(item: dict) -> int:
    return {"failed": 0, "zero_score": 1, "unknown": 2, "passed": 3}[item["outcome"]]


def _observation(item, index: int):
    path = f"observations[{index}]"
    if item is None:
        return None
    if isinstance(item, dict):
        statement = _first_text(item)
        facts = _facts(item)
        if not statement and not facts:
            return None
        outcome = _outcome(item)
    else:
        statement = _text(item, MAX_TEXT_CHARS) if isinstance(item, str) else (
            _text(str(item), MAX_TEXT_CHARS) if _scalar(item) else "")
        facts = {}
        outcome = "zero_score" if item == 0 and type(item) in (int, float) else "unknown"
        if outcome == "zero_score":
            statement = "已记录零分作答观察，零分本身是有效证据。"
        if not statement and item is None:
            return None
    return {
        "ref": f"obs-{index + 1}-{_digest(item)[:8]}",
        "path": path,
        "statement": statement or None,
        "facts": facts,
        "outcome": outcome,
        "basis": "explicit",
        "duplicate_count": 1,
        "conflict_with": [],
        "also_at": [],
    }


def _dedupe_observations(items):
    unique, by_key = [], {}
    omitted = 0
    for index, raw in enumerate(items):
        item = _observation(raw, index)
        if item is None:
            omitted += 1
            continue
        key = _canonical({"statement": item["statement"], "facts": item["facts"]})
        if key in by_key:
            kept = by_key[key]
            kept["duplicate_count"] += 1
            if len(kept["also_at"]) < 3:
                kept["also_at"].append(item["path"])
            continue
        by_key[key] = item
        unique.append(item)
    return unique, omitted


def _mark_conflicts(observations):
    groups = {}
    for item in observations:
        for key in _SUBJECT_KEYS:
            value = item["facts"].get(key)
            if isinstance(value, (str, int, float)) and not isinstance(value, bool):
                groups.setdefault((key, str(value)), []).append(item)
    for group in groups.values():
        if len(group) < 2:
            continue
        signatures = {_canonical(item["facts"]) for item in group}
        if len(signatures) < 2:
            continue
        for item in group:
            for other in group:
                if other is item or other["ref"] in item["conflict_with"]:
                    continue
                if len(item["conflict_with"]) < 3:
                    item["conflict_with"].append(other["ref"])


def _select_observations(observations):
    """优先保留明确失败、零分和冲突证据；冲突对方的保留不会被静默截掉。"""
    ordered = sorted(enumerate(observations), key=lambda pair: (_rank(pair[1]), pair[0]))
    selected = []
    omitted = 0
    for _, item in ordered:
        if len(selected) < MAX_OBSERVATIONS:
            selected.append(item)
            continue
        refs = {kept["ref"] for kept in selected}
        if item["conflict_with"] and refs & set(item["conflict_with"]):
            replace_at = next((pos for pos in range(len(selected) - 1, -1, -1)
                               if not selected[pos]["conflict_with"]), None)
            if replace_at is not None:
                omitted += 1
                selected[replace_at] = item
                continue
        omitted += 1
    return selected, omitted


def _hypotheses(projection):
    result, seen = [], set()
    sources = (("skill_gap", "skill_gaps", projection.get("skill_gaps")),
               ("hypothesis", "hypotheses", projection.get("hypotheses")))
    for kind, field, values in sources:
        for position, value in enumerate(_items(values)):
            path = f"{field}[{position}]" if isinstance(projection.get(field), list) else field
            if isinstance(value, dict):
                statement = _first_text(value)
                skill_id = value.get("skill_id")
                skill_id = _text(skill_id, 64) if isinstance(skill_id, str) else ""
                supporting = []
                for ref in _items(value.get("supporting_evidence_ids"))[:6]:
                    if isinstance(ref, str) and ref.strip():
                        supporting.append("ev-" + hashlib.sha256(ref.encode()).hexdigest()[:10])
                item = {
                    "ref": f"hyp-{kind}-{position + 1}-{_digest(value)[:8]}",
                    "path": path,
                    "kind": kind,
                    "statement": statement or None,
                    "skill_id": skill_id or None,
                    "uncertainty": _text(value.get("uncertainty")) or None,
                    "confidence": _text(value.get("confidence"), 32) or None,
                    "supporting_refs": supporting,
                    "basis": "speculative",
                    "treat_as_fact": False,
                }
            else:
                statement = _text(value) if isinstance(value, str) else ""
                item = {"ref": f"hyp-{kind}-{position + 1}-{_digest(value)[:8]}",
                        "path": path, "kind": kind, "statement": statement or None,
                        "skill_id": None, "uncertainty": None, "confidence": None,
                        "supporting_refs": [], "basis": "speculative",
                        "treat_as_fact": False}
            if not item["statement"]:
                continue
            key = _canonical({"statement": item["statement"], "skill_id": item["skill_id"]})
            if key in seen:
                continue
            seen.add(key)
            result.append(item)
            if len(result) >= MAX_HYPOTHESES:
                return result
    return result


def _extract(projection, keys, prefix, limit, text_limit=MAX_TEXT_CHARS):
    result, seen = [], set()
    for key in keys:
        for position, value in enumerate(_items(projection.get(key))):
            if isinstance(value, dict):
                text = _first_text(value, text_limit) or _summarize(value, limit=text_limit)
            else:
                text = _text(value, text_limit) if isinstance(value, str) else (
                    _text(str(value), text_limit) if _scalar(value) else "")
            if not text:
                continue
            path = f"{key}[{position}]" if isinstance(projection.get(key), list) else key
            digest = _digest(value)[:8]
            ref = f"{prefix}-{len(result) + 1}-{digest}"
            key_text = _canonical(text)
            if key_text in seen:
                continue
            seen.add(key_text)
            result.append({"ref": ref, "path": path, "text": text, "basis": "explicit"})
            if len(result) >= limit:
                return result
    return result


def _teaching(projection):
    teaching = projection.get("teaching")
    if not isinstance(teaching, dict):
        return {}, [], [], {}
    observations, conditions, background, unclassified = [], [], [], []
    observation = _text(teaching.get("observation"), MAX_TEXT_CHARS)
    if observation:
        observations.append({
            "ref": f"teach-obs-{_digest(observation)[:8]}",
            "path": "teaching.observation",
            "statement": observation,
            "facts": {},
            "outcome": "unknown",
            "basis": "teaching_fact",
            "duplicate_count": 1,
            "conflict_with": [],
            "also_at": [],
        })
    for position, skill in enumerate(_items(teaching.get("skills"))[:6]):
        if not isinstance(skill, dict):
            continue
        title = _text(skill.get("title"))
        prerequisite = _text(skill.get("prerequisite"), MAX_TEXT_CHARS)
        if prerequisite:
            text = f"{title}：{prerequisite}" if title else prerequisite
            conditions.append({
                "ref": f"cond-skill-{position}-{_digest(skill)[:8]}",
                "path": f"teaching.skills[{position}].prerequisite",
                "text": text,
                "basis": "teaching_prerequisite",
            })
    for position, value in enumerate(_items(teaching.get("background"))[:MAX_BACKGROUND]):
        text = _text(value) if isinstance(value, str) else _summarize(value)
        if text:
            background.append({
                "ref": f"bg-{position}-{_digest(value)[:8]}",
                "path": f"teaching.background[{position}]",
                "text": text,
                "basis": "soft_evidence",
                "verified": False,
            })
    handled = {"schema_version", "observation", "skills", "background", "assessment"}
    for key in sorted(teaching):
        if key in handled or _key_blocked(key):
            continue
        text = _summarize(teaching[key])
        if text:
            unclassified.append({
                "ref": f"teach-other-{len(unclassified) + 1}",
                "path": f"teaching.{key}",
                "text": text,
                "basis": "unclassified",
            })
        if len(unclassified) >= MAX_UNCLASSIFIED:
            break
    assessment = {}
    value = teaching.get("assessment")
    if isinstance(value, dict):
        skills = []
        for skill in _items(value.get("skills"))[:6]:
            if not isinstance(skill, dict):
                continue
            skill_id = _text(skill.get("skill_id"), 64)
            if not skill_id and type(skill.get("correct")) is not bool:
                continue
            skills.append({"skill_id": skill_id or None,
                           "correct": skill["correct"] if type(skill.get("correct")) is bool else None})
        summary = _text(value.get("summary"), MAX_TEXT_CHARS)
        if summary or skills:
            assessment = {"summary": summary or None, "skills": skills,
                          "basis": "observed_check"}
    teaching_view = {}
    schema_version = _text(teaching.get("schema_version"), 64)
    if schema_version:
        teaching_view["schema_version"] = schema_version
    if observation:
        teaching_view["observation"] = observation
    skills_view = []
    for skill in _items(teaching.get("skills"))[:6]:
        if not isinstance(skill, dict):
            continue
        title = _text(skill.get("title"))
        prerequisite = _text(skill.get("prerequisite"), MAX_TEXT_CHARS)
        if title or prerequisite:
            skills_view.append({"title": title or None, "prerequisite": prerequisite or None})
    if skills_view:
        teaching_view["skills"] = skills_view
    if assessment:
        teaching_view["assessment"] = assessment
    return teaching_view, observations, conditions, background + unclassified


def _verification(projection):
    needs = []
    for value in _items(projection.get("verification_needs"))[:3]:
        text = _text(value) if isinstance(value, str) else _summarize(value)
        if text:
            needs.append(text)
    checks = []
    for position, check in enumerate(_items(projection.get("skill_checks"))[:3]):
        if not isinstance(check, dict):
            continue
        check_id = _text(check.get("id"), 64)
        question = _text(check.get("question") or check.get("body"), MAX_TEXT_CHARS)
        options = []
        for option in _items(check.get("options"))[:4]:
            if isinstance(option, dict):
                text = _text(option.get("text") or option.get("label"))
                value = _text(option.get("value"), 16)
                if text:
                    options.append({"value": value or None, "text": text})
            elif isinstance(option, str):
                text = _text(option)
                if text:
                    options.append({"value": None, "text": text})
        if question:
            checks.append({
                "ref": f"check-{position + 1}-{_digest(check)[:8]}",
                "path": f"skill_checks[{position}]",
                "id": check_id or None,
                "question": question,
                "options": options,
                "expected_omitted": True,
            })
    return {"needs": needs, "checks": checks}


def _focus(observations, hypotheses, projection):
    for item in observations:
        if item["outcome"] in {"failed", "zero_score"}:
            statement = item["statement"] or (
                "已记录一次未通过的作答观察。" if item["outcome"] == "failed"
                else "已记录零分作答观察，零分本身是有效证据。")
            return {"statement": statement, "basis": "explicit_observation",
                    "ref": item["ref"], "path": item["path"],
                    "local_observation_refs": [item["ref"]], "confidence": "explicit",
                    "treat_as_fact": True}
    for item in hypotheses:
        if item["statement"]:
            return {"statement": item["statement"], "basis": "speculative_hypothesis",
                    "ref": item["ref"], "path": item["path"],
                    "local_observation_refs": item["supporting_refs"],
                    "confidence": item["confidence"] or "unverified",
                    "treat_as_fact": False}
    summary = _text(projection.get("summary"), MAX_SUMMARY_CHARS)
    if summary:
        return {"statement": summary, "basis": "diagnosis_summary", "ref": None,
                "path": "summary", "local_observation_refs": [], "confidence": "mixed",
                "treat_as_fact": False}
    return None


def _context(subject, focus, observations, conditions, counterexamples, hypotheses,
             remediation, challenge, background, teaching_view, verification,
             unclassified, projection_truncated):
    return {
        "schema": SCHEMA,
        "subject": subject,
        "focus": focus,
        "observed": observations,
        "conditions": conditions,
        "counterexamples": counterexamples,
        "hypotheses": hypotheses,
        "remediation": remediation,
        "challenge": challenge,
        "background": background,
        "teaching": teaching_view,
        "verification": verification,
        "unclassified": unclassified,
        "limits": {
            "context_bytes_limit": MAX_CONTEXT_BYTES,
            "projection_bytes_limit": MAX_PROJECTION_BYTES,
            "projection_truncated": projection_truncated,
            "truncated": False,
            "omitted": {},
        },
        "guidance": _GUIDANCE,
    }


def _fit(context):
    omitted = dict(context["limits"].get("omitted") or {})
    changed = False

    def note(key):
        nonlocal changed
        omitted[key] = omitted.get(key, 0) + 1
        changed = True

    def current():
        return _bytes(context)

    while current() > MAX_CONTEXT_BYTES and context["background"]:
        context["background"].pop()
        note("background")
    while current() > MAX_CONTEXT_BYTES and context["unclassified"]:
        context["unclassified"].pop()
        note("unclassified")
    while current() > MAX_CONTEXT_BYTES and len(context["hypotheses"]) > 1:
        context["hypotheses"].pop()
        note("hypotheses")
    keep_observations = 2 if any(item["conflict_with"] for item in context["observed"]) else 1
    while current() > MAX_CONTEXT_BYTES and len(context["observed"]) > keep_observations:
        context["observed"].pop()
        note("observed")
    while current() > MAX_CONTEXT_BYTES and len(context["counterexamples"]) > 1:
        context["counterexamples"].pop()
        note("counterexamples")
    while current() > MAX_CONTEXT_BYTES and len(context["conditions"]) > 1:
        context["conditions"].pop()
        note("conditions")
    while current() > MAX_CONTEXT_BYTES and len(context["remediation"]["suggestions"]) > 1:
        context["remediation"]["suggestions"].pop()
        note("suggestions")
    while current() > MAX_CONTEXT_BYTES and context["teaching"].get("skills"):
        context["teaching"]["skills"].pop()
        note("teaching_skills")
    if current() > MAX_CONTEXT_BYTES:
        for section in ("conditions", "counterexamples", "hypotheses"):
            context[section] = context[section][:1]
        context["remediation"]["verification_needs"] = context["remediation"]["verification_needs"][:1]
        changed = True
    if current() > MAX_CONTEXT_BYTES:
        short = _GUIDANCE[:120] + "…"
        context["guidance"] = short
        if context["focus"]:
            context["focus"]["statement"] = _text(context["focus"]["statement"], 120) or None
        changed = True
    if current() > MAX_CONTEXT_BYTES:
        context["background"] = []
        context["unclassified"] = []
        context["teaching"] = {}
        context["verification"] = {"needs": [], "checks": []}
        context["challenge"] = {"available": False, "optional": True, "skip_allowed": True,
                                "note": "省略非必要内容。"}
        changed = True
    if current() > MAX_CONTEXT_BYTES:
        context["observed"] = context["observed"][:1]
        context["conditions"] = context["conditions"][:1]
        context["counterexamples"] = context["counterexamples"][:1]
        context["hypotheses"] = context["hypotheses"][:1]
        changed = True
    if omitted:
        context["limits"]["truncated"] = True
        context["limits"]["omitted"] = omitted
    elif context["limits"]["projection_truncated"] or changed:
        context["limits"]["truncated"] = True
    return context


def build_diagnosis_context(projection: dict, *, topic=None, node_uid=None, goal=None) -> dict:
    """整理一份已授权诊断投影；不修改输入，输出可 JSON 序列化且不超过上下文上限。"""
    if not isinstance(projection, dict):
        projection = {}
    bounded, projection_truncated = bound_projection(projection)
    raw_observations, observation_omitted = _dedupe_observations(
        projection.get("observations") if isinstance(projection.get("observations"), list) else [])
    teaching_view, teaching_observations, teaching_conditions, background = _teaching(projection)
    observations = raw_observations + teaching_observations
    _mark_conflicts(observations)
    selected, selection_omitted = _select_observations(observations)
    hypotheses = _hypotheses(projection)
    conditions = _extract(projection, _CONDITION_KEYS, "cond", MAX_CONDITIONS + 1, MAX_TEXT_CHARS + 1)
    conditions.extend(teaching_conditions)
    counterexamples = _extract(projection, _COUNTEREXAMPLE_KEYS, "cex", MAX_COUNTEREXAMPLES + 1,
                               MAX_TEXT_CHARS + 1)
    # 额外探测一项，区分刚好装满和实际发生信息损失。保留旧修订读取，生成前再拒绝。
    critical_loss = (len(conditions) > MAX_CONDITIONS or len(counterexamples) > MAX_COUNTEREXAMPLES
                     or any(len(item["text"]) > MAX_TEXT_CHARS for item in conditions + counterexamples))
    teaching = projection.get("teaching")
    if isinstance(teaching, dict):
        for index, skill in enumerate(_items(teaching.get("skills"))):
            if isinstance(skill, dict) and skill.get("prerequisite"):
                critical_loss |= index >= 6 or len(str(skill["prerequisite"])) > MAX_TEXT_CHARS
    conditions = conditions[:MAX_CONDITIONS]
    counterexamples = counterexamples[:MAX_COUNTEREXAMPLES]
    suggestions = []
    for value in _items(projection.get("suggestions") or projection.get("recommendations")):
        text = _text(value) if isinstance(value, str) else _summarize(value)
        if text and text not in suggestions:
            suggestions.append(text)
        if len(suggestions) >= MAX_SUGGESTIONS:
            break
    suggestion = _text(projection.get("suggestion"), MAX_TEXT_CHARS)
    if suggestion and suggestion not in suggestions:
        suggestions.insert(0, suggestion)
    verification = _verification(projection)
    remediation = {
        "scope": "single_core_weakness",
        "action": _text(projection.get("next_action"), 64) or None,
        "suggestion": suggestion or None,
        "verification_needs": [text for text in verification["needs"]],
        "suggestions": suggestions[:MAX_SUGGESTIONS],
        "basis": "recommendation",
    }
    challenge_text = ""
    for key in ("challenge", "challenges", "exploration", "extension"):
        value = projection.get(key)
        if isinstance(value, str):
            challenge_text = _text(value, MAX_TEXT_CHARS)
        elif isinstance(value, (dict, list, tuple)):
            challenge_text = _summarize(value, limit=MAX_TEXT_CHARS)
        if challenge_text:
            break
    challenge = {
        "available": bool(challenge_text),
        "optional": True,
        "skip_allowed": True,
        "must_not_block_remediation": True,
        "statement": challenge_text or None,
        "design_note": "如提供挑战，必须可跳过，且不得阻塞核心补救或虚构学生表现。",
    }
    subject = {"topic": _text(topic, 120) or None,
               "node_uid": _text(node_uid, 120) or None,
               "goal": _text(goal, MAX_TEXT_CHARS) or None,
               "status": _text(projection.get("status"), 64) or None,
               "source": "learning_run"}
    unclassified = [{"ref": item["ref"], "path": item["path"], "text": item["text"],
                     "basis": item["basis"]}
                    for item in background if item["basis"] == "unclassified"]
    background = [item for item in background if item["basis"] != "unclassified"]
    context = _context(subject, _focus(selected, hypotheses, projection), selected,
                       conditions, counterexamples, hypotheses, remediation, challenge,
                       background, teaching_view, verification,
                       unclassified, projection_truncated)
    context["source_digest"] = _digest(projection)[:16]
    observation_omitted += selection_omitted
    if observation_omitted:
        context["limits"]["omitted"] = {"observations": observation_omitted}
        context["limits"]["truncated"] = True
    before = len(conditions), len(counterexamples)
    context = _fit(context)
    if critical_loss or before != (len(context["conditions"]), len(context["counterexamples"])):
        context["limits"].update(truncated=True, critical_loss=True)
    # 为上游补记旧投影截断标志预留空间。超限时拒绝生成。
    if _bytes(context) > MAX_CONTEXT_BYTES - 64:
        return {"schema": SCHEMA, "limits": {"truncated": True, "critical_loss": True}}
    return context


def has_usable_evidence(context: dict) -> bool:
    """归一化后仍无可读证据时返回 False，调用方必须拒绝生成。"""
    if not isinstance(context, dict):
        return False
    return bool(context.get("focus") or context.get("observed") or context.get("conditions")
                or context.get("counterexamples") or context.get("hypotheses")
                or context.get("unclassified"))


def context_size(context: dict) -> int:
    """供测试和调用方核对上界的稳定字节数。"""
    return _bytes(context)
