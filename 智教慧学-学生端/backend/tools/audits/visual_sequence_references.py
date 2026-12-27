"""离线验证线性结构的独立参考能否补齐中间序列，不改写原用例。"""
from copy import deepcopy

from app.services import visual_reference_coverage as ref
from app.services.visual_mismatch_audit import operation_path
from app.services.visual_oracle import OracleConflict, freeze_cases


def sequence_references(*, cases, instruction, slot, initial, controls, snapshot_fields):
    context = dict(instruction=instruction, slot=slot, initial=initial,
                   controls=controls, snapshot_fields=snapshot_fields)
    freeze_cases([], cases)
    report = ref.audit_reference_coverage_report(cases=cases, **context)
    if report["status"] == "conflict":
        raise OracleConflict("原用例与独立参考冲突")
    if report["status"] != "verified":
        return []

    # 仅回放已经通过完整控件、输入、动作和断言校验的普通路径。
    normalized = ref._normalize_controls(controls)
    model = ref._build_model(instruction, ref._normalize_slot(slot), initial, normalized, snapshot_fields)
    field = model["sequence_field"]
    by_id = {}
    for control in normalized:
        by_id.setdefault(control["id"], []).append(control)

    # 以完整输入前缀去重，已验证的短用例终态也可覆盖长用例中间步骤。
    covered = set()
    for case in cases:
        path = operation_path(case)
        if path is None:
            return []
        if field in case["expected"]:
            covered.add(path)
        for i, step in enumerate(case["steps"], 1):
            if field in step.get("expected", {}):
                covered.add(path[:i + int(case.get("restoreAfter", i) < i)])

    references = []
    names = {case["name"] for case in cases}
    for number, case in enumerate(cases, 1):
        if "restoreAfter" in case:
            continue
        path = operation_path(case)
        steps = deepcopy(case["steps"])
        clicks = [i for i, step in enumerate(steps) if step["action"] == "click"]
        state = ref._new_state(model)
        added = False
        for i, step in enumerate(steps):
            step.pop("expected", None)
            if step["action"] in ("fill", "select"):
                state["pending"] = step.get("value", "")
                continue
            control = ref._resolve_control(step["selector"], by_id)
            op = ref._classify_control(control, model["kind"])
            if not ref._apply_op(model, state, op):
                return []
            if i < clicks[-1] and path[:i + 1] not in covered:
                covered.add(path[:i + 1])
                step["expected"] = {field: list(state["seq"])}
                added = True
        if added:
            name = f"独立序列{number}"
            while name in names:
                name += "补"
            names.add(name)
            references.append(dict(name=name, steps=steps, expected={field: list(state["seq"])}))
    if references:
        freeze_cases(references, cases)
        if ref.audit_reference_coverage_report(cases=references, **context)["status"] != "verified":
            return []
    return references
