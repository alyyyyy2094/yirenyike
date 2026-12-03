# -*- coding: utf-8 -*-
"""Q1 高频专题资源盘点：只读汇总教材、演示、带练、判分、验证和复习状态。

用法：
    .venv/Scripts/python.exe -B tools/audits/audit_topic_resources.py
    .venv/Scripts/python.exe -B tools/audits/audit_topic_resources.py --json ../docs/engineering/coverage/topic-resources-2026-12-02.json
    .venv/Scripts/python.exe -B tools/audits/audit_topic_resources.py --strict

口径：
- `teaching_ready`：教材、演示、带练、判分、独立验证均有仓库内可复算/可核对实现，
  或课程明确标注 n/a；不把通用 SM-2 当成专题复习已验收。
- `review` 单列：当前所有小节都只有通用 SM-2，真实延迟复测和教师审校未做。
- 本工具不连接数据库、不调用模型、不写掌握度。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.workbench_capability_matrix import DIMENSION_LABELS, build_matrix  # noqa: E402

# 首链“独立中序遍历”之外的常见课程主线；概念/目录小节另见 47×10 矩阵。
HIGH_FREQUENCY_SECTIONS = (
    "2.3", "2.8",
    "3.1", "3.2", "3.3",
    "4.1", "4.2", "4.3",
    "5.3", "5.5", "5.7",
    "6.3", "6.5", "6.6",
    "7.2", "7.3", "7.4",
    "8.2", "8.3", "8.4", "8.5", "8.6",
)

# 判断“可完整学习”的核心维度；先修属于教师/图谱确认，复习单独列出。
CORE_DIMENSIONS = ("textbook", "demo", "practice", "scoring", "verification")
SUPPORT_DIMENSIONS = ("question_types", "misstep", "review")
READY = {"ready", "n/a"}


def _section_rows():
    matrix = build_matrix()
    by_code = {str(item.get("section_code")): item for item in matrix.get("sections", [])}
    rows = []
    for code in HIGH_FREQUENCY_SECTIONS:
        section = by_code.get(code)
        if section is None:
            rows.append({"section_code": code, "section_title": "未登记", "missing_section": True})
            continue
        dims = section.get("dimensions") or {}
        statuses = {name: (dims.get(name) or {}).get("status", "missing") for name in DIMENSION_LABELS}
        gaps = [
            f"{DIMENSION_LABELS[name]}={statuses[name]}"
            for name in (*CORE_DIMENSIONS, *SUPPORT_DIMENSIONS)
            if statuses[name] not in READY
        ]
        rows.append({
            "section_code": code,
            "section_title": section.get("section_title") or "",
            "chapter": section.get("chapter"),
            "methods": [item.get("method") for item in section.get("methods") or []],
            "statuses": statuses,
            "gaps": gaps,
            "teaching_ready": all(statuses[name] in READY for name in CORE_DIMENSIONS),
            "review_ready": statuses["review"] in READY,
        })
    return rows


def build_report() -> dict:
    rows = _section_rows()
    ready = [row for row in rows if row.get("teaching_ready")]
    return {
        "schema_version": "topic-resources/1.0.0",
        "generated_at": "2026-12-02",
        "scope": "首链中序之外的高频专题首批盘点",
        "summary": {
            "sections": len(rows),
            "teaching_ready": len(ready),
            "teaching_partial": len(rows) - len(ready),
            "review_ready": sum(1 for row in rows if row.get("review_ready")),
            "missing_sections": [row["section_code"] for row in rows if row.get("missing_section")],
        },
        "sections": rows,
    }


def to_markdown(report: dict) -> str:
    heading = "| 小节 | 名称 | 教材 | 演示 | 带练 | 判分 | 验证 | 复习 | 结论 | 缺口 |"
    divider = "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"
    lines = [
        "# 高频专题资源盘点（2026-12-02）",
        "",
        "> 类型：审计 | 状态：只读盘点 | 创建：2026-12-02 | 更新：2026-12-02 | 负责人：实施 AI Agent",
        "> 关联：[统一学习任务服务实施计划](../plans/一人一课-统一学习任务服务-实施计划-2026-11-01.md) · [47 节十项矩阵](工作台47节十项能力矩阵-2026-12-01.md) · [方法级矩阵](../engineering/全课程方法覆盖矩阵-2026-12-01.md)",
        "> 边界：自动盘点只证明仓库内有可复算/可核对的实现；不代表教师审校、真人试学、真机/弱网或学习效果。",
        "",
        f"> 自动生成：`backend/tools/audits/audit_topic_resources.py`；范围：{report['scope']}。",
        "",
        "## 汇总",
        "",
        f"- 小节：{report['summary']['sections']}",
        f"- 教学路径完整：{report['summary']['teaching_ready']}",
        f"- 仍有缺口：{report['summary']['teaching_partial']}",
        f"- 专题复习已验收：{report['summary']['review_ready']}（当前通用 SM-2 不计入）",
        "",
        heading,
        divider,
    ]
    for row in report["sections"]:
        if row.get("missing_section"):
            lines.append(f"| {row['section_code']} | 未登记 | - | - | - | - | - | - | missing | 小节未进入矩阵 |")
            continue
        statuses = row["statuses"]
        label = lambda name: statuses[name]  # noqa: E731
        lines.append(
            f"| {row['section_code']} | {row['section_title']} | {label('textbook')} | {label('demo')} | "
            f"{label('practice')} | {label('scoring')} | {label('verification')} | {label('review')} | "
            f"{'可完整学习' if row['teaching_ready'] else 'partial'} | {'；'.join(row['gaps']) or '无'} |"
        )
    lines += [
        "",
        "## 判读",
        "",
        "- `ready` 只代表仓库内有确定性实现或已审核资源；`review` 表示工程链路存在但需教师/课程负责人确认。",
        "- 本轮矩阵接线已把 2.3、2.8、4.1、4.2、4.3、5.7 的带练补到 ready，并补上 8.4 简单选择排序逐趟示例。",
        "- 复习维度当前统一为 `partial`：只有通用 SM-2，方法级延迟复测和真实学生数据未验收。",
        "- 概念/目录/比较小节（如 6.1、6.2、7.1、8.1）不在本表强行补结构化带练，缺口见 47×10 矩阵。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Q1 高频专题资源只读盘点")
    parser.add_argument("--json", type=Path, help="同时写出 JSON 报告")
    parser.add_argument("--markdown", type=Path, help="写出 Markdown 报告")
    parser.add_argument("--strict", action="store_true", help="有必修维度缺口或未登记小节时返回 1")
    args = parser.parse_args()

    report = build_report()
    print(to_markdown(report))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(to_markdown(report), encoding="utf-8")
    if args.strict:
        summary = report["summary"]
        return 0 if summary["missing_sections"] == [] and summary["teaching_partial"] == 0 else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
