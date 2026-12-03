# -*- coding: utf-8 -*-
"""校验 P6/A603 审核题库目录：题量、题型、答案、结构签名与教师审校边界。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.learning_reviewed_questions import summary, validate  # noqa: E402


def main() -> int:
    report = summary()
    errors = validate()
    if errors:
        print(f"A603 审核题库自检失败：{len(errors)} 项")
        for error in errors:
            print(f"- {error}")
        return 1
    print(
        f"A603 审核题库自检通过：{report['sections']} 小节、{report['questions']} 题、"
        f"{report['methods']} 个方法；每节至少 {report['min_per_section']} 题；教师审校 {report['teacher_review']}。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
