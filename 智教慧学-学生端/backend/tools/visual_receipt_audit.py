"""W10-F 生成式 UI 验收收据完整性离线审计。

只读取调用方给定的单份脱敏 JSONL，不联网、不访问数据库、不调用模型、不执行输入中的
任何代码或命令。标准库实现，输出只含固定枚举、行号、轮次、字段名和计数，不回显账号、
任务号、应用号、原文、选区、路径或输入字段值。本工具只检查验收证据的完整性与串联一致性，
不判断教学正确性，不替代正式评分或发布结论。

输入为 JSONL，每行一个 JSON 对象（空行忽略，行号按文件原位置计数）：

1. 可选批次头，最多一行：
   {"type":"batch","claim":"real|mock"}
   声明本批证据属于真实链路还是模拟链路。未声明时为 unspecified。

2. 四入口步骤行：
   {"type":"entry_step","entry":"workspace|wrong|diagnosis|material",
    "stage":"login|read_source|generate|operate|modify_regression|favorite|
             refresh_relogin|restore_state|ask_followup",
    "account":"脱敏账号标识","task_id":"脱敏任务标识","evidence_kind":"real|mock",
    "source_account":"脱敏来源归属账号（仅 read_source 必填）",
    "app_id":"脱敏应用标识","version":1}
   login/read_source 可省略 app_id/version；generate 及其后阶段必填正整数 version 与非空 app_id。
   同一入口的全部步骤须属于同一账号、同一应用、同一证据类型，阶段按固定顺序排列；
   read_source 的 source_account 必须等于 account。

3. 五主题修改轮次行：
   {"type":"theme_round",
    "theme":"shared_stack|circular_queue|binary_tree|graph_traversal|sorting",
    "round":1,"account":"脱敏账号标识","task_id":"脱敏任务标识",
    "evidence_kind":"real|mock","app_id":"脱敏应用标识",
    "kind":"parameter|control|algorithm_view|compare|resize|style|version_branch|question_only",
    "base_version":1,"version":2,"success":true,"new_requirement_met":true,
    "old_features_kept":true,"state_snapshot_ok":true,"previous_restorable":true}
   每个主题需要 1～10 轮，round 递增且不重复。kind=question_only 表示纯提问，不计为
   实质修改并列为问题。version 表示本轮结束后可用的版本号：success=true 时必须等于
   base_version+1；success=false 时必须等于 base_version（保留上一可用版本）。下一轮的
   base_version 必须等于上一轮的 version。同一主题须属于同一账号与同一 app_id。

输出 schema 为 visual_receipt_audit.v1。status=complete 仅表示四入口各 9 个阶段齐全、
五主题各 10 轮齐全且没有发现任何完整性问题，不代表正式验收通过；formal_score 和
release_pass 恒为 false。issues 每条只包含 row/code/entry/stage/theme/round/field，
最多保留前 100 条（issue_count 保留总数，truncated 标明截断）。

问题码：
- invalid_json / invalid_record / missing_field / invalid_field：无法解析或字段非法。
- duplicate_batch / duplicate_record：批次头或同一入口阶段、同一主题轮次重复。
- missing_entry_stage / missing_theme_round / unexpected_round：缺项或超出十轮的轮次。
- out_of_order：入口阶段或主题轮次在文件中倒退。
- cross_account_link / source_account_mismatch / cross_account_task / cross_account_app：
  同链账号不一致、来源归属不符或同一任务/应用跨账号出现。
- chain_app_mismatch：同一入口或主题链混用多个 app_id。
- version_mismatch / version_chain_break / old_version_unrecoverable /
  old_feature_regression / success_without_requirement / state_snapshot_invalid：
  版本串联与旧版保护不一致。
- non_substantive_round：纯提问被计入修改轮次。
- mixed_evidence / mock_in_real / real_in_mock：模拟证据混入真实声明或同链证据类型混用。

退出码：0=完整且无问题；1=已输出报告但存在缺项或问题；2=参数、文件或读取错误等输入无效。
命令行示例（在 backend 目录下）：
  python -B -m tools.visual_receipt_audit receipts.jsonl
无法证明的事项：文件之外是否真实登录、真实模型或浏览器是否实际执行、截图内容是否真实、
教学结论是否正确、账号隔离是否在服务端生效、证据是否被伪造或挑选；本工具只核对所给
脱敏收据自身是否齐全、顺序与串联是否自洽。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

SCHEMA = "visual_receipt_audit.v1"
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_ROWS = 10000
MAX_ISSUES = 100

ENTRIES = ("workspace", "wrong", "diagnosis", "material")
STAGES = (
    "login",
    "read_source",
    "generate",
    "operate",
    "modify_regression",
    "favorite",
    "refresh_relogin",
    "restore_state",
    "ask_followup",
)
STAGE_INDEX = {stage: index for index, stage in enumerate(STAGES)}
STAGE_NEEDS_APP = frozenset(STAGES[2:])
THEMES = (
    "shared_stack",
    "circular_queue",
    "binary_tree",
    "graph_traversal",
    "sorting",
)
ROUNDS = tuple(range(1, 11))
EVIDENCE_KINDS = ("real", "mock")
CLAIMS = ("real", "mock")
MODIFICATION_KINDS = (
    "parameter",
    "control",
    "algorithm_view",
    "compare",
    "resize",
    "style",
    "version_branch",
)
RECORDED_KINDS = MODIFICATION_KINDS + ("question_only",)


class ValidationError(ValueError):
    """输入文件无法按 JSONL 读取时使用的内部异常。"""


def _reject_constant(value: str) -> None:
    raise ValueError(f"不允许非有限数值: {value}")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"JSON 对象存在重复字段: {key}")
        result[key] = value
    return result


def _parse_json_text(text: str) -> Any:
    return json.loads(
        text,
        object_pairs_hook=_no_duplicate_keys,
        parse_constant=_reject_constant,
    )


def load_jsonl_text(text: str) -> list[tuple[int, str]]:
    lines: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        lines.append((lineno, line))
    if len(lines) > MAX_ROWS:
        raise ValidationError("输入行数超过上限")
    return lines


def load_jsonl_file(path: Path) -> list[tuple[int, str]]:
    if not path.exists() or not path.is_file():
        raise ValidationError("输入路径不是可读文件")
    try:
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            raise ValidationError("输入文件超过上限")
        raw = path.read_bytes()
        if len(raw) > MAX_FILE_BYTES:
            raise ValidationError("输入文件超过上限")
        text = raw.decode("utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise ValidationError("输入文件读取失败") from exc
    return load_jsonl_text(text)


def _is_text(value: Any) -> bool:
    return type(value) is str and value.strip() != ""


def _is_positive_int(value: Any) -> bool:
    return type(value) is int and value > 0


def _is_bool(value: Any) -> bool:
    return type(value) is bool


def _validate_batch(
    row: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    errors: list[tuple[str, str]] = []
    claim = row.get("claim")
    if "claim" not in row:
        errors.append(("missing_field", "claim"))
    elif type(claim) is not str or claim not in CLAIMS:
        errors.append(("invalid_field", "claim"))
    if errors:
        return None, errors
    return {"type": "batch", "claim": claim}, []


def _validate_entry_step(
    row: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    errors: list[tuple[str, str]] = []

    def require_text(name: str) -> str | None:
        if name not in row:
            errors.append(("missing_field", name))
            return None
        value = row[name]
        if not _is_text(value):
            errors.append(("invalid_field", name))
            return None
        return value

    def require_enum(name: str, allowed: tuple[str, ...]) -> str | None:
        if name not in row:
            errors.append(("missing_field", name))
            return None
        value = row[name]
        if type(value) is not str or value not in allowed:
            errors.append(("invalid_field", name))
            return None
        return value

    def require_positive_int(name: str) -> int | None:
        if name not in row:
            errors.append(("missing_field", name))
            return None
        value = row[name]
        if not _is_positive_int(value):
            errors.append(("invalid_field", name))
            return None
        return value

    entry = require_enum("entry", ENTRIES)
    stage = require_enum("stage", STAGES)
    account = require_text("account")
    evidence_kind = require_enum("evidence_kind", EVIDENCE_KINDS)
    task_id = require_text("task_id")

    source_account: str | None = None
    app_id: str | None = None
    version: int | None = None
    if stage == "read_source":
        source_account = require_text("source_account")
    if stage is not None and stage in STAGE_NEEDS_APP:
        app_id = require_text("app_id")
        version = require_positive_int("version")
    else:
        if "app_id" in row and row["app_id"] is not None:
            app_id = require_text("app_id")
        if "version" in row and row["version"] is not None:
            version = require_positive_int("version")

    if errors:
        return None, errors
    return (
        {
            "type": "entry_step",
            "entry": entry,
            "stage": stage,
            "account": account,
            "evidence_kind": evidence_kind,
            "task_id": task_id,
            "source_account": source_account,
            "app_id": app_id,
            "version": version,
        },
        [],
    )


def _validate_theme_round(
    row: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    errors: list[tuple[str, str]] = []

    def require_text(name: str) -> str | None:
        if name not in row:
            errors.append(("missing_field", name))
            return None
        value = row[name]
        if not _is_text(value):
            errors.append(("invalid_field", name))
            return None
        return value

    def require_enum(name: str, allowed: tuple[str, ...]) -> str | None:
        if name not in row:
            errors.append(("missing_field", name))
            return None
        value = row[name]
        if type(value) is not str or value not in allowed:
            errors.append(("invalid_field", name))
            return None
        return value

    def require_positive_int(name: str) -> int | None:
        if name not in row:
            errors.append(("missing_field", name))
            return None
        value = row[name]
        if not _is_positive_int(value):
            errors.append(("invalid_field", name))
            return None
        return value

    def require_bool(name: str) -> bool | None:
        if name not in row:
            errors.append(("missing_field", name))
            return None
        value = row[name]
        if not _is_bool(value):
            errors.append(("invalid_field", name))
            return None
        return value

    theme = require_enum("theme", THEMES)
    round_number = require_positive_int("round")
    account = require_text("account")
    task_id = require_text("task_id")
    evidence_kind = require_enum("evidence_kind", EVIDENCE_KINDS)
    app_id = require_text("app_id")
    kind = require_enum("kind", RECORDED_KINDS)
    base_version = require_positive_int("base_version")
    version = require_positive_int("version")
    success = require_bool("success")
    new_requirement_met = require_bool("new_requirement_met")
    old_features_kept = require_bool("old_features_kept")
    state_snapshot_ok = require_bool("state_snapshot_ok")
    previous_restorable = require_bool("previous_restorable")

    if errors:
        return None, errors
    return (
        {
            "type": "theme_round",
            "theme": theme,
            "round": round_number,
            "account": account,
            "task_id": task_id,
            "evidence_kind": evidence_kind,
            "app_id": app_id,
            "kind": kind,
            "base_version": base_version,
            "version": version,
            "success": success,
            "new_requirement_met": new_requirement_met,
            "old_features_kept": old_features_kept,
            "state_snapshot_ok": state_snapshot_ok,
            "previous_restorable": previous_restorable,
        },
        [],
    )


def _safe_context(row: Any) -> tuple[str | None, str | None, str | None, int | None]:
    if type(row) is not dict:
        return None, None, None, None
    entry = row.get("entry")
    stage = row.get("stage")
    theme = row.get("theme")
    round_number = row.get("round")
    return (
        entry if type(entry) is str and entry in ENTRIES else None,
        stage if type(stage) is str and stage in STAGES else None,
        theme if type(theme) is str and theme in THEMES else None,
        round_number if _is_positive_int(round_number) else None,
    )


def build_report(lines: list[tuple[int, str]]) -> dict[str, Any]:
    if len(lines) > MAX_ROWS:
        raise ValidationError("输入行数超过上限")

    issues: list[dict[str, Any]] = []
    entry_issue_counts = {entry: 0 for entry in ENTRIES}
    theme_issue_counts = {theme: 0 for theme in THEMES}

    def add_issue(
        row_number: int | None,
        code: str,
        *,
        entry: str | None = None,
        stage: str | None = None,
        theme: str | None = None,
        round_number: int | None = None,
        field: str | None = None,
    ) -> None:
        issues.append(
            {
                "row": row_number,
                "code": code,
                "entry": entry,
                "stage": stage,
                "theme": theme,
                "round": round_number,
                "field": field,
            }
        )
        if entry is not None:
            entry_issue_counts[entry] += 1
        if theme is not None:
            theme_issue_counts[theme] += 1

    batch_claim: str | None = None
    batch_records = 0
    entry_rows: list[dict[str, Any]] = []
    theme_rows: list[dict[str, Any]] = []
    invalid_rows = 0
    total_rows = len(lines)

    for line_number, line in lines:
        try:
            raw = _parse_json_text(line)
        except (json.JSONDecodeError, ValueError, TypeError, RecursionError):
            add_issue(line_number, "invalid_json")
            invalid_rows += 1
            continue
        if type(raw) is not dict:
            add_issue(line_number, "invalid_record")
            invalid_rows += 1
            continue
        record_type = raw.get("type")
        if "type" not in raw:
            add_issue(line_number, "missing_field", field="type")
            invalid_rows += 1
            continue
        if type(record_type) is not str:
            add_issue(line_number, "invalid_field", field="type")
            invalid_rows += 1
            continue
        if record_type == "batch":
            record, errors = _validate_batch(raw)
            if errors:
                invalid_rows += 1
                for code, field in errors:
                    add_issue(line_number, code, field=field)
                continue
            batch_records += 1
            if batch_claim is None:
                batch_claim = record["claim"]
            else:
                add_issue(line_number, "duplicate_batch")
            continue
        if record_type == "entry_step":
            ctx_entry, ctx_stage, _, _ = _safe_context(raw)
            record, errors = _validate_entry_step(raw)
            if errors:
                invalid_rows += 1
                for code, field in errors:
                    add_issue(
                        line_number,
                        code,
                        entry=ctx_entry,
                        stage=ctx_stage,
                        field=field,
                    )
                continue
            record["_line"] = line_number
            entry_rows.append(record)
            continue
        if record_type == "theme_round":
            _, _, ctx_theme, ctx_round = _safe_context(raw)
            record, errors = _validate_theme_round(raw)
            if errors:
                invalid_rows += 1
                for code, field in errors:
                    add_issue(
                        line_number,
                        code,
                        theme=ctx_theme,
                        round_number=ctx_round,
                        field=field,
                    )
                continue
            record["_line"] = line_number
            theme_rows.append(record)
            continue
        add_issue(line_number, "invalid_record", field="type")
        invalid_rows += 1

    evidence_rows = entry_rows + theme_rows
    evidence_kind_counts = {kind: 0 for kind in EVIDENCE_KINDS}
    for row in evidence_rows:
        evidence_kind_counts[row["evidence_kind"]] += 1

    for row in sorted(evidence_rows, key=lambda item: item["_line"]):
        entry = row.get("entry")
        stage = row.get("stage")
        theme = row.get("theme")
        round_number = row.get("round")
        if batch_claim == "real" and row["evidence_kind"] == "mock":
            add_issue(
                row["_line"],
                "mock_in_real",
                entry=entry,
                stage=stage,
                theme=theme,
                round_number=round_number,
                field="evidence_kind",
            )
        elif batch_claim == "mock" and row["evidence_kind"] == "real":
            add_issue(
                row["_line"],
                "real_in_mock",
                entry=entry,
                stage=stage,
                theme=theme,
                round_number=round_number,
                field="evidence_kind",
            )

    task_owner: dict[str, str] = {}
    app_owner: dict[str, str] = {}
    task_conflicts: set[tuple[str, str]] = set()
    app_conflicts: set[tuple[str, str]] = set()
    for row in sorted(evidence_rows, key=lambda item: item["_line"]):
        entry = row.get("entry")
        stage = row.get("stage")
        theme = row.get("theme")
        round_number = row.get("round")
        task_id = row["task_id"]
        if task_id in task_owner and task_owner[task_id] != row["account"]:
            conflict_key = (task_id, row["account"])
            if conflict_key not in task_conflicts:
                task_conflicts.add(conflict_key)
                add_issue(
                    row["_line"],
                    "cross_account_task",
                    entry=entry,
                    stage=stage,
                    theme=theme,
                    round_number=round_number,
                    field="task_id",
                )
        else:
            task_owner.setdefault(task_id, row["account"])
        app_id = row.get("app_id")
        if app_id is not None:
            if app_id in app_owner and app_owner[app_id] != row["account"]:
                conflict_key = (app_id, row["account"])
                if conflict_key not in app_conflicts:
                    app_conflicts.add(conflict_key)
                    add_issue(
                        row["_line"],
                        "cross_account_app",
                        entry=entry,
                        stage=stage,
                        theme=theme,
                        round_number=round_number,
                        field="app_id",
                    )
            else:
                app_owner.setdefault(app_id, row["account"])

    for row in entry_rows:
        if (
            row["stage"] == "read_source"
            and row["source_account"] != row["account"]
        ):
            add_issue(
                row["_line"],
                "source_account_mismatch",
                entry=row["entry"],
                stage=row["stage"],
                field="source_account",
            )

    entries_report: dict[str, dict[str, Any]] = {}
    for entry in ENTRIES:
        rows = [row for row in entry_rows if row["entry"] == entry]
        seen_stages: dict[str, int] = {}
        for row in rows:
            stage = row["stage"]
            if seen_stages.get(stage, 0) >= 1:
                add_issue(
                    row["_line"],
                    "duplicate_record",
                    entry=entry,
                    stage=stage,
                )
            seen_stages[stage] = seen_stages.get(stage, 0) + 1
        present_stages = [stage for stage in STAGES if stage in seen_stages]
        missing_stages = [stage for stage in STAGES if stage not in seen_stages]
        for stage in missing_stages:
            add_issue(None, "missing_entry_stage", entry=entry, stage=stage)

        previous_index = -1
        for row in rows:
            index = STAGE_INDEX[row["stage"]]
            if index < previous_index:
                add_issue(
                    row["_line"],
                    "out_of_order",
                    entry=entry,
                    stage=row["stage"],
                )
            if index > previous_index:
                previous_index = index

        if rows:
            base_account = rows[0]["account"]
            for row in rows[1:]:
                if row["account"] != base_account:
                    add_issue(
                        row["_line"],
                        "cross_account_link",
                        entry=entry,
                        stage=row["stage"],
                    )
            base_kind = rows[0]["evidence_kind"]
            for row in rows[1:]:
                if row["evidence_kind"] != base_kind:
                    add_issue(
                        row["_line"],
                        "mixed_evidence",
                        entry=entry,
                        stage=row["stage"],
                    )
        app_rows = [row for row in rows if row.get("app_id") is not None]
        if app_rows:
            base_app = app_rows[0]["app_id"]
            for row in app_rows[1:]:
                if row["app_id"] != base_app:
                    add_issue(
                        row["_line"],
                        "chain_app_mismatch",
                        entry=entry,
                        stage=row["stage"],
                    )

        first_by_stage: dict[str, dict[str, Any]] = {}
        for row in rows:
            first_by_stage.setdefault(row["stage"], row)
        previous_version: int | None = None
        for stage in STAGES:
            row = first_by_stage.get(stage)
            if row is None or row.get("version") is None:
                continue
            if previous_version is not None and row["version"] < previous_version:
                add_issue(
                    row["_line"],
                    "version_chain_break",
                    entry=entry,
                    stage=stage,
                )
            previous_version = (
                row["version"]
                if previous_version is None
                else max(previous_version, row["version"])
            )

        last_stage = (
            max(present_stages, key=lambda stage: STAGE_INDEX[stage])
            if present_stages
            else None
        )
        complete = not missing_stages and entry_issue_counts[entry] == 0
        entries_report[entry] = {
            "present_stages": present_stages,
            "missing_stages": missing_stages,
            "last_stage": last_stage,
            "rows": len(rows),
            "complete": complete,
        }

    themes_report: dict[str, dict[str, Any]] = {}
    for theme in THEMES:
        rows = [row for row in theme_rows if row["theme"] == theme]
        seen_rounds: dict[int, int] = {}
        first_by_round: dict[int, dict[str, Any]] = {}
        for row in rows:
            round_number = row["round"]
            if seen_rounds.get(round_number, 0) >= 1:
                add_issue(
                    row["_line"],
                    "duplicate_record",
                    theme=theme,
                    round_number=round_number,
                )
            seen_rounds[round_number] = seen_rounds.get(round_number, 0) + 1
            first_by_round.setdefault(round_number, row)
        present_rounds = sorted(seen_rounds)
        duplicate_rounds = sorted(
            round_number
            for round_number, count in seen_rounds.items()
            if count > 1
        )
        missing_rounds = [
            round_number for round_number in ROUNDS if round_number not in seen_rounds
        ]
        for round_number in missing_rounds:
            add_issue(
                None,
                "missing_theme_round",
                theme=theme,
                round_number=round_number,
            )
        for round_number in present_rounds:
            if round_number > 10:
                add_issue(
                    first_by_round[round_number]["_line"],
                    "unexpected_round",
                    theme=theme,
                    round_number=round_number,
                )

        previous_round = 0
        for row in rows:
            round_number = row["round"]
            if round_number < previous_round:
                add_issue(
                    row["_line"],
                    "out_of_order",
                    theme=theme,
                    round_number=round_number,
                )
            if round_number > previous_round:
                previous_round = round_number

        if rows:
            base_account = rows[0]["account"]
            for row in rows[1:]:
                if row["account"] != base_account:
                    add_issue(
                        row["_line"],
                        "cross_account_link",
                        theme=theme,
                        round_number=row["round"],
                    )
            base_kind = rows[0]["evidence_kind"]
            for row in rows[1:]:
                if row["evidence_kind"] != base_kind:
                    add_issue(
                        row["_line"],
                        "mixed_evidence",
                        theme=theme,
                        round_number=row["round"],
                    )
            base_app = rows[0]["app_id"]
            for row in rows[1:]:
                if row["app_id"] != base_app:
                    add_issue(
                        row["_line"],
                        "chain_app_mismatch",
                        theme=theme,
                        round_number=row["round"],
                    )

        previous_row: dict[str, Any] | None = None
        unique_rows = [
            first_by_round[round_number] for round_number in sorted(first_by_round)
        ]
        for row in unique_rows:
            round_number = row["round"]
            if row["success"]:
                if row["version"] != row["base_version"] + 1:
                    add_issue(
                        row["_line"],
                        "version_mismatch",
                        theme=theme,
                        round_number=round_number,
                        field="version",
                    )
            elif row["version"] != row["base_version"]:
                add_issue(
                    row["_line"],
                    "version_mismatch",
                    theme=theme,
                    round_number=round_number,
                    field="version",
                )
            if not row["previous_restorable"]:
                add_issue(
                    row["_line"],
                    "old_version_unrecoverable",
                    theme=theme,
                    round_number=round_number,
                    field="previous_restorable",
                )
            if not row["old_features_kept"]:
                add_issue(
                    row["_line"],
                    "old_feature_regression",
                    theme=theme,
                    round_number=round_number,
                    field="old_features_kept",
                )
            if row["success"] and not row["new_requirement_met"]:
                add_issue(
                    row["_line"],
                    "success_without_requirement",
                    theme=theme,
                    round_number=round_number,
                    field="new_requirement_met",
                )
            if row["success"] and not row["state_snapshot_ok"]:
                add_issue(
                    row["_line"],
                    "state_snapshot_invalid",
                    theme=theme,
                    round_number=round_number,
                    field="state_snapshot_ok",
                )
            if row["kind"] == "question_only":
                add_issue(
                    row["_line"],
                    "non_substantive_round",
                    theme=theme,
                    round_number=round_number,
                    field="kind",
                )
            if (
                previous_row is not None
                and round_number == previous_row["round"] + 1
                and row["base_version"] != previous_row["version"]
            ):
                add_issue(
                    row["_line"],
                    "version_chain_break",
                    theme=theme,
                    round_number=round_number,
                    field="base_version",
                )
            previous_row = row

        substantive_rows = [
            row
            for round_number, row in first_by_round.items()
            if 1 <= round_number <= 10 and row["kind"] != "question_only"
        ]
        success_count = sum(1 for row in substantive_rows if row["success"])
        old_feature_kept_count = sum(
            1 for row in substantive_rows if row["old_features_kept"]
        )
        complete = (
            not missing_rounds and theme_issue_counts[theme] == 0
        )
        themes_report[theme] = {
            "present_rounds": present_rounds,
            "missing_rounds": missing_rounds,
            "duplicate_rounds": duplicate_rounds,
            "substantive_rounds": len(substantive_rows),
            "success_count": success_count,
            "success_rate": success_count / len(ROUNDS),
            "old_feature_kept_count": old_feature_kept_count,
            "old_feature_kept_rate": old_feature_kept_count / len(ROUNDS),
            "rows": len(rows),
            "complete": complete,
        }

    # 无批次头时，整条模拟链也不能与真实链拼成一次完整验收。
    if (batch_claim is None and all(evidence_kind_counts.values())
            and not any(item["code"] == "mixed_evidence" for item in issues)):
        add_issue(None, "mixed_evidence", field="evidence_kind")

    issues.sort(
        key=lambda item: (
            0 if item["row"] is not None else 1,
            item["row"] if item["row"] is not None else 0,
            item["code"],
            item["entry"] or "",
            item["stage"] or "",
            item["theme"] or "",
            item["round"] if item["round"] is not None else 0,
            item["field"] or "",
        )
    )
    issue_count = len(issues)
    shown_issues = issues[:MAX_ISSUES]
    truncated = issue_count > len(shown_issues)
    entries_complete = sum(
        1 for item in entries_report.values() if item["complete"]
    )
    themes_complete = sum(
        1 for item in themes_report.values() if item["complete"]
    )
    status = (
        "complete"
        if issue_count == 0
        and entries_complete == len(ENTRIES)
        and themes_complete == len(THEMES)
        else "incomplete"
    )
    return {
        "schema": SCHEMA,
        "scope": "offline_evidence_integrity_only",
        "formal_score": False,
        "release_pass": False,
        "status": status,
        "batch": {
            "claim": batch_claim if batch_claim is not None else "unspecified",
            "records": batch_records,
        },
        "counts": {
            "rows": total_rows,
            "evidence_rows": len(evidence_rows),
            "invalid_rows": invalid_rows,
            "entries_complete": entries_complete,
            "themes_complete": themes_complete,
            "evidence_kinds": evidence_kind_counts,
        },
        "entries": entries_report,
        "themes": themes_report,
        "issue_count": issue_count,
        "truncated": truncated,
        "issues": shown_issues,
    }


def exit_code(report: dict[str, Any]) -> int:
    return 0 if report.get("status") == "complete" else 1


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if len(args) != 1:
            raise ValidationError("参数数量非法")
        lines = load_jsonl_file(Path(args[0]))
        report = build_report(lines)
    except (ValidationError, OSError, UnicodeError):
        print(
            json.dumps(
                {"schema": SCHEMA, "error": "invalid_input"},
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return exit_code(report)


if __name__ == "__main__":
    raise SystemExit(main())
