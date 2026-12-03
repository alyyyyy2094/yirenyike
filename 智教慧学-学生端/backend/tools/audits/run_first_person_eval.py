"""第一人称教学评测：展开 12 画像/场景的多轮模拟并复用统一评分。

用法：
    python tools/audits/run_first_person_eval.py
    python tools/audits/run_first_person_eval.py --out first-person.json \
        --transcripts-out first-person-transcripts.json

确定性模拟不调用模型、不写数据库；只用于分支覆盖和改前/改后对比，
不是真人学习增益。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.learning_first_person_eval import run_first_person  # noqa: E402
from app.services.learning_teaching_eval import load_eval_set  # noqa: E402

DEFAULT_CASES = ROOT / "tests" / "fixtures" / "teaching_eval_ds_2026-11-26.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="第一人称教学评测")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES, help="画像/场景 JSON")
    parser.add_argument("--seed", default="first-person-20261201", help="确定性种子")
    parser.add_argument("--max-turns", type=int, default=16, help="单场景最多对话轮数")
    parser.add_argument("--out", type=Path, default=None, help="完整结果 JSON")
    parser.add_argument("--transcripts-out", type=Path, default=None,
                        help="只写 transcript 数组，供 run_teaching_eval.py 复用")
    args = parser.parse_args()

    data = run_first_person(
        load_eval_set(args.cases), seed=args.seed, max_turns=max(4, args.max_turns),
    )
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text)
    if args.transcripts_out:
        rows = [item["transcript"] for item in data["results"]]
        args.transcripts_out.write_text(
            json.dumps({"transcripts": rows}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    summary = data["summary"]
    print(
        f"[first-person] {data['scenarios']} 场景/{data['personas']} 画像；"
        f"通过 {summary['passed']}/{summary['total']}；"
        f"出口 {summary.get('exit_reasons', [])}",
        file=sys.stderr,
    )
    # 低水平画像本就应该失败；模拟退出码不用于判断“教学通过”。
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
