#!/usr/bin/env python3
"""审计 API 路由的 response_model，并维护存量基线。

用法：
    python tools/audit_response_models.py --write   # 更新基线
    python tools/audit_response_models.py --check   # CI：新增无模型路由必须失败

基线只允许存量；新增路由必须声明 response_model，或显式更新基线并说明原因。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
BASELINE = BACKEND_ROOT / "tests" / "response_model_baseline.json"
_PLACEHOLDERS = {
    "AI_SERVICE_URL": "http://127.0.0.1:8001",
    "AI_SERVICE_TOKEN": "ci-schema-token-0123456789abcdef0123456789abcdef",
    "SERVICE_TOKEN": "ci-schema-token-0123456789abcdef0123456789abcdef",
    "JWT_SECRET_KEY": "ci-schema-jwt-0123456789abcdef0123456789abcdef",
    "AGE_HOST": "127.0.0.1",
    "AGE_PORT": "5432",
    "AGE_DB": "schema",
    "AGE_USER": "schema",
    "AGE_PASSWORD": "schema",
    "AGE_GRAPH_NAME": "schema",
}


def _operations() -> tuple[list[dict[str, str]], int]:
    for key, value in _PLACEHOLDERS.items():
        os.environ.setdefault(key, value)
    if str(BACKEND_ROOT) not in sys.path:
        sys.path.insert(0, str(BACKEND_ROOT))
    from fastapi.routing import APIRoute

    from app.main import app

    missing: list[dict[str, str]] = []
    total = 0
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        path = route.path
        if not path.startswith("/api/"):
            continue
        methods = sorted(method for method in route.methods if method not in {"HEAD", "OPTIONS"})
        for method in methods:
            total += 1
            if route.response_model is None:
                missing.append({"method": method, "path": path})
    missing.sort(key=lambda item: (item["path"], item["method"]))
    return missing, total


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="写入基线")
    parser.add_argument("--check", action="store_true", help="检查新增无模型路由")
    args = parser.parse_args()
    if args.write and args.check:
        parser.error("--write 与 --check 只能二选一")

    missing, total = _operations()
    if args.write:
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text(
            json.dumps(
                {
                    "generated_by": "backend/tools/audit_response_models.py",
                    "total_operations": total,
                    "modeled_operations": total - len(missing),
                    "missing": missing,
                },
                ensure_ascii=False,
                indent=2,
            ) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"baseline written: {BASELINE} ({total - len(missing)}/{total} modeled)")
        return 0
    if args.check:
        if not BASELINE.exists():
            print(f"缺少基线：{BASELINE}；请先运行 --write", file=sys.stderr)
            return 1
        baseline = _load(BASELINE)
        current = {(item["method"], item["path"]) for item in missing}
        expected = {(item["method"], item["path"]) for item in baseline.get("missing", [])}
        new_missing = sorted(current - expected)
        fixed = sorted(expected - current)
        if new_missing:
            print("新增路由缺少 response_model：", file=sys.stderr)
            for method, path in new_missing:
                print(f"  {method} {path}", file=sys.stderr)
            print("请补 response_model，或更新基线并说明原因。", file=sys.stderr)
            return 1
        if fixed:
            print(
                f"有 {len(fixed)} 条存量路由已补模型；请运行 --write 刷新基线。",
                file=sys.stderr,
            )
            return 1
        print(
            f"response_model baseline ok: "
            f"{baseline.get('modeled_operations', total - len(missing))}/{total} modeled"
        )
        return 0
    print(
        f"response_model coverage: {total - len(missing)}/{total}; "
        f"missing={len(missing)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
