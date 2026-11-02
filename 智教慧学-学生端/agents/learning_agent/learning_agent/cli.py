"""本地样例运行和 JSON Schema 导出，不加载任何模型或云端凭据。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .contracts import PlanningInput, PlanningProposal
from .samples import ROOT, SAMPLE_NAMES, check_samples, run_sample


def export_schemas(destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for model in (PlanningInput, PlanningProposal):
        (destination / f"{model.__name__}.schema.json").write_text(
            json.dumps(model.model_json_schema(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="第一轮本地规划骨架，无需模型 Key")
    commands = parser.add_subparsers(dest="command", required=True)
    sample = commands.add_parser("sample", help="运行一个合成样例")
    sample.add_argument("name", choices=SAMPLE_NAMES)
    commands.add_parser("check-samples", help="核对全部共享样例的预期结果")
    commands.add_parser("export-schemas", help="导出当前契约到 schemas 目录")
    args = parser.parse_args()
    if args.command == "sample":
        result = run_sample(args.name)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["success"] else 2
    if args.command == "check-samples":
        return 1 if check_samples() else 0
    export_schemas(ROOT / "schemas")
    print("已导出输入和建议 JSON Schema")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
