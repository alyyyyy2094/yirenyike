#!/usr/bin/env python3
"""从 FastAPI 生成 OpenAPI 与前端 TypeScript 类型，并提供漂移检查。

用法：
    python tools/export_openapi.py --write          # 更新生成文件
    python tools/export_openapi.py --check          # CI：生成结果必须与仓库一致
    python tools/export_openapi.py --json-out ...   # 可选：导出 openapi.json

工具只读取应用路由和 schema，不启动 lifespan、不连接数据库、不读写业务数据。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent
DEFAULT_TYPES = PROJECT_ROOT / "frontend" / "src" / "types" / "api-generated.ts"

# 仅用于 schema 生成；不改变运行时配置，也不会写入仓库。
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


def _build_spec() -> dict:
    for key, value in _PLACEHOLDERS.items():
        os.environ.setdefault(key, value)
    if str(BACKEND_ROOT) not in sys.path:
        sys.path.insert(0, str(BACKEND_ROOT))
    from app.main import app

    return app.openapi()


def _ts_type(schema: dict) -> str:
    if not isinstance(schema, dict):
        return "unknown"
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    if "const" in schema:
        value = schema["const"]
        return "null" if value is None else json.dumps(value, ensure_ascii=False)
    enum = schema.get("enum")
    if enum is not None:
        return " | ".join(
            "null" if value is None else json.dumps(value, ensure_ascii=False)
            for value in enum
        ) or "never"
    for key in ("oneOf", "anyOf"):
        if key in schema:
            parts = [_ts_type(item) for item in schema[key]]
            if schema.get("nullable") and "null" not in parts:
                parts.append("null")
            return " | ".join(dict.fromkeys(parts)) or "unknown"
    if "allOf" in schema:
        parts = [_ts_type(item) for item in schema["allOf"]]
        return " & ".join(dict.fromkeys(parts)) or "unknown"
    kind = schema.get("type")
    if isinstance(kind, list):
        return " | ".join(
            "null" if item == "null" else _ts_type({**schema, "type": item})
            for item in kind
        )
    if kind == "array":
        item = _ts_type(schema.get("items", {}))
        if " | " in item and not (item.startswith("(") and item.endswith(")")):
            item = f"({item})"
        return f"{item}[]"
    if kind == "object" or "properties" in schema:
        props = schema.get("properties") or {}
        if not props:
            additional = schema.get("additionalProperties")
            if isinstance(additional, dict):
                return f"Record<string, {_ts_type(additional)}>"
            return "Record<string, unknown>"
        required = set(schema.get("required") or [])
        lines = []
        for name, value in props.items():
            key = name if name.replace("_", "").isalnum() and not name[:1].isdigit() else json.dumps(name, ensure_ascii=False)
            lines.append(f"  {key}{'' if name in required else '?'}: {_ts_type(value)};")
        return "{\n" + "\n".join(lines) + "\n}"
    if kind == "null":
        return "null"
    if kind in ("integer", "number"):
        return "number"
    if kind == "boolean":
        return "boolean"
    if kind == "string":
        return "string"
    return "unknown"


def _render_types(spec: dict) -> str:
    schemas = spec.get("components", {}).get("schemas", {})
    lines = [
        "/* eslint-disable */",
        "// Generated from backend OpenAPI by backend/tools/export_openapi.py.",
        "// Do not edit by hand; run `python tools/export_openapi.py --write`.",
        "",
    ]
    for name in sorted(schemas):
        schema = schemas[name]
        if schema.get("type") == "object" and schema.get("properties"):
            required = set(schema.get("required") or [])
            lines.append(f"export interface {name} {{")
            for prop, value in schema["properties"].items():
                key = prop if prop.replace("_", "").isalnum() and not prop[:1].isdigit() else json.dumps(prop, ensure_ascii=False)
                lines.append(f"  {key}{'' if prop in required else '?'}: {_ts_type(value)};")
            lines.append("}")
        else:
            lines.append(f"export type {name} = {_ts_type(schema)};")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="写入生成文件")
    parser.add_argument("--check", action="store_true", help="检查生成文件是否最新")
    parser.add_argument("--types-out", type=Path, default=DEFAULT_TYPES)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()
    if args.write and args.check:
        parser.error("--write 与 --check 只能二选一")

    spec = _build_spec()
    types = _render_types(spec)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n",
        )
        print(f"openapi: {args.json_out}")
    if args.write:
        args.types_out.parent.mkdir(parents=True, exist_ok=True)
        args.types_out.write_text(types, encoding="utf-8", newline="\n")
        print(f"types written: {args.types_out}")
        return 0
    if args.check:
        if not args.types_out.exists():
            print(f"缺少生成文件：{args.types_out}；请先运行 --write", file=sys.stderr)
            return 1
        current = args.types_out.read_text(encoding="utf-8")
        if current != types:
            print(
                f"生成类型已过期：{args.types_out}；请运行 `python tools/export_openapi.py --write`",
                file=sys.stderr,
            )
            return 1
        print(f"contract types up to date: {args.types_out}")
        return 0
    print(
        f"OpenAPI paths={len(spec.get('paths', {}))} "
        f"schemas={len(spec.get('components', {}).get('schemas', {}))} "
        f"types_lines={len(types.splitlines())}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
