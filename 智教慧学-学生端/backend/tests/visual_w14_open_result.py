"""开放同题对照的离线证据记录，不触发模型请求或制品发布。"""
from collections import Counter

from app.services import visual_pipeline as pipeline


def record(route, system, fragment, html, cases, rows, *, observed_digest, violations=None,
           restored=None, saved=None, isolated=None):
    """每次尝试单独记录。None 表示尚未取得证据，空违规列表才表示已核验。"""
    offered = "<script>playTrace(" in system or "@playTrace:fixedInputs" in system
    try:
        entry = pipeline.trace_entry(fragment)[1] is not None
    except pipeline.FragmentRejected:
        entry = None
    bundled = entry and route == "c" and fragment != html and pipeline.bundle_trace(fragment) == html
    checks = dict(restored=restored, saved=saved, isolated=isolated)
    result = dict(route=route, offered=offered, entry=entry, bundled=bundled,
                  fallback=False,
                  source_digest=pipeline.digest(fragment), artifact_digest=pipeline.digest(html),
                  violations=violations, checks=checks, rows=len(rows))
    expected = Counter((case["name"], width) for case in cases for width in (360, 390, 768, 960))
    observed = Counter((row.get("name"), row.get("width")) for row in rows)
    try:
        pipeline.check_html(html)
    except pipeline.FragmentRejected:
        status = "unsafe"
    else:
        # 未装配且无状态变化不能证明页面自行接管了交互。
        result["fallback"] = (route == "c" and offered and entry is False and fragment == html
                              and observed_digest == result["artifact_digest"] and expected == observed
                              and any(row.get("stateChanged") is True for row in rows))
        if route not in ("a", "c") or (route == "a" and offered):
            status = "route_conflict"
        elif entry is None or (entry and not bundled) or (not entry and fragment != html):
            status = "assembly_failed"
        elif observed_digest != result["artifact_digest"]:
            status = "evidence_conflict"
        elif not expected or observed != expected or any(not row.get("after") for row in rows):
            status = "missing_evidence"
        elif any(row.get("ok") is False or row.get("matched") is False for row in rows):
            status = "browser_failed"
        elif any(row.get("ok") is not True or row.get("matched") is not True for row in rows):
            status = "missing_evidence"
        elif violations:
            status = "semantic_failed"
        elif any(value is False for value in checks.values()):
            status = "lifecycle_failed"
        elif violations != [] or not all(value is True for value in checks.values()):
            status = "missing_evidence"
        else:
            status = "complete"
    return dict(result, status=status)


def summarize(records):
    """按任务计算首版与末版，未生成制品的任务同样进入分母。"""
    outcomes = Counter()
    for attempts in records:
        if not attempts:
            outcomes["no_artifact"] += 1
            continue
        first, last = attempts[0], attempts[-1]
        outcomes[last["status"]] += 1
        outcomes["first_complete"] += first["status"] == "complete"
        for key in ("offered", "entry", "bundled", "fallback"):
            outcomes[key] += last[key] is True
    return dict(tasks=len(records), **outcomes)
