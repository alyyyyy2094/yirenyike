"""单次修复的无凭据复验。只接收已返回的补丁，既不调用模型也不发布制品。

调用方在发送前冻结原件、可编辑行和独立用例。使用 Agent 源码包与后端的
现有检查器。报告仅保留固定类别、计数与摘要，未信任源码不进入诊断日志。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from pydantic import ValidationError

from app.services import visual_pipeline as pipeline
from app.services import visual_review_budget as budget


def _scope(original, candidate, lines):
    # 行号由实验宿主给定，不向模型暴露。允许补丁包含未改动的前后文。
    parts = original.splitlines(keepends=True)
    start, end = lines
    if not 1 <= start <= end <= len(parts):
        return "invalid_region"
    prefix = "".join(parts[:start - 1])
    suffix = "".join(parts[end:])
    if (len(candidate) < len(prefix) + len(suffix)
            or not candidate.startswith(prefix) or not candidate.endswith(suffix)):
        return "outside_region"
    middle = candidate[len(prefix):len(candidate) - len(suffix)]
    if re.search(r"<\s*/?\s*script\b", middle, re.I):
        return "script_boundary"
    return None


def _feedback(rows, cases):
    # 绝不转发浏览器回显的实际值、标题、页面文本、异常或隐藏用例内容。
    for row in rows:
        if row["ok"] and row["matched"] and not row["mismatches"]:
            continue
        result = {"width": row["width"]}
        case = next(item for item in cases if item["name"] == row["name"])
        fields = set(case.get("expected", {}))
        for step in case["steps"]:
            fields.update(step.get("expected", {}))
        for diff in row["mismatches"]:
            key = diff.get("key")
            if isinstance(key, str) and key in fields and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,48}", key):
                result["field"] = key
                break
        return result
    return None


async def evaluate(request, completion, *, lines, cases, report_path: Path, prior_tokens=0):
    """对已结算的一次回答运行完整独立复验。仅通过时将未内联候选交还调用方。"""
    from learning_agent import visual_apps as agent

    original = request.artifact["html"]
    report = dict(stage="usage", reason="interrupted", source=pipeline.digest(original),
                  cases=pipeline.digest(cases), lines=list(lines))

    def stop(reason):
        report["reason"] = reason
        return None

    # 路径由宿主指定，每个尝试只允许写入新文件，不能覆盖历史证据。
    with report_path.open("x", encoding="utf8") as audit:
        try:
            counts = [agent.InvalidVisualResponse._known_tokens(value)
                      for value in (completion.prompt_tokens, completion.completion_tokens)]
            report.update(prompt=counts[0], output=counts[1])
            if None in counts or not sum(counts):
                return stop("unknown_usage")
            if (type(prior_tokens) is not int or prior_tokens < 0
                    or prior_tokens + sum(counts) >= budget.TOKEN_LIMIT
                    or counts[1] > budget.EXPERIMENT_OUTPUT_LIMIT):
                return stop("budget")
            if not cases or len({c["name"] for c in cases}) != len(cases):
                return stop("invalid_cases")
            report["stage"] = "parse"
            report["response"] = hashlib.sha256(completion.content.encode()).hexdigest()
            try:
                candidate = agent._parse_completion(
                    "repair", request, agent.Slot.model_validate(request.slot), completion, single_patch=True)
            except agent._MalformedObject:
                return stop("json_object")
            except agent.PatchViolation as exc:
                report["stage"] = "patch"
                return stop(exc.rule)
            except ValidationError as exc:
                if exc.title == "Patch":
                    return stop("patch_schema")
                report["stage"] = "contract"
                return stop("product_schema")
            except agent._ProductViolation as exc:
                report["stage"] = "contract"
                return stop(exc.rule)
            except ValueError:
                report["stage"] = "contract"
                return stop("product_contract")

            html = candidate["html"]
            report.update(candidate=pipeline.digest(html), stage="scope")
            issue = _scope(original, html, lines)
            if issue:
                return stop(issue)
            report["stage"] = "static"
            try:
                bundled = pipeline.bundle_trace(html)
                pipeline.check_html(bundled)
            except pipeline.FragmentRejected as exc:
                return stop(exc.code)
            report.update(stage="browser", bundle=pipeline.digest(bundled))
            try:
                rows = await pipeline.inspect_browser(bundled, cases)
            except pipeline.ActionFailure:
                return stop("action_failed")
            except pipeline.VerificationUnavailable:
                return stop("unavailable")
            if len(rows) != 4 * len(cases) or any(type(row.get("matched")) is not bool
                               or not isinstance(row.get("mismatches"), list) for row in rows):
                return stop("incomplete")
            report.update(total=len(rows), passed=sum(
                row["ok"] and row["matched"] and not row["mismatches"] for row in rows))
            feedback = _feedback(rows, cases)
            if feedback is not None:
                report["feedback"] = feedback
                return stop("behavior_mismatch")
            report["reason"] = "verified"
            return candidate
        except (ValueError, TypeError, KeyError, RecursionError, AttributeError, StopIteration):
            return stop("invalid_data")
        finally:
            json.dump(report, audit, ensure_ascii=False, allow_nan=False, indent=2)
