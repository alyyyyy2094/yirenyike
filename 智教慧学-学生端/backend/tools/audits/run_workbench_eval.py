"""工作台全链留出集：覆盖自检与固定回放评分。

用法（在 backend 目录）：
    python tools/audits/run_workbench_eval.py
    python tools/audits/run_workbench_eval.py --transcripts transcripts.json --require-all

没有 transcripts 时只检查场景覆盖，报告 not_run，不伪造通过率。
transcripts 是 WorkbenchTranscript 数组，可由真实模型运行或固定录制的回放填写。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.learning_workbench_eval import (  # noqa: E402
    WorkbenchTranscript,
    load_eval_set,
    summarize,
    validate_coverage,
)

DEFAULT_CASES = ROOT / "tests" / "fixtures" / "workbench_full_chain_2026-12-02.json"


def _load_transcripts(path: Path) -> list[WorkbenchTranscript]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = raw.get("transcripts") if isinstance(raw, dict) else raw
    if not isinstance(rows, list):
        raise ValueError("transcripts 必须是数组，或包含 transcripts 数组的对象")
    return [WorkbenchTranscript.model_validate(item) for item in rows]


def main() -> int:
    parser = argparse.ArgumentParser(description="工作台全链留出集评测")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES, help="留出集 JSON")
    parser.add_argument("--transcripts", type=Path, default=None, help="实际/回放记录 JSON")
    parser.add_argument("--out", type=Path, default=None, help="完整结果 JSON")
    parser.add_argument("--require-all", action="store_true", help="未运行场景也返回非零")
    args = parser.parse_args()

    eval_set = load_eval_set(args.cases)
    coverage_errors = validate_coverage(eval_set)
    if coverage_errors:
        for item in coverage_errors:
            print(f"[coverage] {item}", file=sys.stderr)
        return 1

    transcripts = _load_transcripts(args.transcripts) if args.transcripts else []
    summary = summarize(eval_set, transcripts)
    payload = {
        "mode": "replay" if transcripts else "validate",
        "cases": len(eval_set.cases),
        "coverage": {
            "chapters": sorted({item.chapter for item in eval_set.cases}),
            "subjects": sorted({item.subject for item in eval_set.cases}),
            "tags": sorted({tag for item in eval_set.cases for tag in item.tags}),
            "errors": coverage_errors,
        },
        "summary": summary,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    if not transcripts:
        print(
            f"[workbench-eval] {len(eval_set.cases)} 例覆盖通过；未运行真实模型/回放，"
            f"not_run={summary['not_run']}",
            file=sys.stderr,
        )
        return 0 if not args.require_all else 2
    print(
        f"[workbench-eval] run {summary['run']}/{summary['total']}，"
        f"通过 {summary['passed']}，失败 {summary['failed']}，未运行 {summary['not_run']}",
        file=sys.stderr,
    )
    if args.require_all and summary["not_run"]:
        return 2
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
