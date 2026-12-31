"""主控离线复核已落盘的三组对照。只读证据，不启动浏览器或模型。"""
import argparse
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

# 绑定第 161 节 v1 和首轮两种离线副本。改版须重新核定，禁止从送验报告学习期望。
BASE = "a7418230e7b263af78ebf16de205833b2cf31561"
HASHES = {
    "original": ("e906d5a5241c09855c7779d9e2e3f24dd56fdf119efdde46108fa83cb087880f",
                 "18ff4d6e8ae4542862568e6d301365e2da4c1f11850b4c7f4114f8c7168d73e4"),
    "controls": ("3cff3b3276507b476d692613746bb29e5d63578b5a9d4c7c250534f1c0fb60fe",
                 "8bd221eb3d395f6ff2ebfbd39fc91d61a018fabb51090e9b1d3a0397f1244cf5"),
    "bound": ("022774bb59c51b7f8c720208e72875d117b4bba7d3534b46ee94d86a3e2d446a",
              "151e4dec163bd1bca13b9b006f18748d64df33837545e5695d08d2e51ec59ea5"),
}
WIDTHS = (360, 390, 768, 960)
MAIN = ("N", "NN", "NNN", "NNNN", "NNNNN", "NNNB", "NF", "FB", "NNZ")
SPECS = {p: (p, "main", 2 if len(p) >= 3 else None) for p in MAIN}
SPECS.update(initial=("", "initial", None), F=("F", "prefix", None),
             restore_nn=("NN", "restore", 2), NNNBN=("NNNBN", "continuation", None),
             NNZN=("NNZN", "continuation", None))
STATES = ("", "D", "DE", "E", "EF", "F")


def identity(group):
    raw, assembled = HASHES[group]
    return dict(version="fifo-v1/" + group, baseline=BASE,
                fragment_sha256=raw, assembled_sha256=assembled)


def expected(spec, width):
    path, _, restore = SPECS[spec]
    index = 0
    yield f"{spec}|{width}|0|initial", index
    for step, op in enumerate(path, 1):
        index = {"N": index + 1, "B": index - 1, "F": 5, "Z": 0}[op]
        yield f"{spec}|{width}|{step}|click", index
        if restore == step:
            yield f"{spec}|{width}|{step}|restore", index


def audit(summary, observations, lines, manual, execution):
    errors, pending = set(), set()
    counts, seen, detail = Counter(), Counter(), Counter()
    if execution != "success":
        pending.add("集成执行未确认成功")
    # 独立验算时阻止入口异议被全通过行覆盖。
    for record in (summary, observations, manual):
        if record.get("errors") or record.get("decision") == "NO-GO":
            errors.add("联跑入口报告拒绝或错误")
        if record.get("decision") not in ("GO", "NO-GO") or record.get("pending") or record.get("structural_errors"):
            pending.add("入口报告未通过或证据未闭合")
    for record in (summary, observations):
        source = record.get("source", {}).get("sha256")
        if not source:
            pending.add("原件摘要缺失")
        elif source != HASHES["original"][0]:
            errors.add("原件摘要不符")
        if set(record["groups"]) != set(HASHES):
            pending.add("分组不完整或多余")
    for key in ("manual_required", "auto_rejected_diagram"):
        if not isinstance(manual.get(key), list):
            pending.add("人工核查清单不完整")
        elif manual[key]:
            (errors if key == "auto_rejected_diagram" else pending).add(key)
    if summary.get("first_failure"):
        pending.add("摘要存在未闭合问题")

    def check_status(item, label):
        if item.get("verdict") in ("fail", "unsafe"):
            errors.add(label + " 失败或违规")
        elif item.get("verdict") != "pass":
            pending.add(label + " 证据不足")
        if item.get("manual") is not None and item["manual"] is not False:
            pending.add(label + " 待人工核查")

    def check_state(item, index, label):
        queue = STATES[index]
        if (item.get("actual_index") != index or type(item.get("actual_index")) is not int
                or item.get("done") is not (index == 5) or item.get("actual_queue") != list(queue)
                or item.get("visible") != "队列：" + (queue or "空")):
            pending.add(label + " 状态与证据不一致")

    for group in HASHES:
        rows = observations["groups"].get(group, [])
        header = summary["groups"].get(group, {})
        if header.get("errors"):
            errors.add(group + " 组内报告存在错误")
        if header.get("pending"):
            pending.add(group + " 组内待核")
        status = Counter()
        for item in [header, *rows]:
            artifact = item.get("artifact") or {}
            for field, value in identity(group).items():
                if not artifact.get(field):
                    pending.add(group + " 缺制品字段 " + field)
                elif artifact[field] != value:
                    errors.add(group + " 制品不符 " + field)
        for row in rows:
            spec, width = row["spec"], row["width"]
            label = f"{group}/{spec}/{width}"
            seen[(group, spec, width)] += 1
            status[row["verdict"]] += 1
            check_status(row, label)
            if spec not in SPECS or width not in WIDTHS or type(width) is not int:
                errors.add(label + " 未冻结用例")
                continue
            path, kind, restore = SPECS[spec]
            if (row.get("group"), row.get("path"), row.get("kind"), row.get("step"),
                    row.get("restore_after")) != (group, path, kind, len(path), restore):
                errors.add(label + " 用例错绑")
            detail[group, spec, path, kind, width, len(path), row["verdict"]] += 1
            if row.get("manual") is not False or row.get("failure"):
                pending.add(label + " 人工或失败记录未闭合")
            check_status(row.get("diagram") or {}, label)
            steps = row.get("steps") or []
            if [(s.get("step"), s.get("op")) for s in steps] != list(enumerate(path, 1)):
                pending.add(label + " 步骤不完整")
            for step in steps:
                check_status(step, label)
                check_status(step.get("diagram") or {}, label)
            points = list(expected(spec, width))
            keys = [key for key, _ in points]
            captures = row.get("captures") or []
            if row.get("evidence_keys") != keys or [c.get("key") for c in captures] != keys:
                pending.add(group + " 路径取证缺失或错绑")
            for capture, (_, index) in zip(captures, points):
                check_status(capture, label)
                check_status(capture.get("diagram") or {}, label)
                check_state(capture, index, label)
            check_state(row, points[-1][1], label)
        counts.update(status)
        if (header.get("rows") != 56 or header.get("main_rows") != 36
                or header.get("manual_rows") != 0 or header.get("first_failure")
                or Counter(header.get("counts", {})) != status):
            pending.add(group + " 摘要异常")
    required = Counter((g, s, w) for g in HASHES for s in SPECS for w in WIDTHS)
    if required != seen:
        pending.add("必需用例集合不符")
    verdicts = Counter()
    for line in lines:
        check_status(line, "判词")
        verdicts[tuple(line.get(k) for k in ("group", "spec", "path", "kind", "width", "step", "verdict"))] += 1
    if verdicts != detail or Counter(summary["totals"]) != counts:
        pending.add("判词、摘要与观测不一致")
    return dict(execution=execution, decision="NO-GO" if errors else "待核" if pending else "GO",
                manual_items=len(manual.get("manual_required", [])),
                required=168, unique_required=sum((seen & required).values()), counts=dict(counts),
                missing=[list(x) for x in (required - seen).elements()],
                extra=[list(x) for x in (seen - required).elements()],
                failures=sorted(errors), pending=sorted(pending))


def inspect(directory, execution):
    try:
        def read(name):
            return (directory / name).read_text(encoding="utf-8")
        return audit(json.loads(read("summary.json")), json.loads(read("observations.json")),
                     [json.loads(line) for line in read("verdicts.jsonl").splitlines()],
                     json.loads(read("manual_checklist.json")), execution)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return dict(execution=execution, decision="待核", pending=["报告不可用：" + type(exc).__name__])


def run_comparison(directory):
    """只运行离线对照，执行返回码与候选结论分开。禁止复用旧目录。"""
    directory = directory.resolve()
    if directory.exists():
        return dict(execution="failed", decision="待核", pending=["拒绝复用已有证据目录"])
    backend = Path(__file__).resolve().parents[1]
    source = backend.parent / "tmp/controller-fifo32-dec30-01/live/3-compose-reply.json"
    env = dict(os.environ, R2_COLLECT_ONLY="1", R1_SOURCE=str(source), R1_OUT=str(directory), R1_COMPARE="1")
    proc = subprocess.run([sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider",
                           "-q", "tests/test_r1_compare.py", "-rs", "--tb=short"],
                          cwd=backend, env=env, stdout=sys.stderr, check=False)
    completed = proc.returncode == 0 and all((directory / f).is_file() for f in
        ("summary.json", "observations.json", "verdicts.jsonl", "manual_checklist.json"))
    result = inspect(directory, "success" if completed else "failed")
    result["pytest_exit"] = proc.returncode
    if directory.is_dir():
        with (directory / "candidate_decision.json").open("x", encoding="utf-8") as out:
            json.dump(result, out, ensure_ascii=False, indent=2)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="新建离线对照并自动复核")
    mode.add_argument("--execution", choices=("success", "failed", "unknown"), default="unknown")
    args = parser.parse_args()
    result = run_comparison(args.directory) if args.run else inspect(args.directory, args.execution)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit({"GO": 0, "NO-GO": 1, "待核": 2}[result["decision"]])
