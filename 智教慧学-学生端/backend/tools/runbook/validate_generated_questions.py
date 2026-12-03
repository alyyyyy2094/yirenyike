"""离线校验生成题草稿：不调用模型，不写题库。

用法：
    python tools/runbook/validate_generated_questions.py drafts.json
    python tools/runbook/validate_generated_questions.py drafts.json --signatures existing.json

`drafts.json` 为题目数组；字段与 `/api/practice/questions/ingest` 的 items 一致。
`existing.json` 可选，为已有题目的结构签名数组，用于近似重复检查。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.question_validation import validate_draft  # noqa: E402


def _options(value) -> list[str] | None:
    return [str(item) for item in value] if isinstance(value, list) else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drafts", type=Path, help="生成题 JSON 数组")
    parser.add_argument("--signatures", type=Path, default=None,
                        help="已有题目结构签名 JSON 数组（可选）")
    args = parser.parse_args()

    drafts = json.loads(args.drafts.read_text(encoding="utf-8"))
    if not isinstance(drafts, list):
        print("错误：drafts 必须是 JSON 数组", file=sys.stderr)
        return 2
    existing = set()
    if args.signatures is not None:
        raw = json.loads(args.signatures.read_text(encoding="utf-8"))
        existing = {str(item) for item in raw if item}

    results = []
    rejected = 0
    for index, item in enumerate(drafts):
        result = validate_draft(
            question_type=str(item.get("question_type") or ""),
            description=str(item.get("question_description") or ""),
            answer=str(item.get("question_answer") or ""),
            options=_options(item.get("question_options")),
            explanation=item.get("question_explanation"),
            difficulty=int(item.get("question_difficulty") or 3),
            existing_signatures=existing,
        )
        existing.add(result["signature"])
        results.append({"index": index, **result})
        rejected += int(result["status"] == "rejected")

    print(json.dumps({
        "total": len(results),
        "rejected": rejected,
        "needs_review": sum(1 for item in results if item["status"] == "needs_review"),
        "items": results,
        "note": "确定性校验；不替代人工确认和教师离线审校。",
    }, ensure_ascii=False, indent=2))
    return 1 if rejected else 0


if __name__ == "__main__":
    raise SystemExit(main())
