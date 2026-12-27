"""离线审计冻结用例的中间动作断言来源，不判定预期值是否正确。"""
from collections import defaultdict

from app.services.visual_mismatch_audit import operation_path
from app.services.visual_oracle import FrozenCases


def audit_intermediate(frozen: FrozenCases, snapshot_fields: dict, origins=None, *, field=None):
    """来源按冻结顺序传入，独立参考只认冻结器的参考段。可限定单字段，进度统计始终按全部业务字段判定。"""
    cases = frozen.cases
    references = frozen.evidence["reference_count"]
    if origins is None:
        origins = ["reference"] * references + ["unknown"] * (len(cases) - references)
    if (len(origins) != len(cases) or list(origins[:references]) != ["reference"] * references
            or any(o not in ("model_tests", "supplement", "unknown") for o in origins[references:])):
        raise ValueError("来源与冻结段不一致")

    progress_fields = {"index", "inputs", "done"}
    business = set(snapshot_fields) - progress_fields
    fields = business
    if field is not None:
        if type(field) is not str or field not in fields:
            raise ValueError("只能审计已声明的非进度字段")
        fields = {field}
    targets = {}
    evidence = defaultdict(set)
    progress = set()
    has_business = set()

    def record(prefix, expected, origin):
        if fields.intersection(expected):
            evidence[prefix].add(origin)
        if business.intersection(expected):
            has_business.add(prefix)
        if progress_fields.intersection(expected):
            progress.add(prefix)

    for number, (case, origin) in enumerate(zip(cases, origins, strict=True), 1):
        path = operation_path(case)
        if path is None:
            raise ValueError("无法归一化动作路径")
        steps = case["steps"]
        commits = [i for i, step in enumerate(steps, 1) if step["action"] in ("click", "advance")]
        cut = case.get("restoreAfter")
        for i, step in enumerate(steps, 1):
            # 步骤预期在重建之前，后续操作和终态包含重建标记。
            prefix = path[:i + int(cut is not None and cut < i)]
            if commits and i < commits[-1] and step["action"] in ("click", "advance"):
                targets.setdefault(prefix, (number, i))
            record(prefix, step.get("expected", {}), origin)
        record(path, case["expected"], origin)

    # 同一路径可有多种来源，各来源计数不可相加。短用例终态也能覆盖完全相同的前缀。
    missing = [pos for prefix, pos in targets.items() if not evidence[prefix]]
    return {
        "prefixes": len(targets),
        "asserted": len(targets) - len(missing),
        "sources": {origin: sum(origin in evidence[p] for p in targets)
                    for origin in ("reference", "model_tests", "supplement", "unknown")},
        "progress_only": sum(p in progress and p not in has_business for p in targets),
        "missing": missing,
    }
