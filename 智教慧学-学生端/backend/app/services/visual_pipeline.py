"""教学应用生成、独立审查和有限修复。任务持久化与租约由 visual_store 负责。"""
import asyncio
import copy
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
from app.services.planning_client import InvalidVisualOutput, PlanningClient, VISUAL_CONTRACT_DETAILS, VISUAL_PRODUCT_HINTS
from app.services import visual_review_budget as review_budget
from app.services import visual_experiment_routes as experiment_routes
from app.services import visual_spec_cases
from app.services.visual_diagnosis import diagnose, failure_summary, run_failure_categories
from app.services.visual_reference_coverage import (
    audit_reference_coverage_report,
)
from app.services.visual_sequence_trace import replay_sequence
from app.services.visual_archive import archive_from_detail, merge_requirements
from app.services.visual_mismatch_audit import align_rows, build_round_audit, operation_path
from app.services.visual_oracle import (
    TRAVERSAL_SCHEMAS,
    OracleConflict,
    freeze_cases,
    reference_cases,
    same_value,
    shared_stack_covered,
    traversal_cases,
)
from app.services.visual_regression_gate import RegressionBlocked, build_slot_pack

_ROOT = Path(__file__).resolve().parents[3] / "frontend"
_FORBIDDEN = re.compile(
    r"\b(?:location|postMessage|parent|opener|"
    r"indexedDB|sendBeacon|RTCPeerConnection|WebTransport|EventSource|Worker|eval|(?-i:Function))\s*[.(=,\[]",
    re.I,
)


# HTTP 读取限制只约束相邻数据块，整个委托另受任务剩余时间约束。
_AGENT_WALL_SECONDS = 150


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class FragmentRejected(ValueError):
    """只把固定类别交给试测记录，原错误用于定位待修复的制品。"""

    def __init__(self, code, message, *, tag=None, match=None):
        super().__init__(message)
        self.code = code
        self.diagnostic = None
        # 只由实际拒绝规则提供诊断。与面向修复的错误正文分离，不保存匹配对象或位置。
        if code == "tag" and tag in FragmentGuard.blocked_tags:
            self.diagnostic = dict(rule=code, tag=tag)
        if code == "global" and match is not None and match.re is _FORBIDDEN:
            forms = {".": "member", "(": "paren", "=": "equals", ",": "comma", "[": "bracket"}
            token = match[0][:-1].strip()
            if token.isascii() and token.isalpha() and match[0][-1] in forms:
                self.diagnostic = dict(rule=code, name=token.lower(), form=forms[match[0][-1]])


class FragmentGuard(HTMLParser):
    """按标签边界检查，避免把脚本内的 i<a.length 当作超链接。"""

    def handle_decl(self, decl):
        raise FragmentRejected("document", "制品不得包含文档声明")

    blocked_tags = frozenset({"html", "head", "body", "meta", "base", "a", "area", "frame",
                              "portal", "link", "iframe", "object", "embed", "form"})

    def handle_starttag(self, tag, attrs):
        if tag in self.blocked_tags:
            raise FragmentRejected("tag", f"禁止标签 {tag}", tag=tag)
        for key, value in attrs:
            if key in {"src", "href", "xlink:href", "srcset", "action", "formaction", "ping"}:
                if not (value and (value.startswith("#") or
                        (tag == "img" and value.startswith(("data:image/png;", "data:image/jpeg;"))))):
                    raise FragmentRejected("resource", f"禁止外部资源属性 {key}")


def _open_trace_slot(slot):
    schema = slot.get("state_schema")
    return slot.get("delivery") in ("canvas", "steps") and schema not in TRAVERSAL_SCHEMAS and schema != "shared.stack.v1"


class _TraceEntry(HTMLParser):
    """仅定位单一脚本入口，跳过注释、属性、脚本字符串和原始文本。"""
    CDATA_CONTENT_ELEMENTS = (*HTMLParser.CDATA_CONTENT_ELEMENTS, "textarea", "title",
                              "xmp", "iframe", "noembed", "noframes", "noscript")
    entry = None

    def handle_starttag(self, tag, attrs):
        if tag == "script" and self.get_starttag_text() == "<script>":
            line, column = self.getpos()
            match = re.compile(r"<script>\s*playTrace\s*\(").match(self.source, self.lines[line-1] + column)
            if match:
                if self.entry:
                    raise FragmentRejected("api", "统一轨迹只支持一个脚本入口")
                self.entry = match

    def locate(self, html):
        self.source = html
        self.lines = [0] + [m.end() for m in re.finditer("\n", html)]
        self.feed(html)
        self.close()
        return self.entry


_PLAYBACK_BUTTONS = (("next", "下一步"), ("back", "回退"), ("runAll", "一键完成"), ("reset", "复位"))


class _PlaybackContent(HTMLParser):
    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key == "id" and any(value == name for name, _ in _PLAYBACK_BUTTONS):
                raise FragmentRejected("api", "使用 @controls 时勿重复提供播放控件")


def _declares_trace(html: str) -> bool:
    return html.lstrip().startswith("@playTrace:")


def trace_entry(html: str, *, declarations=True):
    """只消费片段开头的独立声明行，生成的末尾入口也必须被原解析器唯一识别。"""
    if declarations and _declares_trace(html):
        source = html.lstrip()
        header, newline, content = source.partition("\n")
        mode = header.rstrip()
        if not newline or not content.strip() or _declares_trace(content):
            raise FragmentRejected("api", "统一轨迹声明缺失正文或重复")
        if mode == "@playTrace:fixedInputs":
            args = "{initial,fixedInputs,applyInput}"
        elif mode == "@playTrace:batch":
            args = "{initial,read,applyInput,batch:true}"
        elif mode == "@playTrace:read":
            args = "{initial,read,applyInput}"
        else:
            raise FragmentRejected("api", "未知统一轨迹模式")
        # 仅解析声明后的独立第二行，绝不替换脚本或页面中的同名文本。
        directive, separator, body = content.partition("\n")
        if directive.strip() == "@controls":
            if mode == "@playTrace:read" or not separator or not body.strip():
                raise FragmentRejected("api", "@controls 仅用于固定序列或批量推进，须提供正文")
            parser = _PlaybackContent()
            parser.feed(body)
            parser.close()
            buttons = "".join(
                f'<button type="button" id="{name}" style="min-height:44px;padding:6px 10px">{label}</button>'
                for name, label in _PLAYBACK_BUTTONS
            )
            content = ('<div role="group" aria-label="播放控制" style="display:flex;flex-wrap:wrap;gap:6px">'
                       + buttons + "</div>" + body)
        html = content + "\n<script>playTrace(" + args + ",render)</script>"
        entry = _TraceEntry().locate(html)
        if not entry or entry.start() != len(content) + 1:
            raise FragmentRejected("api", "无法装配统一轨迹入口")
        return html, entry
    return html, _TraceEntry().locate(html)


def bundle_trace(html: str, *, declarations=True) -> str:
    """显式调用或声明才内联，存档制品自包含，重复校验不二次装配。"""
    if "playTrace" not in html or len(html.encode()) > 65536:
        return html
    html, entry = trace_entry(html, declarations=declarations)
    if not entry:
        return html
    module = (_ROOT / "tools" / "visual-trace.mjs").read_text(encoding="utf-8")
    _, export, body = module.partition("export function playTrace(")
    if not export:
        raise VerificationUnavailable("轨迹运行时不可用")
    return html[:entry.start()] + "<script>(function playTrace(" + body.rstrip() + ")(" + html[entry.end():]


def read_shell_candidate(fragment: str) -> str:
    """仅为空展示区装配标准输入控件，调用方仍须验证完整页面。"""
    if not isinstance(fragment, str) or not re.fullmatch(
        r"""\s*@playTrace:read[ \t]*\r?\n\s*(?:<style>[^<]*</style>\s*)?"""
        r"""<div\s+id=(['"])view\1\s*>\s*</div>\s*<script>(?:(?!</script>).)*</script>\s*""",
        fragment,
        re.DOTALL,
    ):
        raise ValueError("不符合空展示区约定")
    if re.search(r"LearningUI|playTrace|<\s*(?:input|button|select|textarea)\b", fragment.lstrip().split("\n", 1)[1], re.IGNORECASE):
        raise ValueError("制品可能自管交互")
    check_html(bundle_trace(fragment))
    controls = (
        '<label>输入 <input id="arg" autocomplete="off"></label>'
        '<button id="next" type="button">推进</button>'
        '<button id="back" type="button">回退</button>'
        '<button id="reset" type="button">复位</button>'
    )
    candidate = fragment.replace("<div", controls + "<div", 1)
    return candidate


def workspace_trace(fragment: str, declared: bool) -> str:
    # 多按钮也能声明 read，只有明确读取标准输入的单入口才允许补装。
    reader = (
        r"function\s+read\s*\(\s*\)\s*\{\s*"
        r"(?:return\s+|(?:const|let|var)\s+\w+\s*=\s*)"
        r"""document\.(?:getElementById\(['"]arg['"]\)|querySelector\(['"]#arg['"]\))"""
    )
    if (declared and len(fragment.encode()) <= 65536 and re.search(reader, fragment)
            and not re.search(r"data-trace|addEventListener|createElement|onclick", fragment, re.I)):
        try:
            fragment = read_shell_candidate(fragment)
        except FragmentRejected:
            raise
        except ValueError:
            pass
    return bundle_trace(fragment, declarations=declared)


def check_html(html):
    if not html.strip() or len(html.encode()) > 65536:
        raise FragmentRejected("size", "制品为空或过大")
    guard = FragmentGuard()
    guard.feed(html)
    guard.close()
    for code, rule in (("api", _CANVAS_API), ("external", _CANVAS_FORBIDDEN), ("global", _FORBIDDEN)):
        for match in rule.finditer(html):
            if (match[0].strip().startswith("parent") and match[0].endswith("=")
                    and re.search(r"\b(?:let|const|var)\s+$", html[:match.start()])):
                continue
            raise FragmentRejected(code, f"禁止标签或接口 {match[0][:30]}，位置 {match.start()}，请使用本地安全实现",
                                   match=match)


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


_REFERENCE_FIELD_KINDS = frozenset({"value", "type", "shape", "missing"})
_SAFE_FIELD = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,48}$")


class ReferenceConflict(OracleConflict):
    """仅携带可安全记录的类别、用例位置与字段级分类，不含题目、快照、值或代码。"""

    def __init__(self, category, index=None, *, field_diagnostics=None):
        super().__init__(category)
        self.category = category
        self.index = index
        self.field_diagnostics = tuple(
            {"field": item["field"], "kind": item["kind"]}
            for item in (field_diagnostics or ())
            if isinstance(item, dict)
            and isinstance(item.get("field"), str)
            and _SAFE_FIELD.fullmatch(item["field"])
            and item.get("kind") in _REFERENCE_FIELD_KINDS
        )

    @property
    def fields(self):
        return tuple(item["field"] for item in self.field_diagnostics)


def reference_value_diagnostics(computed, case):
    """仅输出不匹配的顶层字段名与固定差异类别，不携带任何具体值。"""
    left = computed.get("expected") if isinstance(computed, dict) else None
    right = case.get("expected") if isinstance(case, dict) else None
    if not isinstance(left, dict) or not isinstance(right, dict):
        return ()
    rows = []
    for field in sorted(set(left) | set(right)):
        if not isinstance(field, str) or not _SAFE_FIELD.fullmatch(field):
            continue
        if field not in left or field not in right:
            kind = "missing"
        elif same_value(left[field], right[field]):
            continue
        else:
            a, b = left[field], right[field]
            if type(a) is not type(b) and not (
                    type(a) in (int, float) and type(b) in (int, float)):
                kind = "type"
            elif isinstance(a, list) and isinstance(b, list) and len(a) != len(b):
                kind = "shape"
            elif isinstance(a, dict) and isinstance(b, dict) and a.keys() != b.keys():
                kind = "shape"
            else:
                kind = "value"
        rows.append({"field": field, "kind": kind})
        if len(rows) >= 8:
            break
    return tuple(rows)


def _safe_value_diagnostic(field):
    if isinstance(field, str) and _SAFE_FIELD.fullmatch(field):
        return {"field": field, "kind": "value"}
    return None


def reference_fields(product):
    """只共享字段的类型和枚举拼写，不让实现给参考方定义算法语义。"""
    def project(shape):
        result = {}
        for key, spec in shape.items():
            if not isinstance(spec, dict):
                continue
            item = {k: spec[k] for k in ("kind", "nullable", "item_kind")
                    if k in spec and spec[k] is not None}
            if (spec.get("fields") and isinstance(spec["fields"], dict)
                    and (spec.get("kind") == "object"
                         or (spec.get("kind") == "array" and spec.get("item_kind") == "object"))):
                item["fields"] = project(spec["fields"])
            result[key] = item
        return result

    fields = {}
    for name, field in product.get("snapshot_fields", {}).items():
        if not isinstance(field, dict):
            continue
        entry = {k: field[k] for k in ("kind", "labels", "item_kind", "nullable", "cumulative", "text_data", "result_scope")
                 if k in field and field[k] is not None}
        if (field.get("fields") and isinstance(field["fields"], dict)
                and (field.get("kind") == "object"
                     or (field.get("kind") == "array" and field.get("item_kind") == "object"))):
            entry["fields"] = project(field["fields"])
        # advance 依赖宿主终态标识。只传该标识的生命周期定义，其他字段语义仍须独立推导。
        if name == "done" and field.get("kind") == "boolean" and field.get("meaning"):
            entry["lifecycle"] = field["meaning"]
        fields[name] = entry
    return fields


def check_representation(rows, fields, category):
    """类型与对象字段形状不符时报告来源，禁止强制转换值或修改任何断言。"""
    types = {"number": (int, float), "string": (str,), "boolean": (bool,),
             "array": (list,), "object": (dict,)}

    def check_object(value, shape, depth, index):
        if depth > 8 or not isinstance(shape, dict) or not shape:
            raise ReferenceConflict(category, index)
        if type(value) is not dict or value.keys() != shape.keys():
            raise ReferenceConflict(category, index)
        for key, spec in shape.items():
            if not isinstance(spec, dict):
                raise ReferenceConflict(category, index)
            check_value(spec, value[key], depth, index, False)

    def check_value(spec, value, depth, index, top):
        if not spec:
            return
        kind = spec.get("kind")
        if top and kind == "mixed" and isinstance(value, str) and spec.get("text_data") is not True \
                and not spec.get("labels"):
            raise ReferenceConflict(category, index)
        if value is None:
            if spec.get("nullable") is True:
                return
            raise ReferenceConflict(category, index)
        if kind in types and type(value) not in types[kind]:
            raise ReferenceConflict(category, index)
        item_kind = spec.get("item_kind")
        if kind == "array" and item_kind in types and any(
                type(item) not in types[item_kind] for item in value):
            raise ReferenceConflict(category, index)
        shape = spec.get("fields")
        if shape:
            if kind == "array":
                if item_kind != "object":
                    raise ReferenceConflict(category, index)
                for item in value:
                    check_object(item, shape, depth + 1, index)
            elif kind == "object":
                check_object(value, shape, depth + 1, index)
            else:
                raise ReferenceConflict(category, index)
        if top and isinstance(value, str) and spec.get("labels") and value not in spec["labels"]:
            raise ReferenceConflict(category, index)

    for i, row in enumerate(rows, 1):
        for key, value in row.items():
            spec = fields.get(key)
            if spec:
                check_value(spec, value, 0, i, True)


def permuted_inputs(inputs):
    """轮换同一控件已有的不同输入值，不创造越界输入，不改变动作次序。"""
    variants = []
    for i, item in enumerate(inputs):
        choices = {}
        for step in item["steps"]:
            if step["action"] == "fill" and step.get("value"):
                choices.setdefault(step["selector"], {})[step["value"]] = None
        for selector, values in choices.items():
            if len(values) < 2:
                continue
            keys = list(values)
            mapping = dict(zip(keys, keys[1:] + keys[:1]))
            steps = [dict(step, value=mapping[step["value"]])
                     if step["action"] == "fill" and step["selector"] == selector
                     and step.get("value") in mapping else step for step in item["steps"]]
            variants.append((i, dict(item, steps=steps)))
            break
    return variants


async def recount_candidate(program, inputs, cases, outputs, fields, request_ledger):
    """只对冻结前的单项累计量分歧申请独立逐步计数，不读取应用运行结果。"""
    differences = [(i, key) for i, case in enumerate(cases) for key, value in case["expected"].items()
                   if digest(value) != digest(outputs[i][key])]
    if len(differences) != 1:
        first_case = differences[0][0] if differences else None
        diagnostics = []
        seen_fields = set()
        for index, key in differences:
            if index != first_case or key in seen_fields:
                continue
            item = _safe_value_diagnostic(key)
            if item is not None:
                diagnostics.append(item)
                seen_fields.add(key)
            if len(diagnostics) >= 8:
                break
        raise ReferenceConflict("reference_value", first_case + 1 if first_case is not None else None,
                                field_diagnostics=tuple(diagnostics))
    i, key = differences[0]
    diagnostic = _safe_value_diagnostic(key)
    start = inputs[i].get("initial", {}).get(key)
    old, new = cases[i]["expected"][key], outputs[i][key]
    if (fields.get(key, {}).get("kind") != "number" or fields[key].get("cumulative") is not True
            or any(type(v) is not int or v < 0 for v in (start, old, new))
            or not 1 <= len(inputs[i]["steps"]) <= 16):
        raise ReferenceConflict("reference_value", i+1,
                                field_diagnostics=((diagnostic,) if diagnostic else ()))
    item = inputs[i]
    indexed = [dict(step, step_index=n) for n, step in enumerate(item["steps"], 1)]
    probe = dict(item, keys=[key], steps=indexed)
    ledger = await request_ledger(probe)
    if not isinstance(ledger, dict):
        raise ReferenceConflict("reference_value", i+1,
                                field_diagnostics=((diagnostic,) if diagnostic else ()))
    counter = ledger.get("program")
    rule = ledger.get("rule")
    if (not isinstance(program, str) or not program.strip()
            or not isinstance(counter, str) or not counter.strip()
            or counter.strip() == program.strip()
            or ledger.get("additive") is not True
            or not isinstance(rule, str) or not rule.strip()):
        raise ReferenceConflict("reference_value", i+1,
                                field_diagnostics=((diagnostic,) if diagnostic else ()))
    try:
        measured = await isolated_report(dict(program=counter, inputs=[probe]), reference=True)
    except (OSError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise VerificationUnavailable("独立计数执行器不可用") from exc
    if not isinstance(measured, list) or len(measured) != 1 or not isinstance(measured[0], dict):
        raise ReferenceConflict("reference_count", i+1)
    deltas = measured[0].get("deltas")
    if (not isinstance(deltas, list) or len(deltas) != len(item["steps"])
            or any(type(n) is not int or not 0 <= n <= 1000000 for n in deltas)
            or start + sum(deltas) != new):
        raise ReferenceConflict("reference_value", i+1,
                                field_diagnostics=((diagnostic,) if diagnostic else ()))
    prefixes = [dict(item, steps=item["steps"][:n]) for n in range(1, len(deltas)+1)]
    total = start
    for offset in range(0, len(prefixes), 8):
        chunk = prefixes[offset:offset+8]
        try:
            rows = await isolated_report(dict(program=program, inputs=chunk), reference=True)
        except (OSError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise VerificationUnavailable("逐步计数复核不可用") from exc
        if not isinstance(rows, list) or len(rows) != len(chunk):
            raise ReferenceConflict("reference_count", i+1)
        for j, row in enumerate(rows, offset):
            total += deltas[j]
            if not isinstance(row, dict) or type(row.get(key)) is not int or row[key] != total:
                raise ReferenceConflict("reference_prefix", i+1)
    updated = list(cases)
    updated[i] = dict(cases[i], expected={**cases[i]["expected"], key: new})
    return updated, dict(case_position=i+1, field=key, original=old, revised=new, initial=start,
                         deltas=deltas, rule=ledger["rule"], counter_digest=digest(counter),
                         original_digest=digest(cases))


def _step_signature(steps):
    if not isinstance(steps, list):
        return None
    path = []
    for step in steps:
        if not isinstance(step, dict):
            return None
        action, selector = step.get("action"), step.get("selector")
        if action not in ("click", "advance", "select", "fill") or not isinstance(selector, str):
            return None
        value = step.get("value", "") if action in ("select", "fill") else ""
        if not isinstance(value, str):
            return None
        path.append((action, selector, value))
    return tuple(path)


def check_input_alignment(inputs, cases):
    """参考程序输入必须与用例逐项同路径、同键集合，避免错位比较。"""
    if not isinstance(inputs, list) or not isinstance(cases, list) or len(inputs) != len(cases):
        raise ReferenceConflict("reference_count")
    for index, (item, case) in enumerate(zip(inputs, cases), 1):
        if not isinstance(item, dict) or not isinstance(case, dict):
            raise ReferenceConflict("reference_fields", index)
        if "steps" not in item and "keys" not in item:
            continue
        expected = case.get("expected")
        if (not isinstance(expected, dict)
                or any(type(key) is not str for key in expected)
                or _step_signature(item.get("steps")) is None
                or _step_signature(item.get("steps")) != _step_signature(case.get("steps"))
                or item.get("keys") != sorted(expected)):
            raise ReferenceConflict("reference_fields", index)


async def verify_program(program, inputs, cases, *, capture=None, value_sensitive=False, fields=None):
    if not isinstance(program, str) or not program.strip():
        raise ReferenceConflict("reference_execution")
    check_input_alignment(inputs, cases)
    try:
        outputs = await isolated_report(dict(program=program, inputs=inputs), reference=True)
    except (OSError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise VerificationUnavailable("参考执行器不可用") from exc
    if capture:
        capture(dict(program=program, inputs=copy.deepcopy(inputs),
                     cases=copy.deepcopy(cases), outputs=copy.deepcopy(outputs)))
    if isinstance(outputs, dict) and outputs.get("failed"):
        raise ReferenceConflict("reference_execution")
    if not isinstance(outputs, list) or len(outputs) != len(cases):
        raise ReferenceConflict("reference_count")
    computed = []
    for i, (case, output) in enumerate(zip(cases, outputs), 1):
        if not isinstance(output, dict) or output.keys() != case["expected"].keys():
            raise ReferenceConflict("reference_fields", i)
        computed.append(dict(case, expected=output))
    check_representation(outputs, fields or {}, "reference_type")
    # 同一操作前缀和字段必须一致，冲突时不能用候选应用的输出裁决。
    freeze_cases([], cases)
    for i, (computed_case, case) in enumerate(zip(computed, cases), 1):
        try:
            freeze_cases([computed_case], [case])
        except OracleConflict as exc:
            raise ReferenceConflict(
                "reference_value", i,
                field_diagnostics=reference_value_diagnostics(computed_case, case),
            ) from exc
    variants = permuted_inputs(inputs) if value_sensitive else []
    if variants:
        try:
            changed = await isolated_report(dict(program=program, inputs=[v for _, v in variants]), reference=True)
        except (OSError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise VerificationUnavailable("输入依赖检查不可用") from exc
        if not isinstance(changed, list) or len(changed) != len(variants):
            raise ReferenceConflict("reference_variation")
        if any(not isinstance(row, dict) or row.keys() != outputs[i].keys()
               for (i, _), row in zip(variants, changed)):
            raise ReferenceConflict("reference_variation")
        check_representation(changed, fields or {}, "reference_variation")
        if all(row == outputs[i] for (i, _), row in zip(variants, changed)):
            raise ReferenceConflict("reference_insensitive")
    return dict(basis="dynamic_crosscheck", variation_count=len(variants), program_digest=digest(program),
                input_digest=digest(inputs), checked_count=len(computed))


def browser_rows(observations, cases, discover):
    if isinstance(observations, dict) and observations.get("failed"):
        if not observations.get("lastAction"):
            raise VerificationUnavailable("浏览器没有可归因的动作")
        raise ActionFailure("浏览器动作未完成：" + str(observations["lastAction"]))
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
            # 只有交互失败且有完整截图证据才标记，不修改验证器通过结论。
            before = row.get("before")
            row["unchanged_viewport"] = bool(
                case.get("steps") and not row["ok"] and row.get("matched") is True
                and isinstance(before, str) and re.fullmatch(r"[a-f0-9]{64}", before)
                and before == row["after"] and "intermediate" in row
                and row["intermediate"] in (None, before))
    return observations


def repair_feedback(failures, cases, reference_count, *, alignment=None):
    """只向修复模型提供定位和复现所需的最小依据，不附带轨迹、页面正文或截图摘要。"""
    case_list = cases if isinstance(cases, list) else []
    positions = {}
    duplicated = set()
    for index, case in enumerate(case_list, 1):
        if isinstance(case, dict) and isinstance(case.get("name"), str):
            name = case["name"]
            if name in positions:
                duplicated.add(name)
            positions.setdefault(name, index)
    reports = []
    for row in failures:
        report = {}
        for key in ("name", "width", "ok", "matched"):
            if key in row:
                report[key] = row[key]
        case_index = None
        if isinstance(alignment, dict):
            value = alignment.get(id(row))
            if type(value) is int and 1 <= value <= len(case_list):
                case_index = value
        if case_index is None and isinstance(row.get("name"), str):
            name = row["name"]
            if name in positions and name not in duplicated:
                case_index = positions[name]
        if case_index is not None:
            report["case_index"] = case_index
            candidate = case_list[case_index - 1]
            restore_after = candidate.get("restoreAfter")
            steps = candidate.get("steps")
            if (type(restore_after) is int and isinstance(steps, list)
                    and 1 <= restore_after <= len(steps)):
                report["restore_after"] = restore_after
        if isinstance(row.get("error"), str):
            report["error"] = row["error"]
        if row.get("unchanged_viewport") is True:
            report["unchanged_viewport"] = True
            report["instruction"] = "操作前后视口画面未变化。在操作控件附近持续展示具体反馈，窄屏也须可见。不要用无关动画或仅改变颜色代替反馈。"
        layout = row.get("layout")
        if isinstance(layout, dict):
            compact = {key: layout[key] for key in ("overflow", "obscured", "clipped") if key in layout}
            if compact:
                report["layout"] = compact
        report["categories"] = run_failure_categories(row)
        differences = row.get("mismatches")
        differences = differences if isinstance(differences, list) else []
        report["mismatch_count"] = len(differences)
        report["mismatches"] = [
            {key: value for key, value in diff.items() if key != "keys"} if isinstance(diff, dict) else diff
            for diff in differences[:3]
        ]
        reports.append(report)
    return dict(first_failure=reports[0], other_failures=reports[1:], cases=cases,
                reference_count=reference_count)


class ActionFailure(ValueError):
    """受限执行器返回了具体的失败操作。"""


class EvidenceIncomplete(RuntimeError):
    """缺证据不能当成应用错误，也不能发布。"""


def _trace_test_artifact(source, initial):
    """控件可直接定位时，出题只看字段契约和浏览器观测，不看待测实现。"""
    # 发现器截断到 48 项、ID 截断到 64 字符。定位不确定时保留未内联原片段。
    ids = [item.get("id") for item in initial["controls"]]
    if (0 < len(ids) < 48 and all(isinstance(k, str) and re.fullmatch(r"[a-zA-Z_][\w-]{0,62}", k, re.ASCII)
                                   for k in ids) and len(set(ids)) == len(ids)):
        return {key: value for key, value in source.items() if key != "html"}
    return source


def _require_trace_assertion(product, cases):
    """拒绝整套只验证播放进度的用例。通过此检查仍不能证明算法正确。"""
    fields = set(product.get("snapshot_fields") or {}) - {"index", "inputs", "done"}
    if not any(fields.intersection(case["expected"]) for case in cases):
        raise EvidenceIncomplete("统一轨迹用例缺少播放进度以外的已声明状态断言")


def workspace_restore_cases(cases, initial):
    """在冻结前派生一个恢复断点。只复用已有断言，不从浏览器轨迹推算答案。"""
    if not isinstance(initial, dict):
        return []

    def changed(expected):
        return any(key in initial and not same_value(initial[key], value)
                   for key, value in expected.items())

    paths = {}
    for case in cases:
        if "restoreAfter" in case:
            continue
        path = operation_path(case)
        # 归一化路径保留输入值和选项。只在点击提交后重载，不承诺恢复未提交的草稿。
        if path and path[-1][0] == "click" and all(action[0] in ("fill", "select", "click") for action in path):
            paths.setdefault(path, {}).update(case["expected"])

    candidates = []
    for case in cases:
        path = operation_path(case)
        if path not in paths:
            continue
        for pos, step in enumerate(case["steps"], 1):
            if step["action"] != "click":
                continue
            expected = {**paths.get(path[:pos], {}), **step.get("expected", {})}
            if not changed(expected):
                continue
            # 优先选择重载后不重新填写就继续点击的断点，避免新输入掩盖控件丢值。
            direct = (pos < len(path) and path[pos][0] == "click"
                      and any(action[0] in ("fill", "select") for action in path[:pos]))
            rank = (pos == len(path), not direct, abs(2 * pos - len(path)), len(path))
            candidates.append((rank, case, pos, expected))
    if not candidates:
        return []
    _, case, pos, expected = min(candidates, key=lambda item: item[0])
    steps = [copy.deepcopy(step) for step in case["steps"]]
    steps[pos - 1]["expected"] = copy.deepcopy(expected)
    probes = [dict(name=f"重建沙箱并核对第{pos}步", steps=steps[:pos],
                   restoreAfter=pos, expected=copy.deepcopy(expected))]
    if pos < len(steps):
        probes.append(dict(name=f"重建沙箱后从第{pos}步继续", steps=copy.deepcopy(steps),
                           restoreAfter=pos, expected=copy.deepcopy(case["expected"])))
    else:
        # 缺少中途真值时，保留终态重载，再用原用例的完整操作和终态检查续做。
        choices = []
        for _, source, end, _ in candidates:
            actions = source["steps"]
            if end != len(actions) or any("expected" in action for action in actions):
                continue
            for i, action in enumerate(actions[:-1], 1):
                if action["action"] == "click":
                    choices.append(((actions[i]["action"] != "click", abs(2*i-end), end), source, i))
        if choices:
            _, source, cut = min(choices, key=lambda item: item[0])
            actions = [copy.deepcopy(action) for action in source["steps"]]
            # 固定版浏览器用对象触发重建，空对象没有任何可比较字段。
            actions[cut - 1]["expected"] = {}
            probes.append(dict(name=f"第{cut}步重建后继续（仅复核终态）", steps=actions,
                               restoreAfter=cut, resumeOnly=True, expected=copy.deepcopy(source["expected"])))
    names = {item["name"] for item in cases}
    for probe in probes:
        while probe["name"] in names:
            probe["name"] += "（恢复）"
    return probes


def restoration_probe(cases, initial, missing, acceptance):
    """仅在审查缺少恢复证据时，复用已核验的非初始终态进行沙箱重建。"""
    if not isinstance(initial, dict):
        return []
    criteria = {item["id"]: item.get("check", "") for item in acceptance}
    if not any(re.search(r"恢复|重载|刷新|还原快照|restore|reload",
                         criteria.get(item["id"], "") + " " + item.get("reason", ""), re.I)
               for item in missing):
        return []
    for case in cases:
        steps = case["steps"]
        expected = case["expected"]
        if (not steps or "restoreAfter" in case or steps[-1]["action"] != "click"
                or "expected" in steps[-1] or not expected):
            continue
        if not any(k in initial and not same_value(initial[k], value) for k, value in expected.items()):
            continue
        # 对重建前后分别断言同一预期，不从制品读取答案或改写已有测试。
        copied_case = copy.deepcopy(case)
        final = dict(copied_case["steps"][-1], expected=copy.deepcopy(copied_case["expected"]))
        return [dict(copied_case, name="重建沙箱并恢复终态", restoreAfter=len(steps),
                     steps=[*copied_case["steps"][:-1], final])]
    return []


def review_evidence(evidence):
    """跨屏相同轨迹只传一份，保留各屏布局和不同轨迹。"""
    runs, traces, layouts, images = [], {}, {}, {}
    for original in evidence["runs"]:
        row = dict(original)
        # 截图摘要仅用于判断画面是否相同。只在模型请求内用一一对应的短编号，原证据仍保留完整摘要。
        for field in ("before", "intermediate", "after"):
            value = row.get(field)
            if isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value):
                row[field] = images.setdefault(value, len(images))
        layout = row.get("layout")
        if isinstance(layout, dict):
            key = digest(layout)
            if key in layouts:
                row.pop("layout")
                row["same_layout_as_run_index"] = layouts[key]
            else:
                layouts[key] = len(runs)
        if row.get("trace"):
            key = digest(row["trace"])
            if key in traces:
                row.pop("trace")
                row["same_trace_as_run_index"] = traces[key]
            else:
                traces[key] = len(runs)
        runs.append(row)
    return dict(cases=evidence["cases"], runs=runs)


class UnknownEvidenceReference(ValueError):
    """规划阶段引用了服务端索引之外的证据。"""


class RepeatedArtifact(ValueError):
    """修复返回本轮已经验证过的制品。"""


class BudgetExceeded(ValueError):
    """耗尽额度时不得再安排修复。"""


def previous_requirements(previous):
    """从已授权的基版凭证投影需求，不复制历史代码与操作明细。"""
    archive = archive_from_detail(previous)
    return {k: archive[k] for k in ("required", "excluded", "convention", "required_actions")}


def inherit_requirements(previous, intent, slot):
    """兼容流水线原调用，完成全部校验后才更新计划。"""
    merged = merge_requirements(previous, intent, slot)
    intent.update(merged["intent"])
    slot.update(merged["slot"])


class PlanConflict(OracleConflict):
    """试测报告仅使用固定原因码、复核轮次和条目位置。"""

    def __init__(self, category, message, attempt, position=None):
        super().__init__(message)
        self.category = category
        self.round = attempt + 1
        self.position = position


def sequence_diagnostic(spec, final, trace):
    """仅用于合成试测，输出已通过复算器校验的操作名及固定类型，不记录值。"""
    kinds = {type(None): "null", int: "integer", str: "string"}
    return dict(operation=spec["steps"][-1]["op"],
                expected_kind=kinds.get(type(final["result"]), "other"),
                reported_kind=kinds.get(type(trace["result"]), "other"),
                items_match=digest(final["items"]) == digest(trace["items"]))


async def check_plan(call, intent, slot, on_conflict=None):
    """只在用例冻结前校核计划，修订须由第二次隔离上下文完整复验。"""
    original = slot["acceptance"]
    expected = {item["id"] for item in original}
    candidate = slot
    changes = []
    sequences = {}
    links = {}
    retry_ids = []
    retry_contract = None
    for attempt in range(2):
        extra = {}
        if changes:
            observations = {"original": original}
            if sequences:
                # 显式保留无前项的条目，避免二次复核自行推断关联。
                observations.update(sequences=dict(sequences), continues_from=dict(links))
            extra["observations"] = observations
        elif retry_ids:
            extra["observations"] = {
                "recheck": "仅复核末步返回值的表达。保持原初值、全部操作和验收要求，逐项完整复算。"
                           "若原验收句本身不成立，必须报告 fail。不得省略已有轨迹。",
                "criteria": retry_ids,
                "sequences": dict(sequences),
                "continues_from": dict(links),
            }
        elif attempt:
            extra["issues"] = ["invalid_output"]
            if retry_contract in VISUAL_CONTRACT_DETAILS:
                extra["retry_contract"] = retry_contract
        try:
            report = await call("plan_check", intent=intent, slot=candidate, **extra)
        except InvalidVisualOutput as exc:
            if attempt:
                raise
            detail = getattr(exc, "contract_detail", None)
            if isinstance(detail, str) and detail in VISUAL_CONTRACT_DETAILS:
                retry_contract = detail
            continue
        rows = report["findings"]
        by_id = {item["id"]: item for item in rows}
        if not rows or len(rows) != len(expected) or set(by_id) != expected:
            raise PlanConflict("plan_coverage", "计划复核缺少可确认的依据", attempt)
        for position, criterion in enumerate(original, 1):
            if by_id[criterion["id"]]["status"] not in {"pass", "fail"}:
                raise PlanConflict("plan_unknown", "计划复核缺少可确认的依据", attempt, position)
        all_pass = all(item["status"] == "pass" for item in rows)
        terminals = {}
        # 对复核者明确给出的逻辑操作独立演算，不能用修订后的答案反推输入。
        for position, criterion in enumerate(original, 1):
            key = criterion["id"]
            row = by_id[key]
            trace = row.get("sequence")
            parent = row.get("continues_from")
            if parent is not None and (not isinstance(parent, str) or parent not in terminals or trace is None):
                raise PlanConflict("sequence_link", "序列接续缺少前项轨迹", attempt, position)
            if key in links and links[key] != parent:
                raise PlanConflict("sequence_changed", "修订复核改变了序列接续关系", attempt, position)
            links[key] = parent
            if trace is None:
                if key in sequences:
                    raise PlanConflict("sequence_missing", "修订复核缺少原序列轨迹", attempt, position)
                continue
            if not isinstance(trace, dict) or set(trace) != {"initial", "steps", "result", "items"}:
                raise PlanConflict("sequence_format", "序列轨迹格式错误", attempt, position)
            spec = dict(initial=trace["initial"], steps=trace["steps"])
            try:
                final = replay_sequence(spec)[-1]
            except ValueError as exc:
                raise PlanConflict("sequence_invalid", "序列操作无法复算", attempt, position) from exc
            if key in sequences and sequences[key] != spec:
                raise PlanConflict("sequence_changed", "修订复核改变了序列操作", attempt, position)
            if parent is not None:
                if any(step["op"] == "reset" for step in spec["steps"]):
                    raise PlanConflict("sequence_link", "复位须从原始初态重放", attempt, position)
                if spec["initial"] != terminals[parent]:
                    raise PlanConflict("sequence_continuity", "序列初态与前项复算终态不一致", attempt, position)
            sequences[key] = spec
            terminals[key] = final["items"]
            for field in ("result", "items"):
                if digest(final[field]) == digest(trace[field]):
                    continue
                if on_conflict and field == "result":
                    on_conflict(attempt + 1, position, sequence_diagnostic(spec, final, trace))
                # 仅重核无返回值操作的表达错误。取值、剩余顺序冲突仍直接阻断。
                if (not attempt and field == "result" and all_pass
                        and spec["steps"][-1]["op"] in ("insert", "reset")):
                    retry_ids.append(key)
                else:
                    raise PlanConflict("sequence_" + field, "验收结果与序列独立复算不一致", attempt, position)
        if not attempt and retry_ids:
            continue
        if all_pass:
            return candidate, changes
        if attempt:
            break
        revised = []
        for position, criterion in enumerate(original, 1):
            finding = by_id[criterion["id"]]
            if finding["status"] == "pass":
                revised.append(criterion)
                continue
            correction = finding.get("correction", "").strip()
            if not correction or correction == criterion["check"] or not finding["reason"].strip():
                raise PlanConflict("plan_correction", "缺少验收修订依据", attempt, position)
            changes.append(dict(id=criterion["id"], original=criterion["check"],
                                revised=correction, reason=finding["reason"]))
            revised.append(dict(criterion, check=correction))
        candidate = dict(slot, acceptance=revised)
    raise PlanConflict("plan_unresolved", "验收条件复核仍不一致", attempt)


_TESTS_RETRY_GENERIC = "请逐项复核顶层只含 cases、每例 1 至 16 步、selector 只允许单个 #id 或 .类名、expected 为非空对象且键名来自已声明快照字段；用实际操作后的状态变化验证，不猜测提示文案或日志。"
_TESTS_RETRY_HINTS = {
    "json_object": "上次输出不是可解析的单个 JSON 对象（字符串内的引号、反斜杠和换行须正确转义，不得输出代码围栏或额外说明）。请仅修正 JSON 语法与转义并输出完整 {\"cases\":[...]}；保留全部必验条件与算法预期，不得删除断言或改变预期。",
    "schema": "上次输出不符合用例结构：顶层只允许 cases（1 至 8 例），每例只允许 name、steps、expected，每步只允许 action、selector、value（value 必须为字符串），expected 至少 1 个键且最多 32 个键；selector 只允许单个 #id 或 .类名。请按该结构修正字段、动作、选择器和非空 expected；保留全部必验条件与算法预期，不得删除断言或改变预期。",
    "sequence_schema": "上次输出的序列轨迹结构不符合约定，请修正 sequence 的 initial、steps、result 和 items 结构与类型；保留全部必验条件与算法预期，不得删除断言或改变预期。",
    "undeclared_text": "上次输出在 mixed 字段断言了未声明字符串，请只在 text_data=true 或命中 labels 原键时断言字符串，否则改为已声明类型或可独立算出的数值、布尔字段；保留全部必验条件与算法预期，不得删除断言或改变预期。",
    "contract": "上次输出的断言与制品契约冲突（对象或对象数组须按 snapshot_fields.fields 恰好包含全部键、类型与 nullable 匹配、枚举只使用 labels 原键、mixed 未声明 text_data 时不得断言任意字符串）。请逐例核对 snapshot_fields 修正断言；保留全部必验条件与算法预期，不得删除断言或改变预期。",
}


def tests_retry_issues(reason):
    """首次 tests 输出无效时按固定分类定向提示，未知分类回退通用提示。"""
    hint = _TESTS_RETRY_HINTS.get(reason) if isinstance(reason, str) else None
    return [hint + _TESTS_RETRY_GENERIC if hint else _TESTS_RETRY_GENERIC]


async def generate(payload, progress=None, *, strict_experiment=False, extended_workspace_budget=False):
    route = experiment_routes.current_route()
    c_preflight = None
    experiment_contract = None
    # 正常工作台任务来自已解析的学习轮次。含任何实验材料的请求仍须完整通过冻结规格门。
    source = payload.get("source") or {}
    fresh_workspace = (
        payload.get("mode") == "explicit" and not payload.get("previous")
        and isinstance(source, dict) and source.get("kind") == "workspace"
        and isinstance(source.get("id"), str) and source["id"].strip()
        and isinstance(payload.get("context"), dict)
        and not any(k.startswith("experiment_") for k in (*payload, *payload["context"]))
    )
    open_workspace = route == "c" and fresh_workspace
    # 仅由受控实验入口显式选择，不能通过学生请求、上下文或旧批次自动提额。
    token_limit = review_budget.TOKEN_LIMIT
    if extended_workspace_budget:
        if not (extended_workspace_budget is True and strict_experiment is True and open_workspace):
            raise ValueError("扩展预算仅限严格的新建工作台 C 实验")
        token_limit = review_budget.WORKSPACE_EXPERIMENT_TOKEN_LIMIT
    if route == "c" and not open_workspace:
        spec = payload.get("experiment_spec")
        actions = payload.get("experiment_actions")
        if "experiment_spec" not in payload or type(actions) is not list:
            raise ValueError("实验路由 C 缺少冻结教学规格与语义动作")
        semantic_cases = payload.get("experiment_semantic_cases")
        if type(semantic_cases) is not dict or not semantic_cases:
            raise ValueError("实验路由 C 缺少冻结语义用例绑定")
        if (any(type(name) is not str or not name for name in semantic_cases)
                or any(not (
                    type(value) is list
                    or (isinstance(value, dict) and type(value.get("actions")) is list)
                ) for value in semantic_cases.values())):
            raise ValueError("实验路由 C 冻结语义用例绑定非法")
        raw_contract = payload.get("experiment_model_contract")
        if raw_contract is None and isinstance(payload.get("context"), dict):
            raw_contract = payload["context"].get("experiment_contract")
        c_preflight, experiment_contract = experiment_routes.prepare_c(spec, actions, raw_contract)
        if not c_preflight["all_hold"]:
            raise EvidenceIncomplete("实验规格预检未通过")
        if experiment_contract is not None:
            contract_names = [item["name"] for item in experiment_contract["semantic_cases"]]
            if contract_names != list(semantic_cases):
                raise ValueError("实验契约与语义用例绑定不一致")
    # 仅显式固定控件、完整规格的新建工作台任务复用单槽方案。编辑与开放入口保留规划。
    fixed_cases = None
    if (experiment_contract is not None and not payload.get("previous")
            and payload.get("mode") == "explicit" and payload.get("source") == {"kind": "workspace"}
            and payload["context"].get("experiment_control_protocol") == visual_spec_cases.CONTROL_PROTOCOL):
        fixed_cases = visual_spec_cases.spec_cases(spec, experiment_contract, semantic_cases)
    client = PlanningClient()
    uid = payload["stu_id"]
    context = dict(payload["context"], preferences=payload.get("preferences", {}))
    context.pop("experiment_contract", None)
    # 能力仅由后端按路由授予，不继承来源材料中的同名标记。
    if context.get("experiment_control_protocol") == "playTrace":
        context.pop("experiment_control_protocol")
    if route == "c" and fixed_cases is None:
        context.pop("experiment_control_protocol", None)
    if experiment_contract is not None:
        context["experiment_contract"] = experiment_contract
    context["evidence_index"] = {k: k for k in ("evidence", "knowledge_pack", "question", "diagnosis", "excerpt")
                                 if context.get(k)}
    base = {key: payload.get(key) for key in ("source", "mode", "selection")}
    base.update(student_id=str(uid), context=context,
                instruction=payload["instruction"] or context.get("original") or "根据来源设计教学实验")
    if payload.get("mode") == "auto" and context.get("original"):
        base["instruction"] = context["original"]
    if payload.get("previous"):
        previous_archive = archive_from_detail(payload["previous"])
        context["previous_requirements"] = {
            key: previous_archive[key]
            for key in ("required", "excluded", "convention", "required_actions")
        }
        base["previous"] = {k: payload["previous"].get(k) for k in ("title", "artifact", "state")}
    else:
        previous_archive = None
    usage = dict(payload.get("usage") or dict(calls=0, tokens=0, repairs=0))

    async def account(delta):
        if payload.get("record_usage"):
            await payload["record_usage"](dict(usage), delta)

    async def stage(name):
        if progress:
            await progress(name)

    reserved = 0
    review_holds = {}
    phase_ratios = {}
    uncertain_tokens = 0
    deadline = payload.get("deadline")
    budget_hook = payload.get("on_budget")

    def remaining():
        return deadline - time() if deadline is not None else 600

    def project_previous(phase, previous):
        if not isinstance(previous, dict):
            return previous
        if phase == "compose":
            return previous
        if phase == "review":
            return None
        if phase == "repair":
            # 修复需要状态约定，但已有当前候选制品，不再重复发送旧 HTML。
            return {key: value for key, value in previous.items() if key != "artifact"}
        # 规划与测试只消费需求投影，旧版制品和状态均不被读取。
        return {"title": previous.get("title", "")}

    def prepare_request(phase, kwargs):
        request = {**base, **kwargs}
        source = request.get("source")
        if isinstance(source, dict):
            request["source"] = {"kind": source.get("kind")}
        if phase in {"reference", "recount"}:
            request = {key: request[key] for key in ("student_id", "instruction", "intent", "slot", "observations")}
        if "previous" in request:
            projected = project_previous(phase, request.get("previous"))
            if projected is None:
                request.pop("previous", None)
            else:
                request["previous"] = projected
        if phase == "review":
            context_value = request.get("context")
            if isinstance(context_value, dict):
                request["context"] = {k: v for k, v in context_value.items()
                                      if k not in {"preferences", "evidence_index",
                                                   "previous_requirements", "experiment_contract", "experiment_control_protocol"}}
            slot_value = request.get("slot")
            if isinstance(slot_value, dict) and "evidence_refs" in slot_value:
                request["slot"] = {k: v for k, v in slot_value.items() if k != "evidence_refs"}
        elif phase == "tests":
            # 测试仅使用制品、观测与槽契约，不重复携带来源/诊断/原题上下文。
            context_value = request.get("context")
            if (route == "c" and isinstance(context_value, dict)
                    and "experiment_contract" in context_value):
                request["context"] = {"experiment_contract": context_value["experiment_contract"]}
            else:
                request["context"] = {}
        elif phase == "repair":
            context_value = request.get("context")
            safe_context = {}
            if isinstance(context_value, dict):
                if "previous_requirements" in context_value:
                    safe_context["previous_requirements"] = context_value["previous_requirements"]
                if route == "c" and "experiment_contract" in context_value:
                    safe_context["experiment_contract"] = context_value["experiment_contract"]
                    if fixed_cases is not None:
                        safe_context["experiment_control_protocol"] = visual_spec_cases.CONTROL_PROTOCOL
            request["context"] = safe_context
        slot = request.get("slot") or {}
        if open_workspace and phase in {"compose", "repair"} and _open_trace_slot(slot):
            request["context"] = dict(request["context"], experiment_control_protocol="playTrace")
        return request

    async def report_budget(phase, reason, *, estimate=0, reserve=0,
                            calls_left=None, tokens_left=None, seconds_left=None):
        if not budget_hook:
            return
        used_calls = usage.get("calls", 0)
        used_tokens = usage.get("tokens", 0)
        event = review_budget.budget_event(
            phase, reason,
            calls_used=used_calls,
            tokens_used=used_tokens,
            uncertain_tokens=uncertain_tokens,
            reserved_tokens=max(0, reserved),
            estimate_tokens=max(0, estimate),
            reserve_tokens=max(0, reserve),
            calls_left=(max(0, review_budget.CALL_LIMIT - used_calls) if calls_left is None else calls_left),
            tokens_left=(max(0, token_limit - used_tokens - uncertain_tokens - max(0, reserved))
                         if tokens_left is None else tokens_left),
            seconds_left=(max(0, int(remaining())) if seconds_left is None else seconds_left),
        )
        try:
            await budget_hook(event)
        except Exception:
            pass

    async def fail_budget(phase, reason, message, *, estimate=0, reserve=0,
                          calls_left=None, tokens_left=None, seconds_left=None):
        await report_budget(phase, reason, estimate=estimate, reserve=reserve,
                            calls_left=calls_left, tokens_left=tokens_left, seconds_left=seconds_left)
        error = BudgetExceeded(message)
        error.reason = reason
        error.phase = phase
        raise error

    async def call(phase, _reserve=None, **kwargs):
        nonlocal reserved, uncertain_tokens
        if strict_experiment and (usage.get("unknown_calls") or usage.get("inflight") or usage.get("pending")):
            await fail_budget(phase, "unknown_usage", "既往用量未结清")
        # 多槽并发前同步预占，最终审查按即将发送的实际请求字节预留。
        request = prepare_request(phase, kwargs)
        size = review_budget.request_bytes(request)
        estimate = review_budget.estimate_for_bytes(phase, size)
        predicted = review_budget.calibrated_estimate(estimate, phase_ratios.get(phase))
        if strict_experiment:
            predicted = review_budget.experiment_reserve(size, predicted)
        slot_value = kwargs.get("slot")
        slot_id = slot_value.get("id") if isinstance(slot_value, dict) else None
        if phase == "review":
            review_holds.pop(slot_id, None)
        elif phase in {"compose", "repair"}:
            if slot_id is not None:
                review_holds.pop(slot_id, None)
                hold_reserve = review_budget.REVIEW_HOLD_FLOOR if _reserve is None else int(_reserve)
                review_holds[slot_id] = max(review_budget.REVIEW_HOLD_FLOOR, hold_reserve)
        elif phase == "tests":
            if slot_id is not None:
                hold_reserve = review_budget.REVIEW_HOLD_FLOOR if _reserve is None else int(_reserve)
                review_holds[slot_id] = max(review_budget.REVIEW_HOLD_FLOOR, hold_reserve,
                                            int(review_holds.get(slot_id, 0)))
        elif phase in {"reference", "recount"} and slot_id is not None and _reserve is not None:
            review_holds[slot_id] = max(review_holds.get(slot_id, 0), review_budget.REVIEW_HOLD_FLOOR, int(_reserve))
        dynamic = False
        if phase == "compose" and isinstance(slot_value, dict):
            dynamic = not (slot_value.get("delivery") == "static" and not slot_value.get("required_actions")
                           and slot_value.get("state_schema") not in TRAVERSAL_SCHEMAS)
        if phase in {"compose", "repair"}:
            future_calls = len(review_holds) + (1 if dynamic and fixed_cases is None else 0)
        else:
            future_calls = len(review_holds)
        future_tokens = sum(int(value) for value in review_holds.values())
        timeout_seconds = remaining()
        if timeout_seconds <= (review_budget.FOLLOWUP_MIN_SECONDS if future_calls else 0):
            await fail_budget(phase, "deadline_insufficient", "剩余时间不足以完成复验",
                              estimate=predicted, reserve=future_tokens)
        if usage["calls"] + 1 + future_calls > review_budget.CALL_LIMIT:
            await fail_budget(phase, "calls_exhausted", "调用预算耗尽",
                              estimate=predicted, reserve=future_tokens)
        if (usage["tokens"] + uncertain_tokens + reserved + predicted + future_tokens
                > token_limit):
            await fail_budget(phase, "tokens_insufficient", "调用预算耗尽",
                              estimate=predicted, reserve=future_tokens)
        reserved += estimate
        usage["calls"] += 1
        def add(key, value):
            usage[key] = usage.get(key, 0) + value

        add(f"{phase}_calls", 1)
        await account(1)
        started = monotonic_ns()
        cost = None
        cancelled = False
        failure = None
        diagnostic = None
        wall = min(_AGENT_WALL_SECONDS, max(0.001, remaining()))
        timer = asyncio.timeout(wall)
        try:
            async with timer:
                result = await client._post("/visual-apps/" + phase, request,
                                            student=uid, timeout=wall,
                                            max_bytes=240000, label="教学应用")
            cost = result.pop("usage", None)
        except TimeoutError:
            diagnostic = {"category": "AGENT_DEADLINE" if timer.expired() else "DELEGATION_TIMEOUT"}
            raise
        except asyncio.CancelledError:
            # 本地取消不能证明远端停止，保留在途标记，阻止重领后重复计费。
            cancelled = True
            raise
        except InvalidVisualOutput as exc:
            # 已收到非法响应时仍按服务端回报的真实用量记账，随后保留原异常。
            cost = getattr(exc, "usage", None)
            failure = exc
            diagnostic = {"category": "INVALID_OUTPUT"}
        except HTTPException as exc:
            diagnostic = getattr(exc, "visual_failure", None)
            # 客户端只从受认可的模型失败回执提取用量，普通任务也须结算已知部分。
            cost = getattr(exc, "usage", None)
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
                if not cancelled:
                    # 账本保持原口径；未知或缺失部分在后续预留中按请求估算保守计入。
                    uncertain_tokens += review_budget.settlement_shortfall(estimate, known)
            elif not cancelled:
                phase_ratios[phase] = review_budget.observed_ratio(
                    phase_ratios.get(phase), estimate, known["prompt_tokens"], known["completion_tokens"])
            if diagnostic and payload.get("record_failure_usage"):
                await payload["record_failure_usage"](dict(usage), -1, dict(phase=phase, **diagnostic))
            else:
                await account(0 if cancelled else -1)
        if strict_experiment and usage.get("unknown_calls"):
            await fail_budget(phase, "unknown_usage", "模型用量不完整", estimate=predicted)
        if strict_experiment and usage["tokens"] == token_limit:
            await fail_budget(phase, "tokens_insufficient", "用量达到预算", estimate=predicted)
        if usage["tokens"] > token_limit:
            await fail_budget(phase, "usage_exceeded", "用量超过预算",
                              estimate=predicted, reserve=future_tokens)
        if failure is not None:
            if strict_experiment and not (
                phase == "compose" and failure.reason == "contract"
                and failure.contract_detail in VISUAL_PRODUCT_HINTS
            ):
                raise ValueError("实验响应不适用定向重试") from failure
            raise failure
        return result

    await stage("planning")
    resume = payload.get("_plan_resume") if fresh_workspace and not strict_experiment else None
    prior = resume.get("prior") if resume else None
    if resume:
        # 绑定完整来源、账号、有效指令、偏好与本轮证据。协议变更时升级版本。
        binding = digest(["workspace-plan-v1", resume["job"], route, base])
    if prior:
        if (prior.get("binding") != binding or prior.get("digest") != digest(prior.get("plan"))
                or usage.get("unknown_calls") or not usage.get("plan_calls")):
            raise EvidenceIncomplete("规划恢复条件已变化，停止重领")
        plan = copy.deepcopy(prior["plan"])
    elif fixed_cases is not None:
        plan = visual_spec_cases.spec_plan(spec, experiment_contract["topic"])
        plan["plan"]["slots"][0]["acceptance"] = [
            {"id": item["id"], "check": item["check"]} for item in spec["acceptance"]
        ]
    else:
        try:
            plan = await call("plan")
        except InvalidVisualOutput:
            plan = await call("plan", issues=["请严格核对计划字段、非空约定及验收条件。"])
    slots = plan["plan"]["slots"]
    if strict_experiment and len(slots) > 1:
        raise ValueError("单题实验禁止多制品并发")
    if not slots:
        payload["clarification"] = plan["plan"].get("clarification", "").strip()
        return []
    if len(slots) > 4 or (payload.get("previous") and len(slots) != 1):
        raise ValueError("应用数量不匹配")
    slot_ids = [item.get("id") if isinstance(item, dict) else None for item in slots]
    if any(type(item) is not str or not item for item in slot_ids) or len(set(slot_ids)) != len(slot_ids):
        raise ValueError("应用数量不匹配")
    # 证据编号只允许引用服务端投影中的已知事实。
    allowed_refs = set(context.get("evidence_index", {}))
    if any(set(s.get("evidence_refs", ())) - allowed_refs for s in slots):
        raise UnknownEvidenceReference("计划引用未知证据")
    if payload.get("previous"):
        inherit_requirements(context["previous_requirements"], plan["intent"], slots[0])
        if previous_archive is not None:
            previous_schema = previous_archive.get("state_schema")
            if type(previous_schema) is str and previous_schema.strip():
                # 编辑轮固定继承基版状态协议，避免规划随机迁移协议被发布前回归门控阻断。
                slots[0]["state_schema"] = previous_schema
    plan_changes = {}
    for i, slot in enumerate(slots):
        if slot.get("risk") == "high":
            slots[i], plan_changes[slot["id"]] = await check_plan(
                call, plan["intent"], slot, payload.get("on_plan_conflict"))
    plan_hash = digest(plan)
    if (resume and not prior and len(slots) == 1 and slots[0].get("risk") == "low"
            and not usage.get("unknown_calls") and len(json.dumps(plan).encode()) <= 65536):
        resume["verified"] = dict(binding=binding, digest=plan_hash, plan=copy.deepcopy(plan))

    repair_limit = 3 if any(slot.get("risk") == "high" for slot in slots) else 2
    if strict_experiment:
        repair_limit = 1

    async def build(slot):
        try:
            return await build_candidate(slot)
        finally:
            review_holds.pop(slot["id"], None)

    async def build_candidate(slot):
        common = dict(intent=plan["intent"], slot=slot, plan_hash=plan_hash)
        # 静态呈现没有交互动作，不能伪造历史回归用例；其余槽以最终冻结用例建私有包。
        static = (slot.get("delivery") == "static" and not slot.get("required_actions")
                  and slot.get("state_schema") not in TRAVERSAL_SCHEMAS)

        def state_contract(item):
            return {"snapshot_fields": item.get("snapshot_fields") or {},
                    "shared_stack": item.get("shared_stack")}

        def review_projection(product_value, evidence=None, extra_bytes=0):
            observations = (review_evidence(evidence) if evidence is not None
                            else {"cases": [], "runs": []})
            args = {"observations": observations, "intent": plan["intent"], "slot": slot,
                    "plan_hash": plan_hash}
            if product_value is not None:
                args["artifact"] = product_value
            request = prepare_request("review", args)
            return review_budget.projected_review_reserve(
                review_budget.request_bytes(request), phase_ratios.get("review"),
                extra_bytes=max(0, int(extra_bytes)))

        def supplement_allowance(evidence):
            projected = review_evidence(evidence)
            cases_list = projected.get("cases") or []
            runs_list = projected.get("runs") or []
            case_bytes = max((review_budget.request_bytes(case) for case in cases_list
                              if isinstance(case, dict)), default=0)
            run_bytes = max((review_budget.request_bytes(run) for run in runs_list
                             if isinstance(run, dict)), default=0)
            return review_budget.growth_allowance(case_bytes, run_bytes)

        def projection_hint(runs_value=None):
            if frozen is not None:
                return {"cases": frozen.cases, "runs": runs_value or []}
            if isinstance(cases, list):
                return {"cases": cases, "runs": runs_value or []}
            return None

        # 仅在尚无后续调用时恢复初稿，不能把旧稿当作补测或修复后的制品。
        candidate = prior.get("candidate") if prior else None
        if candidate and candidate["calls"] == usage["calls"]:
            product = copy.deepcopy(candidate["source"])
            if (usage.get("compose_calls") != 1 or usage.get("repairs")
                    or candidate["digest"] != digest([binding, plan_hash, product])):
                raise EvidenceIncomplete("待验制品与规划不一致")
            review_holds[slot["id"]] = max(review_budget.REVIEW_HOLD_FLOOR, review_projection(None))
        else:
            product = None

        # 首次响应不符合制品协议时没有可供补丁使用的完整代码，按原计划重建。
        while product is None:
            try:
                product = await call("compose", _reserve=review_projection(None), **common)
                break
            except InvalidVisualOutput as exc:
                if usage["repairs"] >= repair_limit:
                    raise
                usage["repairs"] += 1
                await stage("repairing")
                # 只转发固定提示，不拼接模型原文、字段路径或异常详情。
                schema_hint = "制品结构不符，按契约逐项核对必填字段、类型及嵌套结构，删除额外字段。"
                hint = {
                    "json_object": "仅输出一个完整 JSON 对象，正确转义 HTML 内引号和换行，不加代码围栏。",
                    "schema": schema_hint,
                    "sequence_schema": schema_hint,
                    "contract": VISUAL_PRODUCT_HINTS.get(
                        exc.contract_detail, "制品契约校验失败，核对状态字段、内容大小和计划要求。"),
                }.get(exc.reason, "上轮未取得完整制品，请精简装饰并保留全部教学交互。")
                common = {**common, "issues": [hint]}
        common.pop("issues", None)

        def execution_fingerprint(candidate):
            return digest([candidate["html"], candidate.get("shared_stack"), candidate.get("snapshot_fields")])

        async def repair(current, issues, projection=None, *, entry=False):
            if usage["repairs"] >= repair_limit:
                raise ValueError("修复预算耗尽")
            usage["repairs"] += 1
            await stage("repairing")
            reserve = review_projection(current, projection)
            try:
                fixed = await call("repair", _reserve=reserve, artifact=source_product, issues=issues, **common)
                # 入口故障只允许一次定向修复，原片段不能与内联成品直接比较。
                if entry:
                    if execution_fingerprint(fixed) == execution_fingerprint(source_product):
                        raise RepeatedArtifact("修复未改变入口制品")
                    return fixed
                # 浏览器已给出差异时，只改标题也应走原有的有界重写路径，保留冻结用例。
                if execution_fingerprint(fixed) != execution_fingerprint(current):
                    return fixed
                if not (isinstance(issues, dict) and issues.get("first_failure")) and digest(fixed) != digest(current):
                    return fixed
            except InvalidVisualOutput:
                if entry:
                    raise
            if usage["repairs"] >= repair_limit:
                raise ValueError("修复未产生有效变更")
            usage["repairs"] += 1
            return await call("repair", _reserve=reserve, artifact=source_product,
                              issues=["局部修复无效，请重写完整制品，保留状态与控件协议。", issues], **common)

        async def repair_entry(error):
            nonlocal entry_repaired
            if entry_repaired:
                raise EvidenceIncomplete("入口修复后仍无法装配或初始化")
            entry_repaired = True
            return await repair(product, {
                "error": error,
                "instruction": "仅修正入口。保留一个首行模式声明和完整页面，检查顶层绑定 initial、"
                               "applyInput、render 和声明对应的 read 或 fixedInputs，确保控件可用。"
                               "不要自行调用运行时或上报状态。",
            }, projection=projection_hint(), entry=True)

        async def rewrite_after_missing_initial(current, issues, projection=None):
            if usage["repairs"] >= repair_limit:
                raise ValueError("修复预算耗尽")
            usage["repairs"] += 1
            await stage("repairing")
            reserve = review_projection(current, projection)
            rewrite_issues = [
                "初始化缺失兜底：请从头完整重写完整制品，禁止局部修补、复用或原样返回旧 HTML；"
                "保留目标、控件 id 与状态契约，确保脚本无初始化异常，加载完成首次渲染后立即 "
                "LearningUI.stateChanged(完整初始快照)。",
                issues,
            ]
            try:
                return await call("repair", _reserve=reserve, artifact=current,
                                  issues=rewrite_issues, **common)
            except InvalidVisualOutput:
                if usage["repairs"] >= repair_limit:
                    raise
                usage["repairs"] += 1
                return await call("repair", _reserve=reserve, artifact=current,
                                  issues=rewrite_issues, **common)

        def capture_reference(record):
            if payload.get("capture_reference"):
                payload["capture_reference"](dict(record, slot=slot, controls=initial["controls"],
                                                  intent=common["intent"], artifact=product))

        async def crosscheck(batch, recheck=None):
            inputs = [dict(initial=initial["initial"], steps=c["steps"],
                           keys=sorted(c["expected"])) for c in batch]
            observations = dict(inputs=inputs, controls=initial["controls"],
                                snapshot_fields=reference_fields(product))
            if recheck:
                observations["recheck"] = recheck
            fields = observations["snapshot_fields"]
            check_representation([case["expected"] for case in batch], fields, "test_type")
            reserve = review_projection(product, {"cases": batch, "runs": []})
            spec = await call("reference", _reserve=reserve, observations=observations, **common)
            if not isinstance(spec, dict) or spec.get("contract") != "consistent":
                raise ReferenceConflict("reference_contract" if isinstance(spec, dict)
                                        and spec.get("contract") == "conflict" else "reference_unclear")
            captured = {}

            def keep(record):
                captured.update(record)
                capture_reference(record)

            async def ledger(item):
                return await call("recount", _reserve=reserve,
                                  observations=dict(input=item, controls=initial["controls"]), **common)

            async def verify(candidate):
                return await verify_program(spec.get("program"), inputs, candidate, capture=keep,
                                            value_sensitive=spec.get("value_sensitive") is True, fields=fields)

            try:
                proof = await verify(batch)
            except ReferenceConflict as error:
                if error.category in {"reference_execution", "reference_count", "reference_fields"}:
                    if recheck:
                        raise
                    verdict = decide("reference", error=error.category)
                    if verdict["action"] != "recheck_reference":
                        raise await stop_error(verdict)
                    revised = await crosscheck(batch, error.category)
                    revised["recheck"] = dict(reason=error.category, original_program=digest(spec["program"]))
                    return revised
                if error.category != "reference_value" or not fields:
                    raise
                updated, revision = await recount_candidate(
                    spec["program"], inputs, batch, captured["outputs"], fields, ledger)
                proof = await verify(updated)
                proof["recount"] = revision
                batch[:] = updated
            proof["fields_digest"] = digest(observations["snapshot_fields"])
            return proof

        decisions = []
        failures_by_reason = {}
        last_budget_reason = None
        decision_budget = None
        decision_phase = None

        def decision_action(category):
            mapping = {
                "browser_passed": "review",
                "review_unknown": "supplement",
                "artifact_invalid": "repair",
                "plan_invalid": "replan",
                "compose_truncated": "regenerate",
                "tests_invalid": "recheck_tests",
                "reference_execution": "recheck_reference",
                "reference_fields": "recheck_reference",
                "reference_count": "recheck_reference",
            }
            return mapping.get(category)

        def decide(phase, **data):
            nonlocal last_budget_reason, decision_budget, decision_phase
            other_holds = {key: value for key, value in review_holds.items() if key != slot["id"]}
            others = len(other_holds)
            other_tokens = sum(int(value) for value in other_holds.values())
            obs = dict(phase=phase, **data)
            budget = dict(calls_left=max(0, review_budget.CALL_LIMIT-usage["calls"]-others),
                          tokens_left=max(0, token_limit-usage["tokens"]-uncertain_tokens-reserved-other_tokens),
                          seconds_left=max(0, int(remaining())),
                          repairs_left=max(0, repair_limit-usage["repairs"]),
                          supplements_left=int(not supplemental),
                          next_tokens=3000, reserve_tokens=0, next_seconds=1, reserve_seconds=0)
            last_budget_reason = None
            decision_budget = None
            decision_phase = phase

            def remember_stop(action):
                nonlocal last_budget_reason, decision_budget
                if action is None:
                    return
                try:
                    last_budget_reason = review_budget.diagnose_limit_reason(action, budget)
                except ValueError:
                    last_budget_reason = "budget_insufficient"
                decision_budget = dict(calls_left=budget["calls_left"], tokens_left=budget["tokens_left"],
                                       seconds_left=budget["seconds_left"],
                                       estimate=budget["next_tokens"], reserve=budget["reserve_tokens"])

            try:
                verdict = diagnose(obs, budget)
                if verdict["action"] in ("repair", "supplement", "recheck_reference"):
                    action_candidate = verdict["action"]
                    reason = verdict["reason"]
                    obs["same_failure_count"] = failures_by_reason.get(reason, 0)
                    budget.update(next_tokens=6000, reserve_tokens=9000, reserve_seconds=10)
                    verdict = diagnose(obs, budget)
                    failures_by_reason[reason] = obs["same_failure_count"] + 1
                    if verdict["action"] == "stop" and verdict["reason"] == "budget_insufficient":
                        remember_stop(action_candidate)
                elif verdict["action"] == "stop" and verdict["reason"] == "budget_insufficient":
                    remember_stop(decision_action(verdict["category"]))
            except ValueError as exc:
                raise EvidenceIncomplete("诊断输入不完整") from exc
            decisions.append(dict(phase=phase, **verdict))
            return verdict

        async def stop_error(verdict):
            if verdict["category"] == "review_unknown":
                return EvidenceIncomplete("补测后仍缺少验收证据")
            if verdict["reason"] in ("budget_insufficient", "repeat_limit_reached"):
                reason = ("repeat_limit_reached" if verdict["reason"] == "repeat_limit_reached"
                          else (last_budget_reason or "budget_insufficient"))
                error = BudgetExceeded("复验或修复额度不足")
                error.reason = reason
                error.phase = decision_phase
                if verdict["reason"] == "budget_insufficient":
                    details = decision_budget or {}
                    await report_budget(decision_phase or "browser", reason,
                                        estimate=details.get("estimate", 0),
                                        reserve=details.get("reserve", 0),
                                        calls_left=details.get("calls_left"),
                                        tokens_left=details.get("tokens_left"),
                                        seconds_left=details.get("seconds_left"))
                return error
            return EvidenceIncomplete(verdict["reason"])

        supplemental = False
        pending_checks = []
        initial = None
        missing_initial_rewritten = False
        entry_repaired = False
        dynamic = {}
        frozen = None
        frozen_contract = None
        cases = None
        reference = None
        model_cases = []
        supplement_cases = []
        case_origins = []
        audit_round = 0
        seen = set()
        audit_cache = None
        coverage = None
        coverage_diagnostics = []
        b_attempts = []
        b_last_fingerprint = None
        slot_arbitrations = []

        def reference_meta():
            if isinstance(reference, list) and reference:
                return "verified", "dedicated_reference", len(reference)
            if isinstance(dynamic, dict) and dynamic:
                if dynamic.get("basis") != "dynamic_crosscheck":
                    return "unknown", "unknown", 0
                total = 0
                node = dynamic
                for _ in range(8):
                    if not isinstance(node, dict):
                        break
                    checked = node.get("checked_count")
                    if type(checked) is int and checked >= 0:
                        total += checked
                    node = node.get("supplement") if isinstance(node.get("supplement"), dict) else None
                return "verified", "dynamic_crosscheck", total
            return "not_run", "none", 0

        def audit_origins(target):
            if not isinstance(target, list):
                return None
            references = reference if isinstance(reference, list) else []
            origins = case_origins if isinstance(case_origins, list) else []
            combined = ["reference"] * len(references) + list(origins)
            if len(combined) == len(target):
                return combined
            if len(origins) == len(target):
                return list(origins)
            return None

        async def emit_evidence(report, *, stop=None, stop_reason=None, invalid=False):
            if not payload.get("on_evidence"):
                return
            nonlocal audit_round
            event = dict(report)
            if coverage is not None:
                event["reference_coverage"] = copy.deepcopy(coverage)
                event["reference_coverage_diagnostics"] = list(coverage_diagnostics)
            event["summary"] = failure_summary(
                report.get("runs") or [], report.get("cases") or [],
                stop=stop, stop_reason=stop_reason, invalid=invalid)
            audit_round += 1
            if frozen is not None:
                audit_cases = frozen.cases
            elif isinstance(cases, list):
                audit_cases = cases
            elif isinstance(report.get("cases"), list):
                audit_cases = report.get("cases")
            else:
                audit_cases = []
            status, basis, checked = reference_meta()
            event["mismatch_audit"] = build_round_audit(
                report, cases=audit_cases, origins=audit_origins(audit_cases),
                reference=reference if isinstance(reference, list) else None,
                model=model_cases, historical=None, supplement=supplement_cases,
                reference_status=status, reference_basis=basis,
                reference_checked=checked, round_number=audit_round)
            await payload["on_evidence"](slot["id"], event)

        async def ensure_reference_coverage():
            nonlocal coverage, coverage_diagnostics
            primary = reference if open_workspace and cases == [] else fixed_cases or model_cases
            audited = list(primary or []) + list(supplement_cases)
            report = audit_reference_coverage_report(
                instruction=base["instruction"], slot=slot,
                initial=initial.get("initial") if isinstance(initial, dict) else None,
                controls=initial.get("controls") if isinstance(initial, dict) else None,
                cases=audited,
                snapshot_fields=product.get("snapshot_fields") or {},
            )
            coverage = {
                "status": report["status"],
                "checked_count": report["checked_count"],
                "conflicts": report["conflicts"],
            }
            coverage_diagnostics = list(report.get("diagnostics") or [])
            if coverage["status"] == "conflict":
                await emit_evidence(
                    {"cases": frozen.cases if frozen is not None else audited, "runs": []},
                    stop_reason="requires_independent_arbitration", invalid=True)
                raise ReferenceConflict("reference_value", coverage["conflicts"][0]["case_index"])

        while True:
            latest_runs = []
            b_diagnostic = None
            if (product["slot_id"], product["plan_hash"], product["runtime_version"],
                product["state_schema"]) != (slot["id"], plan_hash, "2", slot["state_schema"]):
                raise ValueError("制品与计划不一致")
            if frozen_contract is not None and not same_value(state_contract(product), frozen_contract):
                raise ValueError("修复不得改写状态表示契约")
            # 只向修复端回传原片段。指纹、检查和保存均使用装配后的制品。
            source_product = product
            declared = open_workspace and _open_trace_slot(slot) and _declares_trace(product["html"])
            if open_workspace:
                try:
                    product = dict(product, html=workspace_trace(product["html"], declared))
                except FragmentRejected as exc:
                    if not declared:
                        raise
                    if payload.get("on_evidence"):
                        await payload["on_evidence"](slot["id"], {"error": "fragment_invalid", "rule": exc.code})
                    product = await repair_entry(str(exc))
                    continue
            html = product["html"]
            # 预检失败也计入重复检测，避免标题变化或来回切换掩盖同一无效制品。
            fingerprint = execution_fingerprint(product)
            fingerprint_changed = True if b_last_fingerprint is None else fingerprint != b_last_fingerprint
            if fingerprint in seen:
                raise RepeatedArtifact("修复未改变制品")
            seen.add(fingerprint)
            category = "fragment_invalid"
            try:
                check_html(html)
                category = "reference_mapping_invalid"
                if reference is None:
                    reference = ([] if slot["state_schema"] in TRAVERSAL_SCHEMAS else
                                 reference_cases(base["instruction"], product, slot=slot, multi=len(slots) > 1))
            except ValueError as exc:
                if payload.get("on_evidence"):
                    report = {"error": category}
                    if isinstance(exc, FragmentRejected):
                        report["rule"] = exc.code
                    await payload["on_evidence"](slot["id"], report)
                hint = ("仅修正违规片段，使用本地控件和页面内提示，保留教学操作与状态契约。"
                        if category == "fragment_invalid" else
                        "核对共享存储要求与实际控件，修正 shared_stack 映射。保留原约定和容量范围。")
                product = await repair(product, {"error": str(exc), "instruction": hint},
                                       projection=projection_hint())
                continue
            if (resume and "verified" in resume and "candidate" not in resume
                    and usage.get("compose_calls") == 1 and not usage.get("repairs")
                    and not usage.get("unknown_calls") and len(json.dumps(source_product, ensure_ascii=False).encode()) <= 98304):
                # 保存原片段，恢复后重新装配、预检、发现控件、出题并审查。
                resume["candidate"] = dict(source=copy.deepcopy(source_product), calls=usage["calls"],
                                           digest=digest([binding, plan_hash, source_product]))
            await stage("validating")
            if declared and cases is not None:
                # 修复可以从手写页改为声明页，冻结用例仍须满足同一个下限。
                _require_trace_assertion(product, cases)
            if cases is None:
                if (slot["delivery"] == "static" and not slot["required_actions"]
                        and slot["state_schema"] not in TRAVERSAL_SCHEMAS):
                    cases = [dict(name="静态呈现", steps=[], expected={})]
                    model_cases = []
                    supplement_cases = []
                    case_origins = ["unknown"]
                else:
                    # 探测不属于冻结用例验证，独立回调只接收固定状态。
                    discovery = payload.get("on_discovery")
                    try:
                        initial = await inspect_browser(html, None)
                        missing_initial = bool(initial.get("error") or not initial.get("controls")
                                               or initial.get("initial") is None)
                    except Exception as exc:
                        if discovery:
                            status = "verification_unavailable" if isinstance(exc, VerificationUnavailable) else "browser_error"
                            await discovery(slot["id"], {"status": status})
                        raise
                    if discovery:
                        await discovery(slot["id"], {"status": "missing_initial" if missing_initial else "ready"})
                    if missing_initial:
                        if declared:
                            product = await repair_entry("统一轨迹已装配，但无法取得初态或可操作控件。")
                            continue
                        if missing_initial_rewritten:
                            raise EvidenceIncomplete("初始化缺失：完整重写后仍无法读取初态")
                        missing_initial_rewritten = True
                        product = await rewrite_after_missing_initial(source_product, {
                            "error": "请检查初始化异常，确保存在可操作控件，并在首次渲染立即上报受限快照。",
                            "observed": initial}, projection=projection_hint())
                        continue
                    try:
                        reference = reference or traversal_cases(initial["initial"], slot["state_schema"])
                    except ValueError as exc:
                        if payload.get("on_evidence"):
                            await payload["on_evidence"](slot["id"], {"error": str(exc)})
                        product = await repair(product, {"error": str(exc), "observed": initial},
                                               projection=projection_hint())
                        continue
                    if (open_workspace and len(slots) == 1 and slot["state_schema"] == "shared.stack.v1"
                            and reference and shared_stack_covered(product, initial)):
                        # 专用参考自带逐步断言与恢复检查点，交给冻结器一次即可。
                        cases = []
                    elif fixed_cases is not None:
                        cases = fixed_cases
                    else:
                        tests_reserve = review_projection(product, None)
                        test_product = _trace_test_artifact(source_product, initial) if declared else product
                        try:
                            cases = (await call("tests", _reserve=tests_reserve, artifact=test_product,
                                                observations=initial, **common))["cases"]
                        except InvalidVisualOutput as exc:
                            cases = (await call("tests", _reserve=tests_reserve, artifact=test_product, observations=initial,
                                                issues=tests_retry_issues(exc.reason), **common))["cases"]
                    if c_preflight is not None:
                        names = [case.get("name") for case in cases] if isinstance(cases, list) else []
                        if (not isinstance(cases, list)
                                or any(type(name) is not str for name in names)
                                or len(names) != len(set(names))
                                or set(names) != set(payload["experiment_semantic_cases"])):
                            raise EvidenceIncomplete("W14 语义用例绑定不完整")
                    if declared:
                        _require_trace_assertion(product, cases)
                    if slot.get("risk") == "high" and not reference:
                        dynamic = await crosscheck(cases)
                    if isinstance(cases, list):
                        model_cases = list(cases) if fixed_cases is None else []
                        case_origins = ["model_tests" if fixed_cases is None else "unknown"] * len(cases)
                    else:
                        model_cases = []
                        case_origins = []
                    supplement_cases = []
                    if slot["id"] in review_holds:
                        review_holds[slot["id"]] = max(
                            review_holds[slot["id"]],
                            review_projection(product, {"cases": cases, "runs": []} if isinstance(cases, list) else None))
            if frozen is None:
                frozen = freeze_cases(reference, cases, static=(
                    slot["delivery"] == "static" and not slot.get("required_actions")))
                if (fresh_workspace and route in ("a", "c")
                        and (slot["delivery"] == "canvas" or declared)
                        and not reference and fixed_cases is None and initial
                        and slot["state_schema"] not in TRAVERSAL_SCHEMAS
                        and slot["state_schema"] != "shared.stack.v1"):
                    probes = workspace_restore_cases(frozen.cases, initial["initial"])
                    if probes:
                        cases = cases + probes
                        case_origins.extend(["supplement"] * len(probes))
                        supplement_cases.extend(probes)
                        frozen = freeze_cases(reference, cases)
                if frozen_contract is None:
                    frozen_contract = state_contract(product)
                await ensure_reference_coverage()
            evidence = None
            verdict = None
            action = None
            accepted = None
            terminal = None
            terminal_reason = None
            invalid = False
            try:
                suite = frozen.cases
                runs = await inspect_browser(html, suite)
                latest_runs = runs if isinstance(runs, list) else []
                if slot["id"] in review_holds:
                    review_holds[slot["id"]] = max(
                        review_holds[slot["id"]],
                        review_projection(product, {"cases": suite, "runs": latest_runs}))
                evidence = dict(cases=suite, runs=runs)
                verdict = decide("browser", runs=runs)
                if verdict["action"] == "stop":
                    terminal = await stop_error(verdict)
                else:
                    action = verdict["action"]
                    if action == "review" and pending_checks:
                        # 修复仅处理已证实的缺陷，原先缺失的证据仍须补跑，再做完整审查。
                        checks = pending_checks
                        verdict = decide("review", verdict="unknown", runs=runs, checks=checks,
                                         expected_ids=[c["id"] for c in checks])
                        if audit_cache is not None:
                            evidence["review"] = audit_cache
                        if verdict["action"] == "stop":
                            terminal = await stop_error(verdict)
                        else:
                            action = verdict["action"]
                    elif action == "review":
                        try:
                            audit = await call("review", observations=review_evidence(evidence), artifact=product, **common)
                        except InvalidVisualOutput:
                            audit = await call("review", observations=review_evidence(evidence), artifact=product,
                                               issues=["逐项审查并返回精确的验收编号，理由限120字。"], **common)
                        audit_cache = audit
                        checks = audit.get("checks", [])
                        evidence["review"] = audit
                        verdict = decide("review", verdict=audit.get("verdict"), runs=runs,
                                         checks=checks, expected_ids=[a["id"] for a in slot["acceptance"]])
                        if verdict["action"] == "stop":
                            terminal = await stop_error(verdict)
                        else:
                            action = verdict["action"]
                            if (action == "accept" and audit["verdict"] == "pass" and checks and
                                    all(c["status"] == "pass" for c in checks) and
                                    {c["id"] for c in checks} == {a["id"] for a in slot["acceptance"]}):
                                accepted = dict(slot_id=slot["id"], title=product["title"], artifact=product,
                                                verification=dict(scope="limited", decisions=decisions,
                                                                  plan_changes=plan_changes.get(slot["id"], []),
                                                                  validator="browser-v3", oracle={**frozen.evidence, **dynamic},
                                                                  reference_coverage=copy.deepcopy(coverage),
                                                                  reference_coverage_diagnostics=list(coverage_diagnostics),
                                                                  digest=digest(product), checks=checks,
                                                                  plan_hash=plan_hash, slot=slot, intent=plan["intent"],
                                                                  tested=[c["name"] for c in suite],
                                                                  screenshots=[r["after"] for r in runs],
                                                                  data_policy=plan["intent"]["data_policy"]),
                                                _regression=None if static else build_slot_pack(frozen))
                                if c_preflight is not None:
                                    accepted["verification"]["w14_experiment"] = {
                                        "spec_digest": c_preflight["spec_digest"],
                                        "property_count": c_preflight["property_count"],
                                        "all_hold": c_preflight["all_hold"],
                                        "arbitrations": copy.deepcopy(slot_arbitrations),
                                    }
                            if action == "repair":
                                pending_checks = [c for c in checks if c["status"] == "unknown"]
                                if pending_checks and supplemental:
                                    invalid = True
                                    terminal_reason = "supplement_exhausted"
                                    terminal = EvidenceIncomplete("补测后仍缺少验收证据")
            except ActionFailure as exc:
                invalid = True
                evidence = {"error": str(exc)[:150], "cases": frozen.cases}
                verdict = decide("browser", error="artifact_invalid")
                if verdict["action"] == "stop":
                    terminal = await stop_error(verdict)
                else:
                    action = verdict["action"]
            except VerificationUnavailable as exc:
                invalid = True
                evidence = {"error": str(exc), "cases": frozen.cases}
                verdict = {"action": "stop", "reason": "verification_unavailable",
                           "category": "verification_unavailable"}
                terminal = exc
            except BudgetExceeded:
                await emit_evidence(evidence or {"cases": frozen.cases}, stop_reason="budget_insufficient")
                raise
            except Exception:
                reason = "browser_error" if evidence is None else "unknown_error"
                await emit_evidence(evidence or {"cases": frozen.cases}, stop_reason=reason, invalid=True)
                raise
            await emit_evidence(evidence, stop=verdict, stop_reason=terminal_reason, invalid=invalid)
            if terminal is not None:
                raise terminal
            if accepted is not None:
                return accepted
            if "runs" in evidence:
                failures = [r for r in evidence["runs"] if not r["ok"]]
                if failures:
                    frozen_cases = frozen.cases
                    indices = align_rows(evidence["runs"], frozen_cases)
                    alignment = {id(row): index for row, index in zip(evidence["runs"], indices)
                                 if index is not None}
                    evidence = repair_feedback(failures, frozen_cases,
                                               len(reference) if isinstance(reference, list) else 0,
                                               alignment=alignment)
            if action == "supplement":
                missing = [c for c in checks if c["status"] == "unknown"]
                if fixed_cases is not None or supplemental or not initial or not missing:
                    raise EvidenceIncomplete("验收缺少可核实的运行证据")
                supplemental = True
                usage["supplements"] = usage.get("supplements", 0) + 1
                await stage("validating")
                current_evidence = {"cases": frozen.cases, "runs": latest_runs}
                supplement_reserve = review_projection(product, current_evidence,
                                                       extra_bytes=supplement_allowance(current_evidence))
                test_product = _trace_test_artifact(source_product, initial) if declared else product
                more = (await call("tests", _reserve=supplement_reserve, artifact=test_product, observations=initial,
                                   issues=dict(missing_checks=missing, existing=cases), **common))["cases"]
                # 过滤改名重复之前，先核对全批前缀断言，不得丢弃同路径冲突。
                restoration = restoration_probe(frozen.cases, initial["initial"], missing, slot["acceptance"])
                freeze_cases(reference, cases + more + restoration)

                def signature(case):
                    # 经冻结器确认同路径同字段值一致，仍须保留互补字段及中间检查点。
                    return (operation_path(case), tuple(sorted(case["expected"])),
                            tuple(tuple(sorted(step.get("expected", {}))) for step in case["steps"]))

                existing = {signature(case) for case in frozen.cases}
                original_paths = {key[0] for key in existing}

                def unique_cases(candidates):
                    unique = []
                    for case in candidates:
                        key = signature(case)
                        if key[0] is None:
                            raise EvidenceIncomplete("补测动作路径无效")
                        if key not in existing:
                            unique.append(case)
                            existing.add(key)
                    return unique

                extra = unique_cases(more)
                restoration = unique_cases(restoration)
                if not any(operation_path(case) not in original_paths for case in extra + restoration):
                    raise EvidenceIncomplete("补测未提供新动作")
                if dynamic and extra:
                    dynamic["supplement"] = await crosscheck(extra)
                extra.extend(restoration)
                pending_checks = []
                cases = cases + extra
                case_origins = case_origins + ["supplement"] * len(extra)
                supplement_cases.extend(extra)
                frozen = freeze_cases(reference, cases)
                await ensure_reference_coverage()
                if slot["id"] in review_holds:
                    review_holds[slot["id"]] = max(
                        review_holds[slot["id"]],
                        review_projection(product, {"cases": frozen.cases, "runs": latest_runs}))
                # 只增加测试，原制品原样复跑一次；后续再次缺证据直接停止。
                seen.remove(fingerprint)
                product = source_product
                continue
            if action != "repair":
                raise EvidenceIncomplete("缺少可执行的诊断结论")
            if "review" in evidence:
                observed = []
                for run in runs[:2]:
                    layout = run.get("layout") if isinstance(run, dict) else None
                    if isinstance(layout, dict):
                        observed.append({
                            key: layout[key]
                            for key in ("overflow", "obscured", "clipped")
                            if key in layout
                        })
                evidence = {"review": evidence["review"], "examples": frozen.cases,
                            "observed": observed}
            if route == "b" or c_preflight is not None:
                b_diagnostic = experiment_routes.diagnostic_from_runs(latest_runs)
                if route == "b" or b_diagnostic is not None:
                    b_observation = (
                        experiment_routes.loop_observation(
                            b_diagnostic, fingerprint_changed=fingerprint_changed,
                        )
                        if b_diagnostic is not None else
                        experiment_routes.unknown_observation(fingerprint_changed=fingerprint_changed)
                    )
                    b_budget = experiment_routes.remaining_budget(
                        calls_used=usage["calls"],
                        tokens_used=usage["tokens"],
                        repairs_used=usage["repairs"],
                        repair_limit=repair_limit,
                        uncertain_tokens=uncertain_tokens,
                        reserved_tokens=reserved,
                    )
                    b_feedback = await experiment_routes.request_loop_feedback(
                        client, student=uid, attempts=b_attempts,
                        observation=b_observation, budget=b_budget,
                    )
                    if b_feedback["stop"]:
                        stop_reason = {
                            "budget_exhausted": "budget_insufficient",
                            "unknown_evidence": "unknown_error",
                            "fingerprint_unchanged": "repeat_limit_reached",
                            "repeated_diagnostic": "repeat_limit_reached",
                            "no_effective_change": "repeat_limit_reached",
                            "repair_limit": "repeat_limit_reached",
                        }.get(b_feedback["reason_code"], "unknown_error")
                        await emit_evidence(
                            evidence if isinstance(evidence, dict) else {"cases": frozen.cases},
                            stop_reason=stop_reason, invalid=True,
                        )
                        if b_feedback["reason_code"] == "budget_exhausted":
                            error = BudgetExceeded("复验或修复额度不足")
                            error.reason = stop_reason
                            error.phase = "browser"
                            raise error
                        raise EvidenceIncomplete(f"W14 反馈停止：{b_feedback['reason_code']}")
                    if b_diagnostic is not None:
                        b_attempts.append(experiment_routes.attempt_from_diagnostic(
                            b_diagnostic, fingerprint_changed=fingerprint_changed,
                            patch_effect="repair",
                        ))
                    if isinstance(evidence, dict):
                        evidence = experiment_routes.with_loop_feedback(evidence, b_feedback)
                if route == "c":
                    try:
                        c_observation = experiment_routes.c_observation(
                            payload["experiment_spec"],
                            payload.get("experiment_semantic_cases"),
                            frozen.cases if frozen is not None else (
                                cases if isinstance(cases, list) else []),
                            latest_runs,
                        )
                    except ValueError as exc:
                        raise EvidenceIncomplete("W14 仲裁证据非法") from exc
                    if c_observation is None:
                        await emit_evidence(
                            evidence if isinstance(evidence, dict) else {"cases": frozen.cases},
                            stop_reason="requires_independent_arbitration", invalid=True,
                        )
                        raise EvidenceIncomplete("W14 仲裁证据不足")
                    c_decision = experiment_routes.c_arbitrate(c_observation)
                    slot_arbitrations.append(c_decision)
                    if c_decision["action"] != "repair_page":
                        fault = c_decision["fault"]
                        if fault == "infrastructure_error":
                            stop_reason = "verification_unavailable"
                        elif fault in (
                            "test_error", "reference_error", "reference_conflict",
                            "shared_error", "spec_error", "unknown",
                        ):
                            stop_reason = "requires_independent_arbitration"
                        else:
                            stop_reason = "unknown_error"
                        report = dict(evidence) if isinstance(evidence, dict) else {"cases": frozen.cases}
                        report["w14_arbitration"] = copy.deepcopy(c_decision)
                        await emit_evidence(report, stop_reason=stop_reason, invalid=True)
                        raise EvidenceIncomplete(f"W14 仲裁动作：{c_decision['action']}")
                b_last_fingerprint = fingerprint
            product = await repair(product, evidence, projection=projection_hint(latest_runs))

    await stage("composing")
    results = await asyncio.gather(*(build(slot) for slot in slots), return_exceptions=True)
    for result in results:
        if strict_experiment and (isinstance(result, BudgetExceeded) or (
                isinstance(result, HTTPException) and not isinstance(result, InvalidVisualOutput))):
            raise result
        if isinstance(result, (RegressionBlocked, VerificationUnavailable, OracleConflict, EvidenceIncomplete)) or (
                isinstance(result, HTTPException) and result.status_code == 429):
            raise result
    good = [r for r in results if isinstance(r, dict)]
    if usage["tokens"] > token_limit:
        raise BudgetExceeded("用量超过预算")
    if not good:
        raise ValueError("无可安全发布的制品") from results[0]
    for result in good:
        result["verification"]["usage"] = usage
        if len(good) != len(slots):
            result["status"] = "degraded"
    return good
