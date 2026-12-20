"""历史回归私有归档、发布前四宽复验与旧例失效判定。

只在本模块封装 `visual.regression.v1` 私有键的读写、当轮冻结用例建包、旧核心用例
去重合并和发布前浏览器复验。所有函数不直接提交事务；取包前必须先经 visual_store
的来源与基版校验，浏览器复验不得在持锁事务内执行。
"""
from __future__ import annotations

import hashlib
import json

from app.services import visual_regression as regression
from app.services.visual_archive import archive_from_detail
from app.services.visual_oracle import FrozenCases

PRIVATE_KEY = "_regression_v1"
WIDTHS = (960, 360, 390, 768)
_CANONICAL = dict(sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


class RegressionBlocked(RuntimeError):
    """发布前历史回归未通过；只携带固定原因码，不含用例内容。"""

    def __init__(self, code, reasons=None):
        super().__init__(code)
        self.code = code
        self.reasons = list(reasons or [])


def _canonical(value):
    return json.dumps(value, **_CANONICAL).encode("utf-8")


def case_key(case):
    """按完整用例内容取摘要，用于跨轮去重，不依赖名称或顺序。"""
    return hashlib.sha256(_canonical(case)).hexdigest()


def public_verification(verification):
    """剥离私有回归包并返回新字典，不原地修改 ORM 快照。"""
    if not isinstance(verification, dict):
        return {}
    return {key: value for key, value in verification.items() if key != PRIVATE_KEY}


def _parsed(pack):
    try:
        return regression._load_pack(pack)
    except regression._PackError as exc:
        raise RegressionBlocked("regression_invalid", [exc.code]) from None
    except Exception:
        raise RegressionBlocked("regression_invalid", ["invalid_pack"]) from None


def read_private_pack(verification):
    """缺键返回 None；私有键存在但损坏时阻断，不能伪装成无历史。"""
    if not isinstance(verification, dict) or PRIVATE_KEY not in verification:
        return None
    pack = verification[PRIVATE_KEY]
    _parsed(pack)
    return pack


def build_slot_pack(frozen):
    """由成功交互槽的最终冻结用例建包：稳定顺序编号、全部 core。

    不使用标题推断功能授权，也不裁剪用例；无法建包时抛出阻断，避免交互版无档发布。
    """
    if not isinstance(frozen, FrozenCases):
        raise RegressionBlocked("regression_invalid", ["frozen_cases"])
    try:
        count = len(frozen.cases)
    except Exception:
        raise RegressionBlocked("regression_invalid", ["frozen_cases"]) from None
    metadata = [dict(id=f"case-{index:04d}", features=[], core=True) for index in range(count)]
    try:
        return regression.build_pack(frozen, metadata)
    except (ValueError, TypeError):
        raise RegressionBlocked("regression_invalid", ["build_pack"]) from None


def merge_packs(base_pack, new_pack):
    """保留旧核心用例在前，按内容去重追加当轮新例；超上限阻断而不是静默丢弃。"""
    base_cases, _ = _parsed(base_pack)
    new_cases, _ = _parsed(new_pack)
    seen, merged = set(), []
    for case in base_cases + new_cases:
        key = case_key(case)
        if key in seen:
            continue
        seen.add(key)
        merged.append(case)
    if len(merged) > regression.MAX_CASES:
        raise RegressionBlocked("regression_capacity", ["case_limit"])
    metadata = [dict(id=f"case-{index:04d}", features=[], core=True) for index in range(len(merged))]
    references = min(base_pack["reference_count"], len(merged))
    try:
        frozen = FrozenCases(json.dumps(merged, ensure_ascii=False, allow_nan=False), references)
        return regression.build_pack(frozen, metadata)
    except (ValueError, TypeError):
        raise RegressionBlocked("regression_invalid", ["merge_pack"]) from None


def store_pack(base_pack, new_pack):
    """发布时取旧核心覆盖与当轮新例的并集；静态候选不得丢掉旧覆盖。"""
    if new_pack is not None:
        _parsed(new_pack)
    if base_pack is None:
        return new_pack
    if new_pack is None:
        return base_pack
    return merge_packs(base_pack, new_pack)


SHARED_KEYS = ("capacity", "input", "push_left", "push_right", "pop_left", "pop_right",
               "reset", "cells", "left", "right", "accepted", "removed")


def _shared_signature(spec):
    return {key: spec.get(key) for key in SHARED_KEYS}


def control_change(previous, artifact, before, after):
    """同一旧例在新容量或新控件协议下不再适用时给出需确认的固定原因。"""
    if before["state_schema"] != after["state_schema"]:
        return "state_schema_changed"
    old = (previous.get("artifact") or {}).get("shared_stack")
    new = (artifact or {}).get("shared_stack")
    if old is None and new is None:
        return None
    if not isinstance(old, dict) or not isinstance(new, dict):
        return "control_protocol_changed"
    if _shared_signature(old) != _shared_signature(new):
        return "control_protocol_changed"
    return None


def four_width_runner(html, browser):
    """按 browser_rows 的宽度外层、用例内层顺序归并；每例四宽均 ok 且 matched 才算通过。"""

    async def run(cases):
        rows = await browser(html, cases)
        if not isinstance(rows, list) or len(rows) != len(WIDTHS) * len(cases):
            raise ValueError("宽度证据不完整")
        result = []
        for index in range(len(cases)):
            ok = matched = True
            for width_index, width in enumerate(WIDTHS):
                row = rows[width_index * len(cases) + index]
                if not isinstance(row, dict):
                    raise ValueError("运行记录格式错误")
                if "width" in row and row["width"] != width:
                    raise ValueError("运行记录宽度错位")
                if row.get("ok") is not True:
                    ok = False
                if row.get("matched") is not True:
                    matched = False
            result.append(dict(index=index, ok=ok, matched=matched))
        return result

    return run


def _blocked_code(reasons):
    if {"invalid_pack", "pack_digest_mismatch", "invalid_plan_input", "invalid_plan_result"} & set(reasons):
        return "regression_invalid"
    if "review_required" in reasons:
        return "regression_review"
    if "unapproved_removals" in reasons:
        return "regression_removal"
    return "regression_blocked"


def _failed_code(reasons):
    if "runner_timeout" in reasons:
        return "regression_timeout"
    if any(reason.startswith("runner_") for reason in reasons):
        return "regression_unavailable"
    return "regression_failed"


def _verified(result):
    return dict(status="verified", code=None, mode=result["mode"],
                selected_count=result["selected_count"], reasons=[])


def _blocked(code, reasons=None, mode="blocked", selected_count=0):
    return dict(status="blocked", code=code, mode=mode,
                selected_count=selected_count, reasons=list(reasons or []))


def _uncovered(reason):
    return dict(status="uncovered", code=None, mode=None, selected_count=0, reasons=[reason])


async def evaluate(uid, payload, output, session_factory, browser=None):
    """发布前复验基版私有历史包；返回 verified/uncovered/blocked 固定结果。

    取包走 visual_store.prepare 的授权、来源与基版校验；浏览器在只读会话关闭后运行，
    发布事务由调用方在复验成功后重新加锁执行。
    """
    if not payload.get("app_id"):
        return _uncovered("no_base")
    if not isinstance(output, dict) or not isinstance(output.get("artifact"), dict) \
            or not isinstance(output.get("verification"), dict):
        return _blocked("regression_invalid", ["invalid_output"])
    from app.models.visual_apps import Version
    from app.services.visual_store import prepare
    from sqlalchemy import select

    async with session_factory() as db:
        current = await prepare(db, uid, payload)
        previous = current["previous"]
        if previous is None:
            return _uncovered("no_base")
        row = await db.scalar(select(Version).filter_by(
            app_id=previous["app_id"], version=previous["version"], stu_id=uid))
        if row is None:
            return _blocked("regression_invalid", ["missing_version"])
        pack = read_private_pack(row.verification)
    if pack is None:
        return _uncovered("missing_archive")
    if not isinstance(output.get("_regression"), dict):
        # 交互基版改为静态呈现会丢掉全部历史交互用例，须显式确认而不是当作通过。
        return _blocked("regression_protocol", ["interaction_lost"])

    before = archive_from_detail(previous)
    after = archive_from_detail(dict(version=previous["version"] + 1,
                                     verification=output["verification"]))
    change = control_change(previous, output["artifact"], before, after)
    if change:
        return _blocked("regression_protocol", [change])

    if browser is None:
        from app.services.visual_pipeline import inspect_browser as browser
    runner = four_width_runner(output["artifact"]["html"], browser)
    result = await regression.run_regression(before, after, pack, [], runner)
    if result["status"] == "passed":
        return _verified(result)
    mode, count = result["mode"], result["selected_count"]
    if result["status"] == "blocked":
        return _blocked(_blocked_code(result["reasons"]), result["reasons"], mode, count)
    return _blocked(_failed_code(result["reasons"]), result["reasons"], mode, count)
