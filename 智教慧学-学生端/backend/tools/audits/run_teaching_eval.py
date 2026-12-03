"""教学评测：读取外部 transcripts 并评分。

用法：
  python tools/audits/run_teaching_eval.py --transcripts transcripts.json

transcripts 为 TeachingTranscript 数组，字段见
app/services/learning_teaching_eval.py；本脚本不调用模型、不模拟学生。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.learning_teaching_eval import (  # noqa: E402
    TeachingTranscript,
    load_eval_set,
    summarize,
)

DEFAULT_CASES = ROOT / "tests" / "fixtures" / "teaching_eval_2026-11-26.json"


def _load_transcripts(path: str | Path) -> list[TeachingTranscript]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = raw.get("transcripts") if isinstance(raw, dict) else raw
    if not isinstance(rows, list):
        raise ValueError("transcripts 必须是数组，或包含 transcripts 数组的对象")
    return [TeachingTranscript.model_validate(item) for item in rows]


def main() -> int:
    parser = argparse.ArgumentParser(description="教学效果评测")
    parser.add_argument("--cases", default=str(DEFAULT_CASES), help="场景集 JSON")
    parser.add_argument("--transcripts", required=True, help="真实评测记录 JSON")
    parser.add_argument("--output", help="把汇总写到指定 JSON 文件")
    args = parser.parse_args()

    eval_set = load_eval_set(args.cases)
    transcripts = _load_transcripts(args.transcripts)
    summary = summarize(eval_set, transcripts)
    payload = summary.model_dump(mode="json")
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    print(text)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    return 0 if summary.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
