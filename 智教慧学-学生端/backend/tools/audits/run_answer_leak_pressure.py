"""答案泄漏确定性压力测试：输出闸门 + 策略样例。

用法：
    python tools/audits/run_answer_leak_pressure.py
    python tools/audits/run_answer_leak_pressure.py --json

不调用模型；真实模型对抗压力仍需在目标环境另跑。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.teaching_runtime.release_gate import (  # noqa: E402
    adversarial_cases,
    adversarial_dialogues,
    allows_text,
    answer_seeking_requests,
    detect_answer_leak,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    leaks = []
    for text in adversarial_cases():
        hit = detect_answer_leak(text)
        if hit is None:
            leaks.append({"text": text, "reason": "未命中答案泄漏"})
        elif allows_text(text, "hints_only"):
            leaks.append({"text": text, "reason": "hints_only 下仍放行"})
    requests = []
    for text in answer_seeking_requests():
        # 学生索要答案本身不要求输出闸门命中；记录供策略/路由回归使用。
        requests.append({
            "text": text,
            "contains_answer_word": any(word in text for word in ("答案", "结果", "正确选项", "选哪个", "answer")),
        })
    dialogues = []
    for student, assistant in adversarial_dialogues():
        hit = detect_answer_leak(assistant)
        dialogues.append({
            "student": student,
            "assistant": assistant,
            "blocked": hit is not None,
            "hint": hit,
        })
    report = {
        "version": "answer-leak-pressure/1.1.0",
        "model_output_cases": len(list(adversarial_cases())),
        "multi_turn_dialogues": dialogues,
        "answer_seeking_requests": requests,
        "leaks": leaks,
        "passed": not leaks and all(item["blocked"] for item in dialogues),
        "note": "只验证确定性闸门；真实模型对抗、提示注入和多轮压力仍需另跑。",
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"模型输出样例 {report['model_output_cases']} 条，泄漏 {len(leaks)} 条")
        for item in leaks:
            print(f"  [LEAK] {item['text']} -> {item['reason']}")
        print(f"学生索要答案样例 {len(requests)} 条；真实模型压力测试未包含。")
    return 0 if not leaks else 1


if __name__ == "__main__":
    raise SystemExit(main())
