# -*- coding: utf-8 -*-
"""把 A405 三组运行结果整理成教师盲评包。

用法示例：
    python tools/export_a405_review.py \
      --runs _dbbackup/a405/legacy.json _dbbackup/a405/p4-single.json _dbbackup/a405/p4-expert.json \
      --out _dbbackup/a405/teacher-review.md \
      --key-out _dbbackup/a405/teacher-review-key.json

盲评包隐藏方案名并逐题打乱 A/B/C；揭盲键单独保存，不交给审阅人。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from .a405_common import DEFAULT_CASES, build_review_packet, load_cases, load_runs, validate_cases
except ImportError:  # 直接用 python tools/export_a405_review.py 运行时
    from a405_common import DEFAULT_CASES, build_review_packet, load_cases, load_runs, validate_cases


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=Path, nargs=3, required=True,
                        help="legacy / p4-single / p4-expert 三份 JSON")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--key-out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=405)
    args = parser.parse_args()

    cases = load_cases(args.cases)
    validate_cases(cases)
    runs = load_runs(args.runs)
    markdown, key = build_review_packet(cases, runs, seed=args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.key_out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(markdown, encoding="utf-8")
    args.key_out.write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"审校包：{args.out}")
    print(f"揭盲键：{args.key_out}")


if __name__ == "__main__":
    main()
