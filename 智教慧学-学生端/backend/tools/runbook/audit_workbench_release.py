# -*- coding: utf-8 -*-
"""对话工作台发布前工程自检。

把 47 小节十项矩阵、外部来源逐节矩阵和四类学科夹具合成一个只读发布闸门。
只证明“工程资料齐全、确定性夹具通过”，不替代教师审校、真人试学、真机、
弱网、目标环境多实例和 G8 生产发布。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.services.external_resource_matrix import build_report as build_external  # noqa: E402
from app.services.subject_adapters import evaluate_all, validate_adapter, ADAPTERS  # noqa: E402
from app.services.workbench_capability_matrix import build_matrix  # noqa: E402

EXTERNAL_BOUNDARIES = [
    "独立教师/真人审校尚未签字；当前审校为 AI 子 Agent 或项目负责人确认。",
    "真人试学、隔日保持、迁移测验和教学增益未验证。",
    "真实手机、Safari/Firefox、弱网和触屏手势未验证。",
    "目标生产主机/LB/TLS、多主机滚动发布、容量和真实模型费用未验证。",
    "自组模拟考、费曼检验和 Judge 复核层未实施。",
]


def _adapter_errors() -> list[str]:
    errors: list[str] = []
    for adapter in ADAPTERS.values():
        errors.extend(validate_adapter(adapter))
    for result in evaluate_all():
        if not result.get("passed"):
            errors.append(f"{result.get('subject')}: 夹具未通过 {result.get('failures') or result.get('error')}")
    return errors


def build_release_report() -> dict:
    matrix = build_matrix()
    external = build_external()
    adapter_errors = _adapter_errors()
    method_summary = (matrix.get("method_coverage") or {}).get("summary") or {}
    errors = []
    if matrix["summary"]["missing_cells"]:
        errors.append(f"能力矩阵仍有 {matrix['summary']['missing_cells']} 个 missing")
    if method_summary.get("missing"):
        errors.append(f"方法级矩阵仍有 {method_summary['missing']} 个 missing")
    for status in ("visual_only", "rule_only"):
        if method_summary.get(status):
            errors.append(f"方法级矩阵仍有 {method_summary[status]} 个 {status}")
    if not (matrix.get("method_coverage") or {}).get("registry_ok"):
        errors.append("方法级注册表一致性未通过")
    if external["summary"]["missing"]:
        errors.append(f"外部来源仍有 {external['summary']['missing']} 个 missing")
    errors.extend(f"学科夹具：{item}" for item in adapter_errors)
    engineering_passed = not errors
    release_ready = (
        engineering_passed
        and matrix["summary"]["partial_cells"] == 0
        and matrix["summary"]["review_cells"] == 0
        and external["summary"]["partial"] == 0
        and external["summary"]["zero_approved_sections"] == 0
    )
    return {
        "schema_version": "workbench-release-audit/1.1.0",
        "engineering": {
            "passed": engineering_passed,
            "release_ready": release_ready,
            "errors": errors,
            "matrix": matrix["summary"],
            "method_coverage": method_summary,
            "graph_prerequisites": matrix.get("graph_prerequisites") or {},
            "external": external["summary"],
            "subjects": [item["subject"] for item in evaluate_all()],
        },
        "external_boundaries": EXTERNAL_BOUNDARIES,
    }


def to_markdown(report: dict) -> str:
    engineering = report["engineering"]
    lines = [
        "# 对话工作台发布前工程自检（2026-12-02）",
        "",
        "> 类型：审计 | 状态：只读工程闸门 | 创建：2026-12-01 | 更新：2026-12-02 | 负责人：实施 AI Agent",
        "> 工程通过不等于 G6/G8 教学/生产通过。",
        "",
        "## 工程闸门",
        "",
        f"- 结果：{'PASS' if engineering['passed'] else 'FAIL'}",
        f"- 完整发布就绪：{'YES' if engineering.get('release_ready') else 'NO'}（partial/review 未清零）",
        f"- 能力矩阵：{engineering['matrix']}",
        f"- 方法级矩阵：{engineering.get('method_coverage')}",
        f"- 图谱先修快照：{engineering.get('graph_prerequisites')}",
        f"- 外部来源：{engineering['external']}",
        f"- 学科夹具：{'、'.join(engineering['subjects'])}",
        f"- 外部来源 teaching_ready：{engineering['external'].get('teaching_ready')}；无 approved 小节：{engineering['external'].get('zero_approved_sections')}",
        "",
    ]
    if engineering["errors"]:
        lines += ["### 未通过项", ""]
        lines += [f"- {item}" for item in engineering["errors"]]
        lines += [""]
    lines += ["## 外部边界（不计入工程 PASS）", ""]
    lines += [f"- {item}" for item in report["external_boundaries"]]
    lines += [""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", help="写入 JSON")
    parser.add_argument("--markdown", help="写入 Markdown")
    parser.add_argument("--strict", action="store_true", help="工程闸门失败时返回非零")
    parser.add_argument("--release", action="store_true", help="完整发布就绪才返回零")
    args = parser.parse_args()
    report = build_release_report()
    engineering = report["engineering"]
    print(
        f"工程闸门 {'PASS' if engineering['passed'] else 'FAIL'}；"
        f"完整发布就绪 {'YES' if engineering['release_ready'] else 'NO'}；"
        f"能力矩阵 missing {engineering['matrix']['missing_cells']}，"
        f"外部来源 missing {engineering['external']['missing']}，"
        f"学科夹具 {len(engineering['subjects'])} 个。"
    )
    if args.json:
        path = Path(args.json)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"JSON: {path}")
    if args.markdown:
        path = Path(args.markdown)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(to_markdown(report), encoding="utf-8")
        print(f"Markdown: {path}")
    if args.strict and not engineering["passed"]:
        return 1
    if args.release and not engineering["release_ready"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
