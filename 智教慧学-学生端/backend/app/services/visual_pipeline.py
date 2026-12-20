"""教学应用生成、独立审查和有限修复。任务持久化与租约由 visual_store 负责。"""
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from time import monotonic_ns, time
from html.parser import HTMLParser

from fastapi import HTTPException

from app.services.generated_visuals import _CANVAS_API, _CANVAS_FORBIDDEN
from app.services.planning_client import PlanningClient
from app.services.visual_oracle import TRAVERSAL_SCHEMAS, OracleConflict, freeze_cases, reference_cases, traversal_cases

_ROOT = Path(__file__).resolve().parents[3] / "frontend"
_FORBIDDEN = re.compile(
    r"\b(?:location|postMessage|parent|opener|"
    r"indexedDB|sendBeacon|RTCPeerConnection|WebTransport|EventSource|Worker|eval|(?-i:Function))\s*[.(=,\[]",
    re.I,
)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class FragmentGuard(HTMLParser):
    """按标签边界检查，避免把脚本内的 i<a.length 当作超链接。"""

    def handle_decl(self, decl):
        raise ValueError("制品不得包含文档声明")

    def handle_starttag(self, tag, attrs):
        if tag in {"html", "head", "body", "meta", "base", "a", "area", "frame", "portal",
                   "link", "iframe", "object", "embed", "form"}:
            raise ValueError(f"禁止标签 {tag}")
        for key, value in attrs:
            if key in {"src", "href", "xlink:href", "srcset", "action", "formaction", "ping"}:
                if not (value and (value.startswith("#") or
                        (tag == "img" and value.startswith(("data:image/png;", "data:image/jpeg;"))))):
                    raise ValueError(f"禁止外部资源属性 {key}")


def check_html(html):
    if not html.strip() or len(html.encode()) > 65536:
        raise ValueError("制品为空或过大")
    guard = FragmentGuard()
    guard.feed(html)
    guard.close()
    for rule in (_CANVAS_API, _CANVAS_FORBIDDEN, _FORBIDDEN):
        for match in rule.finditer(html):
            if (match[0].strip().startswith("parent") and match[0].endswith("=")
                    and re.search(r"\b(?:let|const|var)\s+$", html[:match.start()])):
                continue
            raise ValueError(f"禁止标签或接口 {match[0][:30]}，位置 {match.start()}，请使用本地安全实现")


class VerificationUnavailable(RuntimeError):
    """执行器未提供可判定的证据，不能据此修改制品。"""


async def inspect_browser(html, cases):
    try:
        return await _run_browser(html, cases)
    except (OSError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise VerificationUnavailable("浏览器验证不可用") from exc


async def _run_browser(html, cases):
    check_html(html)
    discover = cases is None
    observations = await isolated_report(dict(html=html, cases=[{}] if discover else cases, discover=discover))
    return browser_rows(observations, cases, discover)


async def isolated_report(request, *, reference=False):
    data = json.dumps(request, allow_nan=False).encode()
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "PATH", "SYSTEMROOT", "TEMP", "TMP", "WINDIR", "LOCALAPPDATA", "PROGRAMFILES",
        "PROGRAMFILES(X86)", "COMSPEC", "USERPROFILE", "PATHEXT",
    }}
    proc = subprocess.Popen([
        shutil.which("node") or "node", "tools/visual-isolation/run.mjs", "reference" if reference else "browser"], cwd=_ROOT, env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    # Windows 的 SelectorEventLoop 不支持 asyncio 子进程。管道读写放在线程，取消仍终止进程。
    try:
        raw, _ = await asyncio.wait_for(asyncio.to_thread(proc.communicate, data), timeout=20 if reference else 100)
    finally:
        if proc.poll() is None:
            proc.kill()
            await asyncio.to_thread(proc.wait)
    if proc.returncode or not raw or len(raw) > 2097152:
        raise VerificationUnavailable("浏览器未返回有效报告")
    return json.loads(raw)


class ReferenceConflict(OracleConflict):
    """仅携带可安全记录的类别和用例位置，不含题目、快照或代码。"""

    def __init__(self, category, index=None):
        super().__init__(category)
        self.category = category
        self.index = index


async def verify_program(program, inputs, cases):
    try:
        outputs = await isolated_report(dict(program=program, inputs=inputs), reference=True)
    except (OSError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise VerificationUnavailable("参考执行器不可用") from exc
    if isinstance(outputs, dict) and outputs.get("failed"):
        raise ReferenceConflict("reference_execution")
    if not isinstance(outputs, list) or len(outputs) != len(cases):
        raise ReferenceConflict("reference_count")
    computed = []
    for i, (case, output) in enumerate(zip(cases, outputs), 1):
        if not isinstance(output, dict) or output.keys() != case["expected"].keys():
            raise ReferenceConflict("reference_fields", i)
        computed.append(dict(case, expected=output))
    # 同一操作前缀和字段必须一致，冲突时不能用候选应用的输出裁决。
    freeze_cases([], cases)
    for i, (computed_case, case) in enumerate(zip(computed, cases), 1):
        try:
            freeze_cases([computed_case], [case])
        except OracleConflict as exc:
            raise ReferenceConflict("reference_value", i) from exc
    return dict(basis="dynamic_crosscheck", program_digest=digest(program),
                input_digest=digest(inputs), checked_count=len(computed))


def browser_rows(observations, cases, discover):
    if isinstance(observations, dict) and observations.get("failed"):
        raise ValueError("浏览器动作未完成：" + str(observations.get("lastAction")))
    if not isinstance(observations, list) or not all(isinstance(row, dict) for row in observations):
        raise VerificationUnavailable("浏览器报告格式错误")
    if discover:
        if len(observations) != 1 or not ({"error", "controls"} & observations[0].keys()):
            raise VerificationUnavailable("缺少初始化证据")
        return observations[0]
    widths = (960, 360, 390, 768)
    if not cases or len(observations) != len(widths) * len(cases):
        raise VerificationUnavailable("缺少实际运行记录")
    for width_index, width in enumerate(widths):
        for index, case in enumerate(cases):
            row = observations[width_index * len(cases) + index]
            if (row.get("name") != case["name"] or row.get("width") != width
                    or type(row.get("ok")) is not bool or not row.get("after")):
                raise VerificationUnavailable("运行记录与用例不匹配")
    return observations


def repair_feedback(failures, cases, reference_count):
    """保留每个失败用例的首批差异，完整预期仍由验证器持有。"""
    reports = []
    for row in failures:
        report = {k: v for k, v in row.items() if k not in {"trace", "mismatches"}}
        differences = row.get("mismatches", [])
        report["mismatch_count"] = len(differences)
        report["mismatches"] = [{k: v for k, v in diff.items() if k != "keys" or i == 0}
                                for i, diff in enumerate(differences[:3])]
        reports.append(report)
    return dict(first_failure=reports[0], other_failures=reports[1:], cases=cases,
                reference_count=reference_count)


class EvidenceIncomplete(RuntimeError):
    """缺证据不能当成应用错误，也不能发布。"""


def review_evidence(evidence):
    """跨屏相同轨迹只传一份，保留各屏布局和不同轨迹。"""
    runs, traces = [], {}
    for original in evidence["runs"]:
        row = dict(original)
        if row.get("trace"):
            key = digest(row["trace"])
            if key in traces:
                row.pop("trace")
                row["same_trace_as_run_index"] = traces[key]
            else:
                traces[key] = len(runs)
        runs.append(row)
    return dict(cases=evidence["cases"], runs=runs)


class BudgetExceeded(ValueError):
    """耗尽额度时不得再安排修复。"""


def previous_requirements(previous):
    """从已授权的基版凭证投影需求，不复制历史代码与操作明细。"""
    verification = previous.get("verification") or {}
    intent = verification.get("intent") or {}
    slot = verification.get("slot") or {}
    return dict(required=intent.get("required", []), excluded=intent.get("excluded", []),
                convention=intent.get("convention", ""), required_actions=slot.get("required_actions", []))


def inherit_requirements(previous, intent, slot):
    """合并前先检查替代项，超出协议容量时拒绝静默截断。"""
    removed = set(intent.get("supersedes", []))
    known = {previous["convention"]}
    for key in ("required", "excluded", "required_actions"):
        known.update(previous[key])
    if removed - known:
        raise ValueError("替代项不属于基版")
    for key in ("required", "excluded", "required_actions"):
        target = slot if key == "required_actions" else intent
        kept = [item for item in previous[key] if item not in removed]
        merged = list(dict.fromkeys(kept + target.get(key, [])))
        if len(merged) > 24:
            raise ValueError("合并后需求超过协议容量")
        target[key] = merged
    if set(intent["excluded"]) & (set(intent["required"]) | set(slot["required_actions"])):
        raise ValueError("保留与排除要求冲突")
    old = previous["convention"]
    if old and old not in removed and old != intent.get("convention"):
        raise ValueError("未明确替代原算法约定")


async def generate(payload, progress=None):
    client = PlanningClient()
    uid = payload["stu_id"]
    context = dict(payload["context"], preferences=payload.get("preferences", {}))
    context["evidence_index"] = {k: k for k in ("evidence", "knowledge_pack", "question", "diagnosis", "excerpt")
                                 if context.get(k)}
    base = {key: payload.get(key) for key in ("source", "mode", "selection")}
    base.update(student_id=str(uid), context=context,
                instruction=payload["instruction"] or context.get("original") or "根据来源设计教学实验")
    if payload.get("mode") == "auto" and context.get("original"):
        base["instruction"] = context["original"]
    if payload.get("previous"):
        context["previous_requirements"] = previous_requirements(payload["previous"])
        base["previous"] = {k: payload["previous"].get(k) for k in ("title", "artifact", "state")}
    usage = dict(payload.get("usage") or dict(calls=0, tokens=0, repairs=0))

    async def account(delta):
        if payload.get("record_usage"):
            await payload["record_usage"](dict(usage), delta)

    async def stage(name):
        if progress:
            await progress(name)

    reserved = 0
    review_holds = {}
    deadline = payload.get("deadline")

    def remaining():
        return deadline - time() if deadline is not None else 600

    async def call(phase, **kwargs):
        nonlocal reserved
        # 多槽并发前同步预占，按载荷字节估算，修复必须给随后的审查留出空间。
        request = {**base, **kwargs}
        if phase == "reference":
            request = {key: request[key] for key in ("student_id", "instruction", "intent", "slot", "observations")}
        if phase in {"tests", "review", "repair"} and request.get("previous"):
            # 已有当前候选制品，旧版只需需求投影和状态，不再重复发送旧 HTML。
            request["previous"] = {k: v for k, v in request["previous"].items() if k != "artifact"}
        size = len(json.dumps(request, ensure_ascii=False).encode())
        estimate = size // 3 + (6000 if phase in {"compose", "repair"} else 3000)
        slot_id = kwargs.get("slot", {}).get("id")
        if phase == "review":
            review_holds.pop(slot_id, None)
        hold = phase in {"compose", "repair"} and slot_id not in review_holds
        followup = len(review_holds) + int(hold)
        if remaining() <= (10 if followup else 0):
            raise BudgetExceeded("剩余时间不足以完成复验")
        if usage["calls"] + followup >= 16 or usage["tokens"] + reserved + estimate + followup * 9000 > 100000:
            raise BudgetExceeded("调用预算耗尽")
        if hold:
            review_holds[slot_id] = True
        reserved += estimate
        usage["calls"] += 1
        def add(key, value):
            usage[key] = usage.get(key, 0) + value

        add(f"{phase}_calls", 1)
        await account(1)
        started = monotonic_ns()
        cost = None
        cancelled = False
        try:
            result = await client._post("/visual-apps/" + phase, request,
                                        student=uid, timeout=min(150, max(1, remaining())), max_bytes=240000, label="教学应用")
            cost = result.pop("usage", None)
        except asyncio.CancelledError:
            # 本地取消不能证明远端停止，保留在途标记，阻止重领后重复计费。
            cancelled = True
            raise
        finally:
            reserved -= estimate
            add(f"{phase}_ms", (monotonic_ns() - started) // 1_000_000)
            # 旧服务用两个零代替未知值。部分可知时仍将已知用量纳入预算。
            known = {}
            for key in ("prompt_tokens", "completion_tokens"):
                value = cost.get(key) if isinstance(cost, dict) else None
                if type(value) is int and value >= 0:
                    known[key] = value
                add(key, known.get(key, 0))
                add(f"{phase}_{key}", known.get(key, 0))
            total = sum(known.values())
            usage["tokens"] += total
            if len(known) < 2 or not total:
                add("unknown_calls", 1)
                add(f"{phase}_unknown_calls", 1)
            await account(0 if cancelled else -1)
        if usage["tokens"] > 100000:
            raise BudgetExceeded("用量超过预算")
        return result

    await stage("planning")
    try:
        plan = await call("plan")
    except HTTPException as exc:
        if exc.status_code != 503:
            raise
        plan = await call("plan", issues=["请严格核对计划字段、非空约定及验收条件。"])
    slots = plan["plan"]["slots"]
    if not slots:
        payload["clarification"] = plan["plan"].get("clarification", "").strip()
        return []
    if len(slots) > 4 or (payload.get("previous") and len(slots) != 1):
        raise ValueError("应用数量不匹配")
    # 证据编号只允许引用服务端投影中的已知事实。
    allowed_refs = set(context.get("evidence_index", {}))
    if any(set(s.get("evidence_refs", ())) - allowed_refs for s in slots):
        raise ValueError("计划引用未知证据")
    if payload.get("previous"):
        inherit_requirements(context["previous_requirements"], plan["intent"], slots[0])
    plan_hash = digest(plan)

    repair_limit = 3 if any(slot.get("risk") == "high" for slot in slots) else 2

    async def build(slot):
        try:
            return await build_candidate(slot)
        finally:
            review_holds.pop(slot["id"], None)

    async def build_candidate(slot):
        common = dict(intent=plan["intent"], slot=slot, plan_hash=plan_hash)
        # 首次响应不符合制品协议时没有可供补丁使用的完整代码，按原计划重建。
        while True:
            try:
                product = await call("compose", **common)
                break
            except HTTPException as exc:
                if exc.status_code != 503 or usage["repairs"] >= repair_limit:
                    raise
                usage["repairs"] += 1
                await stage("repairing")
                common = {**common, "issues": ["上轮未取得完整制品，请精简装饰并保留全部教学交互。"]}
        common.pop("issues", None)

        async def repair(current, issues):
            if usage["repairs"] >= repair_limit:
                raise ValueError("修复预算耗尽")
            usage["repairs"] += 1
            await stage("repairing")
            try:
                fixed = await call("repair", artifact=current, issues=issues, **common)
                if digest(fixed) != digest(current):
                    return fixed
            except HTTPException as exc:
                if exc.status_code != 503:
                    raise
            if usage["repairs"] >= repair_limit:
                raise ValueError("修复未产生有效变更")
            usage["repairs"] += 1
            return await call("repair", artifact=current,
                              issues=["局部修复无效，请重写完整制品，保留状态与控件协议。", issues], **common)

        supplemental = False
        initial = None
        dynamic = {}
        frozen = None
        cases = None
        reference = None
        seen = set()
        while True:
            if (product["slot_id"], product["plan_hash"], product["runtime_version"],
                product["state_schema"]) != (slot["id"], plan_hash, "2", slot["state_schema"]):
                raise ValueError("制品与计划不一致")
            html = product["html"]
            try:
                check_html(html)
                if reference is None:
                    reference = ([] if slot["state_schema"] in TRAVERSAL_SCHEMAS else
                                 reference_cases(base["instruction"], product, slot=slot, multi=len(slots) > 1))
            except ValueError as exc:
                product = await repair(product, {"error": str(exc), "instruction": "按错误位置修正，局部变量换成无冲突命名。"})
                continue
            if digest(product) in seen:
                raise ValueError("修复未改变制品")
            seen.add(digest(product))
            await stage("validating")
            if cases is None:
                if (slot["delivery"] == "static" and not slot["required_actions"]
                        and slot["state_schema"] not in TRAVERSAL_SCHEMAS):
                    cases = [dict(name="静态呈现", steps=[], expected={})]
                else:
                    initial = await inspect_browser(html, None)
                    if initial.get("error") or not initial.get("controls") or initial.get("initial") is None:
                        product = await repair(product, {
                            "error": "请检查初始化异常，确保存在可操作控件，并在首次渲染立即上报受限快照。",
                            "observed": initial})
                        continue
                    try:
                        reference = reference or traversal_cases(initial["initial"], slot["state_schema"])
                    except ValueError as exc:
                        if payload.get("on_evidence"):
                            await payload["on_evidence"](slot["id"], {"error": str(exc)})
                        product = await repair(product, {"error": str(exc), "observed": initial})
                        continue
                    try:
                        cases = (await call("tests", artifact=product, observations=initial, **common))["cases"]
                    except HTTPException as exc:
                        if exc.status_code != 503:
                            raise
                        cases = (await call("tests", artifact=product, observations=initial, **common,
                                            issues=["请复核动作数量、选择器和非空预期"]))["cases"]
                    if slot.get("risk") == "high" and not reference:
                        inputs = [dict(initial=initial["initial"], steps=c["steps"],
                                       keys=sorted(c["expected"])) for c in cases]
                        spec = await call("reference", observations=dict(
                            inputs=inputs, controls=initial["controls"]), **common)
                        dynamic = await verify_program(spec["program"], inputs, cases)
            if frozen is None:
                frozen = freeze_cases(reference, cases, static=(
                    slot["delivery"] == "static" and not slot.get("required_actions")))
            try:
                suite = frozen.cases
                runs = await inspect_browser(html, suite)
                evidence = dict(cases=suite, runs=runs)
                if all(row["ok"] for row in runs):
                    try:
                        audit = await call("review", observations=review_evidence(evidence), artifact=product, **common)
                    except HTTPException as exc:
                        if exc.status_code != 503:
                            raise
                        audit = await call("review", observations=review_evidence(evidence), artifact=product,
                                           issues=["逐项审查并返回精确的验收编号，理由限120字。"], **common)
                    checks = audit["checks"]
                    if (audit["verdict"] == "pass" and checks and
                            all(c["status"] == "pass" for c in checks) and
                            {c["id"] for c in checks} == {a["id"] for a in slot["acceptance"]}):
                        if payload.get("on_evidence"):
                            await payload["on_evidence"](slot["id"], {**evidence, "review": audit})
                        return dict(slot_id=slot["id"], title=product["title"], artifact=product,
                                    verification=dict(scope="limited", validator="browser-v2", oracle={**frozen.evidence, **dynamic},
                                                      digest=digest(product), checks=checks,
                                                      plan_hash=plan_hash, slot=slot, intent=plan["intent"],
                                                      tested=[c["name"] for c in suite],
                                                      screenshots=[r["after"] for r in runs],
                                                      data_policy=plan["intent"]["data_policy"]))
                    evidence["review"] = audit
            except BudgetExceeded:
                raise
            except ValueError as exc:
                evidence = {"error": str(exc)[:150], "cases": cases}
            if payload.get("on_evidence"):
                await payload["on_evidence"](slot["id"], evidence)
            if "runs" in evidence:
                failures = [r for r in evidence["runs"] if not r["ok"]]
                if failures:
                    evidence = repair_feedback(failures, cases, len(reference))
            if "review" in evidence and not any(c["status"] == "fail" for c in checks):
                missing = [c for c in checks if c["status"] == "unknown"]
                if supplemental or not initial or not missing:
                    raise EvidenceIncomplete("验收缺少可核实的运行证据")
                supplemental = True
                usage["supplements"] = usage.get("supplements", 0) + 1
                await stage("validating")
                more = (await call("tests", artifact=product, observations=initial,
                                   issues=dict(missing_checks=missing, existing=cases), **common))["cases"]
                existing = {digest(c["steps"]) for c in cases}
                extra = [c for c in more if digest(c["steps"]) not in existing]
                if not extra:
                    raise EvidenceIncomplete("补测未提供新动作")
                if dynamic:
                    new_inputs = [dict(initial=initial["initial"], steps=c["steps"],
                                       keys=sorted(c["expected"])) for c in extra]
                    extra_spec = await call("reference", observations=dict(
                        inputs=new_inputs, controls=initial["controls"]), **common)
                    dynamic["supplement"] = await verify_program(extra_spec["program"], new_inputs, extra)
                cases = cases + extra
                frozen = freeze_cases(reference, cases)
                # 只增加测试，原制品原样复跑一次；后续再次缺证据直接停止。
                seen.remove(digest(product))
                continue
            if "review" in evidence:
                evidence = {"review": evidence["review"], "examples": cases,
                            "observed": [r["layout"] for r in runs[:2]]}
            product = await repair(product, evidence)

    await stage("composing")
    results = await asyncio.gather(*(build(slot) for slot in slots), return_exceptions=True)
    for result in results:
        if isinstance(result, (VerificationUnavailable, OracleConflict, EvidenceIncomplete)) or (
                isinstance(result, HTTPException) and result.status_code == 429):
            raise result
    good = [r for r in results if isinstance(r, dict)]
    if usage["tokens"] > 100000:
        raise BudgetExceeded("用量超过预算")
    if not good:
        raise ValueError("无可安全发布的制品") from results[0]
    for result in good:
        result["verification"]["usage"] = usage
        if len(good) != len(slots):
            result["status"] = "degraded"
    return good
