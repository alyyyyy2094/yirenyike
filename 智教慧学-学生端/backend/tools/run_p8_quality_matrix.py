"""P8/A801：可复现的工程与教学矩阵。

按层执行并记录命令、退出码、耗时、通过/失败/跳过分母和日志位置：
- docs、backend、agent、ai、frontend；
- P6 覆盖/方法/需求自检与八章 e2e；
- P7 证据、路线修订、延迟复测定向回归。

默认不调用真实模型；真实模型层必须显式 `--allow-real-model`，本轮不提供
自动调用，避免未经确认产生费用。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PROJECT = BACKEND.parent
ROOT = PROJECT.parent
PYTHON = sys.executable
AGENT_PYTHON_DEFAULT = "E:/agentarts/.venv/Scripts/python.exe"
AI_PYTHON_DEFAULT = str(PROJECT / "ai/.venv/Scripts/python.exe")
NPM = shutil.which("npm") or "npm"
NPX = shutil.which("npx") or "npx"


def parse_unittest(text: str) -> dict:
    ran = re.findall(r"^Ran (\d+) tests? in", text, re.M)
    skipped = re.findall(r"OK \(skipped=(\d+)\)", text)
    failed = re.findall(r"FAILED \(([^)]*)\)", text)
    return {
        "ran": int(ran[-1]) if ran else None,
        "skipped": int(skipped[-1]) if skipped else 0,
        "ok": bool(re.search(r"^OK(?: \(skipped=\d+\))?$", text, re.M)),
        "failed_detail": failed[-1] if failed else None,
    }


def parse_pytest(text: str) -> dict:
    def value(pattern: str) -> int | None:
        found = re.findall(pattern, text)
        return int(found[-1]) if found else None
    return {
        "passed": value(r"(\d+) passed"),
        "failed": value(r"(\d+) failed"),
        "skipped": value(r"(\d+) skipped") or 0,
        "ok": bool(re.search(r"\d+ passed", text)) and not re.search(r"\d+ failed", text),
    }


def parse_vitest(text: str) -> dict:
    def value(pattern: str) -> int | None:
        found = re.findall(pattern, text)
        return int(found[-1]) if found else None
    return {
        "passed": value(r"Tests\s+(\d+) passed"),
        "failed": value(r"Tests\s+(\d+) failed") or 0,
        "files": value(r"Test Files\s+(\d+) passed"),
        "ok": bool(re.search(r"Tests\s+\d+ passed", text)) and not re.search(r"Tests\s+\d+ failed", text),
    }


LAYERS = {
    "docs": {
        "cwd": PROJECT,
        "cmd": [PYTHON, "tools/check_docs.py"],
        "kind": "generic",
    },
    "backend": {
        "cwd": BACKEND,
        "cmd": [PYTHON, "-m", "unittest", "discover", "-s", "tests", "-v"],
        "kind": "unittest",
        "timeout": 2400,
    },
    "agent": {
        "cwd": PROJECT / "agents/learning_agent",
        "cmd": ["{agent_python}", "-m", "unittest", "discover", "-s", "tests", "-v"],
        "kind": "unittest",
        "timeout": 600,
    },
    "ai": {
        "cwd": PROJECT / "ai",
        "cmd": ["{ai_python}", "-m", "pytest", "tests/", "-q"],
        "kind": "pytest",
        "timeout": 900,
    },
    "frontend-test": {
        "cwd": PROJECT / "frontend",
        "cmd": [NPM, "run", "test", "--", "--run"],
        "kind": "vitest",
        "timeout": 600,
    },
    "frontend-type": {
        "cwd": PROJECT / "frontend",
        "cmd": [NPX, "vue-tsc", "--noEmit"],
        "kind": "generic",
        "timeout": 600,
    },
    "frontend-build": {
        "cwd": PROJECT / "frontend",
        "cmd": [NPM, "run", "build"],
        "kind": "generic",
        "timeout": 900,
    },
    "p6-coverage": {
        "cwd": BACKEND,
        "cmd": [PYTHON, "tools/runbook/check_curriculum_coverage.py"],
        "kind": "generic",
    },
    "p6-methods": {
        "cwd": BACKEND,
        "cmd": [PYTHON, "tools/runbook/check_method_support.py"],
        "kind": "generic",
    },
    "p6-requirement": {
        "cwd": BACKEND,
        "cmd": [PYTHON, "tools/runbook/check_requirement_view.py"],
        "kind": "generic",
    },
    "p6-e2e": {
        "cwd": BACKEND,
        "cmd": [PYTHON, "tools/runbook/run_p6_chapter_e2e.py"],
        "kind": "generic",
        "timeout": 300,
    },
    "p7-targeted": {
        "cwd": BACKEND,
        "cmd": [
            PYTHON, "-m", "unittest",
            "tests.test_learning_evidence_snapshot",
            "tests.test_learning_evidence_api",
            "tests.test_learning_plan_revision",
            "tests.test_learning_plan_revision_api",
            "tests.test_learning_delayed_retest",
            "tests.test_learning_method_recall",
            "tests.test_teaching_runtime_rollout",
            "-v",
        ],
        "kind": "unittest",
        "timeout": 600,
    },
}


def run_layer(name: str, config: dict, *, agent_python: str, ai_python: str, log_dir: Path) -> dict:
    command = [str(part).format(agent_python=agent_python, ai_python=ai_python) for part in config["cmd"]]
    log_path = log_dir / f"matrix-{name}.log"
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            command,
            cwd=str(config["cwd"]),
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=config.get("timeout", 300),
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        output = completed.stdout or ""
        code = completed.returncode
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        code = -1
        output += "\n[TIMEOUT]\n"
    duration = round(time.perf_counter() - started, 2)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(output, encoding="utf-8")
    kind = config["kind"]
    counts = (
        parse_unittest(output) if kind == "unittest"
        else parse_pytest(output) if kind == "pytest"
        else parse_vitest(output) if kind == "vitest"
        else {"ok": code == 0}
    )
    return {
        "name": name,
        "command": command,
        "cwd": str(config["cwd"]),
        "exit_code": code,
        "status": "passed" if code == 0 and counts.get("ok", True) else "failed",
        "duration_s": duration,
        "counts": counts,
        "log": str(log_path),
        "tail": output[-1200:],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="P8 工程与教学矩阵")
    parser.add_argument("--only", default="", help="逗号分隔的层名；默认全部")
    parser.add_argument("--skip", default="", help="逗号分隔的层名")
    parser.add_argument("--agent-python", default=AGENT_PYTHON_DEFAULT)
    parser.add_argument("--ai-python", default=AI_PYTHON_DEFAULT)
    parser.add_argument("--output", type=Path,
                        default=PROJECT / "docs/engineering/p8/quality-matrix-2026-11-22.json")
    parser.add_argument("--fail-fast", action="store_true")
    parser.add_argument("--merge", action="store_true", help="与已有 JSON 按层合并，用于单独补跑 docs 等层")
    args = parser.parse_args()

    only = {item.strip() for item in args.only.split(",") if item.strip()}
    skip = {item.strip() for item in args.skip.split(",") if item.strip()}
    selected = [name for name in LAYERS if (not only or name in only) and name not in skip]
    unknown = (only | skip) - set(LAYERS)
    if unknown:
        raise SystemExit(f"未知层：{', '.join(sorted(unknown))}")

    log_dir = PROJECT / "_dbbackup/p8"
    results = []
    for name in selected:
        print(f"[p8] {name}: {' '.join(LAYERS[name]['cmd'])}", flush=True)
        result = run_layer(
            name, LAYERS[name], agent_python=args.agent_python,
            ai_python=args.ai_python, log_dir=log_dir,
        )
        results.append(result)
        print(f"[p8] {name}: {result['status']} {result['duration_s']}s", flush=True)
        if args.fail_fast and result["status"] != "passed":
            break

    if args.merge and args.output.exists():
        previous = json.loads(args.output.read_text(encoding="utf-8"))
        merged = {item["name"]: item for item in previous.get("layers", [])}
        merged.update({item["name"]: item for item in results})
        results = [merged[name] for name in LAYERS if name in merged]

    failed = [item["name"] for item in results if item["status"] != "passed"]
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git_branch": subprocess.check_output(["git", "branch", "--show-current"], cwd=str(ROOT), text=True).strip(),
        "git_commit": subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT), text=True).strip(),
        "layers": results,
        "summary": {
            "selected": len(results),
            "passed": len(results) - len(failed),
            "failed": failed,
            "real_model_calls": 0,
            "estimated_cost_usd": 0.0,
        },
        "limits": [
            "本轮不调用真实模型；A801 的真实模型层、费用和教学质量未在此报告",
            "单元/集成测试与确定性 e2e 不等同目标部署、真人试学或学习收益",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    markdown = args.output.with_suffix(".md")
    lines = [
        "# P8/A801 工程与教学矩阵结果",
        "",
        f"> 类型：验收 | 创建：2026-11-22 | 更新：2026-11-22 | 负责人：实施 AI Agent",
        f"> 生成：{report['generated_at']} | 分支：`{report['git_branch']}` | 提交：`{report['git_commit']}`",
        "",
        "| 层 | 状态 | 耗时 | 计数 | 日志 |",
        "| --- | --- | ---: | --- | --- |",
    ]
    for item in results:
        counts = item["counts"]
        count_text = ", ".join(f"{k}={v}" for k, v in counts.items() if v is not None) or "-"
        lines.append(
            f"| {item['name']} | {item['status']} | {item['duration_s']}s | {count_text} | `{item['log']}` |"
        )
    lines += [
        "",
        f"通过 {report['summary']['passed']}/{report['summary']['selected']}；失败："
        f"{', '.join(failed) if failed else '无'}；真实模型调用 0 次。",
        "",
        "## 未覆盖边界",
        "",
        *[f"- {item}" for item in report["limits"]],
        "",
    ]
    markdown.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
